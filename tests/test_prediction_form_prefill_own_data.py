"""E-6: form dự đoán (Nhập tay) trước đây LUÔN điền sẵn ô số bằng trung bình
lớp (df[col].mean()), kể cả cho sinh viên đã đăng nhập — nếu họ bấm gửi mà
không sửa gì, sẽ vô tình nhận "dự đoán" cho một sinh viên TRUNG BÌNH, không
phải của chính họ. Với sinh viên có dòng dữ liệu của chính mình trong dataset,
phải điền sẵn bằng dữ liệu CỦA HỌ, không phải trung bình lớp.

Kiểm bằng hành vi: dựng phiếu thật (AppTest) rồi đọc giá trị điền sẵn và gợi ý của từng ô số."""

from __future__ import annotations

import pytest

from tests.fixtures.ml_hub_app import FEATURES, class_frame, resolved_model, run_ml_hub


def _render_form(monkeypatch, *, role, student_id):
    df = class_frame()
    at = run_ml_hub(
        monkeypatch,
        "_personal_prediction_student_form",
        df=df,
        role=role,
        train_config={"target_col": "diem_ky_sau", "selected_features": list(FEATURES)},
        resolved=resolved_model(df, "reg"),
        session={"current_student_id": student_id},
    )
    inputs = {col: at.number_input(key=f"pers_predict_num_{col}") for col in FEATURES}
    return df, inputs


def test_student_form_prefers_own_student_data_over_class_mean(monkeypatch):
    df, inputs = _render_form(monkeypatch, role="Sinh viên", student_id="SV2")
    own_row = df.set_index("student_id").loc["SV2"]
    for col, widget in inputs.items():
        assert widget.value == pytest.approx(own_row[col]), (
            f"Ô `{col}` chưa điền sẵn bằng dữ liệu của chính sinh viên đã đăng nhập."
        )
        assert widget.value != pytest.approx(df[col].mean())
        assert "dữ liệu của bạn" in widget.help and "trung bình lớp" not in widget.help


@pytest.mark.parametrize("student_id", ["SV999", None], ids=["id-not-in-dataset", "no-student-id"])
def test_student_form_discloses_when_using_class_average_fallback(monkeypatch, student_id):
    df, inputs = _render_form(monkeypatch, role="Sinh viên", student_id=student_id)
    for col, widget in inputs.items():
        assert widget.value == pytest.approx(df[col].mean())
        assert "CHƯA có dữ liệu của bạn" in widget.help, (
            "Form dự đoán không ghi rõ cho sinh viên biết khi đang dùng giá trị "
            "trung bình lớp (chưa tìm được dữ liệu của chính họ)."
        )
