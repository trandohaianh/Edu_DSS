"""Câu hỏi TÍNH GPA trong khung chat Tư vấn AI phải được Router thuần (`ai_router.classify`) nhận ra và trả lời
NGAY bằng Calculator (`ai_router.build_gpa_calculation_reply`) — TRƯỚC khi tốn một lượt truy xuất RAG hay gọi
LLM Gateway. LLM không được tự tính con số này.

Chạy tab thật (`ai_advisor_tab`) bằng AppTest với LLM Gateway và truy xuất RAG giả có ghi lại lời gọi
(tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from dss.services import ai_router
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

# 4 số theo thứ tự: GPA hiện tại, tín chỉ đã học, GPA mục tiêu, tín chỉ còn lại -> cần (7.5*40 - 6*20)/20 = 9.00.
GPA_QUESTION = "GPA của em là 6.0, đã học 20 tín chỉ, muốn đạt 7.5 với 20 tín chỉ còn lại thì cần bao nhiêu?"


@pytest.fixture(scope="module")
def chat():
    with advisor_session(answer="LLM tự đoán: em cần khoảng 8.0") as harness:
        gpa_turn = harness.turn(GPA_QUESTION)
        # Đối chứng trên CÙNG phiên: câu hỏi thường vẫn đi tới Gateway giả -> chứng tỏ Gateway giả có hiệu lực.
        general_turn = harness.turn(GENERAL_QUESTION, gpa_turn.at)
        yield gpa_turn, general_turn


def test_gpa_question_is_answered_by_calculator_without_calling_llm_gateway(chat):
    gpa_turn, general_turn = chat
    reply = gpa_turn.reply
    assert reply["role"] == "assistant"
    assert reply["route"] == ai_router.INTENT_GPA_CALCULATION
    assert "9.00" in reply["content"]
    assert "công thức xác định" in reply["content"]
    assert "8.0" not in reply["content"], "Câu trả lời không được lấy từ LLM"
    assert gpa_turn.gateway_calls == [], "Router phải trả lời TRƯỚC, không được gọi LLM Gateway"

    assert len(general_turn.gateway_calls) == 1
    assert general_turn.gateway_calls[0]["request_type"] == "advisor_chat"


def test_gpa_reply_short_circuits_before_rag_and_llm_call(chat):
    """Khi Router đã có câu trả lời xác định, tab dừng lượt đó ngay (chạy lại để hiển thị) — không rơi tiếp xuống
    truy xuất RAG/LLM Gateway, và lịch sử chỉ có đúng 1 câu trả lời cho câu hỏi đó."""
    gpa_turn, general_turn = chat
    assert gpa_turn.rag_calls == []
    assert gpa_turn.gateway_calls == []
    assert [m["role"] for m in gpa_turn.history] == ["user", "assistant"]
    assert gpa_turn.history[0]["content"] == GPA_QUESTION
    assert any("9.00" in text for text in gpa_turn.texts), "Câu trả lời của Calculator phải hiện trong khung chat"

    assert len(general_turn.rag_calls) == 1, "Đối chứng: câu hỏi thường vẫn truy xuất RAG"
