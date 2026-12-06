"""Chạy giao diện Huấn luyện — Dự đoán (dss/tabs/ml_hub.py, dss/main.py) bằng AppTest cho test.

- ``run_ml_hub``: dựng MỘT hàm của ml_hub với mô hình giả lập (không cần Kho dữ liệu thật).
- ``run_main_on_ml_tab``: chạy CẢ dss/main.py, đăng nhập giả, mở thẳng trang "Huấn luyện — Dự đoán".
- ``page_texts``: mọi chữ người dùng nhìn thấy (markdown, caption, thông báo, nhãn/gợi ý ô nhập).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
ML_TAB = "🧪 Huấn luyện — Dự đoán"
FEATURES = ["diem_giua_ky", "ty_le_diem_danh"]

# Script AppTest giữ ASCII: AppTest.from_string ghi tệp bằng bảng mã mặc định của Windows.
_ML_HUB_SCRIPT = """
import streamlit as st
from dss.tabs import ml_hub

ss = st.session_state
kwargs = dict(train_config=ss.get("_t_cfg"), role=ss.get("_t_role"))
if ss["_t_fn"] == "file_prediction_tab":
    ml_hub.file_prediction_tab(ss["_t_df"], None, None, None, current_student_id=ss.get("current_student_id"), **kwargs)
else:
    ml_hub._personal_prediction_student_form(ss["_t_df"], None, **kwargs)
"""


def class_frame() -> pd.DataFrame:
    """Lớp 6 sinh viên: điểm giữa kỳ, tỷ lệ điểm danh, xếp loại Đạt/Chưa đạt."""
    return pd.DataFrame(
        {
            "student_id": ["SV1", "SV2", "SV3", "SV4", "SV5", "SV6"],
            "diem_giua_ky": [3.0, 4.5, 5.5, 7.0, 8.5, 9.5],
            "ty_le_diem_danh": [0.50, 0.60, 0.70, 0.85, 0.90, 0.95],
            "xep_loai": ["Chưa đạt", "Chưa đạt", "Chưa đạt", "Đạt", "Đạt", "Đạt"],
            "diem_ky_sau": [3.5, 4.8, 5.6, 7.2, 8.4, 9.1],
        }
    )


def resolved_model(df: pd.DataFrame, hub_type: str = "clf") -> dict:
    """Kết quả giống ``model_service.resolve_model_for_prediction`` với một mô hình nhỏ đã fit thật."""
    X = df[FEATURES]
    if hub_type == "clf":
        y = (df["xep_loai"] == "Đạt").astype(int).to_numpy()
        model, labels, target = LogisticRegression(), ["Chưa đạt", "Đạt"], "xep_loai"
    else:
        y = df["diem_ky_sau"].to_numpy(dtype=float)
        model, labels, target = LinearRegression(), None, "diem_ky_sau"
    pipeline = Pipeline([("scaler", StandardScaler()), ("model", model)]).fit(X, y)
    return {
        "status": "ok",
        "message": "",
        "pipeline": pipeline,
        "feature_cols": list(FEATURES),
        "target_col": target,
        "model_name": "Mô hình thử",
        "class_labels": labels,
        "hub_type": hub_type,
        "training_id": "t1",
        "version": 1,
        "metrics": {},
        "source": "production",
    }


def run_ml_hub(monkeypatch, fn: str, *, df, role, train_config=None, resolved=None, session=None):
    """Dựng ``ml_hub.<fn>`` (``_personal_prediction_student_form`` / ``file_prediction_tab``) bằng AppTest."""
    from streamlit.testing.v1 import AppTest

    from dss.tabs import ml_hub

    if resolved is not None:
        monkeypatch.setattr(ml_hub, "_resolve_model_for_prediction", lambda *a, **k: resolved)
    monkeypatch.setattr(ml_hub, "render_shap_explanation", lambda **_kwargs: None)  # SHAP không thuộc phạm vi test
    at = AppTest.from_string(_ML_HUB_SCRIPT, default_timeout=30)
    at.session_state["_t_fn"] = fn
    at.session_state["_t_df"] = df
    at.session_state["_t_cfg"] = train_config
    at.session_state["_t_role"] = role
    for key, value in (session or {}).items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def page_texts(node) -> list[str]:
    """Chữ hiển thị trong ``node`` (AppTest hoặc một khối con)."""
    texts: list[str] = []
    for kind in ("markdown", "caption", "info", "warning", "success", "error"):
        texts += [str(element.value) for element in getattr(node, kind)]
    for widget in node.number_input:
        texts += [str(widget.label), str(widget.help or "")]
    return texts


def _no_sample_data(*_args, **_kwargs):
    raise AssertionError("Test đã nạp sẵn dữ liệu lớp: không được sinh dữ liệu mẫu")


def run_main_on_ml_tab(monkeypatch, tmp_path, role: str, *, df=None, session=None, timeout: float = 60):
    """Chạy dss/main.py thật (đăng nhập giả ``role``), mở trang Huấn luyện — Dự đoán với ``df``."""
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    from dss.core import data_helpers, init_app
    from dss.core.trainers import ClassificationTrainer, RegressionTrainer
    from dss.core.warehouse import DataWarehouse
    from dss.services import auth_service, subscription_service

    username = "sv1" if role == "Sinh viên" else "gv1"
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("EDUDSS_ENV", "test")
    monkeypatch.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
    monkeypatch.setenv("EDUDSS_PRIVACY_CONSENT_REQUIRED", "0")
    monkeypatch.setenv("EDUDSS_LECTURER_CLASS_SCOPE", "0")
    monkeypatch.setenv("EDUDSS_N_JOBS", "1")

    def login():
        st.session_state["_authenticated"] = True
        st.session_state["_auth_username"] = username
        st.session_state["_auth_role"] = role
        st.session_state["_auth_student_id"] = "SV1" if role == "Sinh viên" else None
        return {"username": username, "role": role, "student_id": "SV1" if role == "Sinh viên" else None}

    wh = DataWarehouse(base_path=str(tmp_path / "warehouse"))
    trainers = (ClassificationTrainer(), RegressionTrainer(), None, wh)
    monkeypatch.setattr(auth_service, "render_login_gate", login)
    monkeypatch.setattr(init_app, "init_trainers_and_warehouse", lambda: trainers)
    monkeypatch.setattr(subscription_service, "render_subscription_gate", lambda _role: True)
    monkeypatch.setattr(data_helpers, "generate_data", _no_sample_data)
    # AppTest của Streamlit 1.52 không dựng được segmented_control đơn lẻ; không thuộc phạm vi các test này.
    monkeypatch.setattr(st, "segmented_control", lambda *a, **k: None)

    df = class_frame() if df is None else df
    at = AppTest.from_file(str(ROOT / "dss" / "main.py"), default_timeout=timeout)
    at.session_state["current_df"] = df
    at.session_state["current_dataset_id"] = "ds_test"
    at.session_state["_workspace_ready_for"] = f"{username}::{role}::ds_test"  # bỏ qua màn tải sau đăng nhập
    at.session_state["main_nav_radio"] = ML_TAB
    for key, value in (session or {}).items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


__all__ = [
    "FEATURES",
    "ML_TAB",
    "class_frame",
    "page_texts",
    "resolved_model",
    "run_main_on_ml_tab",
    "run_ml_hub",
]
