"""R-3: RegressionTrainer chọn giữa Voting Ensemble và Stacking Ensemble bằng
cách so sánh voting_r2/stacking_r2 TÍNH TRÊN CHÍNH X_test/y_test — tức là dùng
tập test để ra QUYẾT ĐỊNH chọn mô hình, không còn là đánh giá độc lập/trung
thực nữa (data leakage kiểu "chọn theo tập test"). Phải so sánh bằng
cross_val_score trên tập TRAIN; tập test chỉ dùng để BÁO CÁO mô hình đã chọn.

Cách kiểm bằng hành vi: giữ nguyên tập train, chỉ đổi NHÃN tập test sao cho lần
lượt Voting rồi Stacking dự đoán đúng tuyệt đối trên test. Nếu lựa chọn dựa vào
tập test thì ensemble được chọn sẽ đổi theo; chọn bằng CV trên train thì không đổi."""

from __future__ import annotations

import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import sklearn.ensemble
from sklearn.ensemble import RandomForestRegressor

from dss.core.data_helpers import generate_data
from dss.core.trainers import RegressionTrainer
from dss.core.training import regression as regression_module

_N_ROWS, _N_TRAIN = 60, 45
_FEATURES = ["f1", "f2", "f3"]


def _noisy_frame(test_labels=None) -> pd.DataFrame:
    """Dữ liệu nhiễu (R2 CV dưới 0,80) để trainer thực sự cân nhắc cả Stacking."""
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({name: rng.normal(size=_N_ROWS) for name in _FEATURES})
    frame["next_score"] = 2 * frame["f1"] + np.sin(3 * frame["f2"]) + rng.normal(scale=1.5, size=_N_ROWS)
    if test_labels is not None:
        frame.loc[_N_TRAIN:, "next_score"] = np.asarray(test_labels, dtype=float)
    return frame


def _fixed_split(X, target, **_kwargs):
    return X.iloc[:_N_TRAIN], X.iloc[_N_TRAIN:], target.iloc[:_N_TRAIN], target.iloc[_N_TRAIN:]


def _recording(cls, store: dict):
    """Lớp con ghi lại ensemble vừa fit (lần fit cuối cùng là bản fit trên toàn bộ tập train)."""

    class Recording(cls):
        def fit(self, *args, **kwargs):
            fitted = super().fit(*args, **kwargs)
            store[cls.__name__] = self
            return fitted

    Recording.__name__ = cls.__name__
    Recording.__qualname__ = cls.__qualname__
    return Recording


def _fast_trainer() -> RegressionTrainer:
    # Rừng nhỏ, không dò lưới: giữ test nhanh; quyết định Voting/Stacking không phụ thuộc lưới tham số.
    trainer = RegressionTrainer()
    trainer.models["Random Forest Regressor"] = RandomForestRegressor(n_estimators=20, random_state=0)
    trainer.param_grids["Random Forest Regressor"] = {}
    return trainer


def _train_ensemble(frame):
    results, pipelines, _frames, _features, X_test, *_ = _fast_trainer().train_and_evaluate(
        frame,
        _FEATURES,
        "next_score",
        ["Linear Regression", "Random Forest Regressor"],
        training_strategy="Kết hợp (Ensemble)",
        cv_folds=3,
        save_model=False,
    )
    chosen = [name for name in results if str(name).startswith("Auto-Ensemble")]
    assert len(chosen) == 1, f"Phải tạo đúng 1 ensemble: {list(results)}"
    assert chosen[0] in pipelines
    return chosen[0], X_test


def test_chosen_ensemble_does_not_depend_on_test_labels(monkeypatch):
    """Nhãn test được đặt để Voting rồi Stacking thắng tuyệt đối trên test: lựa chọn vẫn y nguyên."""
    store: dict = {}
    monkeypatch.setattr(regression_module, "train_test_split", _fixed_split)
    # Trainer import VotingRegressor/StackingRegressor từ sklearn.ensemble ngay trong hàm: patch tại đó.
    monkeypatch.setattr(sklearn.ensemble, "VotingRegressor", _recording(sklearn.ensemble.VotingRegressor, store))
    monkeypatch.setattr(sklearn.ensemble, "StackingRegressor", _recording(sklearn.ensemble.StackingRegressor, store))

    chosen_natural, X_test = _train_ensemble(_noisy_frame())
    assert {"VotingRegressor", "StackingRegressor"} <= set(store), (
        "Dữ liệu test phải đủ nhiễu để trainer cân nhắc cả Stacking — nếu không, test này không kiểm được gì."
    )
    voting_pred = store["VotingRegressor"].predict(X_test)
    stacking_pred = store["StackingRegressor"].predict(X_test)
    assert not np.allclose(voting_pred, stacking_pred), "Hai ensemble phải dự đoán khác nhau trên tập test"

    chosen_when_voting_perfect, _ = _train_ensemble(_noisy_frame(test_labels=voting_pred))
    chosen_when_stacking_perfect, _ = _train_ensemble(_noisy_frame(test_labels=stacking_pred))

    message = "Đổi nhãn tập test làm đổi ensemble được chọn — trainer đang dùng tập test để CHỌN mô hình."
    assert chosen_when_voting_perfect == chosen_natural, message
    assert chosen_when_stacking_perfect == chosen_natural, message


def test_ensemble_training_runs_end_to_end_with_selection_from_cv():
    df = generate_data()
    feats = [c for c in df.columns if c not in ("student_id", "diem_ky_sau", "xep_loai", "final_score", "grade")]
    reg = RegressionTrainer()
    results, pipelines, *_ = reg.train_and_evaluate(
        df,
        feats,
        "diem_ky_sau",
        ["Linear Regression", "Random Forest Regressor"],
        training_strategy="Kết hợp (Ensemble)",
        cv_folds=3,
        save_model=False,
    )
    ensemble_names = [k for k in results if str(k).startswith("Auto-Ensemble")]
    assert ensemble_names, f"Không có ensemble nào được tạo: {list(results)}"
    ensemble_name = ensemble_names[0]
    assert "R2 Score" in results[ensemble_name]
    assert ensemble_name in pipelines


def test_correlation_leakage_guard_uses_training_labels_only(monkeypatch):
    # Exact target copy in train, unrelated in test. A full-data correlation
    # check can let test labels change whether this feature is removed.
    y = np.arange(60, dtype=float)
    candidate = y.copy()
    candidate[40:] = -candidate[40:]
    frame = pd.DataFrame(
        {
            "snapshot_leak": candidate,
            "independent_feature": np.random.default_rng(7).normal(size=len(y)),
            "next_score": y,
        }
    )

    def fixed_split(X, target, **kwargs):
        return X.iloc[:40], X.iloc[40:], target.iloc[:40], target.iloc[40:]

    # RegressionTrainer nằm ở dss.core.training.regression: patch nơi hàm được dùng.
    monkeypatch.setattr(regression_module, "train_test_split", fixed_split)
    results, pipelines, _, trained_features, *_ = RegressionTrainer().train_and_evaluate(
        frame,
        ["snapshot_leak", "independent_feature"],
        "next_score",
        ["Linear Regression"],
        cv_folds=2,
        save_model=False,
    )

    assert results and pipelines
    assert "snapshot_leak" not in trained_features
    assert "independent_feature" in trained_features
