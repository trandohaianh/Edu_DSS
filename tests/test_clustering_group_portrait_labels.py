"""Mục "Chân dung các nhóm học tập" của tab Phân cụm (dss/tabs/clustering.py) phải gọi các chỉ số bằng
nhãn tiếng Việt (`data_helpers.feature_label`), không in tên cột kỹ thuật kiểu `diem_giua_ky`.

Lỗi cũ (sửa 06/12/2026): bảng trung bình và biểu đồ đã dùng nhãn tiếng Việt, nhưng phần mô tả từng cụm
("Điểm mạnh", "Điểm yếu", danh sách giá trị trung bình) vẫn in tên cột thô, kể cả cho Sinh viên.

Kiểm bằng hành vi: dựng `clustering_hybrid_tab` thật bằng AppTest với một kết quả phân cụm có sẵn trong
phiên (như sau khi Giảng viên đã chạy K-Means), rồi đọc chữ trong từng ô "Cụm …".
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from dss.core.data_helpers import feature_label
from tests.fixtures.tab_apps_c import run_tab

_FEATURES = ["diem_giua_ky", "ty_le_diem_danh", "so_gio_hoc_tuan"]


def _clustered_class() -> tuple[pd.DataFrame, np.ndarray]:
    """Lớp 9 sinh viên chia rõ 3 cụm: yếu / trung bình / khá."""
    df = pd.DataFrame(
        {
            "student_id": [f"SV{i:02d}" for i in range(1, 10)],
            "diem_giua_ky": [3.0, 3.5, 4.0, 6.0, 6.5, 7.0, 8.5, 9.0, 9.5],
            "ty_le_diem_danh": [0.50, 0.55, 0.60, 0.75, 0.80, 0.82, 0.92, 0.95, 0.98],
            "so_gio_hoc_tuan": [2.0, 3.0, 2.5, 8.0, 9.0, 8.5, 15.0, 16.0, 18.0],
            "cluster": [0, 0, 0, 1, 1, 1, 2, 2, 2],
        }
    )
    values = df[_FEATURES].to_numpy(dtype=float)
    return df, (values - values.mean(axis=0)) / values.std(axis=0)


def _render(role: str):
    df, x_processed = _clustered_class()
    session = {
        "cluster_results_df": df,
        "cluster_selected_cols": list(_FEATURES),
        "cluster_X_processed": x_processed,
        "cluster_k_optimal": 3,
        "cluster_features": list(_FEATURES),  # Giảng viên: ô chọn đặc trưng giữ đúng 3 cột đã phân cụm
    }
    at = run_tab(
        "dss.tabs.clustering",
        "clustering_hybrid_tab",
        args=(df.drop(columns=["cluster"]),),
        kwargs={"role": role, "current_student_id": "SV01"},
        login_role=role,
        login_student_id="SV01" if role == "Sinh viên" else None,
        session=session,
    )
    assert not at.exception, at.exception
    return at


def _portrait_texts(at) -> dict[str, str]:
    """Chữ trong từng ô mô tả cụm ("Cụm 0 (3 sinh viên)", ...)."""
    out = {}
    for expander in at.expander:
        if "sinh viên)" not in expander.label:
            continue
        parts = []
        for kind in ("markdown", "success", "warning", "info"):
            parts += [str(el.value) for el in getattr(expander, kind)]
        out[expander.label] = "\n".join(parts)
    return out


@pytest.mark.parametrize("role", ["Sinh viên", "Giảng viên / CVHT"], ids=["student", "lecturer"])
def test_group_portraits_use_vietnamese_feature_labels(role):
    portraits = _portrait_texts(_render(role))
    assert len(portraits) == 3, list(portraits)
    for label, text in portraits.items():
        leaked = [col for col in _FEATURES if col in text]
        assert leaked == [], f"{label} còn tên cột thô {leaked}:\n{text}"
        assert "features" not in text, text
        # Mỗi cụm liệt kê giá trị trung bình của đủ 3 chỉ số, bằng nhãn tiếng Việt.
        assert all(f"**{feature_label(col)}:**" in text for col in _FEATURES), text
    # Cụm yếu nhất có điểm yếu ở cả 3 chỉ số, gọi bằng nhãn tiếng Việt.
    weakest = next(text for label, text in portraits.items() if "Cụm 0" in label)
    assert "Điểm yếu:** Điểm giữa kỳ" in weakest, weakest
