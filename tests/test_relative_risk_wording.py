"""FINAL REMEDIATION PASS — Mục 5 (đọc lập review 2026-09, K-2 re-audit):
mọi "Mức rủi ro"/"Sinh viên rủi ro cao" hiển thị trong hệ thống được tính
bằng PHÂN VỊ điểm dự đoán trong CHÍNH lớp/tập dữ liệu hiện tại
(`compute_lecturer_dashboard_overview`, `ai_advisor.py`, `home.py`) — KHÔNG
có ngưỡng tuyệt đối nào. Nếu cả lớp đều học giỏi, vẫn luôn có ~25% hiện
"rủi ro cao" thuần vì vị trí tương đối trong lớp, không phải vì yếu theo
chuẩn chung — trước đợt này, badge/KPI hiển thị số liệu đó KHÔNG có bất kỳ
chú thích nào giải thích tính tương đối, có thể bị đọc nhầm thành đánh giá
tuyệt đối/chính thức.

Mỗi trang được dựng thật bằng AppTest (dự đoán/tổng quan rủi ro giả lập): nơi nào hiển thị badge
"Mức rủi ro" hoặc KPI "rủi ro cao" thì câu `ui_kit.RELATIVE_RISK_DISCLAIMER` phải hiện CÙNG khối đó.
"""

from __future__ import annotations

from dss.tabs import ui_kit
from tests.fixtures.tab_apps_c import (
    FakeWarehouse,
    innermost_block_with,
    page_text,
    render_ai_advisor,
    render_student_home,
    run_tab,
    student_class_df,
)

DISCLAIMER = ui_kit.RELATIVE_RISK_DISCLAIMER

_OVERVIEW = {
    "status": "ok",
    "avg_predicted": 6.4,
    "risk_counts": {"cao": 1, "trung bình": 1, "thấp": 2},
    "metric_name": "R2 Score",
    "metric_value": 0.71,
    "predicted_values": [4.2, 6.1, 7.4, 8.3],
    "target_col": "diem_ky_sau",
    "model_name": "RF",
    "version": 1,
    "high_risk_students": [{"id": "SV001", "current": 4.0, "predicted": 4.2, "top_factor": "Điểm danh"}],
}


def _captions(block) -> list[str]:
    return [str(c.value) for c in block.caption]


def test_relative_risk_disclaimer_constant_exists_and_is_non_trivial():
    assert hasattr(ui_kit, "RELATIVE_RISK_DISCLAIMER")
    assert "tương đối" in ui_kit.RELATIVE_RISK_DISCLAIMER.lower()


def test_ai_advisor_plan_risk_badge_has_relative_disclaimer(monkeypatch):
    """2 badge rủi ro trong ai_advisor_tab (hồ sơ rủi ro + bối cảnh chat) — cả 2 phải đi kèm disclaimer."""
    at = render_ai_advisor(monkeypatch, student_class_df(), role="Giảng viên / CVHT")
    assert not at.exception
    for heading, badge in (("Hồ sơ rủi ro", "Mức rủi ro:"), ("Bối cảnh", "Rủi ro:")):
        block = innermost_block_with(at.main, heading)
        assert block is not None, f"Không thấy khối {heading!r}"
        assert any(badge in str(m.value) for m in block.markdown), f"Khối {heading!r} thiếu badge rủi ro"
        assert DISCLAIMER in _captions(block), f"Badge rủi ro ở khối {heading!r} thiếu câu miễn trừ tương đối"


def test_home_tab_risk_banner_and_badge_have_relative_disclaimer(monkeypatch):
    """Trang chủ Sinh viên: dòng tóm tắt "Mức rủi ro" đầu trang và badge rủi ro ở thẻ Điểm dự báo."""
    at = render_student_home(monkeypatch)
    assert not at.exception
    summary = [c for c in at.caption if str(c.value).startswith("Căn cứ:")]
    assert len(summary) == 1 and DISCLAIMER in str(summary[0].value), "Dòng 'Mức rủi ro' đầu trang thiếu miễn trừ"
    forecast = innermost_block_with(at.main, "Rủi ro: cao")
    assert forecast is not None and DISCLAIMER in _captions(forecast), "Badge ở thẻ Điểm dự báo thiếu miễn trừ"


def test_lecturer_home_high_risk_kpi_has_relative_disclaimer(monkeypatch):
    from dss.tabs import home

    monkeypatch.setattr(home, "compute_lecturer_dashboard_overview", lambda *a, **k: _OVERVIEW)
    at = run_tab(
        "dss.tabs.home", "render_lecturer_home", (FakeWarehouse(), student_class_df()), login_role="Giảng viên / CVHT"
    )
    assert not at.exception
    assert "Sinh viên cần chú ý" in page_text(at)
    assert DISCLAIMER in [str(c.value) for c in at.caption]


def test_dashboard_high_risk_section_has_relative_disclaimer(monkeypatch):
    from dss.tabs import dashboard

    monkeypatch.setattr(dashboard, "compute_lecturer_dashboard_overview", lambda *a, **k: _OVERVIEW)
    at = run_tab(
        "dss.tabs.dashboard",
        "main_dashboard_tab",
        (student_class_df(), FakeWarehouse()),
        login_role="Giảng viên / CVHT",
    )
    assert not at.exception
    block = innermost_block_with(at.main, "Sinh viên rủi ro cao")
    assert block is not None and DISCLAIMER in _captions(block)


def test_admin_reports_high_risk_kpi_has_relative_disclaimer(monkeypatch):
    from dss.services import auth_service, token_tracker
    from dss.tabs import admin_reports

    monkeypatch.setattr(admin_reports, "compute_lecturer_dashboard_overview", lambda *a, **k: _OVERVIEW)
    monkeypatch.setattr(auth_service, "count_users_by_role", lambda: {"Admin": 1})
    monkeypatch.setattr(token_tracker, "get_system_budget_status", lambda: None)
    monkeypatch.setattr(admin_reports, "_cost_and_operations_section", lambda: None)
    at = run_tab("dss.tabs.admin_reports", "admin_reports_tab", (FakeWarehouse(),), {"df": student_class_df()})
    assert not at.exception
    kpi = [m for m in at.metric if m.label.startswith("Sinh viên rủi ro cao")]
    assert len(kpi) == 1 and kpi[0].value == "1"
    assert kpi[0].proto.help == DISCLAIMER, "KPI rủi ro cao phải có chú thích tương đối"
    assert DISCLAIMER in [str(c.value) for c in at.caption]
