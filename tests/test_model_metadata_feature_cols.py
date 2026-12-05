"""S-2: metadata feature_cols lưu vào Kho phải khớp cột PIPELINE THẬT SỰ dùng
(st.session_state.hub_feats, do run_training() ghi SAU khi lọc rò rỉ dữ liệu),
KHÔNG PHẢI danh sách chọn thô trên UI (selected_features) — có thể còn chứa cột
đã bị loại (vd. final_score khi target=diem_ky_sau).

Lưu Candidate tự động nằm ở ``model_service.save_session_candidates`` (gọi ngay
trong ``model_service.run_training`` — nút "Huấn luyện" của ML Hub gọi hàm này);
``dss/tabs/ml_hub.py`` không tự lưu mô hình."""

from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import streamlit as st

from dss.core.trainers import ClassificationTrainer, RegressionTrainer
from dss.services import model_service
from dss.services.model_service import resolve_saved_feature_cols


def test_resolve_saved_feature_cols_prefers_hub_feats_over_raw_selection():
    st.session_state["hub_feats"] = ["diem_ky_nay", "diem_giua_ky"]
    selected_features = ["diem_ky_nay", "diem_giua_ky", "final_score"]  # final_score bị lọc rò rỉ
    assert resolve_saved_feature_cols(selected_features) == ["diem_ky_nay", "diem_giua_ky"]


def test_resolve_saved_feature_cols_falls_back_when_hub_feats_missing():
    assert "hub_feats" not in st.session_state
    selected_features = ["diem_ky_nay", "diem_giua_ky"]
    assert resolve_saved_feature_cols(selected_features) == selected_features


class _RecordingWarehouse:
    """Kho giả: ghi lại đối số mỗi lần lưu mô hình."""

    def __init__(self):
        self.saved: list[dict] = []

    def save_model_training(self, **kwargs):
        self.saved.append(kwargs)
        return f"t{len(self.saved)}", {}

    def log_activity(self, *args, **kwargs):
        pass


def test_training_autosaves_candidates_with_the_pipeline_features_not_the_raw_selection(monkeypatch):
    """Huấn luyện thật (Linear Regression) với lựa chọn thô có cột rò rỉ final_score: metadata lưu vào
    Kho phải là đúng cột pipeline nhận, để form dự đoán/Dashboard dựng lại được đầu vào."""
    monkeypatch.setenv("EDUDSS_N_JOBS", "1")
    rng = np.random.default_rng(4)
    df = pd.DataFrame({"diem_ky_nay": rng.uniform(4, 9, 40), "diem_giua_ky": rng.uniform(4, 9, 40)})
    df["diem_ky_sau"] = 0.7 * df["diem_ky_nay"] + 0.3 * df["diem_giua_ky"] + rng.normal(scale=0.2, size=40)
    df["final_score"] = df["diem_ky_sau"]  # bí danh của mục tiêu -> trainer phải loại
    selected_features = ["diem_ky_nay", "diem_giua_ky", "final_score"]
    config = {
        "target_col": "diem_ky_sau",
        "selected_features": selected_features,
        "problem_type": "Hồi quy (Regression)",
        "models_to_run": ["Linear Regression"],
        "test_size": 0.2,
        "cv_folds": 3,
        "balance_method": "none",
        "fs_method": "none",
        "k_features": 3,
        "outlier_method": "none",
        "scaler_type": "StandardScaler",
    }
    st.session_state["current_dataset_id"] = "ds_s2"
    wh = _RecordingWarehouse()

    model_service.run_training(df, config, ClassificationTrainer(), RegressionTrainer(), wh)

    trained_features = st.session_state["hub_feats"]
    assert "final_score" not in trained_features, "Tiền đề: trainer phải loại cột rò rỉ final_score"
    assert wh.saved, "Lượt huấn luyện phải tự lưu Candidate vào Kho"
    for record in wh.saved:
        assert record["feature_cols"] == list(trained_features), (
            "Vẫn lưu metadata feature_cols bằng danh sách chọn thô trên UI thay vì cột pipeline thật sự dùng."
        )
        assert record["auto_promote"] is False
        # Metadata đủ để dự đoán lại: pipeline nhận đúng các cột đã lưu.
        assert len(record["model_pipeline"].predict(df[record["feature_cols"]])) == len(df)
