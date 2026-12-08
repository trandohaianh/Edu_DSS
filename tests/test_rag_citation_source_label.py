"""E-4: Kho 19 tài liệu viết cứng (_init_enhanced_knowledge_base) được trình bày
làm "nguồn" trong câu trả lời RAG mà không phân biệt với tài liệu do trường tải
lên/kiểm duyệt — người đọc dễ hiểu nhầm đây là tài liệu đã được thẩm định.

Test cuối chạy tab Tư vấn AI thật bằng AppTest (tests/fixtures/ai_advisor_app.py) với truy xuất RAG giả."""

from __future__ import annotations

import html

from dss.services.rag_service import format_document_citation
from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session


def test_unverified_internal_kb_doc_labeled_not_reviewed():
    doc = {
        "title": "Kỹ năng quản lý thời gian",
        "source": "knowledge_base",
        "status": "DRAFT",
        "source_verified": False,
    }
    citation = format_document_citation(doc)
    assert "CHƯA kiểm duyệt" in citation
    assert "Kỹ năng quản lý thời gian" in citation


def test_verified_internal_kb_doc_labeled_reviewed():
    doc = {"title": "Phương pháp SQ3R", "source": "knowledge_base", "status": "APPROVED", "source_verified": True}
    citation = format_document_citation(doc)
    assert "đã kiểm duyệt" in citation
    assert "CHƯA" not in citation


def test_non_knowledge_base_doc_uses_plain_title():
    doc = {"title": "Ghi chú bài giảng tuần 3", "source": "runtime_upload"}
    assert format_document_citation(doc) == "Ghi chú bài giảng tuần 3"


def test_ai_advisor_chat_sources_use_format_document_citation():
    """Nguồn của câu trả lời chat (lưu trong lịch sử, hiện trong "Nguồn tham khảo" và khối "Bằng chứng") phải là
    nhãn đầy đủ của format_document_citation — có ghi "CHƯA kiểm duyệt" — không phải tiêu đề trần trụi."""
    doc = {
        "id": "doc_kb_1",
        "title": "Kỹ năng quản lý thời gian",
        "source": "knowledge_base",
        "status": "DRAFT",
        "source_verified": False,
        "content": "Chia nhỏ công việc theo khung giờ.",
    }
    expected = format_document_citation(doc)
    assert "CHƯA kiểm duyệt" in expected

    with advisor_session(rag_chunks=[doc]) as harness:
        turn = harness.turn(GENERAL_QUESTION)

    assert turn.reply["sources"] == [expected]
    assert f"• {expected}" in [str(c.value) for c in turn.at.caption]
    evidence_panel = [str(m.value) for m in turn.at.markdown if "📄" in str(m.value)]
    assert len(evidence_panel) == 1 and html.escape(expected) in evidence_panel[0], evidence_panel
