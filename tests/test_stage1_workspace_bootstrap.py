"""Login hydrates approved artifacts without training or process-wide UI mutation."""

from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
import streamlit as st

from dss.core import bootstrap_service
from dss.services import clustering_service


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setattr(
        bootstrap_service,
        "_detect_default_training_config",
        lambda _df: {
            "target_col": "diem_ky_sau",
            "selected_features": ["diem_ky_nay"],
            "problem_type": "Hồi quy (Regression)",
        },
    )
    st.session_state["current_dataset_id"] = "pilot"
    # Bước 8: bootstrap tải artifact qua Model Registry (cache dùng chung giữa các phiên). Ở đây nối
    # registry về warehouse giả để giữ nguyên các kiểm tra hành vi bên dưới.
    from dss.services import model_registry

    def _resolve(wh, dataset_id, target_col):
        pipeline, metadata = wh.get_production_model(dataset_id, target_col)
        return {"status": "ok" if pipeline else "empty", "pipeline": pipeline, "metadata": metadata}

    monkeypatch.setattr(model_registry, "resolve_production", _resolve)
    return SimpleNamespace(
        role="Sinh viên",
        df=pd.DataFrame({"diem_ky_nay": [5, 6, 7], "diem_ky_sau": [6, 7, 8]}),
        warehouse=SimpleNamespace(get_production_model=Mock(return_value=(None, None))),
        clf=SimpleNamespace(train_and_evaluate=Mock()),
        reg=SimpleNamespace(train_and_evaluate=Mock()),
    )


def initialize(context, callback=None):
    bootstrap_service.initialize_workspace(
        context.role,
        context.df,
        context.warehouse,
        context.clf,
        context.reg,
        callback,
    )


@pytest.mark.parametrize("role", ["Sinh viên", "Giảng viên / CVHT", "Admin"])
def test_login_never_computes_clusters_or_trains(context, monkeypatch, role):
    context.role = role
    spies = []
    for name in ("preprocess_features", "run_kmeans", "compute_cluster_quality_metrics", "silhouette_score"):
        spy = Mock(side_effect=AssertionError("Unexpected login computation"))
        monkeypatch.setattr(clustering_service, name, spy)
        spies.append(spy)
    progress = []
    initialize(context, lambda percent, stage: progress.append((percent, stage)))
    for spy in spies:
        spy.assert_not_called()
    context.clf.train_and_evaluate.assert_not_called()
    context.reg.train_and_evaluate.assert_not_called()
    assert "cluster_results_df" not in st.session_state
    assert progress[-1] == (100, "workspace_ready")


def test_artifact_hydration_never_monkeypatches_streamlit(context):
    pipeline = object()
    names = ("write", "info", "columns", "spinner", "dataframe")
    originals = {name: getattr(st, name) for name in names}

    def load(*_args):
        for name in names:
            assert getattr(st, name) is originals[name]
        return pipeline, {"model_name": "Approved", "metrics": {"mae": 0.4}, "feature_cols": ["diem_ky_nay"]}

    context.warehouse.get_production_model.side_effect = load
    initialize(context)
    assert st.session_state["hub_pipelines"] == {"Approved": pipeline}
    assert st.session_state["hub_type"] == "reg"
    for name in names:
        assert getattr(st, name) is originals[name]


def test_same_dataset_is_not_reloaded(context):
    initialize(context)
    initialize(context)
    context.warehouse.get_production_model.assert_called_once_with("pilot", "diem_ky_sau")


def test_unavailable_artifact_does_not_trigger_training(context):
    context.warehouse.get_production_model.side_effect = OSError("Unavailable")
    progress = []
    initialize(context, lambda percent, stage: progress.append((percent, stage)))
    context.clf.train_and_evaluate.assert_not_called()
    context.reg.train_and_evaluate.assert_not_called()
    assert progress[-1] == (100, "workspace_ready")


def test_empty_dataset_is_ready_without_artifact_access(context):
    context.df = None
    progress = []
    initialize(context, lambda percent, stage: progress.append((percent, stage)))
    context.warehouse.get_production_model.assert_not_called()
    assert progress[-1] == (100, "workspace_ready")


_DEFAULT_CONFIG = {
    "target_col": "diem_ky_sau",
    "selected_features": ["diem_ky_nay"],
    "problem_type": "Hồi quy (Regression)",
}


def test_login_reuses_the_cross_session_artifact_cache(monkeypatch, tmp_path):
    """Bước 8 (thử tải 25 phiên): mỗi lần đăng nhập không được đọc + băm lại .joblib.
    Ba phiên đăng nhập liên tiếp (session_state sạch mỗi lần) chỉ được tải artifact Production MỘT lần."""
    from dss.core.warehouse import DataWarehouse
    from dss.services import model_registry

    monkeypatch.setattr(bootstrap_service, "_detect_default_training_config", lambda _df: dict(_DEFAULT_CONFIG))
    wh = DataWarehouse(base_path=str(tmp_path))
    wh.save_model_training(
        dataset_id="pilot",
        model_pipeline={"kind": "approved"},
        model_name="Approved",
        feature_cols=["diem_ky_nay"],
        target_col="diem_ky_sau",
        metrics={"MAE": 0.4},
        auto_promote=True,
    )
    loaded_ids = []
    real_load = wh.load_model_training

    def counting_load(training_id):
        loaded_ids.append(training_id)
        return real_load(training_id)

    monkeypatch.setattr(wh, "load_model_training", counting_load)
    model_registry.clear_production_cache()
    df = pd.DataFrame({"diem_ky_nay": [5, 6, 7], "diem_ky_sau": [6, 7, 8]})
    trainer = SimpleNamespace(train_and_evaluate=Mock(side_effect=AssertionError("login must not train")))
    try:
        for _login in range(3):
            st.session_state.clear()  # phiên mới
            st.session_state["current_dataset_id"] = "pilot"
            bootstrap_service.initialize_workspace("Sinh viên", df, wh, trainer, trainer)
            assert st.session_state["hub_pipelines"] == {"Approved": {"kind": "approved"}}
            assert st.session_state["hub_feats"] == ["diem_ky_nay"]
    finally:
        model_registry.clear_production_cache()
    assert len(loaded_ids) == 1, f"Mỗi lần đăng nhập lại đọc .joblib: {loaded_ids}"


# Script AppTest giữ ASCII: AppTest.from_string ghi tệp bằng bảng mã mặc định của Windows.
_STUDENT_HOME_SCRIPT = """
import streamlit as st
from dss.tabs import home

home._render_student_home_dashboard(st.session_state["_t_wh"], "SV1", st.session_state["_t_df"])
"""


def test_student_home_shap_is_cached_per_model_version(monkeypatch, tmp_path):
    """SHAP ở Trang chủ Sinh viên dùng chung giữa các phiên theo PHIÊN BẢN mô hình Production:
    hai phiên cùng bản -> tính 1 lần; Admin đổi bản (training_id mới) -> tính lại, không dùng nhầm kết quả cũ."""
    from sklearn.linear_model import LinearRegression
    from streamlit.testing.v1 import AppTest

    from dss.core.warehouse import DataWarehouse
    from dss.tabs import home

    df = pd.DataFrame(
        {
            "student_id": ["SV1", "SV2", "SV3", "SV4"],
            "diem_ky_nay": [5.0, 6.0, 7.0, 8.0],
            "diem_ky_sau": [5.5, 6.4, 7.2, 8.1],
        }
    )
    pipeline = LinearRegression().fit(df[["diem_ky_nay"]], df["diem_ky_sau"])
    production = {"training_id": "v1"}

    def fake_resolve(_wh, _dataset_id, target_col):
        return {
            "status": "ok",
            "hub_type": "reg",
            "pipeline": pipeline,
            "feature_cols": ["diem_ky_nay"],
            "target_col": target_col,
            "training_id": production["training_id"],
        }

    shap_calls = []

    def counting_shap(_pipeline, input_df, background, feature_cols, problem_type="regression"):
        shap_calls.append(production["training_id"])
        return None, "SHAP giả trong test"

    monkeypatch.setattr(home, "resolve_production_for_prediction", fake_resolve)
    monkeypatch.setattr(home, "compute_shap_local_explanation", counting_shap)
    wh = DataWarehouse(base_path=str(tmp_path))

    def open_home_page():
        at = AppTest.from_string(_STUDENT_HOME_SCRIPT, default_timeout=30)
        at.session_state["_t_wh"] = wh
        at.session_state["_t_df"] = df
        at.session_state["current_dataset_id"] = "pilot"
        at.run()
        assert not at.exception, at.exception

    open_home_page()
    open_home_page()  # phiên khác, cùng bản mô hình
    assert shap_calls == ["v1"], "Cùng bản mô hình Production mà mỗi lượt vẽ trang lại tính SHAP"
    production["training_id"] = "v2"  # Admin Promote bản mới
    open_home_page()
    assert shap_calls == ["v1", "v2"], "Đổi bản mô hình Production mà vẫn dùng SHAP của bản cũ"


def test_large_silhouette_uses_deterministic_bounded_sample(monkeypatch):
    import numpy as np

    values = np.zeros((3000, 2))
    labels = np.arange(3000) % 2
    score = Mock(return_value=0.4)
    monkeypatch.setattr(clustering_service, "silhouette_score", score)
    metrics = clustering_service.compute_cluster_quality_metrics(values, labels)
    assert metrics["silhouette"] == 0.4
    assert metrics["silhouette_sample_size"] == 2000
    assert score.call_args.kwargs["sample_size"] == 2000
    assert score.call_args.kwargs["random_state"] == 42
