"""Unit test cho `dss/services/model_explainability.py` (giải thích mô hình bằng SHAP).

Ghi nhận hành vi hiện tại trên mô hình nhỏ huấn luyện bằng dữ liệu mô phỏng
(`generate_data`), dùng đúng bộ tiền xử lý của app (`DataPreprocessor`):
- hình dạng đầu ra và tên đặc trưng sau tiền xử lý;
- giá trị SHAP cộng đủ về dự đoán (kiểm đúng lớp được giải thích);
- xử lý khi thiếu thư viện `shap` hoặc pipeline sai chuẩn (trả lỗi, không ném ngoại lệ);
- không rò cột nhãn vào đặc trưng (`filter_leakage_features` chạy trước khi huấn luyện).

Chỉ dùng mô hình cây (TreeExplainer) nên mỗi test chạy trong phần nhỏ của giây.
"""

from __future__ import annotations

import importlib.util
import sys

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from dss.core.data_helpers import generate_data
from dss.core.target_utils import filter_leakage_features
from dss.core.training.preprocessing import DataPreprocessor
from dss.services import model_explainability as mx

shap = pytest.importorskip("shap")

# Cột nhãn và các cột suy ra từ nhãn mà generate_data() sinh kèm; không cột nào được lọt vào đặc trưng.
_LEAKY_COLUMNS = {"xep_loai", "grade", "diem_ky_sau", "final_score", "student_id"}


# ----------------------------------------------------------------------------- dữ liệu, mô hình
@pytest.fixture(scope="module")
def student_df() -> pd.DataFrame:
    df = generate_data(n_students=120, random_state=7)
    # Thêm một cột phân loại để kiểm tên cột sau one-hot.
    df["khoa"] = np.random.RandomState(7).choice(["CNTT", "KinhTe"], len(df))
    return df


def _split_features(df: pd.DataFrame, target_col: str) -> tuple[list[str], list[str]]:
    features = filter_leakage_features(df, target_col, [c for c in df.columns if c != target_col])
    numeric = [c for c in features if pd.api.types.is_numeric_dtype(df[c])]
    categorical = [c for c in features if c not in numeric]
    return numeric, categorical


def _fit_pipeline(df: pd.DataFrame, target, model, target_col: str):
    numeric, categorical = _split_features(df, target_col)
    preprocessor = DataPreprocessor().create_preprocessor(numeric, categorical)
    pipeline = Pipeline([("preprocessor", preprocessor), ("model", model)])
    pipeline.fit(df[numeric + categorical], target)
    return pipeline, numeric, categorical


@pytest.fixture(scope="module")
def multiclass_model(student_df):
    model = RandomForestClassifier(n_estimators=15, max_depth=4, random_state=0)
    pipeline, numeric, categorical = _fit_pipeline(student_df, student_df["xep_loai"], model, "xep_loai")
    return pipeline, numeric + categorical, numeric


@pytest.fixture(scope="module")
def binary_model(student_df):
    target = (student_df["diem_ky_sau"] >= 7.0).astype(int)
    model = RandomForestClassifier(n_estimators=15, max_depth=4, random_state=0)
    pipeline, numeric, categorical = _fit_pipeline(student_df, target, model, "diem_ky_sau")
    return pipeline, numeric + categorical


@pytest.fixture(scope="module")
def regression_model(student_df):
    model = RandomForestRegressor(n_estimators=15, max_depth=4, random_state=0)
    pipeline, numeric, categorical = _fit_pipeline(student_df, student_df["diem_ky_sau"], model, "diem_ky_sau")
    return pipeline, numeric + categorical, numeric


def _expected_names(numeric: list[str]) -> list[str]:
    """Tên đặc trưng sau tiền xử lý, đã bỏ tiền tố num__/cat__: cột số giữ nguyên, cột 'khoa' thành one-hot."""
    return [*numeric, "khoa_CNTT", "khoa_KinhTe"]


# ----------------------------------------------------------------------------- chống rò nhãn
@pytest.mark.parametrize("target_col", ["xep_loai", "diem_ky_sau"])
def test_leakage_filter_drops_target_aliases_and_id_but_keeps_predictors(student_df, target_col):
    features, removed = filter_leakage_features(
        student_df, target_col, [c for c in student_df.columns if c != target_col], return_removed=True
    )

    assert not (_LEAKY_COLUMNS & set(features))
    assert set(removed) == _LEAKY_COLUMNS - {target_col}
    for predictor in ("diem_ky_nay", "diem_giua_ky", "ty_le_diem_danh", "khoa"):
        assert predictor in features


def test_shap_feature_names_never_contain_label_columns(student_df, multiclass_model):
    pipeline, features, _ = multiclass_model

    sv, err = mx.compute_shap_local_explanation(
        pipeline, student_df[features].iloc[[0]], student_df[features], features
    )

    assert err is None, err
    names = set(sv.feature_names)
    assert not (names & _LEAKY_COLUMNS)
    assert not any(n.startswith(("xep_loai_", "grade_")) for n in names)


# ----------------------------------------------------------------------------- SHAP cục bộ
def test_local_explanation_multiclass_shape_names_and_predicted_class(student_df, multiclass_model):
    pipeline, features, numeric = multiclass_model
    row = student_df[features].iloc[[3]]

    sv, err = mx.compute_shap_local_explanation(pipeline, row, student_df[features], features)

    assert err is None, err
    assert sv.values.shape == (1, len(numeric) + 2)
    assert list(sv.feature_names) == _expected_names(numeric)
    # Lát cắt trả về là của lớp được dự đoán: base + tổng SHAP = xác suất của lớp đó.
    proba = pipeline.predict_proba(row)[0]
    predicted_index = list(pipeline.named_steps["model"].classes_).index(pipeline.predict(row)[0])
    assert sv.base_values[0] + sv.values[0].sum() == pytest.approx(proba[predicted_index], abs=1e-6)


def test_local_explanation_regression_is_additive(student_df, regression_model):
    pipeline, features, numeric = regression_model
    row = student_df[features].iloc[[5]]

    sv, err = mx.compute_shap_local_explanation(
        pipeline, row, student_df[features], features, problem_type="regression"
    )

    assert err is None, err
    assert sv.values.shape == (1, len(numeric) + 2)
    assert list(sv.feature_names) == _expected_names(numeric)
    assert sv.base_values[0] + sv.values[0].sum() == pytest.approx(pipeline.predict(row)[0], abs=1e-6)


# ----------------------------------------------------------------------------- SHAP tổng thể
def _raw_tree_shap(pipeline, X):
    transformed = pipeline.named_steps["preprocessor"].transform(X)
    return shap.TreeExplainer(pipeline.named_steps["model"])(transformed)


def test_summary_multiclass_without_class_idx_averages_absolute_impact(student_df, multiclass_model):
    pipeline, features, numeric = multiclass_model
    background = student_df[features].iloc[:30]

    sv, err = mx.compute_shap_summary(pipeline, background, features)

    assert err is None, err
    raw = _raw_tree_shap(pipeline, background)
    assert raw.values.shape[2] > 2  # đúng là bài toán nhiều lớp
    assert sv.values.shape == (30, len(numeric) + 2)
    assert list(sv.feature_names) == _expected_names(numeric)
    np.testing.assert_allclose(sv.values, np.abs(raw.values).mean(axis=-1))
    assert (sv.values >= 0).all()


def test_summary_multiclass_with_class_idx_returns_that_class_slice(student_df, multiclass_model):
    pipeline, features, _ = multiclass_model
    background = student_df[features].iloc[:30]

    sv, err = mx.compute_shap_summary(pipeline, background, features, class_idx=1)

    assert err is None, err
    np.testing.assert_allclose(sv.values, _raw_tree_shap(pipeline, background).values[:, :, 1])


def test_summary_multiclass_out_of_range_class_idx_falls_back_to_average(student_df, multiclass_model):
    pipeline, features, _ = multiclass_model
    background = student_df[features].iloc[:20]

    sv, err = mx.compute_shap_summary(pipeline, background, features, class_idx=99)

    assert err is None, err
    np.testing.assert_allclose(sv.values, np.abs(_raw_tree_shap(pipeline, background).values).mean(axis=-1))


def test_summary_binary_defaults_to_positive_class(student_df, binary_model):
    pipeline, features = binary_model
    background = student_df[features].iloc[:25]

    sv, err = mx.compute_shap_summary(pipeline, background, features)

    assert err is None, err
    assert sv.values.shape == (25, len(sv.feature_names))
    np.testing.assert_allclose(sv.values, _raw_tree_shap(pipeline, background).values[:, :, 1])


def test_summary_regression_shape(student_df, regression_model):
    pipeline, features, numeric = regression_model

    sv, err = mx.compute_shap_summary(pipeline, student_df[features].iloc[:20], features, problem_type="regression")

    assert err is None, err
    assert sv.values.shape == (20, len(numeric) + 2)


# ----------------------------------------------------------------------------- thiếu SHAP, pipeline sai chuẩn
def test_shap_available_flag_matches_installed_library():
    import dss.config as dss_config

    assert dss_config.SHAP_AVAILABLE is (importlib.util.find_spec("shap") is not None)


def test_missing_shap_library_returns_friendly_error(student_df, multiclass_model, monkeypatch):
    pipeline, features, _ = multiclass_model
    monkeypatch.setitem(sys.modules, "shap", None)  # `import shap` ném ImportError như khi chưa cài

    local, local_err = mx.compute_shap_local_explanation(
        pipeline, student_df[features].iloc[[0]], student_df[features], features
    )
    summary, summary_err = mx.compute_shap_summary(pipeline, student_df[features], features)

    assert local is None and summary is None
    assert local_err == summary_err == "Thư viện `shap` chưa được cài (pip install shap)."


def test_pipeline_without_preprocessor_returns_error_not_exception(student_df):
    numeric, _ = _split_features(student_df, "diem_ky_sau")
    pipeline = Pipeline([("model", RandomForestRegressor(n_estimators=5, random_state=0))])
    pipeline.fit(student_df[numeric], student_df["diem_ky_sau"])

    local, local_err = mx.compute_shap_local_explanation(
        pipeline, student_df[numeric].iloc[[0]], student_df[numeric], numeric, problem_type="regression"
    )
    summary, summary_err = mx.compute_shap_summary(pipeline, student_df[numeric], numeric, problem_type="regression")

    assert local is None and "thiếu 'model' hoặc 'preprocessor'" in local_err
    assert summary is None and summary_err.startswith("Pipeline không theo chuẩn chung")


def test_input_missing_a_trained_column_returns_error_not_exception(student_df, multiclass_model):
    pipeline, features, _ = multiclass_model
    broken = student_df[features].drop(columns=["diem_giua_ky"])

    sv, err = mx.compute_shap_local_explanation(pipeline, broken.iloc[[0]], broken, features)

    assert sv is None
    assert err.startswith("Không thể tính SHAP cho mô hình này:")


# ----------------------------------------------------------------------------- hàm phụ
def test_resolve_feature_names_strips_column_transformer_prefixes(multiclass_model):
    pipeline, features, numeric = multiclass_model
    preprocessor = pipeline.named_steps["preprocessor"]

    assert any(n.startswith("num__") for n in preprocessor.get_feature_names_out())
    assert mx._resolve_shap_feature_names(preprocessor, features, 0) == _expected_names(numeric)


def test_resolve_feature_names_falls_back_to_numbered_names():
    class _NoNames:
        pass

    assert mx._resolve_shap_feature_names(_NoNames(), ["a", "b"], 3) == ["Feature 0", "Feature 1", "Feature 2"]


def test_input_transformer_skips_sampler_and_passthrough_steps():
    class _Step:
        def transform(self, X):
            return X

    class _Sampler:
        def fit_resample(self, X, y):
            return X, y

    pre, select = _Step(), _Step()

    single = mx._shap_input_transformer(
        Pipeline(
            [("preprocessor", pre), ("smote", _Sampler()), ("skip", "passthrough"), ("model", LogisticRegression())]
        )
    )
    chained = mx._shap_input_transformer(
        Pipeline([("preprocessor", pre), ("smote", _Sampler()), ("select", select), ("model", LogisticRegression())])
    )

    assert single is pre
    assert [name for name, _ in chained.steps] == ["preprocessor", "select"]


# ----------------------------------------------------------------------------- độ quan trọng đặc trưng
def test_production_feature_importance_top_n_sorted_with_processed_names(multiclass_model):
    pipeline, features, numeric = multiclass_model

    top = mx.get_production_feature_importance(pipeline, features, top_n=4)
    every = mx.get_production_feature_importance(pipeline, features, top_n=100)

    assert list(top.columns) == ["Feature", "Importance (%)"]
    assert len(top) == 4
    assert top["Importance (%)"].is_monotonic_decreasing
    assert set(every["Feature"]) == set(_expected_names(numeric))
    assert every["Importance (%)"].sum() == pytest.approx(100.0, abs=0.1)


def test_production_feature_importance_empty_for_model_without_importances(student_df):
    numeric, _ = _split_features(student_df, "diem_ky_sau")
    target = (student_df["diem_ky_sau"] >= 7.0).astype(int)
    pipeline = Pipeline([("model", LogisticRegression(max_iter=500))]).fit(student_df[numeric], target)

    result = mx.get_production_feature_importance(pipeline, numeric)

    assert result.empty
    assert list(result.columns) == ["Feature", "Importance (%)"]


def test_production_feature_importance_without_preprocessor_uses_feature_cols_or_numbers(student_df):
    numeric, _ = _split_features(student_df, "diem_ky_sau")
    pipeline = Pipeline([("model", RandomForestRegressor(n_estimators=5, random_state=0))])
    pipeline.fit(student_df[numeric], student_df["diem_ky_sau"])

    matching = mx.get_production_feature_importance(pipeline, numeric, top_n=100)
    mismatched = mx.get_production_feature_importance(pipeline, numeric[:2], top_n=100)

    assert set(matching["Feature"]) == set(numeric)
    assert set(mismatched["Feature"]) == {f"Feature {i}" for i in range(len(numeric))}


def test_production_feature_importance_never_raises_on_bad_input():
    result = mx.get_production_feature_importance(None, ["a"])

    assert result.empty
    assert list(result.columns) == ["Feature", "Importance (%)"]
