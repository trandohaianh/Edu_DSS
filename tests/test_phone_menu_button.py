"""Nút mở menu trên điện thoại (03/12/2026): trước đây là ô vuông "»" trơn của Streamlit, không chữ,
không cùng kiểu với thanh trên, và trình đọc màn hình đọc thành "keyboard_double_arrow_right"
(aria-label rỗng). Giờ là viên bo tròn "☰ Menu" cùng hàng, cùng chiều cao và kiểu với ô tài khoản.

Kiểm tra trên chính main.css (bất biến của CSS); hành vi trên trình duyệt thật ở
tests/e2e/test_c1_3_ui_journeys_e2e.py::test_phone_menu_button_*.
"""

from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
CSS = (APP / "dss" / "styles" / "main.css").read_text(encoding="utf-8")
BUTTON = r'\[data-testid="stExpandSidebarButton"\]'


def _phone_css() -> str:
    blocks = [CSS[m.start() :] for m in re.finditer(r"@media \(max-width: 640px\)", CSS)]
    return "\n".join(b[: b.index("\n}") + 2] for b in blocks)


def _rules(selector_regex: str, css: str) -> list[str]:
    return [m.group(1) for m in re.finditer(selector_regex + r"[^{}]*\{([^}]*)\}", css)]


def test_phone_menu_button_says_menu():
    after = _rules(BUTTON + r"::after", _phone_css())
    assert any(re.search(r'content:\s*"Menu"', r) for r in after), after


def test_phone_menu_button_hides_the_bare_arrow_icon():
    icon = _rules(BUTTON + r' \[data-testid="stIconMaterial"\]', _phone_css())
    assert any(re.search(r"display:\s*none", r) for r in icon), icon


def test_phone_menu_button_draws_a_hamburger_in_the_text_colour():
    before = _rules(BUTTON + r"::before", _phone_css())
    assert any("mask" in r and "currentColor" in r for r in before), before


def test_phone_menu_button_is_a_pill_as_tall_as_the_account_block():
    rules = _rules(BUTTON, _phone_css())
    assert any("border-radius: 999px" in r and re.search(r"height:\s*48px", r) for r in rules), rules
    assert any("var(--shadow-sm)" in r and "var(--surface)" in r for r in rules), rules


def test_phone_menu_button_has_a_visible_keyboard_focus_ring():
    focus = _rules(BUTTON + r":focus-visible", _phone_css())
    assert any("outline" in r for r in focus), focus
