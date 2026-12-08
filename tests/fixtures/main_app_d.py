"""Trợ giúp dùng chung cho test nhóm D (khung app `dss/main.py`, điều hướng theo vai trò, chính sách
demo/production, cổng đăng nhập).

- `run_main`: chạy CẢ `dss/main.py` bằng AppTest với đăng nhập giả (đọc danh tính từ session_state như
  `auth_service.current_user`), các trang nặng thay bằng hàm ghi lại lời gọi.
- `run_script`: ghi một kịch bản Streamlit ra tệp utf-8 (có tiếng Việt) rồi chạy bằng AppTest.
- `rendered_text` / `ordered_nodes` / `find_block`: đọc những gì trang thật sự gửi xuống trình duyệt.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

APP_ROOT = Path(__file__).resolve().parents[2]
MAIN_PY = APP_ROOT / "dss" / "main.py"

STUDENT = "Sinh viên"
LECTURER = "Giảng viên / CVHT"
ADMIN = "Admin"

ML_HUB_TAB = "🧪 Huấn luyện — Dự đoán"
AI_TAB = "🤖 Tư vấn — AI (LLM)"
DASHBOARD_TAB = "📊 Dashboard"
CLUSTER_TAB = "🔬 Phân cụm — Gợi ý"

# Các trang nặng được thay bằng hàm ghi lại lời gọi khi chạy cả main.py: (module, tên hàm, giá trị trả về).
_PAGE_STUBS: list[tuple[str, str, Any]] = [
    ("dss.tabs.ml_hub", "personal_prediction_tab", None),
    ("dss.tabs.ml_hub", "file_prediction_tab", None),
    ("dss.tabs.ml_hub", "batch_prediction_tab", None),
    ("dss.tabs.ml_hub", "render_training_config_ui", None),
    ("dss.tabs.evaluation_report", "evaluation_report_tab", None),
    ("dss.tabs.ai_advisor", "ai_advisor_tab", None),
    ("dss.tabs.advisory", "student_advisory_tab", None),
    ("dss.tabs.learning_explainer_tab", "learning_explainer_tab", None),
    ("dss.tabs.dashboard", "main_dashboard_tab", None),
    ("dss.tabs.dashboard", "render_dashboard_activity_feed", None),
    ("dss.tabs.clustering", "clustering_hybrid_tab", None),
    ("dss.tabs.home", "render_home_tab", None),
]

# Bỏ qua các trường định danh nội bộ (chứa khoá widget), không phải chữ người dùng thấy.
_SKIPPED_FIELDS = {"id", "form_id"}


# --------------------------------------------------------------------------- đọc cây phần tử
def _proto_strings(message) -> Iterator[str]:
    for field, value in message.ListFields():
        if field.name in _SKIPPED_FIELDS:
            continue
        values = value if isinstance(value, (list, tuple)) or hasattr(value, "extend") else [value]
        for item in values:
            if isinstance(item, str):
                yield item
            elif hasattr(item, "ListFields"):
                yield from _proto_strings(item)


def ordered_nodes(node) -> Iterator[Any]:
    """Duyệt cây phần tử theo đúng thứ tự hiển thị (nút cha trước, con theo chỉ số tăng dần)."""
    yield node
    children = getattr(node, "children", None) or {}
    for idx in sorted(children):
        yield from ordered_nodes(children[idx])


def rendered_strings(node) -> list[str]:
    """Mọi chuỗi chữ (nhãn, nội dung, chú thích, lựa chọn, help...) mà nhánh cây này gửi xuống trình duyệt."""
    out: list[str] = []
    for n in ordered_nodes(node):
        proto = getattr(n, "proto", None)
        if proto is not None and hasattr(proto, "ListFields"):
            out.extend(_proto_strings(proto))
    return out


def rendered_text(node) -> str:
    return "\n".join(rendered_strings(node))


def find_block(node, key: str):
    """Container có key=`key` (AppTest lưu key ở cuối proto.id: "$$ID-<hash>-<key>")."""
    for n in ordered_nodes(node):
        proto_id = getattr(getattr(n, "proto", None), "id", "") or ""
        if getattr(n, "type", None) == "flex_container" and proto_id.endswith("-" + key):
            return n
    return None


def expander_labels(node) -> list[str]:
    return [n.proto.label for n in ordered_nodes(node) if getattr(n, "type", None) == "expander"]


_PAGE_TITLE_RE = re.compile(r"<h1 class='dss-page-title'>(.*?)</h1>", re.S)
_GROUP_TITLE_RE = re.compile(r'<div class="dss-sidebar-group-title">(.*?)</div>', re.S)


def page_titles(node) -> list[str]:
    """Tiêu đề trang (ui_kit.page_header / section_header) đang hiển thị."""
    return [m for s in rendered_strings(node) for m in _PAGE_TITLE_RE.findall(s)]


def sidebar_menu(sidebar) -> list[tuple[str | None, str]]:
    """Menu điều hướng theo thứ tự hiển thị: (tiêu đề nhóm đứng trước mục, nhãn nút)."""
    rail = find_block(sidebar, "dss_main_nav_rail")
    assert rail is not None, "Thiếu khung menu điều hướng (key=dss_main_nav_rail)"
    group, items = None, []
    for n in ordered_nodes(rail):
        if getattr(n, "type", None) == "markdown":
            found = _GROUP_TITLE_RE.findall(n.proto.body)
            if found:
                group = found[0]
        elif getattr(n, "type", None) == "button":
            items.append((group, n.label))
    return items


# --------------------------------------------------------------------------- chạy kịch bản
def run_script(directory: Path, body: str, *, session: dict | None = None, timeout: float = 30, name="app.py"):
    """Ghi kịch bản ra tệp utf-8 (AppTest.from_string dùng bảng mã mặc định của HĐH) rồi chạy."""
    from streamlit.testing.v1 import AppTest

    path = Path(directory) / name
    path.write_text(body, encoding="utf-8")
    at = AppTest.from_file(str(path), default_timeout=timeout)
    for key, value in (session or {}).items():
        at.session_state[key] = value
    return at.run()


def _recorder(calls: dict, name: str, result: Any) -> Callable:
    def _stub(*args, **kwargs):
        calls.setdefault(name, []).append((args, kwargs))
        return result

    return _stub


def _fake_login_gate():
    """Đăng nhập giả: chỉ trả danh tính khi phiên đã có cờ đăng nhập (giống `current_user`)."""
    import streamlit as st

    if not st.session_state.get("_authenticated"):
        return None
    return {
        "username": st.session_state.get("_auth_username"),
        "role": st.session_state.get("_auth_role"),
        "student_id": st.session_state.get("_auth_student_id"),
    }


def run_main(
    mp: pytest.MonkeyPatch,
    data_root: Path,
    *,
    role: str,
    username: str = "user1",
    student_id: str | None = None,
    df: pd.DataFrame | None = None,
    nav: str | None = None,
    env: dict[str, str | None] | None = None,
    session: dict | None = None,
    subscription_ok: bool = True,
    generate_data: Callable | None = None,
    stub_pages: bool = True,
    logged_in: bool = True,
    llm_integration: Any = None,
    timeout: float = 60,
):
    """Chạy `dss/main.py` thật với đăng nhập giả. Trả (AppTest, calls) — `calls[tên]` là các lời gọi đã ghi.

    `logged_in=False`: phiên chưa đăng nhập (cổng đăng nhập giả trả None như form đăng nhập thật).

    `df` đặt sẵn vào `current_df` (main.py không tự sinh dữ liệu khi đã có); `nav` mở sẵn một trang.
    `generate_data` mặc định ghi lời gọi và trả một bảng nhỏ (không sinh 20.000 dòng).
    `llm_integration`: đối tượng AI mà `init_trainers_and_warehouse()` trả về (mặc định None)."""
    import importlib

    from streamlit.testing.v1 import AppTest

    from dss.core import bootstrap_service, data_helpers, init_app
    from dss.services import auth_service, subscription_service

    base_env = {
        "EDUDSS_DATA_ROOT": str(data_root),
        "EDUDSS_ENV": "test",
        "EDUDSS_MODE": "DEMO_SYNTHETIC",
        "EDUDSS_ORGANIZATION_ID": "1",
        "EDUDSS_LEARNING_PLANS_STORE": "local",
        "EDUDSS_PRIVACY_CONSENT_REQUIRED": "0",
        "EDUDSS_LECTURER_CLASS_SCOPE": "0",
        "EDUDSS_ENGINE_URL": None,
    }
    base_env.update(env or {})
    for key, value in base_env.items():
        if value is None:
            mp.delenv(key, raising=False)
        else:
            mp.setenv(key, value)

    calls: dict[str, list] = {}
    mp.setattr(auth_service, "render_login_gate", _fake_login_gate)
    mp.setattr(init_app, "init_trainers_and_warehouse", lambda: (None, None, llm_integration, None))
    mp.setattr(bootstrap_service, "initialize_workspace", _recorder(calls, "initialize_workspace", None))

    def _subscription_gate(role_arg):
        calls.setdefault("subscription_gate", []).append(((role_arg,), {}))
        return subscription_ok

    mp.setattr(subscription_service, "render_subscription_gate", _subscription_gate)
    small = pd.DataFrame({"student_id": ["SV1", "SV2"], "diem_giua_ky": [6.0, 7.0]})
    mp.setattr(data_helpers, "generate_data", generate_data or _recorder(calls, "generate_data", small))
    if stub_pages:
        for module_name, func_name, result in _PAGE_STUBS:
            mp.setattr(importlib.import_module(module_name), func_name, _recorder(calls, func_name, result))

    at = AppTest.from_file(str(MAIN_PY), default_timeout=timeout)
    if logged_in:
        at.session_state["_authenticated"] = True
        at.session_state["_auth_username"] = username
        at.session_state["_auth_role"] = role
        at.session_state["_auth_student_id"] = student_id
    if df is not None:
        at.session_state["current_df"] = df
        at.session_state["current_dataset_id"] = "test_dataset"
    if nav is not None:
        at.session_state["main_nav_radio"] = nav
    for key, value in (session or {}).items():
        at.session_state[key] = value
    at.run()
    return at, calls
