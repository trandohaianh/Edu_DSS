"""NHÓM F: Tư vấn AI (ai_advisor.py) phải trích dẫn qua `rag_service.retrieve_unified_context` (kho tri thức thật,
đã duyệt, namespace `student_learning`) — KHÔNG còn gọi `rag_service.retrieve_documents` (đường cũ, chỉ đọc 19 tài
liệu viết cứng + runtime_documents, không bao giờ chạm tới vector_store thật). Khi kho không có tài liệu đã duyệt
phù hợp, khối "Bằng chứng & Nguồn tham khảo" phải nói thật "chưa có", không im lặng.

Chạy tab thật bằng AppTest với Gateway/RAG giả ghi lại lời gọi (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from dss.services import rag_service
from dss.services.rag_namespaces import NAMESPACE_STUDENT_LEARNING
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, STUDENT_ROLE, advisor_session

APPROVED_DOC = {
    "id": "doc_on_tap",
    "title": "Hướng dẫn ôn tập cuối kỳ",
    "content": "NOI_DUNG_TAI_LIEU_DA_DUYET: lập lịch ôn theo tuần.",
    "source": "vector_store",
}
NO_EVIDENCE_MESSAGE = "Chưa có tài liệu chính thức được duyệt cho chủ đề này (thông báo thử)."


@pytest.fixture(scope="module")
def chat_with_docs():
    legacy_calls = []
    with advisor_session(rag_chunks=[APPROVED_DOC]) as harness, pytest.MonkeyPatch.context() as mp:
        mp.setattr(rag_service, "retrieve_documents", lambda *a, **k: legacy_calls.append((a, k)) or [])
        yield harness.turn(GENERAL_QUESTION), legacy_calls


def test_chat_retrieves_through_unified_context_in_student_learning_namespace(chat_with_docs):
    turn, _ = chat_with_docs
    assert len(turn.rag_calls) == 1
    call = turn.rag_calls[0]
    assert call["kwargs"]["namespace"] == NAMESPACE_STUDENT_LEARNING
    assert call["kwargs"]["role"] == STUDENT_ROLE
    assert GENERAL_QUESTION in call["args"][1]
    # Tài liệu truy xuất được thật sự đi vào prompt gửi LLM.
    assert "NOI_DUNG_TAI_LIEU_DA_DUYET" in turn.prompt


def test_chat_never_calls_legacy_retrieve_documents(chat_with_docs):
    turn, legacy_calls = chat_with_docs
    assert turn.reply["role"] == "assistant"
    assert legacy_calls == [], "Đường RAG cũ (retrieve_documents) vẫn được gọi — 2 luồng RAG chưa hợp nhất"


def test_evidence_panel_shows_honest_message_when_no_approved_docs():
    with advisor_session(rag_chunks=[], rag_status="NO_RELEVANT_EVIDENCE", rag_message=NO_EVIDENCE_MESSAGE) as harness:
        turn = harness.turn(GENERAL_QUESTION)
    assert turn.at.session_state["_last_rag_retrieval_status"] == "NO_RELEVANT_EVIDENCE"
    warnings = [str(w.value) for w in turn.at.warning]
    assert any(NO_EVIDENCE_MESSAGE in w for w in warnings), warnings
    assert turn.reply["sources"] == []
