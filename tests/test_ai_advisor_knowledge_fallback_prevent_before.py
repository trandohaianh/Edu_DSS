"""Knowledge Fallback phải CHẶN TRƯỚC (prevent-before), không chỉ KIỂM SAU (verify-after): với câu hỏi RAG_QA (hỏi
nội dung một tài liệu) mà truy xuất KHÔNG có tài liệu đã duyệt nào, tab Tư vấn AI không được gọi LLM rồi mới gắn
cờ "bịa" — phải trả lời ngay "chưa tìm thấy tài liệu" và dừng. Việc chặn chỉ xảy ra SAU khi đã thử truy xuất
(phải biết kết quả rỗng), và chỉ áp dụng cho RAG_QA (hội thoại chung vẫn được trả lời).

Chạy tab thật bằng AppTest với Gateway/RAG giả ghi lại lời gọi (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from dss.services import ai_router
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

RAG_QA_QUESTION = "Tóm tắt tài liệu về phương pháp học nhóm giúp em"
APPROVED_DOC = {
    "id": "doc_hoc_nhom",
    "title": "Phương pháp học nhóm hiệu quả",
    "content": "Chia vai trò rõ ràng, họp ngắn mỗi tuần.",
    "source": "vector_store",
}


@pytest.fixture(scope="module")
def chat():
    with advisor_session(rag_chunks=[], rag_status="NO_RELEVANT_EVIDENCE", answer="LLM tự bịa nội dung") as harness:
        empty_rag_qa = harness.turn(RAG_QA_QUESTION)
        # Đối chứng 1: hội thoại chung (ADVISOR_CHAT) với truy xuất rỗng vẫn được hỏi LLM.
        empty_general = harness.turn(GENERAL_QUESTION, empty_rag_qa.at)
        # Đối chứng 2: cùng câu hỏi RAG_QA nhưng truy xuất CÓ tài liệu -> được hỏi LLM.
        harness.rag_chunks = [APPROVED_DOC]
        harness.rag_status = "OK"
        found_rag_qa = harness.turn(RAG_QA_QUESTION, empty_general.at)
        yield empty_rag_qa, empty_general, found_rag_qa


def test_rag_qa_with_empty_retrieval_never_reaches_llm_gateway(chat):
    empty_rag_qa, empty_general, found_rag_qa = chat
    assert empty_rag_qa.reply["route"] == ai_router.INTENT_RAG_QA
    assert empty_rag_qa.gateway_calls == [], "Truy xuất rỗng cho RAG_QA: KHÔNG được gọi LLM"
    assert "LLM tự bịa" not in empty_rag_qa.reply["content"]

    assert len(empty_general.gateway_calls) == 1, "Chỉ RAG_QA bị chặn; hội thoại chung vẫn được trả lời"
    assert len(found_rag_qa.gateway_calls) == 1, "Có tài liệu thì RAG_QA được hỏi LLM bình thường"


def test_prevent_before_reply_is_honest_and_shown_without_calling_llm(chat):
    empty_rag_qa, _, _ = chat
    reply = empty_rag_qa.reply
    assert reply["role"] == "assistant"
    assert "chưa tìm thấy tài liệu đã được duyệt" in reply["content"]
    assert "KHÔNG để AI tự suy đoán" in reply["content"]
    assert reply["sources"] == [] and reply["hallucinated"] is False
    assert [m["role"] for m in empty_rag_qa.history] == ["user", "assistant"]
    assert any("chưa tìm thấy tài liệu đã được duyệt" in text for text in empty_rag_qa.texts)


def test_prevent_before_check_happens_after_retrieval_not_before(chat):
    """Chặn phải xảy ra SAU khi đã thử truy xuất — có truy xuất đúng 1 lần cho chính câu hỏi đó."""
    empty_rag_qa, _, found_rag_qa = chat
    assert len(empty_rag_qa.rag_calls) == 1
    query = empty_rag_qa.rag_calls[0]["args"][1]
    assert RAG_QA_QUESTION in query
    assert len(found_rag_qa.rag_calls) == 1
