"""Thanh trên cùng của mọi trang sau đăng nhập (03/12/2026).

Góc trên bên phải vùng nội dung: ô tìm sinh viên (chỉ vai trò được phép), khối tài khoản (avatar chữ cái
đầu + tên + vai trò), công tắc trượt sáng/tối và nút "Đăng xuất". Sidebar chỉ còn thương hiệu + điều hướng.

Chỉ trình bày, không có mã màu: hình dáng nằm ở dss/styles/main.css (§14 THANH TRÊN CÙNG).
"""

from __future__ import annotations

import html
import re

import streamlit as st

from dss.config import current_theme
from dss.services import auth_service

ROLE_SHORT = {"Giảng viên / CVHT": "Giảng viên / CVHT", "Sinh viên": "Sinh viên", "Admin": "Quản trị viên"}

THEME_SWITCH_LABEL = "Chế độ tối"
THEME_SWITCH_KEY = "dss_theme_switch"
# Chưa chọn lần nào (chế độ "system", mặc định): máy chủ không biết hệ điều hành đang sáng hay tối, nên
# dựng 2 công tắc — một ở vị trí Sáng, một ở vị trí Tối — và CSS (prefers-color-scheme) chỉ hiện cái khớp
# với giao diện đang thấy. Nhờ vậy công tắc luôn đúng vị trí và bấm vào luôn chuyển sang giao diện còn lại.
OS_TWIN_KEYS = {"light": "dss_theme_switch_os_light", "dark": "dss_theme_switch_os_dark"}


def _initials(username: str) -> str:
    """Chữ cái đầu cho avatar: "nguyen.van.an" -> "NA", "sv911" -> "S"."""
    parts = [p for p in re.split(r"[^0-9A-Za-zÀ-ỹ]+", username) if p]
    letters = [p[0] for p in parts if p[0].isalpha()]
    if len(letters) >= 2:
        return (letters[0] + letters[-1]).upper()
    return (letters[0] if letters else username[:1] or "?").upper()


def account_html(username: str, role: str) -> str:
    name = html.escape(username or "")
    return (
        "<div class='dss-account'>"
        f"<span class='dss-account-avatar' aria-hidden='true'>{html.escape(_initials(username or ''))}</span>"
        "<div class='dss-account-meta'>"
        f"<div class='dss-account-name' title='{name}'>{name}</div>"
        f"<div class='dss-account-role'>{html.escape(ROLE_SHORT.get(role, role or ''))}</div>"
        "</div></div>"
    )


def _apply_theme_switch(key: str) -> None:
    """Callback (chạy TRƯỚC lượt dựng lại trang) — nên inject_styles của lượt kế tiếp đã dùng giao diện mới."""
    st.session_state["dss_theme"] = "dark" if st.session_state.get(key) else "light"


def render_theme_switch() -> None:
    """Công tắc trượt Sáng <-> Tối (st.toggle thật, CSS vẽ lại thành rãnh bo tròn + núm có icon).

    Bật = Tối (nhãn cho trình đọc màn hình: "Chế độ tối"). Vị trí ban đầu = giao diện đang hiển thị.
    """
    mode = current_theme()
    twins = list(OS_TWIN_KEYS.items()) if mode not in ("light", "dark") else [(mode, THEME_SWITCH_KEY)]
    with st.container(key="dss_theme_box", horizontal=True, vertical_alignment="center", width="content"):
        for shown, key in twins:
            # Gán trạng thái trước khi tạo widget (không truyền value=) — công tắc luôn khớp dss_theme,
            # kể cả khi dss_theme đổi ở nơi khác.
            st.session_state[key] = shown == "dark"
            st.toggle(
                THEME_SWITCH_LABEL,
                key=key,
                on_change=_apply_theme_switch,
                args=(key,),
                label_visibility="collapsed",
            )


def render_top_bar(user: dict, role: str, *, show_search: bool) -> str:
    """Dựng thanh trên cùng; trả về chuỗi người dùng gõ vào ô tìm sinh viên ("" nếu không có ô)."""
    query = ""
    with st.container(
        key="dss_topbar",
        horizontal=True,
        horizontal_alignment="right",
        vertical_alignment="center",
        gap="small",
    ):
        if show_search:
            query = st.text_input(
                "Tìm sinh viên theo mã số",
                placeholder="Tìm sinh viên theo mã số…",
                label_visibility="collapsed",
                key="topbar_student_search",
            )
        with st.container(key="dss_account_bar", horizontal=True, vertical_alignment="center", width="content"):
            st.markdown(account_html(str(user.get("username") or ""), role), unsafe_allow_html=True, width="content")
            render_theme_switch()
            if st.button("Đăng xuất", key="btn_logout", icon=":material/logout:"):
                auth_service.logout()
                st.rerun()
    return query or ""
