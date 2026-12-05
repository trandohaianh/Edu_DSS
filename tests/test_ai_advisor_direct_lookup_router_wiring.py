"""Câu hỏi TRA CỨU DỮ LIỆU TRỰC TIẾP ("điểm hiện tại của em", "điểm danh của em") trong khung chat Tư vấn AI phải
được trả lời thẳng từ dữ liệu bằng `ai_router.build_direct_data_lookup_reply` — không qua LLM — và CHỈ từ dòng
dữ liệu của chính sinh viên đang đăng nhập (an toàn chéo sinh viên), dù câu hỏi có nhắc mã sinh viên khác.

Chạy tab thật bằng AppTest (tests/fixtures/ai_advisor_app.py): sinh viên đăng nhập SV1 nằm GIỮA bảng, SV2/SV3 có
giá trị khác hẳn, nên lấy nhầm dòng nào cũng lộ ra."""

from __future__ import annotations

import pytest

from dss.services import ai_router
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

SCORE_QUESTION = "Điểm hiện tại của em là bao nhiêu?"
ATTENDANCE_QUESTION = "Tỷ lệ điểm danh của em thế nào? Em hỏi giúp cả bạn SV2 nữa."


@pytest.fixture(scope="module")
def chat():
    with advisor_session(answer="LLM tự đoán số liệu") as harness:
        score_turn = harness.turn(SCORE_QUESTION)
        attendance_turn = harness.turn(ATTENDANCE_QUESTION, score_turn.at)
        general_turn = harness.turn(GENERAL_QUESTION, attendance_turn.at)
        yield score_turn, attendance_turn, general_turn


def test_direct_lookup_is_answered_from_data_without_calling_llm_gateway(chat):
    score_turn, attendance_turn, general_turn = chat
    for turn in (score_turn, attendance_turn):
        assert turn.reply["role"] == "assistant"
        assert turn.reply["route"] == ai_router.INTENT_DIRECT_DATA_LOOKUP
        assert "không qua AI suy luận" in turn.reply["content"]
        assert turn.gateway_calls == []
    # Đối chứng: câu hỏi thường vẫn tới LLM Gateway giả.
    assert len(general_turn.gateway_calls) == 1


def test_direct_lookup_uses_only_the_current_authenticated_students_own_row(chat):
    """SV1: diem_ky_nay 6.0, điểm danh 90%. SV2: 8.0 / 50%. SV3: 7.0 / 70%. Không có tham số mã sinh viên nào lấy từ
    nội dung câu hỏi — nhắc "SV2" trong câu hỏi cũng không đổi được dòng dữ liệu."""
    score_turn, attendance_turn, _ = chat
    assert "**6.00**" in score_turn.reply["content"]
    for other in ("8.00", "7.00", "9.50"):  # SV2, SV3, và target diem_ky_sau của SV1
        assert other not in score_turn.reply["content"]

    assert "**90.0%**" in attendance_turn.reply["content"]
    for other in ("50.0%", "70.0%"):
        assert other not in attendance_turn.reply["content"]


def test_direct_lookup_short_circuits_before_rag_and_llm_call(chat):
    score_turn, attendance_turn, _ = chat
    assert score_turn.rag_calls == [] and attendance_turn.rag_calls == []
    assert [m["role"] for m in attendance_turn.history] == ["user", "assistant", "user", "assistant"]
    assert any("**6.00**" in text for text in score_turn.texts)
