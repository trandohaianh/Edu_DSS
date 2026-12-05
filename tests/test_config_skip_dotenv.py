"""`EDUDSS_SKIP_DOTENV`: tắt việc nạp tệp `.env` ở gốc repo.

Lý do: `dss/config.py` nạp `.env` khi import. Máy dev có `.env` chứa khoá AI thật thì
chạy test có thể gọi nhà cung cấp AI thật. CI và `tests/conftest.py` đặt
`EDUDSS_SKIP_DOTENV=1` để chặn việc này; các test dưới đây ghi nhận đúng hành vi đó.

Mọi test dùng tệp `.env` tạm với khoá giả, không đọc `.env` thật.
"""

from __future__ import annotations

import os

import pytest

import dss.config as dss_config

_FAKE_KEY = "EDUDSS_TEST_FAKE_DOTENV_KEY"
_FAKE_VALUE = "gia-tri-gia-chi-de-test"


@pytest.fixture
def fake_env_file(tmp_path):
    """Tệp `.env` tạm có một khoá giả; dọn khoá khỏi `os.environ` sau test."""
    os.environ.pop(_FAKE_KEY, None)
    env_file = tmp_path / ".env"
    env_file.write_text(f"{_FAKE_KEY}={_FAKE_VALUE}\n", encoding="utf-8")
    try:
        yield env_file
    finally:
        os.environ.pop(_FAKE_KEY, None)


@pytest.mark.parametrize("flag_value", ["1", "true", "TRUE", "yes", " on "])
def test_skip_flag_prevents_loading_env_file(fake_env_file, monkeypatch, flag_value):
    monkeypatch.setenv("EDUDSS_SKIP_DOTENV", flag_value)

    status = dss_config._load_env_file(fake_env_file)

    assert status == "skipped"
    assert _FAKE_KEY not in os.environ


def test_without_flag_env_file_is_loaded_as_before(fake_env_file, monkeypatch):
    monkeypatch.delenv("EDUDSS_SKIP_DOTENV", raising=False)

    status = dss_config._load_env_file(fake_env_file)

    assert status == "loaded"
    assert os.environ[_FAKE_KEY] == _FAKE_VALUE


@pytest.mark.parametrize("flag_value", ["", "0", "false", "no"])
def test_falsy_flag_values_still_load_env_file(fake_env_file, monkeypatch, flag_value):
    monkeypatch.setenv("EDUDSS_SKIP_DOTENV", flag_value)

    assert dss_config._load_env_file(fake_env_file) == "loaded"
    assert os.environ[_FAKE_KEY] == _FAKE_VALUE


def test_loading_never_overrides_existing_environment_variable(fake_env_file, monkeypatch):
    monkeypatch.delenv("EDUDSS_SKIP_DOTENV", raising=False)
    monkeypatch.setenv(_FAKE_KEY, "gia-tri-tu-he-dieu-hanh")

    assert dss_config._load_env_file(fake_env_file) == "loaded"
    assert os.environ[_FAKE_KEY] == "gia-tri-tu-he-dieu-hanh"


def test_missing_env_file_is_reported_not_raised(tmp_path, monkeypatch):
    monkeypatch.delenv("EDUDSS_SKIP_DOTENV", raising=False)

    assert dss_config._load_env_file(tmp_path / "khong-co.env") == "missing"


def test_test_session_never_loads_the_real_env_file():
    """`tests/conftest.py` đặt cờ trước khi import `dss`, nên lần nạp lúc import đã bị bỏ qua."""
    assert os.environ.get("EDUDSS_SKIP_DOTENV") == "1"
    assert dss_config._DOTENV_STATUS == "skipped"
