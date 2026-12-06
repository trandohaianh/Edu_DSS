"""Audit 2026-09-15 (Issue MODELREG-001) — warehouse.py đã ghi đúng 3 trạng
thái ('candidate' | 'production' | 'archived') vào field `status` từ trước,
nhưng UI (dss/tabs/warehouse_tab.py) chỉ đọc field nhị phân `is_production`,
gộp 'candidate' (chưa từng duyệt) và 'archived' (từng Production, đã bị thay
thế) thành cùng 1 nhãn "Lưu trữ" — mất thông tin đã có sẵn. Test khoá lại
hành vi ĐÚNG của `_model_lifecycle_badge_text()` sau khi sửa; các trang dùng nhãn này (Báo cáo hệ
thống, Kho dữ liệu, Model Registry, Dashboard) được dựng thật bằng AppTest để kiểm chữ hiển thị.
"""

from __future__ import annotations

import re

import pandas as pd

from dss.tabs.warehouse_tab import _model_lifecycle_badge_text
from tests.fixtures.tab_apps_c import FakeWarehouse, page_text, plotly_specs, run_tab

_THREE_STATES = [
    {"training_id": "t_prod", "model_name": "RF", "status": "production", "is_production": True},
    {"training_id": "t_cand", "model_name": "XGB", "status": "candidate", "is_production": False},
    {"training_id": "t_arch", "model_name": "LR", "status": "archived", "is_production": False},
]
for _m in _THREE_STATES:
    _m.update(dataset_id="ds1", target_col="diem_ky_sau", version=1, metrics={"R2 Score": 0.8}, trained_at="")


def test_production_status_shows_production_badge():
    model = {"status": "production", "is_production": True}
    assert "Production" in _model_lifecycle_badge_text(model)


def test_candidate_status_distinguished_from_archived():
    candidate = {"status": "candidate", "is_production": False}
    archived = {"status": "archived", "is_production": False}
    candidate_label = _model_lifecycle_badge_text(candidate)
    archived_label = _model_lifecycle_badge_text(archived)
    assert candidate_label != archived_label
    assert "Candidate" in candidate_label or "Chờ duyệt" in candidate_label
    assert "Lưu trữ" in archived_label


def test_is_production_true_wins_even_if_status_field_disagrees():
    """is_production=True là NGUỒN SỰ THẬT cuối cùng (được set_production_model
    cập nhật đồng thời với status) — nếu 2 field lỡ lệch nhau, tin is_production."""
    model = {"status": "candidate", "is_production": True}
    assert "Production" in _model_lifecycle_badge_text(model)


def test_legacy_record_without_status_field_falls_back_safely():
    """Record cũ (trước khi field `status` tồn tại) không có key này — KHÔNG
    được suy diễn/bịa, chỉ fallback về is_production nhị phân như hành vi cũ."""
    legacy_production = {"is_production": True}
    legacy_archived = {"is_production": False}
    assert "Production" in _model_lifecycle_badge_text(legacy_production)
    assert "Lưu trữ" in _model_lifecycle_badge_text(legacy_archived)
    assert "Candidate" not in _model_lifecycle_badge_text(legacy_archived)


def test_single_shared_definition_reused_by_warehouse_tab_and_admin_reports(monkeypatch):
    """Audit 2026-09-15 (follow-up): 'Mô hình theo trạng thái' ở admin_reports.py
    (Báo cáo hệ thống) trước đây dùng lại logic nhị phân is_production riêng,
    khiến biểu đồ đó gộp nhầm Candidate vào Lưu trữ trong khi bảng Model
    Registry (warehouse_tab.py) đã hiển thị đúng 3 trạng thái — không nhất
    quán giữa 2 trang cùng hiển thị 1 khái niệm. Cả 2 giờ phải dùng chung
    đúng 1 định nghĩa ở model_service.py: biểu đồ của trang Báo cáo phải có
    đúng 3 cột, mang đúng nhãn mà bảng Model Registry hiển thị."""
    from dss.services import auth_service, token_tracker
    from dss.services.model_service import model_lifecycle_badge_text
    from dss.tabs import admin_reports

    assert _model_lifecycle_badge_text is model_lifecycle_badge_text
    monkeypatch.setattr(auth_service, "count_users_by_role", lambda: {"Admin": 1})
    monkeypatch.setattr(token_tracker, "get_system_budget_status", lambda: None)
    monkeypatch.setattr(admin_reports, "_cost_and_operations_section", lambda: None)
    at = run_tab("dss.tabs.admin_reports", "admin_reports_tab", (FakeWarehouse(models=_THREE_STATES),))
    assert not at.exception
    charts = [
        spec
        for spec in plotly_specs(at)
        if spec["layout"].get("xaxis", {}).get("title", {}).get("text") == "Trạng thái"
    ]
    assert len(charts) == 1, "Thiếu biểu đồ 'Mô hình theo trạng thái'"
    categories = list(charts[0]["data"][0]["x"])
    assert sorted(categories) == sorted(model_lifecycle_badge_text(m) for m in _THREE_STATES)
    assert len(set(categories)) == 3, f"Candidate và Archived bị gộp chung: {categories}"


_AUTO_PROMOTION_CLAIM = re.compile(r"tự động (?:thành|lên) Production", re.IGNORECASE)


def _claims_auto_promotion(text: str) -> list[str]:
    """Các câu nói huấn luyện TỰ ĐỘNG lên Production mà không có phủ định "không" ngay trước."""
    return [
        text[max(0, m.start() - 60) : m.end()]
        for m in _AUTO_PROMOTION_CLAIM.finditer(text)
        if "không" not in text[max(0, m.start() - 40) : m.start()].lower()
    ]


def test_no_ui_text_claims_training_auto_promotes_to_production(monkeypatch):
    """Lecturer Product Acceptance audit (2026-09): tìm thấy qua ảnh chụp màn hình thật rằng trang
    "Quản lý mô hình" (Model Registry, warehouse_tab.py) tự mâu thuẫn với chính nó — 1 dòng nói "Model
    mới huấn luyện tốt nhất tự động thành Production" trong khi dòng khác cùng trang nói "KHÔNG BAO GIỜ
    tự động lên Production". Hành vi THẬT (warehouse.py::save_model_training, ml_hub.py gọi với
    auto_promote=False) khớp với vế "không tự động" — dashboard.py và model_registry.py cũng từng có câu
    sai tương tự. Dựng các trang/thông điệp đó và kiểm chữ người dùng thực sự đọc được."""
    from dss.services import model_registry
    from dss.tabs import dashboard

    texts = {}
    at = run_tab("dss.tabs.warehouse_tab", "warehouse_tab", (FakeWarehouse(models=_THREE_STATES),), login_role="Admin")
    assert not at.exception
    texts["Kho dữ liệu"] = page_text(at)
    at = run_tab(
        "dss.tabs.warehouse_tab", "model_registry_tab", (FakeWarehouse(models=_THREE_STATES),), login_role="Admin"
    )
    assert not at.exception
    texts["Model Registry"] = page_text(at)
    monkeypatch.setattr(dashboard, "compute_lecturer_dashboard_overview", lambda *a, **k: {"status": "empty"})
    df = pd.DataFrame({"student_id": ["SV1", "SV2"], "diem_ky_sau": [6.0, 7.0]})
    at = run_tab("dss.tabs.dashboard", "main_dashboard_tab", (df, FakeWarehouse()), login_role="Giảng viên / CVHT")
    assert not at.exception
    texts["Dashboard"] = page_text(at)

    class _NoProductionWarehouse:
        def get_production_training_id(self, dataset_id, target_col):
            return None

    texts["model_registry.resolve_production"] = model_registry.resolve_production(
        _NoProductionWarehouse(), "ds1", "diem_ky_sau"
    )["message"]

    for where, text in texts.items():
        assert "Candidate" in text, f"{where}: phải nói rõ mô hình mới ở trạng thái Candidate (chờ duyệt)"
        assert not _claims_auto_promotion(text), f"{where} vẫn còn câu sai: {_claims_auto_promotion(text)}"
