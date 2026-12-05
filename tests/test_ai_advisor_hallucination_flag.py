"""NHÓM F mục 5: câu trả lời chat có trích dẫn không khớp tài liệu đã nạp (`citation_service.verify_citations`
phát hiện `hallucinated_citations`) trước đây CHỈ được nối thêm 1 câu cảnh báo vào nội dung, nhưng vẫn lưu vào
lịch sử chat như MỌI câu trả lời khác — không phân biệt được "đã xác minh" với "chưa xác minh" khi xem lại. Giờ
mỗi tin nhắn lưu kèm cờ `hallucinated` rõ ràng, và khi hiển thị lại lịch sử, tin nhắn có cờ này kèm cảnh báo.

Chạy tab thật bằng AppTest với Gateway/RAG giả (tests/fixtures/ai_advisor_app.py)."""

from __future__ import annotations

import pytest

from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

UNVERIFIED_WARNING = "Một số nguồn trong câu trả lời này chưa được xác minh khớp tài liệu."
RETRIEVED_DOC = {
    "id": "doc_001",
    "title": "Phương pháp ôn tập ngắt quãng",
    "content": "Ôn lại kiến thức theo các khoảng thời gian tăng dần.",
    "source": "vector_store",
}


@pytest.fixture(scope="module")
def chat():
    with advisor_session(rag_chunks=[RETRIEVED_DOC], answer="Theo [Nguồn: doc_999], em nên ôn lại Toán.") as harness:
        fabricated = harness.turn(GENERAL_QUESTION)
        harness.answer = "Theo [Nguồn: doc_001], em nên ôn theo khoảng thời gian tăng dần."
        grounded = harness.turn(GENERAL_QUESTION, fabricated.at)
        yield fabricated, grounded


def test_chat_history_entry_carries_hallucinated_flag(chat):
    fabricated, grounded = chat
    assert fabricated.reply["role"] == "assistant"
    assert fabricated.reply["hallucinated"] is True, "Trích dẫn doc_999 không có trong tài liệu đã nạp"
    assert "doc_999" in fabricated.reply["content"], "Câu trả lời vẫn được giữ (chỉ gắn cờ, không xoá)"
    assert grounded.reply["hallucinated"] is False, "Trích dẫn doc_001 khớp tài liệu đã nạp"


def test_chat_render_shows_warning_only_for_hallucinated_messages():
    """Hiển thị lại lịch sử: tin nhắn có `hallucinated=True` kèm cảnh báo, tin nhắn đã xác minh thì không."""
    history = [
        {"role": "user", "content": "Câu hỏi 1"},
        {"role": "assistant", "content": "Trả lời CHƯA xác minh", "sources": [], "hallucinated": True},
        {"role": "user", "content": "Câu hỏi 2"},
        {"role": "assistant", "content": "Trả lời đã xác minh", "sources": [], "hallucinated": False},
    ]
    with advisor_session(initial_history=history) as harness:
        at = harness.app()
    messages = {
        " ".join(str(m.value) for m in message.markdown): [str(c.value) for c in message.caption]
        for message in at.chat_message
    }
    assert any(UNVERIFIED_WARNING in c for c in messages["Trả lời CHƯA xác minh"])
    assert not any(UNVERIFIED_WARNING in c for c in messages["Trả lời đã xác minh"])
    assert not any(UNVERIFIED_WARNING in c for c in messages["Câu hỏi 1"])
