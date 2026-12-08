"""Câu hỏi về QUY CHẾ ĐANG ÁP DỤNG trong khung chat Tư vấn AI phải được Router chặn và trả lời bằng
`ai_router.build_regulation_lookup_reply` (câu trả lời xác định, trung thực khi chưa tra cứu được) — LLM không có
cơ hội tự đoán quy chế: không truy xuất RAG, không gọi LLM Gateway.

Chạy tab thật bằng AppTest với Gateway/RAG giả ghi lại lời gọi (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from dss.services import ai_router
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

REGULATION_QUESTION = "Quy chế nào đang áp dụng cho em?"


@pytest.fixture(scope="module")
def chat():
    with advisor_session(answer="LLM đoán: em áp dụng quy chế 2021") as harness:
        regulation_turn = harness.turn(REGULATION_QUESTION)
        general_turn = harness.turn(GENERAL_QUESTION, regulation_turn.at)
        yield regulation_turn, general_turn


def test_regulation_question_is_answered_by_router_without_calling_llm_gateway(chat):
    regulation_turn, general_turn = chat
    reply = regulation_turn.reply
    assert reply["route"] == ai_router.INTENT_REGULATION_LOOKUP
    assert reply["content"] == ai_router.build_regulation_lookup_reply(REGULATION_QUESTION)
    assert "Phòng Đào tạo" in reply["content"]
    assert "2021" not in reply["content"]
    assert regulation_turn.gateway_calls == []
    assert len(general_turn.gateway_calls) == 1, "Đối chứng: câu hỏi thường vẫn tới LLM Gateway giả"


def test_regulation_reply_short_circuits_before_rag_and_llm_call(chat):
    regulation_turn, general_turn = chat
    assert regulation_turn.rag_calls == []
    assert [m["role"] for m in regulation_turn.history] == ["user", "assistant"]
    assert any("Phòng Đào tạo" in text for text in regulation_turn.texts)
    assert len(general_turn.rag_calls) == 1
