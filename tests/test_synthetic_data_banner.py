"""E-1: khi dữ liệu đang dùng là MÔ PHỎNG (Synthetic/Demo, generate_data()),
Dashboard/Phân cụm/Tư vấn AI (Huấn luyện đã có sẵn ở ml_hub.py) phải hiển thị
rõ nhãn "Dữ liệu mô phỏng" — trước khi sửa, các trang này không hề đọc
df.attrs['data_source_type'] nên không hiển thị gì.

Mỗi trang được dựng thật bằng AppTest 2 lần: với dữ liệu mô phỏng (phải có nhãn) và với dữ liệu đã
tải lên (không được có nhãn — nhãn phản ánh đúng nguồn dữ liệu, không hiện vô điều kiện)."""

from __future__ import annotations

import pandas as pd
import pytest

from dss.core.data_helpers import generate_data, is_synthetic_data
from tests.fixtures.tab_apps_c import render_ai_advisor, run_tab

BANNER = "Dữ liệu mô phỏng (demo)"


def _data(source: str) -> pd.DataFrame:
    df = generate_data(n_students=40, random_state=7)
    df.attrs["data_source_type"] = source
    return df


def _banner_count(at) -> int:
    return sum(BANNER in str(m.value) for m in at.markdown)


def test_is_synthetic_data_true_for_generate_data():
    df = generate_data()
    assert is_synthetic_data(df) is True


def test_is_synthetic_data_false_when_marked_real():
    df = pd.DataFrame({"a": [1, 2, 3]})
    df.attrs["data_source_type"] = "real_lms"
    assert is_synthetic_data(df) is False


@pytest.mark.parametrize(("source", "expected"), [("synthetic", 1), ("uploaded", 0)])
def test_dashboard_tab_shows_synthetic_banner(monkeypatch, source, expected):
    from dss.tabs import dashboard

    monkeypatch.setattr(dashboard, "compute_lecturer_dashboard_overview", lambda *a, **k: {"status": "empty"})
    at = run_tab("dss.tabs.dashboard", "main_dashboard_tab", (_data(source),), login_role="Giảng viên / CVHT")
    assert not at.exception
    assert _banner_count(at) == expected


@pytest.mark.parametrize(("source", "expected"), [("synthetic", 1), ("uploaded", 0)])
def test_clustering_tab_shows_synthetic_banner(source, expected):
    at = run_tab(
        "dss.tabs.clustering",
        "clustering_hybrid_tab",
        (_data(source),),
        {"role": "Giảng viên / CVHT"},
        login_role="Giảng viên / CVHT",
    )
    assert not at.exception
    assert _banner_count(at) == expected


@pytest.mark.parametrize(("source", "expected"), [("synthetic", 1), ("uploaded", 0)])
def test_ai_advisor_tab_shows_synthetic_banner(monkeypatch, source, expected):
    at = render_ai_advisor(monkeypatch, _data(source), role="Giảng viên / CVHT")
    assert not at.exception
    assert _banner_count(at) == expected
