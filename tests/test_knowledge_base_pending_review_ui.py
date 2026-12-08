"""NHÓM F: tab "Quản lý tri thức" (Admin) phải có hàng đợi "Chờ duyệt" và mọi thao tác duyệt/từ chối
phải đi qua `document_approval_service` (kiểm tra thẩm quyền + nhật ký kiểm toán) — trước đây không
có UI nào để duyệt tài liệu (document_ingestion không có khái niệm trạng thái, mọi tài liệu tải lên
dùng được ngay). Nút "Nạp tài liệu mẫu nội bộ" chỉ được đưa tài liệu vào hàng đợi, không tự duyệt.

Dựng tab thật bằng AppTest với kho vector giả (chỉ có `list_documents` — UI mà tự ghi trạng thái vào
kho sẽ lỗi ngay) và dịch vụ duyệt giả ghi lại lời gọi.
"""

from __future__ import annotations

import pytest

from dss.config import strip_leading_decoration
from dss.services import cms_lecture_repository, document_approval_service, legacy_knowledge_seed, vector_store
from dss.services import document_governance as gov
from dss.services.rag_namespaces import NAMESPACE_STUDENT_LEARNING
from tests.fixtures.tab_apps_c import Spy, find_button, page_text, run_tab

_PENDING = {
    "document_id": "doc_pending_1",
    "title": "Đề cương Giải tích",
    "status": gov.STATUS_PENDING_REVIEW,
    "doc_type": "de_cuong",
    "course_id": "MATH1",
    "uploaded_by": "gv_a",
}
_APPROVED = {
    "document_id": "doc_ok_1",
    "title": "Quy chế đào tạo",
    "status": gov.STATUS_APPROVED,
    "doc_type": "quy_che",
    "course_id": "",
    "uploaded_by": "admin",
}


class _FakeLLM:
    def __init__(self):
        self.knowledge_base = {"documents": []}


class _ReadOnlyVectorStore:
    """Kho chỉ đọc: không có phương thức ghi nào để UI tự đổi trạng thái tài liệu."""

    def __init__(self, docs):
        self._docs = docs

    def list_documents(self):
        return [dict(d) for d in self._docs]


@pytest.fixture
def kb(monkeypatch):
    approve = Spy((True, "Đã duyệt tài liệu."))
    reject = Spy((True, "Đã từ chối tài liệu."))
    seed = Spy(19)

    def _get_store(namespace=NAMESPACE_STUDENT_LEARNING, **_kw):
        return _ReadOnlyVectorStore([_PENDING, _APPROVED] if namespace == NAMESPACE_STUDENT_LEARNING else [])

    monkeypatch.setattr(vector_store, "get_vector_store", _get_store)
    monkeypatch.setattr(cms_lecture_repository, "list_lessons", lambda *a, **k: [])
    monkeypatch.setattr(document_approval_service, "approve_document", approve)
    monkeypatch.setattr(document_approval_service, "reject_document", reject)
    monkeypatch.setattr(legacy_knowledge_seed, "seed_legacy_knowledge_base_documents", seed)
    llm = _FakeLLM()
    at = run_tab("dss.tabs.knowledge_base", "knowledge_base_tab", (llm,), login_role="Admin", login_username="admin")
    assert not at.exception
    return at, approve, reject, seed, llm


def test_knowledge_base_tab_shows_pending_review_queue(kb):
    at, *_ = kb
    text = page_text(at)
    assert "Chờ duyệt (1 tài liệu)" in text, "Hàng đợi phải đếm đúng tài liệu PENDING_REVIEW"
    labels = [e.label for e in at.expander]
    assert any("Đề cương Giải tích" in label and "doc_pending_1" in label for label in labels)
    assert not any("doc_ok_1" in label for label in labels), "Tài liệu đã duyệt không được nằm trong hàng đợi"
    # main.py cài bộ lọc bỏ emoji đầu nhãn cho toàn tiến trình (dss.config.install_display_text_filter): so nhãn
    # sau khi bỏ trang trí để test không phụ thuộc việc test khác đã chạy main.py trước hay chưa.
    assert strip_leading_decoration(find_button(at, key="kb_approve_doc_pending_1").label) == "Duyệt"
    assert strip_leading_decoration(find_button(at, key="kb_reject_doc_pending_1").label) == "Từ chối"
    assert not [b for b in at.button if b.key == "kb_approve_doc_ok_1"]


def test_knowledge_base_tab_calls_approval_service_not_direct_status_write(kb):
    """Duyệt/Từ chối phải gọi `document_approval_service` (có kiểm tra thẩm quyền + audit log) với đúng
    tài liệu, namespace và người thao tác — không tự ghi status="APPROVED" vào kho."""
    at, approve, reject, *_ = kb
    find_button(at, key="kb_approve_doc_pending_1").click().run()
    assert not at.exception
    assert len(approve.calls) == 1
    kwargs = approve.calls[0][1]
    assert kwargs["document_id"] == "doc_pending_1"
    assert kwargs["namespace"] == NAMESPACE_STUDENT_LEARNING
    assert kwargs["actor_username"] == "admin" and kwargs["actor_role"] == "Admin"

    at.text_input(key="kb_review_note_doc_pending_1").input("Sai học phần").run()
    find_button(at, key="kb_reject_doc_pending_1").click().run()
    assert not at.exception
    assert len(reject.calls) == 1
    assert reject.calls[0][1]["document_id"] == "doc_pending_1"
    assert reject.calls[0][1]["review_note"] == "Sai học phần"


def test_knowledge_base_tab_legacy_seed_button_never_auto_approves(kb):
    """FINAL REMEDIATION PASS Mục 4: nút "Nạp tài liệu mẫu (Chờ duyệt)" gọi đúng
    `legacy_knowledge_seed.seed_legacy_knowledge_base_documents` (luôn PENDING_REVIEW, xem
    test_legacy_knowledge_seed.py) và KHÔNG duyệt/từ chối tài liệu nào trong cùng thao tác — nạp xong
    tài liệu vẫn nằm ở hàng đợi Chờ duyệt, chờ Admin tự xem xét."""
    at, approve, reject, seed, llm = kb
    find_button(at, key="kb_seed_legacy_docs").click().run()
    assert not at.exception
    assert len(seed.calls) == 1 and seed.calls[0][0] == (llm,)
    assert approve.calls == [] and reject.calls == []
