"""FINAL GAP CLOSURE — Câu 85 (D-1): trang Model Registry phải THẬT SỰ gọi
`model_registry.run_on_demand_drift_check()` khi bấm nút "Chạy kiểm tra Drift" (không chỉ có hàm tồn
tại riêng lẻ) và hiển thị kết quả; đồng thời trung thực rằng đây là kiểm tra THEO YÊU CẦU — không có
giám sát tự động liên tục (mở trang không tự chạy kiểm tra nào).

Dựng `warehouse_tab.model_registry_tab` thật bằng AppTest với kho giả và hàm kiểm tra drift giả.
"""

from __future__ import annotations

import pytest

from dss.services import model_registry
from tests.fixtures.tab_apps_c import FakeWarehouse, Spy, find_button, page_text, run_tab

_MODELS = [
    {
        "training_id": "train_prod_000000000001",
        "model_name": "RandomForest",
        "version": 2,
        "status": "production",
        "is_production": True,
        "dataset_id": "ds1",
        "target_col": "diem_ky_sau",
        "metrics": {"R2 Score": 0.81},
        "trained_at": "2026-11-01T10:00:00",
    },
    {
        "training_id": "train_cand_000000000002",
        "model_name": "XGBoost",
        "version": 3,
        "status": "candidate",
        "is_production": False,
        "dataset_id": "ds1",
        "target_col": "diem_ky_sau",
        "metrics": {"R2 Score": 0.84},
        "trained_at": "2026-11-20T09:30:00",
    },
]
_DRIFT_RESULT = {
    "status": "OK",
    "checked_at": "2026-12-01 10:00",
    "model_version": 3,
    "dataset_id": "ds1",
    "data_drift": {"overall_status": "NO_DRIFT"},
    "performance_drift": {"overall_status": "STABLE"},
    "recommended_action": "Giữ nguyên mô hình",
    "window_note": "So sánh train-split với test-split gốc.",
}


@pytest.fixture
def registry(monkeypatch):
    drift = Spy(_DRIFT_RESULT)
    monkeypatch.setattr(model_registry, "run_on_demand_drift_check", drift)
    wh = FakeWarehouse(models=_MODELS)
    at = run_tab("dss.tabs.warehouse_tab", "model_registry_tab", (wh,), login_role="Admin")
    assert not at.exception
    return at, drift, wh


def test_model_registry_tab_wires_drift_check_button(registry):
    at, drift, wh = registry
    at.selectbox(key="drift_check_model_choice").select_index(1).run()
    find_button(at, key="run_drift_check_btn").click().run()
    assert not at.exception
    assert len(drift.calls) == 1
    args = drift.calls[0][0]
    assert args[0] == "train_cand_000000000002", "Phải kiểm tra đúng mô hình đang chọn"
    assert args[1] is wh
    text = page_text(at)
    assert "NO_DRIFT" in text and "STABLE" in text and "Giữ nguyên mô hình" in text
    assert any(_DRIFT_RESULT["window_note"] in str(i.value) for i in at.info)


def test_drift_ui_does_not_claim_continuous_monitoring(registry):
    at, drift, _wh = registry
    assert drift.calls == [], "Mở trang không được tự chạy kiểm tra drift (chỉ chạy khi người dùng bấm)"
    labels = [e.label for e in at.expander]
    assert any("theo yêu cầu" in label and "không phải giám sát tự động" in label for label in labels), labels
    assert find_button(at, key="run_drift_check_btn").label == "Chạy kiểm tra Drift"


def test_drift_check_failure_is_reported_honestly(monkeypatch):
    drift = Spy({"status": "INSUFFICIENT_DATA", "message": "Chưa đủ dữ liệu để kiểm tra drift."})
    monkeypatch.setattr(model_registry, "run_on_demand_drift_check", drift)
    at = run_tab("dss.tabs.warehouse_tab", "model_registry_tab", (FakeWarehouse(models=_MODELS),), login_role="Admin")
    find_button(at, key="run_drift_check_btn").click().run()
    assert not at.exception
    assert [w.value for w in at.warning] == ["Chưa đủ dữ liệu để kiểm tra drift."]
