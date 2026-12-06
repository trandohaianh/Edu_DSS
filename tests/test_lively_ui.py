"""Giao diện "sinh động" (02/12/2026): ô KPI có icon + dải màu, thẻ hiện dần,
nổi nhẹ khi rê chuột, tiêu đề trang có vạch gradient, nền có vầng màu nhạt, mục menu đang mở tô gradient,
trạng thái trống có hình minh hoạ; tắt mọi chuyển động khi người dùng bật "giảm chuyển động".
Tiêu đề trang/khu vực/thẻ là cụm danh từ ngắn.

Ô KPI/trạng thái trống được dựng thật bằng AppTest; phần CSS kiểm tra trên chính main.css.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
CSS = (APP / "dss" / "styles" / "main.css").read_text(encoding="utf-8")


def _render(fn) -> str:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(fn).run()
    assert not at.exception
    return "\n".join(str(m.value) for m in at.markdown)


def _kpis():
    from dss.tabs.ui_kit import kpi_row

    kpi_row(
        [
            ("Tổng sinh viên", "180"),
            ("Học phần", "6"),
            ("Điểm trung bình", "7,2"),
            ("Sinh viên nguy cơ cao", "12", None, "danger"),
        ]
    )


def _empty():
    from dss.tabs.ui_kit import empty_state

    empty_state("Chưa có dữ liệu", hint="Nhập điểm để bắt đầu.")


def test_every_kpi_gets_an_icon_and_a_tone():
    html = _render(_kpis)
    icons = re.findall(r"<div class='dss-kpi-icon dss-kpi-tone-(\w+)'[^>]*>\s*<svg", html)
    assert len(icons) == 4, html
    assert icons[3] == "danger", "ô trạng thái giữ đúng màu ý nghĩa"
    assert len(set(icons[:3])) >= 2, f"ô thường cần nhiều màu khác nhau, đang có {icons[:3]}"


def test_kpi_icon_follows_the_meaning_of_the_label():
    html = _render(_kpis)
    assert "data-icon='users'" in html  # sinh viên
    assert "data-icon='book'" in html  # học phần
    assert "data-icon='alert'" in html  # nguy cơ


def test_empty_state_has_an_illustration():
    html = _render(_empty)
    block = html[html.index("dss-empty") :]
    assert "<svg" in block and "dss-empty-art" in block


@pytest.mark.parametrize(
    "cls",
    [
        "dss-kpi-icon",
        "dss-kpi-tone-brand",
        "dss-kpi-tone-sun",
        "dss-kpi-tone-info",
        "dss-kpi-tone-success",
        "dss-kpi-tone-warning",
        "dss-kpi-tone-danger",
        "dss-empty-art",
    ],
)
def test_new_classes_are_styled(cls):
    assert re.search(rf"\.{cls}\b[^{{]*{{", CSS), f"main.css chưa có style cho .{cls}"


def test_cards_and_kpis_fade_in_and_lift_on_hover():
    assert "@keyframes dss-fade-up" in CSS
    for sel in ('[data-testid="stMetric"]', ".dss-page-header", '[data-testid="stVerticalBlockBorderWrapper"]'):
        assert re.search(re.escape(sel) + r"[^{]*{[^}]*animation:\s*dss-fade-up", CSS), (
            f"{sel} chưa có hiệu ứng hiện dần"
        )
    assert re.search(r'\[data-testid="stMetric"\]:hover\s*{[^}]*transform:\s*translateY\(-2px\)', CSS)


def test_all_motion_stops_when_the_user_prefers_reduced_motion():
    block = CSS[CSS.rindex("@media (prefers-reduced-motion: reduce)") :]
    block = block[: block.index("}\n}") + 3]
    assert re.search(r"\*,\s*::before,\s*::after\s*{[^}]*animation:\s*none\s*!important", block), block
    assert "transition: none !important" in block


def test_page_title_has_a_gradient_accent_and_the_page_a_soft_glow():
    assert re.search(r"\.dss-page-header::before\s*{[^}]*linear-gradient", CSS)
    assert re.search(r'\[data-testid="stAppViewContainer"\]\s*{[^}]*radial-gradient', CSS)


def test_open_menu_item_is_painted_with_a_gradient():
    rule = re.search(
        r'\.st-key-dss_main_nav_rail button\[kind="primary"\],\s*'
        r'\.st-key-dss_main_nav_rail \[data-testid="stBaseButton-primary"\]\s*{([^}]*)}',
        CSS,
    )
    assert rule and "linear-gradient" in rule.group(1), rule and rule.group(1)


OLD_TITLES = [
    "Sửa tài khoản",
    "Việc nên làm tiếp theo",
    "Đồng bộ dữ liệu mẫu",
    "Truy cập nhanh",
    "Phân tích chi tiết điểm số & xếp loại",
    "Tổng chi phí tháng này (AI + hạ tầng)",
    "Thêm trường đại học mới",
    "Thiết lập chương trình",
    "Vô hiệu hoá / Kích hoạt lại",
    "### 5. Kiểm tra Dữ liệu Đã xử lý",
    "### Bước 3: So sánh Trước & Sau",
    "### Thêm Thông tin & Gợi ý Tiếp theo",
    "### 🧪 Giả lập tình huống & Hỗ trợ Ra Quyết định",
    "#### Chọn Sinh viên để Dự đoán",
    "#### Chọn nguồn AI",
    "#### Dự đoán Toàn bộ File",
    "#### Lưu & Xuất Kết quả",
    "#### Lưu Dữ liệu Đã xử lý vào Kho",
    "#### Lưu phiếu (tùy chọn)",
    "#### Nhập Features Mới Thủ Công",
    "#### Tính Toán Features Mới",
    "#### Xuất báo cáo xử lý",
    "#### Bạn đã nhập",
    "#### Top 5 nghề nghiệp phù hợp nhất với bạn:",
    "#### Đồ thị So sánh Trước & Sau Xử lý:",
]


_TITLE_FUNCS = {"page_header", "section_header", "subsection_header", "card_title", "subheader", "header"}


def _literal_text(node: ast.AST) -> str | None:
    """Chữ của đối số chuỗi (kể cả f-string: phần biểu thức thay bằng "{}"); không phải chuỗi thì None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def _ui_titles() -> list[str]:
    """Mọi tiêu đề trang/khu vực/thẻ viết sẵn trong dss/: đối số đầu của page_header/section_header/... và dòng
    đầu của st.markdown("### ..."/"#### ...")."""
    titles: list[str] = []
    for path in sorted((APP / "dss").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            text = _literal_text(node.args[0])
            if text is None:
                continue
            if name in _TITLE_FUNCS:
                titles.append(text)
            elif name == "markdown" and re.match(r"#{3,4} ", text):
                titles.append(text.splitlines()[0].rstrip())
    return titles


# Giữ dạng đọc mã nguồn: lint chữ tiêu đề trên toàn bộ dss/ (nhiều trang không dựng được nhánh nào cũng hiện).
def test_titles_are_short_noun_phrases():
    titles = set(_ui_titles())
    assert len(titles) > 50, "Không tìm thấy tiêu đề nào — cách quét đã lệch so với mã giao diện"
    left = [t for t in OLD_TITLES if t in titles]
    assert not left, f"còn tiêu đề dạng câu/động từ: {left}"
