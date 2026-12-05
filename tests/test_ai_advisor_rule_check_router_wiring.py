"""Câu hỏi về ĐIỀU KIỆN HỌC VỤ ("có đủ điều kiện...", "có được đăng ký...") trong khung chat Tư vấn AI phải được
Router chặn và trả lời bằng `ai_router.build_academic_rule_check_reply` — LLM không được tự quyết định ALLOW/DENY:
không truy xuất RAG, không gọi LLM Gateway.

Chạy tab thật bằng AppTest với Gateway/RAG giả ghi lại lời gọi (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from dss.services import ai_router
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

RULE_CHECK_QUESTION = "Em có đủ điều kiện làm khóa luận không?"


@pytest.fixture(scope="module")
def chat():
    with advisor_session(answer="LLM quyết định: em ĐỦ điều kiện") as harness:
        rule_turn = harness.turn(RULE_CHECK_QUESTION)
        general_turn = harness.turn(GENERAL_QUESTION, rule_turn.at)
        yield rule_turn, general_turn


def test_rule_check_question_is_answered_by_router_without_calling_llm_gateway(chat):
    rule_turn, general_turn = chat
    reply = rule_turn.reply
    assert reply["route"] == ai_router.INTENT_ACADEMIC_RULE_CHECK
    assert reply["content"] == ai_router.build_academic_rule_check_reply(RULE_CHECK_QUESTION)
    assert "Cố vấn học tập" in reply["content"]
    assert "LLM quyết định" not in reply["content"]
    assert rule_turn.gateway_calls == []
    assert len(general_turn.gateway_calls) == 1, "Đối chứng: câu hỏi thường vẫn tới LLM Gateway giả"


def test_rule_check_reply_short_circuits_before_rag_and_llm_call(chat):
    rule_turn, general_turn = chat
    assert rule_turn.rag_calls == []
    assert [m["role"] for m in rule_turn.history] == ["user", "assistant"]
    assert any("Cố vấn học tập" in text for text in rule_turn.texts)
    assert len(general_turn.rag_calls) == 1
