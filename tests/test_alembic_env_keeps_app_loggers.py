"""Chạy Alembic trong cùng tiến trình không được tắt logger của ứng dụng (08/12/2026).

`dss/db/migrations/env.py` gọi `logging.config.fileConfig(alembic.ini)`. Mặc định hàm này
`disable_existing_loggers=True`: mọi logger `dss.*` đã tạo trước đó bị tắt im lặng. Hệ quả thấy được:
`ops.migration_check roundtrip` (gọi `command.upgrade` trong tiến trình) làm mất cảnh báo của app; trong
bộ test có PostgreSQL, `test_db_row_level_security.py` chạy migration rồi
`test_ml_provenance_repository.py::test_postgres_mode_without_organization_id_still_warns` hỏng vì
cảnh báo "ML provenance" không còn được ghi.
"""

from __future__ import annotations

import logging
import os

from alembic import command
from alembic.config import Config

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_running_alembic_in_process_does_not_disable_existing_app_loggers(tmp_path, monkeypatch):
    """Sau một lệnh Alembic trong tiến trình, logger dss.* đã có trước vẫn hoạt động."""
    import dss.core.warehouse  # noqa: F401 — tạo logger "dss.core.warehouse" như khi app đang chạy

    app_logger = logging.getLogger("dss.core.warehouse")
    assert app_logger.disabled is False

    # SQLite tạm, dùng một lần: `current` chỉ đọc bảng alembic_version nhưng vẫn chạy env.py (fileConfig).
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'alembic_env.db').as_posix()}")
    command.current(Config(os.path.join(REPO, "alembic.ini")))

    assert app_logger.disabled is False, "env.py của Alembic đã tắt logger của ứng dụng"
