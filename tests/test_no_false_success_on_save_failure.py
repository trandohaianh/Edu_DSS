"""FINAL PRODUCTION GAP CLOSURE — Phần 3/4/46 ("'success' giả"): audit 55 silent-except phát hiện 2 vị trí
(`dashboard.py`::lưu điểm chỉnh sửa, `warehouse_tab.py`::đồng bộ LMS giả lập) LUÔN đặt
`st.session_state.show_success_message = "✅ Đã lưu..."` ngay sau một khối
`try: wh.save_dataset(...) except Exception: pass` — nếu ghi kho thất bại (đĩa đầy, lỗi ghi tệp...),
lỗi bị nuốt nhưng người dùng vẫn thấy THÀNH CÔNG, tưởng dữ liệu đã lưu lâu dài trong khi thực ra chỉ
tồn tại tạm trong phiên (mất khi tải lại trang) — đúng loại lỗi "hệ thống tưởng đã làm việc mà thực tế
chưa làm" (Phần 46).

Dựng tab thật bằng AppTest, bấm nút lưu/đồng bộ với kho giả ghi thành công hoặc lỗi, rồi kiểm thông
báo được đặt cho lượt chạy sau; `dss/main.py` (chạy thật bằng AppTest) phải hiển thị thông báo lỗi đó.
"""

from __future__ import annotations

import pandas as pd
import pytest
import streamlit as st

from dss.tabs import dashboard
from tests.fixtures.tab_apps_c import FakeWarehouse, find_button, run_main, run_tab


# ---------------------------------------------------------------- Dashboard: lưu điểm đã sửa
def _grades():
    df = pd.DataFrame({"student_id": ["SV001", "SV002"], "diem_ky_nay": [6.0, 7.0], "diem_ky_sau": [6.5, 7.2]})
    df.attrs["data_source_type"] = "uploaded"
    return df


def _save_grade_edits(monkeypatch, wh):
    original = _grades()
    edited = original.copy()
    edited.loc[0, "diem_ky_sau"] = 9.0
    # AppTest chưa sửa được ô của st.data_editor: giả lập người dùng đã sửa 1 ô.
    monkeypatch.setattr(st, "data_editor", lambda data, **kwargs: edited.copy())
    monkeypatch.setattr(dashboard, "compute_lecturer_dashboard_overview", lambda *a, **k: {"status": "empty"})
    at = run_tab(
        "dss.tabs.dashboard",
        "main_dashboard_tab",
        (original, wh),
        login_role="Giảng viên / CVHT",
        session={"_show_grade_editor": True, "current_dataset_id": "ds_lop_a"},
    )
    assert not at.exception
    find_button(at, key="gv_save_grade_edits_btn").click().run()
    assert not at.exception
    return at


def test_dashboard_grade_save_does_not_claim_success_on_write_failure(monkeypatch):
    wh = FakeWarehouse(save_error=OSError("disk full"))
    at = _save_grade_edits(monkeypatch, wh)
    assert "show_success_message" not in at.session_state, "Ghi kho lỗi thì không được báo 'Đã lưu'"
    assert "Không thể lưu thay đổi điểm" in at.session_state["show_error_message"]
    assert at.session_state["current_dataset_id"] == "ds_lop_a", "Chưa lưu được thì không đổi sang dataset mới"


def test_dashboard_grade_save_reports_success_only_after_a_real_write(monkeypatch):
    wh = FakeWarehouse()
    at = _save_grade_edits(monkeypatch, wh)
    assert len(wh.saved) == 1 and wh.saved[0]["df"].loc[0, "diem_ky_sau"] == 9.0
    assert "Đã lưu thay đổi điểm" in at.session_state["show_success_message"]
    assert "show_error_message" not in at.session_state
    assert at.session_state["current_dataset_id"] == "ds_saved_1"


# ---------------------------------------------------------------- Kho dữ liệu: đồng bộ LMS giả lập
def _sync_lms(wh):
    at = run_tab("dss.tabs.warehouse_tab", "warehouse_tab", (wh,), {"role": "Admin"}, login_role="Admin")
    assert not at.exception
    find_button(at, key="wh_sync_lms_btn").click().run()
    assert not at.exception
    return at


def test_warehouse_tab_lms_sync_does_not_claim_success_on_write_failure():
    at = _sync_lms(FakeWarehouse(save_error=OSError("disk full")))
    assert "show_success_message" not in at.session_state
    assert "KHÔNG lưu được vào kho dữ liệu lâu dài" in at.session_state["show_error_message"]
    assert at.session_state["current_df"] is not None, "Dữ liệu vẫn dùng được trong phiên này"


def test_warehouse_tab_lms_sync_reports_success_after_a_real_write():
    wh = FakeWarehouse()
    at = _sync_lms(wh)
    assert len(wh.saved) == 1
    assert "Đã đồng bộ dữ liệu từ LMS" in at.session_state["show_success_message"]
    assert "show_error_message" not in at.session_state
    assert at.session_state["current_dataset_id"] == "ds_saved_1"


# ---------------------------------------------------------------- main.py hiển thị thông báo
@pytest.mark.parametrize("kind", ["error", "success"])
def test_main_app_renders_and_clears_the_pending_save_message(monkeypatch, tmp_path, kind):
    message = "⚠️ Không thể lưu thay đổi điểm vào kho dữ liệu lâu dài" if kind == "error" else "✅ Đã lưu!"
    app = run_main(monkeypatch, tmp_path, session={f"show_{kind}_message": message})
    shown = [el.value for el in getattr(app, kind)]
    assert any(message.split(" ", 1)[1] in value for value in shown), shown
    assert f"show_{kind}_message" not in app.session_state, "Thông báo chỉ hiện 1 lần rồi bị xoá"
