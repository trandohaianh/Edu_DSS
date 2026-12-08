"""`docker compose up` (chỉ streamlit) phải chạy được khi chưa có .env, nhưng PostgreSQL
vẫn không được khởi tạo với mật khẩu rỗng: việc chặn dời từ lúc compose đọc file sang lúc
container postgres khởi động (ảnh postgres + postgres-init/01-app-role.sh)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

APP = Path(__file__).resolve().parents[1]
COMPOSE = APP / "docker-compose.yml"


def _postgres_env() -> dict[str, str]:
    svc = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["postgres"]
    return dict(item.split("=", 1) for item in svc["environment"])


def test_compose_does_not_require_db_passwords_at_parse_time():
    text = COMPOSE.read_text(encoding="utf-8")
    assert "${DB_PASSWORD:?" not in text
    assert "${DB_APP_PASSWORD:?" not in text


def test_postgres_still_refuses_empty_passwords_at_start():
    env = _postgres_env()
    # Ảnh postgres từ chối khởi tạo khi POSTGRES_PASSWORD rỗng, trừ khi bật trust.
    assert "POSTGRES_HOST_AUTH_METHOD" not in env
    init = (APP / "postgres-init" / "01-app-role.sh").read_text(encoding="utf-8")
    assert ': "${POSTGRES_APP_PASSWORD:?' in init
    assert ': "${POSTGRES_APP_USER:?' in init
    assert "set -eu" in init


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI not installed")
def test_docker_compose_config_succeeds_without_env_file(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "--project-directory",
            str(APP),
            "--env-file",
            os.devnull,
            "config",
            "--quiet",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
