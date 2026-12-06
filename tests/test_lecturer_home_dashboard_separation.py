"""Bất biến: "Trang chủ" (home.py::render_lecturer_home) và "Dashboard" (dashboard.py::main_dashboard_tab)
của Giảng viên phải là 2 trải nghiệm render ĐỘC LẬP — không route nào được là bí danh (alias) gọi thẳng
hàm còn lại. Trước bản sửa này, cả HOME_TAB_LABEL lẫn tab "Dashboard" đều gọi chung
`dashboard.main_dashboard_tab()`, khiến 2 trải nghiệm không thể phân biệt.

Trang chủ được dựng thật bằng AppTest (kèm dữ liệu lớp và tổng quan rủi ro giả lập) với
`main_dashboard_tab` bị thay bằng bản ghi lời gọi: Trang chủ chỉ được ĐIỀU HƯỚNG sang Dashboard, không
được tự vẽ Dashboard. Nội dung hiển thị chi tiết của 2 trang còn có ở `tests/e2e/test_role_flows.py`.
"""

import pandas as pd
import pytest

from dss.tabs import dashboard, home
from tests.fixtures.tab_apps_c import Spy, find_button, page_text, run_tab

_OVERVIEW = {
    "status": "ok",
    "avg_predicted": 6.4,
    "risk_counts": {"cao": 1, "trung bình": 1, "thấp": 2},
    "metric_name": "R2 Score",
    "metric_value": 0.71,
    "high_risk_students": [{"id": "SV001", "current": 4.0, "predicted": 4.2, "top_factor": "Điểm danh"}],
}


@pytest.fixture
def dashboard_spy(monkeypatch):
    spy = Spy()
    monkeypatch.setattr(dashboard, "main_dashboard_tab", spy)
    monkeypatch.setattr(home, "main_dashboard_tab", spy, raising=False)
    return spy


def _class_df():
    df = pd.DataFrame(
        {
            "student_id": ["SV001", "SV002", "SV003", "SV004"],
            "diem_ky_nay": [4.0, 6.0, 7.5, 8.0],
            "diem_ky_sau": [4.2, 6.1, 7.4, 8.3],
        }
    )
    df.attrs["data_source_type"] = "uploaded"
    return df


def test_render_lecturer_home_is_not_main_dashboard_tab():
    assert home.render_lecturer_home is not dashboard.main_dashboard_tab


def test_lecturer_home_renders_its_own_page_and_only_links_to_the_dashboard(monkeypatch, dashboard_spy):
    monkeypatch.setattr(home, "compute_lecturer_dashboard_overview", lambda *a, **k: _OVERVIEW)
    at = run_tab(
        "dss.tabs.home",
        "render_lecturer_home",
        (object(), _class_df()),
        login_role="Giảng viên / CVHT",
    )
    assert not at.exception
    assert dashboard_spy.calls == [], "Trang chủ không được gọi main_dashboard_tab()"
    text = page_text(at)
    assert "Tổng quan lớp học" in text and "Sinh viên cần chú ý" in text
    assert "Dashboard lớp học" not in text, "Tiêu đề của Dashboard không được xuất hiện trên Trang chủ"

    find_button(at, key="lect_home_open_dashboard").click().run()
    assert not at.exception
    assert at.session_state["_pending_nav_target"] == "📊 Dashboard"
    assert dashboard_spy.calls == [], "Bấm 'Mở Dashboard' chỉ điều hướng, không vẽ Dashboard ngay trong Trang chủ"


def test_lecturer_home_without_data_shows_empty_state_not_dashboard(dashboard_spy):
    at = run_tab("dss.tabs.home", "render_lecturer_home", (None, None), login_role="Giảng viên / CVHT")
    assert not at.exception
    assert dashboard_spy.calls == []
    assert "Chưa có dữ liệu lớp học để tổng hợp." in page_text(at)


def test_lecturer_home_dashboard_no_longer_exists():
    """Hàm cũ `_render_lecturer_home_dashboard` (bí danh gọi thẳng
    main_dashboard_tab) đã bị xoá hoàn toàn, không còn tồn tại để lỡ ai đó
    gọi nhầm lại."""
    assert not hasattr(home, "_render_lecturer_home_dashboard")


def test_dashboard_tab_label_renamed_and_distinct_from_home_label():
    from dss.core.roles import ALL_TABS, HOME_TAB_LABEL, TAB_ACCESS

    assert "📊 Dashboard" in ALL_TABS
    assert HOME_TAB_LABEL != "📊 Dashboard"
    assert TAB_ACCESS["📊 Dashboard"] == {"Giảng viên / CVHT"}
