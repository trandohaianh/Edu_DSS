"""Unit test cho `dss/db/repositories/ml_provenance_repository.py` (lịch sử, nguồn gốc mô hình).

Kho này chỉ ghi CSDL (bảng model_versions, model_metrics, dataset_provenance,
feature_schema_provenance, drift_evaluations) khi `EDUDSS_ML_PROVENANCE_STORE=postgres`.
Ở chế độ tệp (mặc định), nguồn sự thật duy nhất là `DataWarehouse` (joblib + JSON
trong `EDUDSS_DATA_ROOT`), còn kho này không được gọi tới.

Ba nhóm test:
1. Chế độ tệp: lịch sử huấn luyện ghi/đọc trong `EDUDSS_DATA_ROOT` tạm, không chạm CSDL.
2. Logic kho trên SQLite trong RAM (thay `tenant_session_scope`, vốn chỉ chạy trên
   PostgreSQL vì dùng `SET LOCAL`): upsert theo khoá tự nhiên, thay số đo, đọc lại cả
   chuỗi nguồn gốc. SQLite không có RLS nên nhóm này KHÔNG kiểm cách ly giữa trường.
3. PostgreSQL thật: tự bỏ qua khi thiếu URL test (`WORKSTREAM_C_OWNER_URL`,
   `WORKSTREAM_C_DATABASE_URL`, cùng biến với tests/test_workstream_c_ml_provenance.py).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from dss.core.data_root import DATA_ROOT_ENV_VAR
from dss.db.base import Base
from dss.db.models import (
    DatasetProvenance,
    DriftEvaluation,
    FeatureSchemaProvenance,
    ModelMetric,
    ModelVersion,
    Organization,
)
from dss.db.repositories import ml_provenance_repository as repo

_TABLES = [
    Organization.__table__,
    DatasetProvenance.__table__,
    FeatureSchemaProvenance.__table__,
    ModelVersion.__table__,
    ModelMetric.__table__,
    DriftEvaluation.__table__,
]
_ORG_A, _ORG_B = 1, 2


# ----------------------------------------------------------------------------- tiện ích
@pytest.fixture
def sqlite_repo(monkeypatch):
    """Kho thật, nhưng phiên CSDL là SQLite trong RAM (commit khi xong, rollback khi lỗi, như bản gốc)."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=_TABLES)
    factory = sessionmaker(bind=engine)

    @contextlib.contextmanager
    def _scope(organization_id):
        assert isinstance(organization_id, int)
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    monkeypatch.setattr(repo, "tenant_session_scope", _scope)
    with factory() as session:
        session.add_all(
            [
                Organization(id=_ORG_A, org_code="truong_a", name="Trường A"),
                Organization(id=_ORG_B, org_code="truong_b", name="Trường B"),
            ]
        )
        session.commit()
    try:
        yield factory
    finally:
        engine.dispose()


def _count(factory, model) -> int:
    with factory() as session:
        return session.scalar(select(func.count()).select_from(model))


def _record_version(org=_ORG_A, training_id="train_001", **overrides) -> int:
    fields = {
        "organization_id": org,
        "training_id": training_id,
        "model_key": "ds_hk1::xep_loai",
        "dataset_id": "ds_hk1",
        "target_col": "xep_loai",
        "model_name": "RandomForest",
    }
    fields.update(overrides)
    return repo.record_model_version(**fields)


def _record_dataset(org=_ORG_A, dataset_id="ds_hk1", fingerprint="fp_data_1") -> int:
    return repo.record_dataset_provenance(
        organization_id=org,
        dataset_id=dataset_id,
        source_type="training_split",
        schema_fingerprint="fp_schema_1",
        dataset_fingerprint=fingerprint,
        row_count=120,
        column_count=3,
        feature_list=["diem_giua_ky", "ty_le_diem_danh", "diem_du_an"],
    )


def _record_feature_schema(org=_ORG_A, fingerprint="fp_features_1") -> int:
    return repo.record_feature_schema_provenance(
        organization_id=org,
        fingerprint=fingerprint,
        feature_names=["diem_giua_ky", "ty_le_diem_danh"],
        feature_dtypes={"diem_giua_ky": "float64", "ty_le_diem_danh": "float64"},
        feature_roles={"diem_giua_ky": "numeric", "ty_le_diem_danh": "numeric"},
        model_task_type="classification",
        target_definition="xep_loai",
    )


def _small_pipeline():
    X = pd.DataFrame({"diem_giua_ky": [5.0, 6.5, 7.0, 8.5, 9.0], "ty_le_diem_danh": [0.6, 0.7, 0.8, 0.9, 1.0]})
    y = [5.5, 6.4, 7.2, 8.1, 9.0]
    return Pipeline([("model", LinearRegression())]).fit(X, y), X


@pytest.fixture
def file_mode_root(tmp_path, monkeypatch):
    """Chế độ tệp mặc định: EDUDSS_DATA_ROOT tạm riêng cho test, cờ PostgreSQL tắt, không có mã trường."""
    root = tmp_path / "data_root"
    monkeypatch.setenv(DATA_ROOT_ENV_VAR, str(root))
    monkeypatch.delenv("EDUDSS_ML_PROVENANCE_STORE", raising=False)
    monkeypatch.delenv("EDUDSS_ORGANIZATION_ID", raising=False)
    return root


@pytest.fixture
def database_forbidden(monkeypatch):
    """Mọi lần mở phiên CSDL của kho này đều làm test fail (chứng minh chế độ tệp không chạm CSDL)."""
    calls = []

    @contextlib.contextmanager
    def _forbidden(organization_id):
        calls.append(organization_id)
        raise AssertionError("chế độ tệp không được mở phiên CSDL")
        yield  # pragma: no cover

    monkeypatch.setattr(repo, "tenant_session_scope", _forbidden)
    return calls


# ----------------------------------------------------------------------------- 1. chế độ tệp
def test_file_mode_training_history_is_written_and_read_under_data_root(file_mode_root, database_forbidden):
    from dss.core.warehouse import DataWarehouse

    pipeline, X = _small_pipeline()
    warehouse = DataWarehouse()
    first_id, first_meta = warehouse.save_model_training(
        "ds_hk1", pipeline, "LinearRegression", list(X.columns), "diem_ky_sau", {"r2": 0.91, "mae": 0.2}
    )
    second_id, _ = warehouse.save_model_training(
        "ds_hk1", pipeline, "LinearRegression", list(X.columns), "diem_ky_sau", {"r2": 0.93, "mae": 0.18}
    )

    assert warehouse.base_path == str(file_mode_root)
    history_file = file_mode_root / "history" / "training_history.json"
    stored = json.loads(history_file.read_text(encoding="utf-8"))
    assert [r["training_id"] for r in stored] == [first_id, second_id]

    history_ids = {r["training_id"] for r in warehouse.get_history("training")}
    assert history_ids == {first_id, second_id}
    versions = warehouse.list_model_versions("ds_hk1", "diem_ky_sau")
    assert {v["training_id"]: v["version"] for v in versions} == {first_id: 1, second_id: 2}
    assert first_meta["status"] == "candidate"
    assert len(first_meta["model_sha256"]) == 64
    assert (file_mode_root / "models" / f"{first_id}.joblib").is_file()
    assert database_forbidden == []


def test_file_mode_record_training_provenance_is_a_no_op(file_mode_root, database_forbidden):
    from dss.services import ml_provenance

    pipeline, X = _small_pipeline()
    result = ml_provenance.record_training_provenance(
        organization_id=_ORG_A,
        training_id="train_file_mode",
        dataset_id="ds_hk1",
        target_col="diem_ky_sau",
        model_name="LinearRegression",
        model_pipeline=pipeline,
        feature_cols=list(X.columns),
        metrics={"r2": 0.9},
        status="candidate",
        model_task_type="regression",
        X_train=X,
    )

    assert result is None
    assert database_forbidden == []


def _save_training_capturing_warnings(caplog):
    """Lưu một lượt huấn luyện thật qua `DataWarehouse`, trả các cảnh báo của dss.core.warehouse."""
    from dss.core.warehouse import DataWarehouse

    pipeline, X = _small_pipeline()
    # Logger "dss" đặt propagate=False (dss/core/logging_config.py), nên phải gắn bộ bắt log trực tiếp.
    warehouse_logger = logging.getLogger("dss.core.warehouse")
    warehouse_logger.addHandler(caplog.handler)
    try:
        DataWarehouse().save_model_training(
            "ds_hk1", pipeline, "LinearRegression", list(X.columns), "diem_ky_sau", {"r2": 0.9}
        )
    finally:
        warehouse_logger.removeHandler(caplog.handler)
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def test_file_mode_training_does_not_log_a_spurious_provenance_warning(file_mode_root, database_forbidden, caplog):
    """Lỗi cũ (sửa 06/12/2026): `save_model_training` tính `_current_organization_id()` làm đối số
    cho `record_training_provenance` TRƯỚC khi kiểm cờ EDUDSS_ML_PROVENANCE_STORE. Ở chế độ tệp không có
    EDUDSS_ORGANIZATION_ID nên hàm ném RuntimeError, bị bắt và ghi một cảnh báo kèm traceback ở MỖI lần
    huấn luyện dù không có lỗi gì: nhật ký kỹ thuật bị nhiễu và dễ che lỗi thật."""
    assert _save_training_capturing_warnings(caplog) == []
    assert database_forbidden == []


def test_postgres_mode_training_still_records_provenance_for_the_organization(tmp_path, monkeypatch, caplog):
    """Bật EDUDSS_ML_PROVENANCE_STORE=postgres thì mỗi lượt huấn luyện vẫn ghi nguồn gốc cho đúng trường."""
    from dss.services import ml_provenance

    monkeypatch.setenv(DATA_ROOT_ENV_VAR, str(tmp_path / "data_root"))
    monkeypatch.setenv("EDUDSS_ML_PROVENANCE_STORE", "postgres")
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", str(_ORG_B))
    recorded = []
    monkeypatch.setattr(ml_provenance, "record_training_provenance", lambda **kwargs: recorded.append(kwargs))

    assert _save_training_capturing_warnings(caplog) == []
    assert [(r["organization_id"], r["target_col"]) for r in recorded] == [(_ORG_B, "diem_ky_sau")]


def test_postgres_mode_without_organization_id_still_warns(tmp_path, monkeypatch, caplog):
    """Bật kho PostgreSQL mà thiếu EDUDSS_ORGANIZATION_ID là cấu hình sai thật: vẫn phải có cảnh báo
    (huấn luyện vẫn lưu ở tệp, không hỏng)."""
    from dss.services import ml_provenance

    monkeypatch.setenv(DATA_ROOT_ENV_VAR, str(tmp_path / "data_root"))
    monkeypatch.setenv("EDUDSS_ML_PROVENANCE_STORE", "postgres")
    monkeypatch.delenv("EDUDSS_ORGANIZATION_ID", raising=False)
    recorded = []
    monkeypatch.setattr(ml_provenance, "record_training_provenance", lambda **kwargs: recorded.append(kwargs))

    warnings = _save_training_capturing_warnings(caplog)
    assert [w for w in warnings if "ML provenance" in w], warnings
    assert recorded == []


# ----------------------------------------------------------------------------- 2. logic kho (SQLite)
def test_dataset_provenance_upserts_on_org_dataset_and_fingerprint(sqlite_repo):
    first = _record_dataset()
    again = _record_dataset()
    new_content = _record_dataset(fingerprint="fp_data_2")
    other_org = _record_dataset(org=_ORG_B)

    assert again == first
    assert len({first, new_content, other_org}) == 3
    assert _count(sqlite_repo, DatasetProvenance) == 3


def test_feature_schema_provenance_upserts_on_org_and_fingerprint(sqlite_repo):
    first = _record_feature_schema()

    assert _record_feature_schema() == first
    assert _record_feature_schema(fingerprint="fp_features_2") != first
    assert _record_feature_schema(org=_ORG_B) != first
    assert _count(sqlite_repo, FeatureSchemaProvenance) == 3


def test_model_version_upserts_on_training_id_and_overwrites_every_field(sqlite_repo):
    first = _record_version(status="candidate", algorithm="RandomForestClassifier", owner="gv01")
    second = _record_version(status="production", model_name="RandomForest v2")

    assert second == first
    assert _count(sqlite_repo, ModelVersion) == 1
    with sqlite_repo() as session:
        row = session.get(ModelVersion, first)
        assert (row.status, row.model_name) == ("production", "RandomForest v2")
        # Hành vi hiện tại: lần gọi sau ghi đè MỌI trường, kể cả trường không truyền (thành None).
        assert row.algorithm is None and row.owner is None


def test_model_metrics_are_replaced_and_non_numeric_values_skipped(sqlite_repo):
    version_id = _record_version()

    first_count = repo.record_model_metrics(_ORG_A, version_id, {"accuracy": 0.81, "f1_macro": 0.77})
    second_count = repo.record_model_metrics(_ORG_A, version_id, {"accuracy": 0.85, "note": "khong phai so"})

    assert (first_count, second_count) == (2, 1)
    assert repo.get_model_provenance(_ORG_A, "train_001")["metrics"] == {"accuracy": 0.85}


def test_full_provenance_chain_is_read_back(sqlite_repo):
    dataset_id = _record_dataset()
    schema_id = _record_feature_schema()
    version_id = _record_version(
        algorithm="RandomForestClassifier",
        artifact_path="models/train_001.joblib",
        artifact_checksum_sha256="a" * 64,
        dataset_provenance_id=dataset_id,
        feature_schema_provenance_id=schema_id,
        hyperparameters={"n_estimators": 50},
        python_version="3.11.9",
        library_versions={"scikit-learn": "1.8.0"},
        created_by="gv01",
    )
    repo.record_model_metrics(_ORG_A, version_id, {"accuracy": 0.81})
    older = datetime(2026, 11, 1, tzinfo=UTC)
    for evaluated_at, status in ((older, "NO_DRIFT"), (older + timedelta(days=7), "WARNING")):
        repo.record_drift_evaluation(
            organization_id=_ORG_A,
            model_version_id=version_id,
            evaluation_type="data_drift",
            overall_status=status,
            recommended_action="monitor",
            details={"features": {}},
            thresholds_used={"psi_warning": 0.1},
            evaluated_at=evaluated_at,
        )

    chain = repo.get_model_provenance(_ORG_A, "train_001")

    mv = chain["model_version"]
    assert mv["id"] == version_id
    assert (mv["algorithm"], mv["artifact_checksum_sha256"], mv["created_by"]) == (
        "RandomForestClassifier",
        "a" * 64,
        "gv01",
    )
    assert mv["hyperparameters"] == {"n_estimators": 50}
    assert mv["trained_at"]  # có mặc định lúc tạo
    assert chain["dataset_provenance"]["id"] == dataset_id
    assert chain["dataset_provenance"]["row_count"] == 120
    assert chain["feature_schema_provenance"]["fingerprint"] == "fp_features_1"
    assert chain["feature_schema_provenance"]["model_task_type"] == "classification"
    assert chain["metrics"] == {"accuracy": 0.81}
    assert [d["overall_status"] for d in chain["drift_history"]] == ["WARNING", "NO_DRIFT"]  # mới nhất trước


def test_provenance_without_linked_records_has_empty_sections(sqlite_repo):
    _record_version()

    chain = repo.get_model_provenance(_ORG_A, "train_001")

    assert chain["dataset_provenance"] is None
    assert chain["feature_schema_provenance"] is None
    assert chain["metrics"] == {}
    assert chain["drift_history"] == []


def test_unknown_training_or_other_organization_returns_none(sqlite_repo):
    _record_version(org=_ORG_A)

    assert repo.get_model_provenance(_ORG_A, "khong_ton_tai") is None
    assert repo.get_model_provenance(_ORG_B, "train_001") is None


def test_postgres_flag_routes_training_into_repository(sqlite_repo, file_mode_root, monkeypatch):
    """Bật cờ postgres: lưu mô hình ghi thêm nguồn gốc qua kho này, đọc lại khớp metadata trên tệp."""
    from dss.core.warehouse import DataWarehouse

    monkeypatch.setenv("EDUDSS_ML_PROVENANCE_STORE", "postgres")
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", str(_ORG_A))
    monkeypatch.setenv("EDUDSS_GIT_COMMIT", "test-commit")
    pipeline, X = _small_pipeline()

    training_id, meta = DataWarehouse().save_model_training(
        "ds_hk1", pipeline, "LinearRegression", list(X.columns), "diem_ky_sau", {"r2": 0.91}, X_train=X
    )
    chain = repo.get_model_provenance(_ORG_A, training_id)

    assert chain["model_version"]["artifact_checksum_sha256"] == meta["model_sha256"]
    assert chain["model_version"]["algorithm"] == "LinearRegression"
    assert chain["model_version"]["code_commit"] == "test-commit"
    assert chain["metrics"] == {"r2": 0.91}
    assert chain["dataset_provenance"]["row_count"] == len(X)
    assert chain["feature_schema_provenance"]["feature_names"] == list(X.columns)
    assert chain["feature_schema_provenance"]["model_task_type"] == "regression"


# ----------------------------------------------------------------------------- 3. PostgreSQL thật
_PG_OWNER_URL = os.getenv("WORKSTREAM_C_OWNER_URL")
_PG_APP_URL = os.getenv("WORKSTREAM_C_DATABASE_URL")


@pytest.mark.skipif(not _PG_OWNER_URL or not _PG_APP_URL, reason="cần URL PostgreSQL test của Workstream C")
def test_postgres_round_trip_and_tenant_isolation(monkeypatch):
    from sqlalchemy import text

    from dss.db.session import reset_engine_for_tests

    owner = create_engine(_PG_OWNER_URL)
    org_ids = []
    with owner.begin() as conn:
        for _ in range(2):
            code = "prov_" + uuid.uuid4().hex[:10]
            org_ids.append(
                conn.execute(
                    text(
                        "INSERT INTO organizations (org_code,name,is_active,created_at,updated_at) "
                        "VALUES (:c,:c,true,now(),now()) RETURNING id"
                    ),
                    {"c": code},
                ).scalar_one()
            )
    monkeypatch.setenv("DATABASE_URL", _PG_APP_URL)
    reset_engine_for_tests()
    try:
        org, other_org = org_ids
        training_id = "train_" + uuid.uuid4().hex
        dataset_id = _record_dataset(org=org, dataset_id="ds_" + uuid.uuid4().hex[:8])
        version_id = _record_version(org=org, training_id=training_id, dataset_provenance_id=dataset_id)
        assert _record_version(org=org, training_id=training_id, dataset_provenance_id=dataset_id) == version_id
        repo.record_model_metrics(org, version_id, {"accuracy": 0.8})

        chain = repo.get_model_provenance(org, training_id)

        assert chain["model_version"]["id"] == version_id
        assert chain["dataset_provenance"]["id"] == dataset_id
        assert chain["metrics"] == {"accuracy": 0.8}
        assert repo.get_model_provenance(other_org, training_id) is None
    finally:
        reset_engine_for_tests()
        owner.dispose()
