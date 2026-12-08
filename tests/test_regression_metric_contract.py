"""FINAL GAP CLOSURE — Câu 33 (R-5): the regression metric contract must be
explicit, not silently inconsistent. Locks in the deliberate choice: MAE for
GridSearchCV hyperparameter tuning (outlier-robust, stable across small CV
folds), RMSE as the PRIMARY final-ranking metric (penalizes large errors
more — appropriate for an at-risk-student warning system where a large miss
matters more than several small ones), R2/MAE as SECONDARY metrics still
shown alongside. This test exists so a future change to either side of the
contract must consciously break it, not silently drift apart again.

Phía tuning được kiểm bằng hành vi: chạy RegressionTrainer thật trên dữ liệu nhỏ,
ghi lại tham số mà GridSearchCV (trong ``dss.core.tuning``) thực sự nhận."""

from __future__ import annotations

import warnings
from collections import OrderedDict

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import pytest

from dss.core import tuning
from dss.core.trainers import RegressionTrainer
from dss.services.model_service import build_metrics_dataframe, resolve_ranking_col


@pytest.fixture(scope="module")
def tuned_regression_run():
    """Một lượt huấn luyện hồi quy thật (Random Forest có dò lưới) với GridSearchCV bị theo dõi."""
    rng = np.random.default_rng(3)
    frame = pd.DataFrame({"f1": rng.normal(size=60), "f2": rng.normal(size=60)})
    frame["next_score"] = 3 * frame["f1"] - frame["f2"] + rng.normal(scale=0.3, size=60)

    grid_search_calls: list[dict] = []
    real_grid_search = tuning.GridSearchCV

    def spy_grid_search(*args, **kwargs):
        grid_search_calls.append(kwargs)
        return real_grid_search(*args, **kwargs)

    trainer = RegressionTrainer()
    # Lưới nhỏ cho nhanh — hợp đồng metric không phụ thuộc kích thước lưới.
    trainer.param_grids["Random Forest Regressor"] = {"model__n_estimators": [5, 10]}
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("EDUDSS_N_JOBS", "1")  # không khởi động tiến trình con joblib: test nhanh hơn nhiều
        mp.setattr(tuning, "GridSearchCV", spy_grid_search)
        mp.setattr(
            tuning, "_BEST_PARAMS_CACHE", OrderedDict()
        )  # không dùng lại tham số đã nhớ -> GridSearchCV chạy thật
        results, *_ = trainer.train_and_evaluate(
            frame, ["f1", "f2"], "next_score", ["Random Forest Regressor"], cv_folds=3, save_model=False
        )
    return results, grid_search_calls


def test_gridsearch_tuning_uses_mae_scoring(tuned_regression_run):
    results, calls = tuned_regression_run
    assert len(calls) == 1, "Random Forest Regressor có lưới tham số -> phải dò bằng GridSearchCV đúng 1 lần"
    assert calls[0]["scoring"] == "neg_mean_absolute_error", (
        "Hợp đồng metric: GridSearchCV tuning cho hồi quy phải dùng MAE (ít nhạy ngoại lai)."
    )
    # cv_mean báo cáo là MAE dương (đã đổi dấu từ neg_mean_absolute_error), không phải điểm âm.
    assert results["Random Forest Regressor"]["cv_mean"] > 0


def test_gridsearch_uses_single_metric_refit_no_ambiguity(tuned_regression_run):
    """refit=True (đơn tiêu chí, không phải multi-metric refit callable) —
    không có nhập nhằng metric nào được refit."""
    _results, calls = tuned_regression_run
    assert calls[0]["refit"] is True
    assert isinstance(calls[0]["scoring"], str), "Một tiêu chí duy nhất, không phải dict/list nhiều metric"


def test_ranking_col_primary_metric_is_rmse_for_regression():
    metrics_df = pd.DataFrame({"RMSE": [1.2, 0.9], "MAE": [1.0, 0.8], "R2 Score": [0.8, 0.9]})
    sort_col, ascending = resolve_ranking_col(metrics_df, "reg")
    assert sort_col == "RMSE", "RMSE phải là PRIMARY ranking metric cho hồi quy."
    assert ascending is True, "RMSE càng thấp càng tốt -> sort ascending."


def test_ranking_col_falls_back_to_r2_when_rmse_absent():
    """Nếu vì lý do nào đó RMSE không có sẵn, R2 Score là fallback hợp lý
    (KHÔNG phải MAE — giữ nhất quán với hợp đồng: MAE chỉ dùng cho tuning,
    không dùng để xếp hạng cuối cùng)."""
    metrics_df = pd.DataFrame({"MAE": [1.0, 0.8], "R2 Score": [0.8, 0.9]})
    sort_col, ascending = resolve_ranking_col(metrics_df, "reg")
    assert sort_col == "R2 Score"
    assert ascending is False, "R2 Score càng cao càng tốt -> sort descending."


def test_mae_and_r2_still_reported_as_secondary_metrics(tuned_regression_run):
    """Hợp đồng KHÔNG được ẩn MAE/R2 khỏi báo cáo chỉ vì RMSE là primary —
    cả 2 vẫn phải xuất hiện trong bảng kết quả dựng từ kết quả huấn luyện thật."""
    results, _calls = tuned_regression_run
    metrics_df = build_metrics_dataframe(results, "reg")
    row = metrics_df.loc["Random Forest Regressor"]
    for column in ("RMSE", "MAE", "R2 Score"):
        assert column in metrics_df.columns, column
        assert row[column] == pytest.approx(results["Random Forest Regressor"][column]), column
