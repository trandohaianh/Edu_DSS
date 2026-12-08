"""Student Product Acceptance audit (2026-09) — FUNC-ML-002: the "Dự đoán —
Từ file" prediction sub-tab has no file uploader at all (it shows the
prediction for a row already in the loaded dataset); worse, for Sinh viên it
pointed to 2 tabs ("Huấn luyện mô hình", "Kho dữ liệu") that do not exist for
that role at all (main.py sets tab_train_ml=None for Sinh viên, and Sinh
viên has no "Kho dữ liệu" sidebar entry), leaving the student with an
unfollowable instruction whenever no target/model was configured yet.

Kiểm bằng hành vi: chạy dss/main.py thật (AppTest, đăng nhập giả) để đọc nhãn tab con,
và dựng từng hàm của ml_hub để đọc đúng thông báo người dùng nhìn thấy."""

from __future__ import annotations

import pytest

from tests.fixtures.ml_hub_app import class_frame, page_texts, run_main_on_ml_tab, run_ml_hub

_UNREACHABLE_FOR_STUDENT = ("Huấn luyện mô hình", "Kho dữ liệu")


def _mentions(texts, phrases):
    return [t for t in texts if any(p in t for p in phrases)]


@pytest.mark.parametrize(
    ("role", "expected_tabs"),
    [
        ("Sinh viên", ["Dự đoán — Nhập tay", "Dự đoán — Dữ liệu đã có"]),
        ("Giảng viên / CVHT", ["Dự đoán — Nhập tay", "Dự đoán — Dữ liệu đã có", "Dự đoán — Hàng loạt"]),
    ],
    ids=["student", "lecturer"],
)
def test_main_py_no_longer_uses_misleading_tu_file_label(monkeypatch, tmp_path, role, expected_tabs):
    at = run_main_on_ml_tab(monkeypatch, tmp_path, role)
    labels = [tab.label for tab in at.tabs]
    assert [label for label in labels if label.startswith("Dự đoán —")] == expected_tabs
    assert not [label for label in labels if "Từ file" in label], labels


def test_lecturer_hints_name_the_real_prediction_tabs(monkeypatch, tmp_path):
    """Chú thích đầu trang và thẻ cấu hình huấn luyện của Giảng viên phải gọi đúng tên 3 tab con
    dự đoán đang hiển thị, không còn tên cũ "Từ file" (tab đó không tải tệp lên)."""
    at = run_main_on_ml_tab(monkeypatch, tmp_path, "Giảng viên / CVHT")
    texts = page_texts(at)
    assert not [t for t in texts if "Từ file" in t]
    caption = [t for t in at.caption.values if "**Dự đoán**" in t]
    assert caption, "Thiếu chú thích giới thiệu khu Dự đoán"
    assert all(name in caption[0] for name in ("Nhập tay", "Dữ liệu đã có", "Hàng loạt")), caption[0]


def test_file_prediction_tab_role_branches_target_missing_message_for_student(monkeypatch):
    """Nhánh Sinh viên (chưa có mục tiêu dự đoán) không được nhắc tới 2 tab Sinh viên không vào được;
    nhánh Giảng viên thì vẫn chỉ đường tới đúng 2 tab đó."""
    student = run_ml_hub(monkeypatch, "file_prediction_tab", df=class_frame(), role="Sinh viên")
    assert any("chờ Giảng viên" in t for t in student.warning.values), "Sinh viên phải được báo chờ Giảng viên"
    assert _mentions(page_texts(student), _UNREACHABLE_FOR_STUDENT) == []

    lecturer = run_ml_hub(monkeypatch, "file_prediction_tab", df=class_frame(), role="Giảng viên / CVHT")
    lecturer_texts = page_texts(lecturer)
    assert _mentions(lecturer_texts, ("Huấn luyện mô hình",)) and _mentions(lecturer_texts, ("Kho dữ liệu",))


def test_file_prediction_tab_header_no_longer_implies_file_upload(monkeypatch):
    at = run_ml_hub(monkeypatch, "file_prediction_tab", df=class_frame(), role="Sinh viên")
    assert any("Dự đoán — Dữ liệu đã có" in t for t in at.markdown.values)
    assert not [t for t in page_texts(at) if "Từ file" in t]


def test_personal_prediction_student_form_no_target_message_is_role_aware(monkeypatch):
    """Cùng lớp lỗi ở form nhập tay (_personal_prediction_student_form) —
    thông báo 'chưa có Target' trước đây cũng chỉ Sinh viên tới tab không
    tồn tại."""
    student = run_ml_hub(monkeypatch, "_personal_prediction_student_form", df=class_frame(), role="Sinh viên")
    assert any("chờ Giảng viên" in t for t in student.info.values)
    assert _mentions(page_texts(student), _UNREACHABLE_FOR_STUDENT) == []

    lecturer = run_ml_hub(monkeypatch, "_personal_prediction_student_form", df=class_frame(), role="Giảng viên / CVHT")
    assert _mentions(lecturer.info.values, ("Huấn luyện mô hình",))
