"""FINAL GAP CLOSURE — Câu 85 (D-1): drift evaluation must actually be
callable end-to-end from a real Warehouse model record, not just exist as
an isolated, never-invoked function. Confirms
`model_registry.run_on_demand_drift_check()` genuinely loads a model's real
persisted train/test split and returns a real, honest result — including
its window-limitation disclosure."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from dss.core.warehouse import DataWarehouse
from dss.services import model_registry


@pytest.fixture()
def warehouse(tmp_path):
    return DataWarehouse(base_path=str(tmp_path))


def _fit_and_save_classifier(wh):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline

    rng = np.random.RandomState(42)
    X = pd.DataFrame({"f1": rng.normal(size=60), "f2": rng.normal(size=60)})
    y = pd.Series((X["f1"] + X["f2"] > 0).astype(int), name="target")
    X_train, X_test = X.iloc[:40], X.iloc[40:]
    y_train, y_test = y.iloc[:40], y.iloc[40:]

    pipeline = Pipeline([("clf", LogisticRegression())])
    pipeline.fit(X_train, y_train)

    training_id, _metadata = wh.save_model_training(
        dataset_id="ds1",
        model_pipeline=pipeline,
        model_name="LogisticRegression",
        feature_cols=["f1", "f2"],
        target_col="target",
        metrics={"Accuracy": 0.9},
        X_train=X_train,
        y_train=y_train,
        X_test=X_test,
        y_test=y_test,
        class_labels=[0, 1],
        auto_promote=True,
    )
    return training_id


def test_on_demand_drift_check_runs_against_real_saved_split(warehouse):
    training_id = _fit_and_save_classifier(warehouse)
    result = model_registry.run_on_demand_drift_check(training_id, warehouse)

    assert "data_drift" in result
    assert "performance_drift" in result
    assert "recommended_action" in result
    assert "checked_at" in result
    assert result["model_version"] is not None
    assert result["dataset_id"] == "ds1"
    assert "sanity" in result["window_note"].lower() or "train-split" in result["window_note"]


def test_on_demand_drift_check_reports_insufficient_data_for_unknown_model(warehouse):
    result = model_registry.run_on_demand_drift_check("does-not-exist", warehouse)
    assert result["status"] == "ERROR"


def _texts(value):
    """Mọi chuỗi trong kết quả (kể cả lồng trong dict/list) — đúng những gì giao diện có thể hiển thị."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


_CONTINUOUS_CLAIMS = ("giám sát liên tục", "liên tục theo dõi", "tự động giám sát", "continuous", "real-time")


def test_on_demand_drift_check_never_claims_continuous_monitoring(warehouse):
    """Xác nhận kết quả (mọi nhánh: chạy được, không tìm thấy mô hình, thiếu dữ liệu)
    không bao giờ dùng cụm từ ngụ ý giám sát tự động liên tục — đây LÀ điều đề bài
    cảnh báo rõ không được tuyên bố sai — và nhánh chạy được tự nói rõ giới hạn."""
    training_id = _fit_and_save_classifier(warehouse)
    ok_result = model_registry.run_on_demand_drift_check(training_id, warehouse)
    missing_result = model_registry.run_on_demand_drift_check("does-not-exist", warehouse)
    no_split_id, _ = warehouse.save_model_training(
        dataset_id="ds1",
        model_pipeline={"kind": "dummy"},
        model_name="NoSplit",
        feature_cols=["f1"],
        target_col="target",
        metrics={"Accuracy": 0.5},
        auto_promote=False,
    )
    no_split_result = model_registry.run_on_demand_drift_check(no_split_id, warehouse)
    assert no_split_result["status"] == "INSUFFICIENT_DATA"

    for result in (ok_result, missing_result, no_split_result):
        text = " ".join(_texts(result)).lower()
        for claim in _CONTINUOUS_CLAIMS:
            assert claim not in text, f"Kết quả kiểm tra drift tự nhận '{claim}': {text[:300]}"
    note = ok_result["window_note"].lower()
    assert "không phải" in note and "giám sát drift sản xuất" in note, (
        "Kết quả phải tự nói rõ đây KHÔNG PHẢI giám sát drift sản xuất thật, mỗi lần gọi."
    )
