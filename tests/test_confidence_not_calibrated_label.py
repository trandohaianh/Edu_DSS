"""P-7: predict_proba() là xác suất mô hình tự ước lượng, CHƯA HIỆU CHUẨN (chưa
qua CalibratedClassifierCV/Brier score) — trước đây gọi thẳng là "độ tin cậy"
(≥0.8 "cao", ≥0.6 "trung bình"), khiến người dùng hiểu nhầm đây là xác suất đã
kiểm định.

Kiểm bằng hành vi: dựng phiếu dự đoán thật (AppTest), gửi phiếu với một mô hình
phân loại có predict_proba, đọc đúng phần kết luận người dùng nhìn thấy."""

from __future__ import annotations

from tests.fixtures.ml_hub_app import FEATURES, class_frame, page_texts, resolved_model, run_ml_hub


def test_personal_prediction_does_not_call_predict_proba_confidence_without_caveat(monkeypatch):
    df = class_frame()
    at = run_ml_hub(
        monkeypatch,
        "_personal_prediction_student_form",
        df=df,
        role="Sinh viên",
        train_config={"target_col": "xep_loai", "selected_features": list(FEATURES)},
        resolved=resolved_model(df, "clf"),
        session={"current_student_id": "SV5"},
    )
    submit = next(button for button in at.button if "Gửi" in str(button.label))
    submit.click().run()
    assert not at.exception, at.exception

    conclusions = [str(s.value) for s in at.success if "Kết luận" in str(s.value)]
    assert len(conclusions) == 1, [str(s.value) for s in at.success]
    assert "xác suất theo mô hình" in conclusions[0]
    texts = page_texts(at)
    assert any("CHƯA HIỆU CHUẨN" in t or "chưa hiệu chuẩn" in t for t in texts), (
        "Phần kết luận phải ghi rõ đây là xác suất mô hình CHƯA HIỆU CHUẨN."
    )
    assert not [t for t in texts if "độ tin cậy" in t.lower()], (
        "Phiếu dự đoán vẫn gọi predict_proba() là \"độ tin cậy\"."
    )
