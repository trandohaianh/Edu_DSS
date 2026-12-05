"""P-1: XGBoost Classifier bỏ qua GridSearchCV VÔ ĐIỀU KIỆN — kể cả khi dữ
liệu đủ lớn/cân bằng để tối ưu an toàn như LightGBM/Random Forest. Chỉ nên bỏ
qua khi THẬT SỰ có nguy cơ thiếu lớp trong fold (lớp nhỏ nhất < số fold yêu
cầu); ngược lại phải tối ưu bằng GridSearchCV với lưới nhỏ tương đương LightGBM."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

import pytest
from sklearn.base import clone

from dss.core import tuning
from dss.core.data_helpers import generate_data
from dss.core.trainers import XGBOOST_AVAILABLE, ClassificationTrainer
from dss.core.training import classification as classification_module

_N_TRAIN = 40


def _frame_with_minority_in_train(minority_in_train: int) -> pd.DataFrame:
    """40 dòng train (lớp "B" đúng `minority_in_train` dòng) + 10 dòng test có đủ 2 lớp."""
    rng = np.random.default_rng(11)
    train_labels = ["B"] * minority_in_train + ["A"] * (_N_TRAIN - minority_in_train)
    test_labels = ["A"] * 7 + ["B"] * 3
    labels = train_labels + test_labels
    return pd.DataFrame(
        {
            "f1": rng.normal(size=len(labels)) + np.where(np.array(labels) == "B", 1.5, 0.0),
            "f2": rng.normal(size=len(labels)),
            "target": labels,
        }
    )


@pytest.mark.skipif(not XGBOOST_AVAILABLE, reason="xgboost chưa cài đặt")
@pytest.mark.parametrize(
    ("minority_in_train", "expect_tuning"),
    [(4, True), (3, False)],
    ids=["minority-equals-folds-tunes", "minority-below-folds-skips"],
)
def test_xgboost_skips_gridsearch_only_when_minority_class_is_below_fold_count(
    monkeypatch, minority_in_train, expect_tuning
):
    """Ranh giới đúng của điều kiện an toàn: cv_folds=4, lớp nhỏ nhất trong train có 4 mẫu -> dò tham số;
    còn 3 mẫu (< 4 fold) -> huấn luyện trực tiếp với tham số ổn định."""
    tuned: list[str] = []

    def fake_tuned_fit(name, pipeline, param_grid, X, y, cv, scoring, sign=1.0):
        tuned.append(name)
        return clone(pipeline).fit(X, y), 0.5, 0.0, {}

    def fixed_split(X, y, **_kwargs):
        return X.iloc[:_N_TRAIN], X.iloc[_N_TRAIN:], y[:_N_TRAIN], y[_N_TRAIN:]

    monkeypatch.setenv("EDUDSS_N_JOBS", "1")
    monkeypatch.setattr(tuning, "tuned_fit", fake_tuned_fit)
    monkeypatch.setattr(classification_module, "train_test_split", fixed_split)

    results, *_ = ClassificationTrainer().train_and_evaluate(
        _frame_with_minority_in_train(minority_in_train),
        ["f1", "f2"],
        "target",
        ["XGBoost Classifier"],
        cv_folds=4,
        save_model=False,
    )

    assert "XGBoost Classifier" in results, results.get("__failed_models__")
    assert ("XGBoost Classifier" in tuned) is expect_tuning
    assert (results["XGBoost Classifier"].get("cv_mean") is not None) is expect_tuning


@pytest.mark.skipif(not XGBOOST_AVAILABLE, reason="xgboost chưa cài đặt")
def test_xgboost_still_skips_gridsearch_on_rare_class_sample_data():
    """Đối chứng: trên dữ liệu mẫu (lớp "Yếu" chỉ 2 mẫu, cv_folds mặc định=5),
    hành vi AN TOÀN (bỏ qua GridSearchCV) phải được giữ nguyên."""
    df = generate_data()
    feats = [c for c in df.columns if c not in ("student_id", "diem_ky_sau", "xep_loai", "final_score", "grade")]
    clf = ClassificationTrainer()
    results, *_ = clf.train_and_evaluate(df, feats, "xep_loai", ["XGBoost Classifier"], cv_folds=5, save_model=False)
    assert "XGBoost Classifier" in results
    assert results["XGBoost Classifier"].get("cv_mean") is None


@pytest.mark.skipif(not XGBOOST_AVAILABLE, reason="xgboost chưa cài đặt")
def test_xgboost_uses_gridsearch_when_enough_minority_samples(monkeypatch):
    """Trên dữ liệu đủ mẫu (lớp nhỏ nhất >= số fold), XGBoost PHẢI được tối ưu
    bằng GridSearchCV (cv_mean có giá trị) thay vì luôn train trực tiếp."""
    monkeypatch.setenv("EDUDSS_N_JOBS", "1")  # GridSearchCV chạy tuần tự: không chờ khởi động tiến trình con
    rng = np.random.RandomState(42)
    n_majority, n_minority = 340, 60
    n = n_majority + n_minority
    df = (
        pd.DataFrame(
            {
                "f1": rng.normal(0, 1, n),
                "f2": rng.normal(0, 1, n),
                "f3": rng.normal(0, 1, n),
                "target": ["A"] * n_majority + ["B"] * n_minority,
            }
        )
        .sample(frac=1.0, random_state=42)
        .reset_index(drop=True)
    )

    clf = ClassificationTrainer()
    results, *_ = clf.train_and_evaluate(
        df, ["f1", "f2", "f3"], "target", ["XGBoost Classifier"], cv_folds=3, save_model=False
    )
    assert "XGBoost Classifier" in results
    assert results["XGBoost Classifier"].get("cv_mean") is not None, (
        "XGBoost vẫn bỏ qua GridSearchCV dù lớp thiểu số (60 mẫu) >> số fold (3)."
    )
