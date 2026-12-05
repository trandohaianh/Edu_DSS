"""Lưới dò tham số theo cỡ dữ liệu (dss/core/tuning.py):
- dữ liệu nhỏ: lưới ĐẦY ĐỦ (RF phân loại 24, RF hồi quy 12) — ở đây lưới quyết
  định độ chính xác và chạy vẫn nhanh;
- dữ liệu lớn (>= tuning.LARGE_DATA_ROWS): lưới GỌN (8 / 4) + tối đa 3 fold —
  đo trên 20.000 SV, chọn cùng tham số tốt nhất với lưới đầy đủ.

Ngoài kiểm tra trên thuộc tính trainer, hai test ``*_grids_used_in_training*`` chạy
huấn luyện thật và ghi lại lưới mà ``tuning.tuned_fit`` THỰC SỰ nhận (audit ML-REG-001:
từng có khối ghi đè lưới nằm ngay trong vòng huấn luyện, lệch với lưới khai báo)."""

from __future__ import annotations

import itertools
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone

from dss.config import LIGHTGBM_AVAILABLE, XGBOOST_AVAILABLE
from dss.core import trainers, tuning
from dss.core.trainers import ClassificationTrainer, RegressionTrainer


def _combination_count(grid: dict) -> int:
    if not grid:
        return 0
    return len(list(itertools.product(*grid.values())))


def _spy_tuned_fit(monkeypatch) -> dict:
    """Thay ``tuning.tuned_fit`` (cả 2 trainer gọi qua ``tuning.tuned_fit``) bằng bản ghi lại lưới
    rồi fit thẳng pipeline — không chạy GridSearchCV nên test nhanh."""
    grids: dict = {}

    def fake_tuned_fit(name, pipeline, param_grid, X, y, cv, scoring, sign=1.0):
        grids[name] = param_grid
        fitted = clone(pipeline).fit(X, y)
        return fitted, 0.5, 0.0, {}

    monkeypatch.setenv("EDUDSS_N_JOBS", "1")
    monkeypatch.setattr(tuning, "tuned_fit", fake_tuned_fit)
    return grids


def _regression_frame() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    frame = pd.DataFrame({"f1": rng.normal(size=50), "f2": rng.normal(size=50)})
    frame["next_score"] = 2 * frame["f1"] + rng.normal(scale=0.5, size=50)
    return frame


def _classification_frame() -> pd.DataFrame:
    rng = np.random.default_rng(6)
    frame = pd.DataFrame({"f1": rng.normal(size=60), "f2": rng.normal(size=60)})
    frame["label"] = np.where(frame["f1"] + rng.normal(scale=0.5, size=60) > 0, "Đạt", "Chưa đạt")
    return frame


def test_random_forest_regressor_full_and_compact_grids():
    trainer = RegressionTrainer()
    assert _combination_count(trainer.param_grids["Random Forest Regressor"]) == 12
    assert _combination_count(trainer._compact_param_grids["Random Forest Regressor"]) == 4


def test_compact_grid_is_subset_of_full_grid():
    trainer = RegressionTrainer()
    full, compact = (
        trainer.param_grids["Random Forest Regressor"],
        trainer._compact_param_grids["Random Forest Regressor"],
    )
    assert all(set(v) <= set(full[k]) for k, v in compact.items())
    assert all(
        set(v) <= set(trainers.RF_CLASSIFIER_GRID_FULL[k]) for k, v in trainers.RF_CLASSIFIER_GRID_COMPACT.items()
    )


def test_linear_regression_has_no_grid_search():
    trainer = RegressionTrainer()
    assert trainer.param_grids["Linear Regression"] == {}


@pytest.mark.parametrize("large_data", [False, True], ids=["small-data-full-grid", "large-data-compact-grid"])
def test_regression_grids_used_in_training_are_the_declared_ones(monkeypatch, large_data):
    """Lưới hồi quy chỉ có MỘT nguồn: ``param_grids`` / ``_compact_param_grids`` khai báo ở __init__.
    Vòng huấn luyện phải dùng đúng lưới đó cho mọi mô hình, không tự định nghĩa lại."""
    grids = _spy_tuned_fit(monkeypatch)
    if large_data:
        monkeypatch.setattr(tuning, "LARGE_DATA_ROWS", 10)  # 40 dòng train đã tính là "lớn"
    trainer = RegressionTrainer()
    results, *_ = trainer.train_and_evaluate(
        _regression_frame(), ["f1", "f2"], "next_score", list(trainer.models), cv_folds=3, save_model=False
    )

    assert "__failed_models__" not in results, results.get("__failed_models__")
    tuned_models = {name for name, grid in trainer.param_grids.items() if grid}
    assert set(grids) == tuned_models, "Chỉ mô hình có lưới khai báo mới được dò tham số (Linear Regression thì không)"
    for name, used in grids.items():
        declared = trainer.param_grids[name]
        if large_data:  # mô hình không có lưới gọn riêng thì dùng lại lưới đầy đủ
            declared = trainer._compact_param_grids.get(name, declared)
        assert used == declared, name
    expected_rf = 4 if large_data else 12
    assert _combination_count(grids["Random Forest Regressor"]) == expected_rf


@pytest.mark.parametrize(
    "model_name,expected_combinations,requires",
    [
        ("Random Forest Regressor", 12, None),
        ("XGBoost Regressor", 4, "xgboost"),
        ("LightGBM Regressor", 4, "lightgbm"),
    ],
)
def test_exact_combination_counts_for_all_boosting_models(model_name, expected_combinations, requires):
    if requires == "xgboost" and not XGBOOST_AVAILABLE:
        pytest.skip("xgboost không cài trong môi trường này")
    if requires == "lightgbm" and not LIGHTGBM_AVAILABLE:
        pytest.skip("lightgbm không cài trong môi trường này")
    trainer = RegressionTrainer()
    grid = trainer.param_grids.get(model_name)
    assert grid is not None, f"{model_name} phải có param_grid (đã cài đặt package tương ứng)"
    assert _combination_count(grid) == expected_combinations


def test_large_data_fit_count_is_bounded():
    trainer = RegressionTrainer()
    n = tuning.LARGE_DATA_ROWS
    grid = tuning.select_grid(
        trainer.param_grids["Random Forest Regressor"], trainer._compact_param_grids["Random Forest Regressor"], n
    )
    assert _combination_count(grid) * tuning.effective_cv_folds(n, 5) == 4 * 3


def test_classification_grid_constants():
    assert _combination_count(trainers.RF_CLASSIFIER_GRID_FULL) == 24
    assert _combination_count(trainers.RF_CLASSIFIER_GRID_COMPACT) == 8


@pytest.mark.parametrize("large_data", [False, True], ids=["small-data-full-grid", "large-data-compact-grid"])
def test_classification_grids_used_in_training(monkeypatch, large_data):
    """Lưới phân loại mà GridSearchCV thực sự nhận: RF 24 (gọn: 8), XGBoost 4, LightGBM 4,
    Logistic Regression 3 — dữ liệu đủ mẫu ở lớp nhỏ nhất nên XGBoost cũng được dò tham số."""
    grids = _spy_tuned_fit(monkeypatch)
    if large_data:
        monkeypatch.setattr(tuning, "LARGE_DATA_ROWS", 10)
    trainer = ClassificationTrainer()
    results, *_ = trainer.train_and_evaluate(
        _classification_frame(), ["f1", "f2"], "label", list(trainer.models), cv_folds=3, save_model=False
    )

    assert "__failed_models__" not in results, results.get("__failed_models__")
    counts = {name: _combination_count(grid) for name, grid in grids.items()}
    expected = {"Random Forest Classifier": 8 if large_data else 24, "Logistic Regression (Softmax)": 3}
    if XGBOOST_AVAILABLE:
        expected["XGBoost Classifier"] = 4
    if LIGHTGBM_AVAILABLE:
        expected["LightGBM Classifier"] = 4
    assert counts == expected
    if large_data:
        assert grids["Random Forest Classifier"] == trainers.RF_CLASSIFIER_GRID_COMPACT
    else:
        assert grids["Random Forest Classifier"] == trainers.RF_CLASSIFIER_GRID_FULL
