"""Lịch sử hội thoại là VĂN BẢN TỰ DO do chính sinh viên gõ — sinh viên có thể tự gõ email/SĐT bất kỳ lúc nào.
Khi tab Tư vấn AI ghép lịch sử gần đây vào bối cảnh gửi LLM, MỖI lượt phải qua
`privacy_service.sanitize_conversation_turn_for_provider` TRƯỚC khi ghép — prompt gửi đi không được chứa PII thô.

Chạy tab thật bằng AppTest, LLM Gateway giả ghi lại prompt (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

EMAIL = "sv.test@example.com"
PHONE = "0912345678"
EARLIER_TURNS = [
    {"role": "user", "content": f"Em là sinh viên năm 2, liên hệ em qua {EMAIL} hoặc số {PHONE} nhé."},
    {"role": "assistant", "content": "Chào em, mình đã ghi nhận câu hỏi.", "sources": [], "hallucinated": False},
]


@pytest.fixture(scope="module")
def turn():
    with advisor_session(initial_history=EARLIER_TURNS) as harness:
        yield harness.turn(GENERAL_QUESTION)


def test_prompt_sent_to_llm_has_no_raw_pii_from_history(turn):
    prompt = turn.prompt
    assert EMAIL not in prompt
    assert PHONE not in prompt
    # Lịch sử VẪN được đưa vào (đã khử PII) — không phải bỏ hẳn lịch sử để né kiểm tra.
    assert "[EMAIL_ẨN_DANH]" in prompt
    assert "[SĐT_ẨN_DANH]" in prompt


def test_sanitized_history_is_part_of_the_student_context_block(turn):
    """Lịch sử đã khử PII nằm trong khối bối cảnh sinh viên (trước câu hỏi hiện tại), câu hỏi hiện tại không bị
    lặp lại trong phần lịch sử."""
    prompt = turn.prompt
    context = prompt.split("<student_context>", 1)[1].split("</student_context>", 1)[0]
    history_part = context.split("Lịch sử hội thoại gần đây:", 1)[1]
    assert "[EMAIL_ẨN_DANH]" in history_part and "[SĐT_ẨN_DANH]" in history_part
    assert "Chào em, mình đã ghi nhận câu hỏi." in history_part
    assert GENERAL_QUESTION not in history_part
    assert GENERAL_QUESTION in prompt.split("<user_query>", 1)[1]


# Câu hỏi đang gõ cũng là văn bản tự do (sửa 06/12/2026): trước đây chỉ lịch sử được khử PII, còn câu hỏi hiện tại
# đi nguyên văn vào <user_query> gửi nhà cung cấp AI.
QUESTION_WITH_PII = (
    f"{GENERAL_QUESTION} Liên hệ em qua {EMAIL} hoặc số {PHONE}, mã SV2051012345, tên em là Trần Thị Bình"
)


@pytest.fixture(scope="module")
def pii_question_turn():
    with advisor_session() as harness:
        yield harness.turn(QUESTION_WITH_PII)


def test_current_question_is_sanitized_before_it_reaches_the_llm(pii_question_turn):
    prompt = pii_question_turn.prompt
    for raw in (EMAIL, PHONE, "2051012345", "Trần Thị Bình"):
        assert raw not in prompt
    user_query = prompt.split("<user_query>", 1)[1]
    assert "[EMAIL_ẨN_DANH]" in user_query and "[SĐT_ẨN_DANH]" in user_query
    assert GENERAL_QUESTION in user_query


def test_chat_history_on_screen_keeps_the_question_as_typed(pii_question_turn):
    """Chỉ bản gửi đi bị khử; lịch sử trên màn hình giữ đúng câu sinh viên đã gõ."""
    user_turns = [m["content"] for m in pii_question_turn.history if m["role"] == "user"]
    assert user_turns == [QUESTION_WITH_PII]
