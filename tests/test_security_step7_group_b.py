"""Bước 7, nhóm B (21/11/2026): tự đăng xuất, thông báo + đồng ý, giảng viên chỉ xem lớp mình,
nút xuất/xoá dữ liệu cho Admin. Xem docs/security/SECURITY_CHECKLIST.md.

Phần nối dây trong giao diện (cổng đăng nhập, cổng đồng ý, lọc dữ liệu giảng viên, bảng xuất/xoá) được dựng
thật bằng AppTest — cả `dss/main.py` với đăng nhập giả (tests/fixtures/main_app_d.py) — và kiểm theo hành vi
người dùng thấy, không đọc chữ trong mã nguồn."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st

from dss.platform import store
from dss.platform.context import Actor
from dss.services import classroom_service as classes
from tests.fixtures.main_app_d import CLUSTER_TAB, DASHBOARD_TAB, STUDENT, rendered_text, run_main, run_script

APP = Path(__file__).resolve().parents[1]
ADMIN = Actor("1", "admin", "Admin")
LECTURER = "Giảng viên / CVHT"


@pytest.fixture
def platform(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUDSS_ENV", "test")
    monkeypatch.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
    monkeypatch.setenv("EDUDSS_PLATFORM_STORE", "local")
    monkeypatch.setenv("EDUDSS_REQUIRE_PROGRAM_ALLOCATION", "0")
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", "1")
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    store.reset_platform_engines()
    yield
    store.reset_platform_engines()


# ------------------------------------------------------------------ tự đăng xuất
def test_idle_timeout_defaults_to_30_minutes_and_has_a_floor(monkeypatch):
    from dss.services import auth_service

    monkeypatch.delenv("EDUDSS_IDLE_TIMEOUT_MINUTES", raising=False)
    assert auth_service.idle_timeout_seconds() == 30 * 60
    monkeypatch.setenv("EDUDSS_IDLE_TIMEOUT_MINUTES", "1")
    assert auth_service.idle_timeout_seconds() == 5 * 60
    monkeypatch.setenv("EDUDSS_IDLE_TIMEOUT_MINUTES", "abc")
    assert auth_service.idle_timeout_seconds() == 30 * 60


def test_session_expires_only_after_idle_period(monkeypatch):
    from dss.services import auth_service

    monkeypatch.delenv("EDUDSS_IDLE_TIMEOUT_MINUTES", raising=False)
    st.session_state["_auth_last_activity_at"] = 1_000.0
    assert auth_service.session_idle_expired(now=1_000.0 + 29 * 60) is False  # thao tác: làm mới mốc
    assert auth_service.session_idle_expired(now=1_000.0 + 29 * 60 + 31 * 60) is True
    st.session_state.pop("_auth_last_activity_at", None)


_LOGIN_GATE_SCRIPT = """
import streamlit as st
from dss.services import auth_service

user = auth_service.render_login_gate()
st.session_state["_t_gate_user"] = user["username"] if user else None
"""


def _run_login_gate(tmp_path, *, idle_seconds: float):
    now = time.time()
    return run_script(
        tmp_path,
        _LOGIN_GATE_SCRIPT,
        session={
            "_authenticated": True,
            "_auth_username": "sv001",
            "_auth_role": STUDENT,
            "_auth_student_id": "SV001",
            "_auth_checked_at": now,  # vừa kiểm lại tài khoản: chỉ còn điều kiện "không thao tác quá lâu"
            "_auth_last_activity_at": now - idle_seconds,
        },
    )


def test_login_gate_logs_out_idle_session_instead_of_returning_identity(monkeypatch, tmp_path):
    """Phiên đã đăng nhập nhưng bỏ không quá thời hạn: cổng đăng nhập phải đăng xuất và báo hết phiên, KHÔNG trả
    danh tính cũ (nếu trả trước khi kiểm thời gian rảnh, máy bỏ quên vẫn vào thẳng được app)."""
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("EDUDSS_IDLE_TIMEOUT_MINUTES", raising=False)

    idle = _run_login_gate(tmp_path, idle_seconds=31 * 60)
    assert not idle.exception, idle.exception
    assert idle.session_state["_t_gate_user"] is None
    assert "_authenticated" not in idle.session_state and "_auth_username" not in idle.session_state
    assert any("hết hạn" in w.value for w in idle.warning), [w.value for w in idle.warning]

    active = _run_login_gate(tmp_path, idle_seconds=60)
    assert not active.exception, active.exception
    assert active.session_state["_t_gate_user"] == "sv001"
    assert not active.warning


# ------------------------------------------------------------------ thông báo + đồng ý
def test_notice_lists_exactly_what_is_sent_to_ai():
    from dss.services import privacy_notice

    text = privacy_notice.notice_markdown("Sinh viên")
    for item in privacy_notice.DATA_SENT_TO_AI:
        assert item in text
    for item in ("Họ tên", "Mã sinh viên", "Email"):
        assert item in text  # liệt kê ở mục "không gửi"
    assert privacy_notice.NOTICE_VERSION in text


def test_consent_required_follows_real_data_and_env(monkeypatch):
    from dss.services import privacy_notice

    monkeypatch.setenv("EDUDSS_PRIVACY_CONSENT_REQUIRED", "1")
    assert privacy_notice.consent_required() is True
    monkeypatch.setenv("EDUDSS_PRIVACY_CONSENT_REQUIRED", "0")
    assert privacy_notice.consent_required() is False


def test_consent_is_recorded_per_user_and_version(platform, as_role):
    from dss.services import privacy_notice

    as_role("Sinh viên", username="sv001", student_id="SV001")
    assert privacy_notice.has_accepted("sv001") is False
    privacy_notice.record_acceptance("sv001")
    assert privacy_notice.has_accepted("sv001") is True
    with pytest.raises(PermissionError):
        privacy_notice.record_acceptance("sv002")  # không đồng ý thay người khác
    as_role("Sinh viên", username="sv002", student_id="SV002")
    assert privacy_notice.has_accepted("sv002") is False


@pytest.fixture
def consent_app(monkeypatch, tmp_path):
    """Chạy cả dss/main.py cho sinh viên sv001 khi trường bật yêu cầu đồng ý. Bằng chứng đồng ý giữ trong bộ nhớ
    (việc lưu thật vào kho platform đã có test_consent_is_recorded_per_user_and_version ở trên)."""
    from dss.services import privacy_notice

    accepted: set[str] = set()
    monkeypatch.setattr(privacy_notice, "has_accepted", lambda username: username in accepted)
    monkeypatch.setattr(privacy_notice, "record_acceptance", lambda username: accepted.add(username))

    def _open():
        return run_main(
            monkeypatch,
            tmp_path,
            role=STUDENT,
            username="sv001",
            student_id="SV001",
            env={"EDUDSS_PRIVACY_CONSENT_REQUIRED": "1"},
        )

    return _open


def test_main_runs_consent_gate_right_after_login(consent_app):
    """Ngay sau đăng nhập, chưa đồng ý thì chỉ thấy thông báo xử lý dữ liệu: chưa kiểm thuê bao, chưa nạp dữ liệu,
    chưa dựng trang nào. Đồng ý xong mới vào app; lần sau (phiên mới) không hỏi lại."""
    at, calls = consent_app()
    assert not at.exception, at.exception
    assert any("Thông báo về xử lý dữ liệu cá nhân" in m.value for m in at.markdown)
    assert at.session_state["current_student_id"] == "SV001"  # danh tính đã có từ cổng đăng nhập
    assert "current_df" not in at.session_state
    for later_step in ("subscription_gate", "generate_data", "render_home_tab"):
        assert later_step not in calls, later_step
    assert at.button(key="privacy_notice_accept").disabled

    at.checkbox(key="privacy_notice_ack").check().run()
    at.button(key="privacy_notice_accept").click().run()  # ghi nhận đồng ý rồi st.rerun() vào app
    assert not at.exception, at.exception
    assert calls["subscription_gate"] and calls["generate_data"] and calls["render_home_tab"]

    again, again_calls = consent_app()
    assert not again.exception, again.exception
    assert "privacy_notice_ack" not in {c.key for c in again.checkbox}
    assert again_calls["render_home_tab"]


# ------------------------------------------------------------------ giảng viên chỉ xem lớp mình
def _df():
    return pd.DataFrame({"student_id": ["SV001", "SV002", "SV003", "SV004"], "gpa": [6.0, 7.0, 8.0, 5.0]})


def test_lecturer_sees_only_students_of_assigned_classes(platform, as_role, monkeypatch):
    from dss.services import lecturer_scope

    monkeypatch.setenv("EDUDSS_LECTURER_CLASS_SCOPE", "1")
    mine = classes.create_class(ADMIN, "A1", "C1", "Lớp A1", "2026")
    other = classes.create_class(ADMIN, "B1", "C1", "Lớp B1", "2026")
    classes.import_enrollments(ADMIN, mine["id"], ["sv001", "SV003"])
    classes.import_enrollments(ADMIN, other["id"], ["SV002"])
    classes.assign_teacher(ADMIN, mine["id"], "gv_a")

    as_role(LECTURER, username="gv_a")
    res = lecturer_scope.scope_for_lecturer(_df(), "gv_a", LECTURER)
    assert res.applied and res.n_classes == 1
    assert sorted(res.df["student_id"]) == ["SV001", "SV003"]

    as_role(LECTURER, username="gv_b")
    res = lecturer_scope.scope_for_lecturer(_df(), "gv_b", LECTURER)
    assert res.applied and res.df.empty and res.reason  # chưa được gán lớp: thấy 0 dòng


def test_lecturer_scope_fails_closed_and_skips_other_roles(platform, as_role, monkeypatch):
    from dss.services import lecturer_scope

    monkeypatch.setenv("EDUDSS_LECTURER_CLASS_SCOPE", "1")
    as_role(LECTURER, username="gv_a")

    def _boom(_u):
        raise RuntimeError("CSDL lỗi")

    monkeypatch.setattr(lecturer_scope, "assigned_student_codes", _boom)
    assert lecturer_scope.scope_for_lecturer(_df(), "gv_a", LECTURER).df.empty
    monkeypatch.setattr(lecturer_scope, "assigned_student_codes", lambda _u: (1, {"SV001"}))
    no_id = pd.DataFrame({"gpa": [1.0]})
    assert lecturer_scope.scope_for_lecturer(no_id, "gv_a", LECTURER).df.empty
    assert lecturer_scope.scope_for_lecturer(_df(), "admin", "Admin").applied is False


def test_scoped_grade_edits_merge_back_without_losing_other_classes():
    from dss.services.lecturer_scope import merge_scoped_edits

    full = _df()
    edited = full[full["student_id"].isin(["SV001"])].copy()
    edited.loc[:, "gpa"] = 9.5
    merged = merge_scoped_edits(full, edited)
    assert len(merged) == 4
    assert merged.set_index("student_id")["gpa"].to_dict() == {"SV001": 9.5, "SV002": 7.0, "SV003": 8.0, "SV004": 5.0}


def test_main_filters_df_once_for_lecturers(monkeypatch, tmp_path):
    """dss/main.py lọc dữ liệu theo lớp được gán ở MỘT chỗ trước khi gọi trang: Dashboard và Phân cụm của giảng
    viên chỉ nhận sinh viên lớp mình; bản đầy đủ vẫn giữ nguyên trong session_state.current_df."""
    from dss.services import lecturer_scope

    monkeypatch.setattr(lecturer_scope, "assigned_student_codes", lambda username: (1, {"SV001", "SV003"}))
    at, calls = run_main(
        monkeypatch,
        tmp_path,
        role=LECTURER,
        username="gv_a",
        df=_df(),
        nav=DASHBOARD_TAB,
        env={"EDUDSS_LECTURER_CLASS_SCOPE": "1"},
    )
    assert not at.exception, at.exception
    ((dashboard_args, _kwargs),) = calls["main_dashboard_tab"]
    assert sorted(dashboard_args[0]["student_id"]) == ["SV001", "SV003"]
    assert any("Bạn đang xem 2 sinh viên thuộc 1 lớp được gán (trên tổng 4" in c.value for c in at.caption)
    assert len(at.session_state["current_df"]) == 4

    at.button(key=f"nav_btn_{CLUSTER_TAB}").click().run()
    assert not at.exception, at.exception
    ((cluster_args, _kwargs),) = calls["clustering_hybrid_tab"]
    assert sorted(cluster_args[0]["student_id"]) == ["SV001", "SV003"]


# ------------------------------------------------------------------ xuất/xoá dữ liệu cho Admin
def test_data_rights_panel_is_admin_only(as_role):
    from dss.tabs import admin_settings

    as_role(LECTURER, username="gv_a")
    with pytest.raises(PermissionError):
        admin_settings._student_data_rights_panel()


_DATA_RIGHTS_SCRIPT = """
from dss.tabs import admin_settings

admin_settings._student_data_rights_panel()
"""


def test_data_rights_panel_calls_lifecycle_and_confirms_erasure(monkeypatch, tmp_path):
    """Bảng "Yêu cầu về dữ liệu cá nhân": xuất bản sao và xoá đều đi qua data_lifecycle của đúng trường; nút xoá
    chỉ bấm được khi đã gõ lại ĐÚNG mã sinh viên VÀ tick "không hoàn tác được"; người yêu cầu xoá được ghi lại."""
    from dss.services import data_lifecycle

    lifecycle_calls = []
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", "7")
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/edudss_unused_in_this_test")
    monkeypatch.setattr(
        data_lifecycle,
        "export_student_data",
        lambda org_id, code: lifecycle_calls.append(("export", org_id, code)) or {"student": code},
    )
    report = SimpleNamespace(
        as_dict=lambda: {"deleted": {"chat": 2, "pred": 1}, "anonymized": {"profile": 1}, "retained": {"grades": 4}}
    )
    monkeypatch.setattr(
        data_lifecycle,
        "erase_student_data",
        lambda org_id, code, requested_by: lifecycle_calls.append(("erase", org_id, code, requested_by)) or report,
    )
    at = run_script(
        tmp_path,
        _DATA_RIGHTS_SCRIPT,
        session={"_authenticated": True, "_auth_role": "Admin", "_auth_username": "admin1"},
    )
    assert not at.exception, at.exception
    assert at.button(key="dr_export_btn").disabled and at.button(key="dr_erase_btn").disabled

    at.text_input(key="dr_student_code").input("SV001").run()
    assert not at.button(key="dr_export_btn").disabled
    at.button(key="dr_export_btn").click().run()
    assert lifecycle_calls == [("export", 7, "SV001")]
    assert "Tải file JSON" in rendered_text(at.main)

    at.checkbox(key="dr_erase_sure").check().run()
    at.text_input(key="dr_erase_confirm").input("SV002").run()
    assert at.button(key="dr_erase_btn").disabled, "Gõ lại sai mã thì không được xoá"
    at.checkbox(key="dr_erase_sure").uncheck().run()
    at.text_input(key="dr_erase_confirm").input("SV001").run()
    assert at.button(key="dr_erase_btn").disabled, "Chưa tick xác nhận thì không được xoá"
    at.checkbox(key="dr_erase_sure").check().run()
    assert not at.button(key="dr_erase_btn").disabled

    at.button(key="dr_erase_btn").click().run()
    assert not at.exception, at.exception
    assert lifecycle_calls[-1] == ("erase", 7, "SV001", "admin1")
    assert any("Đã xoá 3 bản ghi, ẩn danh 1 hồ sơ, giữ 4 bản ghi học tập" in m.value for m in at.success)


# ------------------------------------------------------------------ thư viện đã vá
def test_lock_file_has_patched_versions():
    lock = (APP / "requirements.lock.txt").read_text(encoding="utf-8").splitlines()
    pins = dict(line.split("==", 1) for line in lock if "==" in line and not line.startswith("#"))
    pins = {k.lower(): v.strip() for k, v in pins.items()}
    for name, minimum in {"tornado": "6.6.1", "pypdf": "6.21.4", "pyasn1": "0.6.5", "gitpython": "3.2.1"}.items():
        assert tuple(map(int, pins[name].split("."))) >= tuple(map(int, minimum.split("."))), name


# ------------------------------------------------------------------ chạy thật trên PostgreSQL có RLS (bước 8)
_PG_APP = __import__("os").getenv("EDUDSS_PLATFORM_TEST_APP_URL")
_PG_OWNER = __import__("os").getenv("EDUDSS_PLATFORM_TEST_OWNER_URL")


@pytest.mark.skipif(not _PG_APP or not _PG_OWNER, reason="Cần PostgreSQL cô lập (owner/app URL)")
def test_consent_and_lecturer_scope_work_under_postgres_rls(monkeypatch, as_role):
    from uuid import uuid4

    from sqlalchemy import create_engine, text

    from dss.db.session import reset_engine_for_tests
    from dss.services import lecturer_scope, privacy_notice
    from dss.services import program_allocation_service as programs

    seed = int(uuid4().hex[:8], 16) * 10 + 20000
    school, other = str(seed), str(seed + 1)
    monkeypatch.setenv("DATABASE_URL", _PG_APP)
    monkeypatch.setenv("EDUDSS_ENV", "test")
    monkeypatch.setenv("EDUDSS_MODE", "REAL_LMS")
    monkeypatch.setenv("EDUDSS_PLATFORM_STORE", "postgres")
    monkeypatch.setenv("EDUDSS_REQUIRE_PROGRAM_ALLOCATION", "0")
    monkeypatch.setenv("EDUDSS_PSEUDONYM_KEY", "isolated-step8-test-only-key-1234567890")
    monkeypatch.setenv("EDUDSS_LECTURER_CLASS_SCOPE", "1")
    reset_engine_for_tests()
    store.reset_platform_engines()
    operator = Actor(school, "operator", "Platform Admin")
    admin, other_admin = Actor(school, "admin", "Admin"), Actor(other, "admin", "Admin")
    try:
        programs.register_school(operator, school, "Trường thử bước 8")
        programs.register_school(operator, other, "Trường khác")
        mine = classes.create_class(admin, "A1", "C1", "Lớp A1", "2026")
        theirs = classes.create_class(other_admin, "Z1", "C1", "Lớp trường khác", "2026")
        classes.import_enrollments(admin, mine["id"], ["SV001", "SV003"])
        classes.import_enrollments(other_admin, theirs["id"], ["SV002"])
        classes.assign_teacher(admin, mine["id"], "gv_a")
        classes.assign_teacher(other_admin, theirs["id"], "gv_a")  # cùng tên đăng nhập ở trường khác

        monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", school)
        as_role(LECTURER, username="gv_a")
        res = lecturer_scope.scope_for_lecturer(_df(), "gv_a", LECTURER)
        assert sorted(res.df["student_id"]) == ["SV001", "SV003"]  # không lẫn lớp của trường khác

        as_role("Sinh viên", username="sv001", student_id="SV001")
        assert privacy_notice.has_accepted("sv001") is False
        privacy_notice.record_acceptance("sv001")
        assert privacy_notice.has_accepted("sv001") is True
        monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", other)
        assert privacy_notice.has_accepted("sv001") is False  # đồng ý ở trường này không tính cho trường khác
    finally:
        reset_engine_for_tests()
        store.reset_platform_engines()
        owner = create_engine(_PG_OWNER)
        with owner.begin() as conn:
            for table in ("lp_audit_events", "lp_teaching_assignments", "lp_enrollments", "lp_classes"):
                conn.execute(text(f"DELETE FROM {table} WHERE school_id IN (:a, :b)"), {"a": school, "b": other})
            conn.execute(text("DELETE FROM lp_schools WHERE id IN (:a, :b)"), {"a": school, "b": other})
        owner.dispose()
