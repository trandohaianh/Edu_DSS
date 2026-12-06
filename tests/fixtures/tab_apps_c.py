"""Trợ giúp dùng chung cho test giao diện nhóm C: chạy MỘT hàm tab thật bằng Streamlit AppTest.

AppTest chạy script trong cùng tiến trình với pytest, nên `monkeypatch` đặt ở test có hiệu lực bên
trong script. Đối số của hàm tab (DataFrame, kho giả, đối tượng LLM giả...) được truyền qua
`session_state` — không cần tuần tự hoá. Script giữ thuần ASCII vì `AppTest.from_string` ghi tệp tạm
bằng bảng mã mặc định của hệ điều hành (cp1252 trên Windows).
"""

from __future__ import annotations

import json
from typing import Any

from streamlit.testing.v1 import AppTest

_TAB_SCRIPT = """
import importlib

import streamlit as st

_mod = importlib.import_module(st.session_state["_tc_module"])
_fn = getattr(_mod, st.session_state["_tc_func"])
_fn(*st.session_state["_tc_args"], **st.session_state["_tc_kwargs"])
"""

_ROLE_USERNAMES = {"Sinh viên": "sv1", "Giảng viên / CVHT": "giangvien", "Admin": "admin"}


def run_tab(
    module: str,
    func: str,
    args: tuple = (),
    kwargs: dict[str, Any] | None = None,
    *,
    login_role: str | None = None,
    login_username: str | None = None,
    login_student_id: str | None = None,
    session: dict[str, Any] | None = None,
    timeout: float = 60,
) -> AppTest:
    """Dựng `module.func(*args, **kwargs)` trong AppTest và chạy lượt đầu.

    `login_role`: giả lập đăng nhập (đặt đúng các khoá `auth_service.current_user` đọc).
    `session`: các khoá session_state khác cần có sẵn trước lượt chạy đầu."""
    at = AppTest.from_string(_TAB_SCRIPT, default_timeout=timeout)
    at.session_state["_tc_module"] = module
    at.session_state["_tc_func"] = func
    at.session_state["_tc_args"] = tuple(args)
    at.session_state["_tc_kwargs"] = dict(kwargs or {})
    if login_role is not None:
        at.session_state["_authenticated"] = True
        at.session_state["_auth_role"] = login_role
        at.session_state["_auth_username"] = login_username or _ROLE_USERNAMES.get(login_role, "test_user")
        at.session_state["_auth_student_id"] = login_student_id
    for key, value in (session or {}).items():
        at.session_state[key] = value
    return at.run()


def page_text(at: AppTest) -> str:
    """Toàn bộ chữ người dùng nhìn thấy (markdown/caption/thông báo/tiêu đề/nhãn), nối bằng xuống dòng."""
    parts: list[str] = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "title", "header", "subheader"):
        parts += [str(el.value) for el in getattr(at, kind)]
    parts += [str(el.label) for el in at.expander]
    parts += [str(el.label) for el in at.button]
    for metric in at.metric:
        parts += [str(metric.label), str(metric.value), str(getattr(metric.proto, "help", "") or "")]
    return "\n".join(parts)


def unsafe_html(at: AppTest) -> list[str]:
    """Nội dung mọi `st.markdown(..., unsafe_allow_html=True)` — nơi HTML được trình duyệt thực thi."""
    return [str(el.value) for el in at.markdown if getattr(el.proto, "allow_html", False)]


def block_by_key(node, key: str):
    """Container có key=`key` (AppTest lưu key ở cuối proto.id: "$$ID-<hash>-<key>")."""
    for child in getattr(node, "children", {}).values():
        proto_id = getattr(getattr(child, "proto", None), "id", "") or ""
        if child.type == "flex_container" and proto_id.endswith("-" + key):
            return child
        found = block_by_key(child, key)
        if found is not None:
            return found
    return None


def find_button(at: AppTest, *, key: str | None = None, label: str | None = None):
    """Nút đầu tiên khớp `key` hoặc `label` (báo lỗi rõ ràng nếu không có)."""
    for button in at.button:
        if (key is not None and button.key == key) or (label is not None and button.label == label):
            return button
    raise AssertionError(f"Không thấy nút key={key!r} label={label!r}: {[(b.key, b.label) for b in at.button]}")


def plotly_specs(at: AppTest) -> list[dict]:
    """Đặc tả JSON của mọi biểu đồ Plotly trên trang (AppTest chưa có kiểu phần tử riêng cho Plotly)."""
    return [json.loads(el.proto.spec) for el in at.get("plotly_chart")]


def innermost_block_with(node, text: str):
    """Container (khối) nhỏ nhất có một đoạn markdown chứa `text` — để kiểm các phần tử đi CÙNG nhau."""
    for child in getattr(node, "children", {}).values():
        if hasattr(child, "children"):
            found = innermost_block_with(child, text)
            if found is not None:
                return found
    if any(text in str(m.value) for m in getattr(node, "markdown", [])):
        return node
    return None


class FakeLLM:
    """Đối tượng tích hợp AI giả: không có khoá nào, không gọi mạng."""

    def __init__(self):
        self.knowledge_base = {"documents": []}
        self.embedding_model = None

    def get_api_key_from_secrets(self, provider):
        return None


def student_class_df():
    """Lớp 4 sinh viên (dữ liệu "đã tải lên", không phải mô phỏng) — SV001 có điểm thấp nhất."""
    import pandas as pd

    df = pd.DataFrame(
        {
            "student_id": ["SV001", "SV002", "SV003", "SV004"],
            "diem_ky_nay": [4.0, 6.0, 7.5, 8.0],
            "ty_le_diem_danh": [0.6, 0.85, 0.9, 0.95],
            "so_gio_hoc_tuan": [4, 8, 10, 12],
            "diem_ky_sau": [4.2, 6.1, 7.4, 8.3],
        }
    )
    df.attrs["data_source_type"] = "uploaded"
    return df


def render_student_home(monkeypatch, *, llm_integration=None, risk_level: str = "cao") -> AppTest:
    """Dựng Trang chủ Sinh viên (SV001) với mô hình Production giả (dự đoán 4.3, không SHAP)."""
    from dss.services import model_service
    from dss.tabs import home

    class _Pipeline:
        def predict(self, frame):
            return [4.3] * len(frame)

    monkeypatch.setattr(
        home,
        "resolve_production_for_prediction",
        lambda *a, **k: {
            "status": "ok",
            "hub_type": "reg",
            "feature_cols": ["diem_ky_nay", "ty_le_diem_danh"],
            "pipeline": _Pipeline(),
            "training_id": None,
        },
    )
    monkeypatch.setattr(home, "compute_shap_local_explanation", lambda *a, **k: (None, "không có SHAP"))
    monkeypatch.setattr(
        model_service, "student_risk_profile", lambda *a, **k: {"risk_level": risk_level, "source": "model"}
    )
    return run_tab(
        "dss.tabs.home",
        "_render_student_home_dashboard",
        (FakeWarehouse(), "SV001", student_class_df()),
        {"llm_integration": llm_integration},
        login_role="Sinh viên",
        login_student_id="SV001",
    )


def render_ai_advisor(
    monkeypatch,
    df,
    *,
    role: str,
    student_id: str | None = None,
    predicted: float = 6.2,
    session: dict[str, Any] | None = None,
):
    """Dựng phần đầu tab "Tư vấn" (không chat): tắt engine ngoài, không vẽ kế hoạch học tập, dự đoán
    điểm cố định, không có nhà cung cấp AI nào sẵn sàng."""
    from dss.services import engine_gateway
    from dss.tabs import ai_advisor, learning_plan_workspace

    monkeypatch.setattr(engine_gateway, "enabled", lambda: False)
    monkeypatch.setattr(learning_plan_workspace, "render_learning_plan_workspace", lambda *a, **k: None)
    monkeypatch.setattr(
        ai_advisor,
        "predict_for_student",
        lambda *a, **k: {"value": predicted, "source": "model", "model_name": "RF", "version": 1},
    )
    monkeypatch.setattr(ai_advisor.admin_ai_config, "get_default_provider", lambda: None)
    monkeypatch.setattr(ai_advisor, "_check_ollama_running", lambda *a, **k: False)
    return run_tab(
        "dss.tabs.ai_advisor",
        "ai_advisor_tab",
        (df, FakeLLM()),
        {"role": role, "current_student_id": student_id, "wh": None},
        login_role=role,
        login_student_id=student_id,
        session=session,
    )


def run_main(
    monkeypatch,
    tmp_path,
    *,
    role: str = "Sinh viên",
    username: str = "sv1",
    student_id: str | None = "SV1",
    session: dict[str, Any] | None = None,
) -> AppTest:
    """Chạy CẢ `dss/main.py` thật (như `_run_main_as_student` trong test_top_bar_account_theme_switch):
    người dùng đã đăng nhập với vai trò `role`, chế độ REAL_LMS chưa có dữ liệu, không kho/mô hình."""
    from pathlib import Path
    from unittest.mock import Mock

    import streamlit as st

    from dss.core import data_helpers, init_app
    from dss.services import auth_service, learning_plan_history, subscription_service

    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("EDUDSS_ENV", "production")
    monkeypatch.setenv("EDUDSS_MODE", "REAL_LMS")
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", "1")
    monkeypatch.setenv("EDUDSS_LEARNING_PLANS_STORE", "postgres")
    monkeypatch.setenv("EDUDSS_PSEUDONYM_KEY", "group-c-test-only-key-not-for-deployment-12345")
    monkeypatch.setenv("EDUDSS_PRIVACY_CONSENT_REQUIRED", "0")

    def login():
        st.session_state["_authenticated"] = True
        st.session_state["_auth_username"] = username
        st.session_state["_auth_role"] = role
        st.session_state["_auth_student_id"] = student_id
        return {"username": username, "role": role, "student_id": student_id}

    monkeypatch.setattr(auth_service, "render_login_gate", login)
    monkeypatch.setattr(init_app, "init_trainers_and_warehouse", lambda: (None, None, None, None))
    monkeypatch.setattr(subscription_service, "render_subscription_gate", lambda role: True)
    monkeypatch.setattr(data_helpers, "generate_data", Mock(side_effect=AssertionError("no synthetic data")))
    monkeypatch.setattr(learning_plan_history, "list_learning_plans", lambda sid: [])
    # AppTest của bản Streamlit này tuần tự hoá segmented_control đơn lẻ thành từng ký tự.
    monkeypatch.setattr(st, "segmented_control", lambda *a, **k: None)
    main_path = Path(__file__).resolve().parents[2] / "dss" / "main.py"
    app = AppTest.from_file(str(main_path), default_timeout=60)
    for key, value in (session or {}).items():
        app.session_state[key] = value
    app.run()
    assert not app.exception, app.exception
    return app


class FakeWarehouse:
    """Kho dữ liệu giả tối thiểu (đúng các phương thức các tab đọc); `save_error` làm `save_dataset` lỗi."""

    def __init__(self, models=(), datasets=(), save_error: Exception | None = None, history=None):
        self.models = [dict(m) for m in models]
        self.datasets = [dict(d) for d in datasets]
        self.history = dict(history or {})
        self.save_error = save_error
        self.saved: list[dict[str, Any]] = []
        self.data_path = self.models_path = self.metadata_path = self.embeddings_path = ""

    def list_models(self):
        return [dict(m) for m in self.models]

    def list_datasets(self):
        return [dict(d) for d in self.datasets]

    def get_history(self, kind, limit=None):
        return list(self.history.get(kind, []))

    def get_recent_activities(self, limit=10):
        return []

    def log_activity(self, *args, **kwargs):
        return None

    def save_dataset(self, df, dataset_name=None, description="", data_type="raw"):
        if self.save_error is not None:
            raise self.save_error
        self.saved.append({"df": df, "dataset_name": dataset_name, "data_type": data_type})
        return f"ds_saved_{len(self.saved)}", {}


class Spy:
    """Cộng tác viên giả ghi lại mọi lời gọi; trả `result` (hoặc gọi `result(*a, **kw)` nếu là hàm)."""

    def __init__(self, result: Any = None):
        self.calls: list[tuple[tuple, dict]] = []
        self._result = result

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((args, kwargs))
        return self._result(*args, **kwargs) if callable(self._result) else self._result
