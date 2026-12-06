"""Thanh trên cùng (03/12/2026): tài khoản + nút "Đăng xuất" nằm ở GÓC TRÊN BÊN PHẢI vùng nội dung
(không còn ở chân sidebar), chế độ sáng/tối là MỘT công tắc trượt (rãnh bo tròn + núm có icon mặt
trăng/mặt trời) thay cho nhóm 3 nút "Sáng | Tối | Hệ thống".

Hành vi được dựng thật bằng AppTest (widget thật, callback thật); phần hình dáng công tắc kiểm tra
trên chính main.css (bất biến của CSS).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.fixtures.main_app_d import STUDENT, run_main

APP = Path(__file__).resolve().parent.parent
CSS = (APP / "dss" / "styles" / "main.css").read_text(encoding="utf-8")

# Script AppTest giữ ASCII: AppTest.from_string ghi file bằng bảng mã mặc định của HĐH (cp1252).
TOP_BAR_SCRIPT = """
import streamlit as st
from dss.tabs import top_bar

if st.session_state.get("_authenticated"):
    user = {"username": st.session_state.get("_auth_username"), "role": st.session_state.get("_auth_role")}
    query = top_bar.render_top_bar(user, user["role"], show_search=st.session_state.get("_t_search", False))
    st.write("QUERY=" + (query or ""))
else:
    st.write("LOGGED_OUT")
"""


def _top_bar_app(*, theme: str | None = "light", search: bool = False, role: str = "Sinh viên"):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_string(TOP_BAR_SCRIPT, default_timeout=30)
    at.session_state["_authenticated"] = True
    at.session_state["_auth_username"] = "sv911"
    at.session_state["_auth_role"] = role
    at.session_state["_t_search"] = search
    if theme is not None:
        at.session_state["dss_theme"] = theme
    return at.run()


def _block(node, key: str):
    """Container có key=`key` (AppTest lưu key ở cuối proto.id: "$$ID-<hash>-<key>")."""
    for child in getattr(node, "children", {}).values():
        proto_id = getattr(getattr(child, "proto", None), "id", "") or ""
        if child.type == "flex_container" and proto_id.endswith("-" + key):
            return child
        found = _block(child, key)
        if found is not None:
            return found
    return None


def _markdown_html(node) -> str:
    return "\n".join(str(m.value) for m in node.markdown)


# ---------------------------------------------------------------- tài khoản + đăng xuất
def test_account_block_and_logout_are_rendered_inside_the_top_bar():
    at = _top_bar_app()
    assert not at.exception
    bar = _block(at.main, "dss_topbar")
    assert bar is not None, "Thiếu container thanh trên cùng (key=dss_topbar)"
    account = _block(bar, "dss_account_bar")
    assert account is not None, "Khối tài khoản phải nằm TRONG thanh trên cùng"
    html = _markdown_html(account)
    assert "dss-account-avatar" in html and ">S<" in html, html  # chữ cái đầu của sv911
    assert "dss-account-name" in html and "sv911" in html
    assert "dss-account-role" in html and "Sinh viên" in html
    logout = [b for b in account.button if b.key == "btn_logout"]
    assert len(logout) == 1 and logout[0].label == "Đăng xuất"


def test_role_line_is_short_and_human_readable():
    at = _top_bar_app(role="Admin")
    assert "Quản trị viên" in _markdown_html(_block(at.main, "dss_account_bar"))


def test_logout_from_the_top_bar_clears_identity_but_keeps_the_theme():
    at = _top_bar_app(theme="dark")
    at.session_state["gemini_key_input"] = "should-not-survive"
    at.button(key="btn_logout").click().run()
    assert not at.exception
    assert any("LOGGED_OUT" in str(m.value) for m in at.markdown)
    for key in ("_authenticated", "_auth_username", "_auth_role", "gemini_key_input"):
        assert key not in at.session_state, key
    assert at.session_state["dss_theme"] == "dark", "Đăng xuất chỉ giữ lại lựa chọn sáng/tối"


def test_search_box_shares_the_top_bar_row_with_the_account_block():
    at = _top_bar_app(search=True, role="Admin")
    bar = _block(at.main, "dss_topbar")
    search = [t for t in bar.text_input if t.key == "topbar_student_search"]
    assert len(search) == 1, "Ô tìm sinh viên phải nằm cùng hàng thanh trên cùng"
    assert _block(bar, "dss_account_bar") is not None
    search[0].input("SV0001").run()
    assert any("QUERY=SV0001" in str(m.value) for m in at.markdown)


# ---------------------------------------------------------------- công tắc sáng/tối
def test_theme_switch_has_an_accessible_label_and_toggles_dark_and_light():
    at = _top_bar_app(theme="light")
    switch = at.toggle(key="dss_theme_switch")
    assert switch.label == "Chế độ tối"
    assert switch.value is False, "Đang sáng thì công tắc ở vị trí Sáng"
    assert _block(_block(at.main, "dss_account_bar"), "dss_theme_box") is not None

    switch.set_value(True).run()
    assert not at.exception
    assert at.session_state["dss_theme"] == "dark"
    assert at.toggle(key="dss_theme_switch").value is True

    at.toggle(key="dss_theme_switch").set_value(False).run()
    assert at.session_state["dss_theme"] == "light"
    assert at.toggle(key="dss_theme_switch").value is False


def test_theme_switch_reflects_dark_when_dark_was_chosen():
    at = _top_bar_app(theme="dark")
    assert at.toggle(key="dss_theme_switch").value is True


def test_theme_switch_follows_the_os_until_the_user_chooses():
    """Chưa chọn lần nào -> vẫn theo hệ điều hành (máy chủ không biết HĐH đang sáng hay tối).
    Có 2 công tắc: một ở vị trí Sáng (CSS chỉ hiện khi HĐH sáng), một ở vị trí Tối (chỉ hiện khi
    HĐH tối) — nên công tắc người dùng thấy luôn đúng giao diện đang hiển thị, và bấm vào luôn
    chuyển sang giao diện còn lại."""
    at = _top_bar_app(theme=None)
    assert "dss_theme" not in at.session_state, "Chưa bấm thì không được tự ghi lựa chọn"
    os_light = at.toggle(key="dss_theme_switch_os_light")
    os_dark = at.toggle(key="dss_theme_switch_os_dark")
    assert os_light.value is False and os_dark.value is True
    assert os_light.label == os_dark.label == "Chế độ tối"

    os_dark.set_value(False).run()  # HĐH tối, người dùng bấm -> sang Sáng
    assert at.session_state["dss_theme"] == "light"
    assert at.toggle(key="dss_theme_switch").value is False

    at2 = _top_bar_app(theme=None)
    at2.toggle(key="dss_theme_switch_os_light").set_value(True).run()  # HĐH sáng -> sang Tối
    assert at2.session_state["dss_theme"] == "dark"


# ---------------------------------------------------------------- toàn bộ app (main.py)
def _run_main_as_student(monkeypatch, tmp_path):
    """Chạy dss/main.py thật như test_stage1_plan_workspace_ui (sinh viên, chưa có dữ liệu LMS)."""
    from unittest.mock import Mock

    import streamlit as st
    from streamlit.testing.v1 import AppTest

    from dss.core import data_helpers, init_app
    from dss.services import auth_service, learning_plan_history, subscription_service

    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("EDUDSS_ENV", "production")
    monkeypatch.setenv("EDUDSS_MODE", "REAL_LMS")
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", "1")
    monkeypatch.setenv("EDUDSS_LEARNING_PLANS_STORE", "postgres")
    monkeypatch.setenv("EDUDSS_PSEUDONYM_KEY", "stage1-test-only-key-not-for-deployment-123456")
    monkeypatch.setenv("EDUDSS_PRIVACY_CONSENT_REQUIRED", "0")

    def login():
        st.session_state["_authenticated"] = True
        st.session_state["_auth_username"] = "sv1"
        st.session_state["_auth_role"] = "Sinh viên"
        st.session_state["_auth_student_id"] = "SV1"
        return {"username": "sv1", "role": "Sinh viên", "student_id": "SV1"}

    monkeypatch.setattr(auth_service, "render_login_gate", login)
    monkeypatch.setattr(init_app, "init_trainers_and_warehouse", lambda: (None, None, None, None))
    monkeypatch.setattr(subscription_service, "render_subscription_gate", lambda role: True)
    monkeypatch.setattr(data_helpers, "generate_data", Mock(side_effect=AssertionError("no synthetic data")))
    monkeypatch.setattr(learning_plan_history, "list_learning_plans", lambda sid: [])
    segmented_labels: list[str] = []
    monkeypatch.setattr(st, "segmented_control", lambda label, *a, **k: segmented_labels.append(label))
    app = AppTest.from_file(str(APP / "dss" / "main.py")).run(timeout=45)
    assert not app.exception
    return app, segmented_labels


def test_main_app_puts_account_and_logout_in_the_top_bar_not_the_sidebar(monkeypatch, tmp_path):
    app, segmented_labels = _run_main_as_student(monkeypatch, tmp_path)

    assert "Giao diện" not in segmented_labels, "Nhóm nút Sáng | Tối | Hệ thống cũ phải bỏ"
    assert not [b for b in app.sidebar.button if b.key == "btn_logout" or b.label == "Đăng xuất"]
    assert not app.sidebar.toggle, "Sidebar chỉ còn thương hiệu + điều hướng"
    sidebar_html = _markdown_html(app.sidebar)
    assert "dss-account" not in sidebar_html and "dss-profile" not in sidebar_html
    assert _block(app.sidebar, "dss_sidebar_footer") is None

    bar = _block(app.main, "dss_topbar")
    assert bar is not None
    account = _block(bar, "dss_account_bar")
    assert account is not None and "sv1" in _markdown_html(account)
    assert [b.label for b in account.button if b.key == "btn_logout"] == ["Đăng xuất"]
    assert [t.label for t in account.toggle] == ["Chế độ tối", "Chế độ tối"]  # theo HĐH: 2 công tắc


def test_locked_subscription_screen_has_its_own_logout_and_no_old_theme_controls(monkeypatch, tmp_path):
    """Màn khoá thuê bao không có thanh trên cùng (nơi có nút "Đăng xuất"), nên phải có nút đăng xuất riêng
    (key="locked_logout") và bấm vào thì thoát thật; cũng không được sót lại nhóm nút/khối chân sidebar chọn giao
    diện kiểu cũ ("Giao diện", sidebar_theme_mode, dss_sidebar_footer)."""
    import streamlit as st

    segmented_labels: list[str] = []
    monkeypatch.setattr(st, "segmented_control", lambda label, *a, **k: segmented_labels.append(label))
    app, calls = run_main(monkeypatch, tmp_path, role=STUDENT, username="sv1", student_id="SV1", subscription_ok=False)
    assert not app.exception, app.exception
    assert calls["subscription_gate"] and "render_home_tab" not in calls

    assert "Giao diện" not in segmented_labels
    assert "sidebar_theme_mode" not in app.session_state
    assert _block(app.sidebar, "dss_sidebar_footer") is None and _block(app.main, "dss_sidebar_footer") is None
    assert _block(app.main, "dss_topbar") is None, "Màn khoá không dựng thanh trên cùng"
    assert not app.toggle
    assert [b.label for b in app.button if b.key == "locked_logout"] == ["Đăng xuất"]

    app.button(key="locked_logout").click().run()
    assert not app.exception, app.exception
    assert "_authenticated" not in app.session_state and "_auth_username" not in app.session_state
    assert "render_home_tab" not in calls


# ---------------------------------------------------------------- CSS của công tắc / thanh trên cùng
SWITCH = r'\[class\*="st-key-dss_theme_switch"\]'


def _rules(selector_regex: str) -> list[str]:
    return [m.group(1) for m in re.finditer(selector_regex + r'[^{}]*\{([^}]*)\}', CSS)]


def test_switch_css_draws_a_pill_track_with_a_round_knob():
    track = _rules(SWITCH + r' label\[data-baseweb="checkbox"\] > div:first-child')
    assert any("border-radius: 999px" in r and "width:" in r and "height:" in r for r in track), track
    knob = _rules(SWITCH + r' label\[data-baseweb="checkbox"\] > div:first-child > div')
    assert any("border-radius: 50%" in r for r in knob), knob
    slid = _rules(SWITCH + r' label\[data-baseweb="checkbox"\]:has\(input:checked\) > div:first-child > div')
    assert any("translateX(" in r for r in slid), "Núm phải trượt sang khi bật Tối"
    assert any("transition:" in r for r in knob), "Núm trượt có chuyển động"


def test_switch_css_shows_sun_and_moon_icons_and_state_text():
    for icon in ("--dss-icon-sun", "--dss-icon-moon"):
        assert re.search(rf"{icon}:\s*url\(\"data:image/svg\+xml", CSS), f"Thiếu icon {icon}"
        assert re.search(rf"mask(?:-image)?:\s*var\({icon}\)", CSS), f"Icon {icon} chưa được vẽ"
    assert 'content: "Sáng"' in CSS and 'content: "Tối"' in CSS


def test_switch_has_a_visible_keyboard_focus_ring():
    focus = _rules(SWITCH + r' label\[data-baseweb="checkbox"\]:has\(input:focus-visible\) > div:first-child')
    assert any("outline:" in r for r in focus), focus


def test_switch_knob_stops_sliding_when_the_user_prefers_reduced_motion():
    blocks = [CSS[m.start() :] for m in re.finditer(r"@media \(prefers-reduced-motion: reduce\)", CSS)]
    assert any(re.search(SWITCH + r"[^{]*\{[^}]*transition:\s*none", b[: b.index("\n}") + 2]) for b in blocks)


def test_switch_follows_os_by_showing_only_the_matching_twin():
    light = re.search(
        r"@media \(prefers-color-scheme: dark\)\s*\{[^@]*\.st-key-dss_theme_switch_os_light[^{]*\{[^}]*display:\s*none",
        CSS,
    )
    dark = re.search(r"\.st-key-dss_theme_switch_os_dark\s*\{[^}]*display:\s*none", CSS)
    assert light and dark, "Công tắc theo HĐH: mỗi lúc chỉ hiện đúng 1 trong 2 công tắc"


def test_narrow_screens_hide_the_name_and_compact_the_logout():
    blocks = [CSS[m.start() :] for m in re.finditer(r"@media \(max-width: 640px\)", CSS)]
    blocks = [b[: b.index("\n}") + 2] for b in blocks]
    assert any(re.search(r"\.dss-account-meta[^{]*\{[^}]*display:\s*none", b) for b in blocks), (
        "Màn hẹp: ẩn tên/vai trò"
    )
    assert any(".st-key-btn_logout" in b for b in blocks), "Màn hẹp: nút đăng xuất gọn lại"


@pytest.mark.parametrize(
    "cls", ["dss-account", "dss-account-avatar", "dss-account-meta", "dss-account-name", "dss-account-role"]
)
def test_account_classes_are_styled(cls):
    assert re.search(rf"\.{cls}\b[^{{]*{{", CSS), f"main.css chưa có style cho .{cls}"


def test_avatar_uses_the_brand_to_sun_gradient_from_tokens():
    rule = _rules(r"\.dss-account-avatar")
    assert any("linear-gradient" in r and "var(--primary)" in r and "var(--sun)" in r for r in rule), rule


def test_old_sidebar_footer_styles_are_gone():
    for gone in (".st-key-dss_sidebar_footer", ".dss-profile"):
        assert gone not in CSS, gone
