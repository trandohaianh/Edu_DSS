"""Giới hạn tài nguyên khi nhiều người dùng chung một máy chủ (audit 2026-12).

- Số nhân CPU cho mỗi lần huấn luyện lấy từ MỘT chỗ (``EDUDSS_N_JOBS``), không còn ``n_jobs=-1`` rải rác.
- Số lần huấn luyện đồng thời có giới hạn: hết chỗ thì từ chối NGAY bằng thông báo thân thiện, không xếp hàng.
- Nút chạy lâu (huấn luyện, gọi AI) bị vô hiệu trong chính lượt chạy xử lý cú bấm -> không bấm đúp được.
- Cấu hình Streamlit chặn tệp tải lên vượt giới hạn trước khi đọc vào RAM.
"""

from __future__ import annotations

import ast
import threading
import time
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------- n_jobs
def test_n_jobs_default_is_small_and_bounded(monkeypatch):
    from dss.core import compute_limits

    monkeypatch.delenv("EDUDSS_N_JOBS", raising=False)
    monkeypatch.setattr(compute_limits.os, "cpu_count", lambda: 16)
    assert compute_limits.get_n_jobs() == 2
    monkeypatch.setattr(compute_limits.os, "cpu_count", lambda: 1)
    assert compute_limits.get_n_jobs() == 1
    monkeypatch.setattr(compute_limits.os, "cpu_count", lambda: None)
    assert compute_limits.get_n_jobs() == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("4", 4), ("64", 8), ("-1", -1), ("0", 2), ("abc", 2), ("  3 ", 3), ("-5", 2)],
)
def test_n_jobs_from_env(monkeypatch, raw, expected):
    from dss.core import compute_limits

    monkeypatch.setattr(compute_limits.os, "cpu_count", lambda: 8)
    monkeypatch.setenv("EDUDSS_N_JOBS", raw)
    assert compute_limits.get_n_jobs() == expected


def _is_all_cores(node) -> bool:
    """Giá trị ``-1`` (dù viết ``-1`` hay ``-(1)``)."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return isinstance(node.operand, ast.Constant) and node.operand.value == 1
    return isinstance(node, ast.Constant) and node.value == -1


def _names_n_jobs(target) -> bool:
    if isinstance(target, ast.Name):
        return target.id.endswith("n_jobs")
    if isinstance(target, ast.Attribute):
        return target.attr.endswith("n_jobs")
    if isinstance(target, ast.Subscript):
        key = target.slice
        return isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value.endswith("n_jobs")
    return False


def _all_cores_lines(tree) -> list[int]:
    """Dòng đặt n_jobs = -1: tham số gọi hàm (kể cả ``model__n_jobs``), phép gán, khoá trong dict."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg and node.arg.endswith("n_jobs") and _is_all_cores(node.value):
            lines.append(node.value.lineno)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and _is_all_cores(node.value):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(_names_n_jobs(t) for t in targets):
                lines.append(node.lineno)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and str(key.value).endswith("n_jobs") and _is_all_cores(value):
                    lines.append(value.lineno)
        elif isinstance(node, ast.arguments):  # giá trị mặc định của tham số hàm: def fit(..., n_jobs=-1)
            positional = node.posonlyargs + node.args
            defaults = [(positional[len(positional) - len(node.defaults) + i], d) for i, d in enumerate(node.defaults)]
            defaults += [(a, d) for a, d in zip(node.kwonlyargs, node.kw_defaults, strict=True) if d is not None]
            lines += [d.lineno for a, d in defaults if a.arg.endswith("n_jobs") and _is_all_cores(d)]
    return sorted(lines)


# Giữ dạng đọc mã nguồn: quét TOÀN BỘ dss/ để bắt mọi chỗ song song cứng, kể cả nhánh hiếm chạy (vd. RFE,
# mô hình tuỳ chọn) mà test hành vi không với tới. Dùng cây cú pháp (ast) thay vì regex theo dòng: không
# báo nhầm chữ trong chuỗi/chú thích, bắt được cả lệnh viết nhiều dòng, dict tham số và ``set_params``.
def test_no_hardcoded_all_cores_in_app_code():
    """Mọi chỗ song song phải đi qua get_n_jobs(): ``n_jobs=-1`` cứng làm MỘT người huấn luyện chiếm hết CPU."""
    offenders = []
    for path in (ROOT / "dss").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders += [f"{path.relative_to(ROOT)}:{lineno}" for lineno in _all_cores_lines(tree)]
    assert offenders == []


def test_all_cores_detector_catches_every_spelling():
    """Đối chứng cho bộ quét ở trên: phải nhận ra các cách viết thường gặp, không nhận nhầm chú thích/chuỗi."""
    sample = """
RandomForestClassifier(n_jobs=-1)
GridSearchCV(est, grid, n_jobs=-1,
             cv=3)
pipeline.set_params(model__n_jobs=-1)
self.n_jobs = -1
params = {"n_jobs": -1}
ok = Model(n_jobs=get_n_jobs())  # n_jobs=-1 trong chú thích không tính
text = "n_jobs=-1 trong chuỗi không tính"
def fit(X, n_jobs=-1, *, inner_n_jobs=-1, verbose=0): ...
"""
    assert _all_cores_lines(ast.parse(sample)) == [2, 3, 5, 6, 7, 10, 10]


def test_trainers_pass_limited_n_jobs_to_boosting_libraries(monkeypatch):
    """XGBoost/LightGBM mặc định dùng MỌI nhân; phải nhận cùng giới hạn."""
    monkeypatch.setenv("EDUDSS_N_JOBS", "1")
    from dss.core.training.classification import ClassificationTrainer
    from dss.core.training.regression import RegressionTrainer

    for trainer in (ClassificationTrainer(), RegressionTrainer()):
        for name, model in trainer.models.items():
            params = model.get_params()
            if "n_jobs" in params and ("XGB" in name or "LightGBM" in name):
                assert params["n_jobs"] == 1, name


# ------------------------------------------------------------------ training slots
def _hold_slot(started: threading.Event, release: threading.Event, errors: list):
    from dss.core import compute_limits

    try:
        with compute_limits.training_slot():
            started.set()
            release.wait(10)
    except Exception as exc:  # ghi lại để luồng chính kiểm tra
        errors.append(exc)
        started.set()


def test_second_concurrent_training_is_rejected_immediately(monkeypatch):
    from dss.core import compute_limits

    monkeypatch.setenv("EDUDSS_MAX_CONCURRENT_TRAININGS", "1")
    started, release, errors = threading.Event(), threading.Event(), []
    holder = threading.Thread(target=_hold_slot, args=(started, release, errors))
    holder.start()
    try:
        assert started.wait(5)
        t0 = time.monotonic()
        with pytest.raises(compute_limits.TrainingBusyError) as info:
            with compute_limits.training_slot():
                pytest.fail("không được vào khi đã hết chỗ")
        assert time.monotonic() - t0 < 1.0  # từ chối ngay, không xếp hàng
        assert "bận" in str(info.value) and "thử lại" in str(info.value)
    finally:
        release.set()
        holder.join(10)
    assert errors == []
    with compute_limits.training_slot():  # đã trả chỗ -> dùng lại được
        pass


def test_slot_is_released_when_training_fails(monkeypatch):
    from dss.core import compute_limits

    monkeypatch.setenv("EDUDSS_MAX_CONCURRENT_TRAININGS", "1")
    with pytest.raises(ValueError):
        with compute_limits.training_slot():
            raise ValueError("lỗi huấn luyện")
    with compute_limits.training_slot():
        pass


def test_limit_allows_configured_number_of_parallel_trainings(monkeypatch):
    from dss.core import compute_limits

    monkeypatch.setenv("EDUDSS_MAX_CONCURRENT_TRAININGS", "2")
    release, errors = threading.Event(), []
    holders = []
    try:
        for _ in range(2):  # 2 người dùng cùng train: đều được chạy
            started = threading.Event()
            holder = threading.Thread(target=_hold_slot, args=(started, release, errors))
            holder.start()
            holders.append(holder)
            assert started.wait(5)
        assert errors == []
        with pytest.raises(compute_limits.TrainingBusyError):  # người thứ 3 thì không
            with compute_limits.training_slot():
                pass
    finally:
        release.set()
        for holder in holders:
            holder.join(10)
    assert errors == []


class _BlockingTrainer:
    """Trainer giả: lần gọi đầu chặn tới khi được thả, mọi lần gọi đều ghi lại rồi dừng bằng _Stop."""

    class _Stop(Exception):
        pass

    def __init__(self):
        self.calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()

    def train_and_evaluate(self, *args, **kwargs):
        self.calls += 1
        self.entered.set()
        self.release.wait(10)
        raise self._Stop()


def test_run_training_rejects_parallel_call_without_blocking(monkeypatch):
    """Hai người bấm Huấn luyện cùng lúc: người thứ hai được báo bận ngay, trainer không bị gọi lần hai."""
    from dss.core import compute_limits
    from dss.services import model_service

    monkeypatch.setenv("EDUDSS_MAX_CONCURRENT_TRAININGS", "1")
    trainer = _BlockingTrainer()
    config = {
        "target_col": "y",
        "selected_features": ["x"],
        "problem_type": "Phân loại (Classification)",
        "models_to_run": ["Random Forest Classifier"],
        "test_size": 0.2,
        "cv_folds": 3,
        "balance_method": "none",
        "fs_method": "none",
        "k_features": 1,
        "outlier_method": "none",
        "scaler_type": "standard",
    }
    first_outcome: list = []

    def _first():
        try:
            model_service.run_training(object(), config, trainer, trainer, wh=None)
        except BaseException as exc:
            first_outcome.append(exc)

    first = threading.Thread(target=_first)
    first.start()
    try:
        assert trainer.entered.wait(5)
        t0 = time.monotonic()
        with pytest.raises(compute_limits.TrainingBusyError):
            model_service.run_training(object(), config, trainer, trainer, wh=None)
        assert time.monotonic() - t0 < 1.0
        assert trainer.calls == 1
    finally:
        trainer.release.set()
        first.join(10)
    assert len(first_outcome) == 1 and isinstance(first_outcome[0], _BlockingTrainer._Stop)


# ------------------------------------------------------------- double-click guard
def _guarded_app():
    import streamlit as st

    from dss.tabs import ui_kit

    st.session_state.setdefault("runs", 0)
    if ui_kit.guarded_button("Huấn luyện", key="train_btn"):
        st.session_state.runs += 1


def test_guarded_button_is_disabled_while_its_click_is_processed():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_guarded_app).run()
    assert not at.button(key="train_btn").disabled
    at.button(key="train_btn").click().run()
    # Lượt chạy xử lý cú bấm hiển thị nút ở trạng thái vô hiệu -> không bấm thêm được khi đang chạy.
    assert at.session_state.runs == 1
    assert at.button(key="train_btn").disabled
    at.run()  # lượt chạy kế tiếp (sau khi xong việc) -> nút dùng lại được, không tự chạy lại
    assert not at.button(key="train_btn").disabled
    assert at.session_state.runs == 1


# ------------------------------------------------------------------ upload limit
def test_streamlit_rejects_oversized_uploads_before_reading_into_memory():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    # Khớp mặc định EDUDSS_MAX_UPLOAD_MB (dss/security/upload_security.py) — Streamlit mặc định 200 MB.
    assert config["server"]["maxUploadSize"] == 10


def test_nested_slot_in_same_thread_counts_once(monkeypatch):
    """Giao diện giành chỗ rồi gọi run_training (cũng giành chỗ) trong cùng luồng: không tự chặn chính mình."""
    from dss.core import compute_limits

    monkeypatch.setenv("EDUDSS_MAX_CONCURRENT_TRAININGS", "1")
    with compute_limits.training_slot():
        with compute_limits.training_slot():
            pass
        started, release, errors = threading.Event(), threading.Event(), []
        other = threading.Thread(target=_hold_slot, args=(started, release, errors))
        other.start()
        assert started.wait(5)
        release.set()
        other.join(10)
        assert len(errors) == 1 and isinstance(errors[0], compute_limits.TrainingBusyError)
    with compute_limits.training_slot():
        pass
