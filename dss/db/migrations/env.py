import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# dss/db/migrations/env.py -> app/ is 4 parents up.
_APP_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from dss.db import models  # noqa: E402,F401  (import registers all tables on Base.metadata)
from dss.db.base import Base  # noqa: E402
from dss.db.session import _resolve_database_url  # noqa: E402

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    # Không tắt logger đã có (08/12/2026): mặc định fileConfig tắt mọi logger dss.* khi Alembic chạy
    # trong cùng tiến trình (ops.migration_check roundtrip, test PostgreSQL), làm mất cảnh báo của app.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Real connection string, resolved from environment variables only (same
# resolver the running application uses) — never read from alembic.ini,
# never hard-coded.
config.set_main_option("sqlalchemy.url", _resolve_database_url())

from dss.platform.models import PlatformBase

target_metadata = [Base.metadata, PlatformBase.metadata]

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
