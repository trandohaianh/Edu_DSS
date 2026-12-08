"""Mã số sinh viên dạng ngắn (vd. `SV001`) phải được che trước khi gửi nhà cung cấp AI.

Lỗi cũ (sửa 08/12/2026): `privacy_service._STUDENT_ID_REGEX` chỉ bắt mã có 5–10 chữ số liền, trong khi dữ liệu
mô phỏng của app sinh mã `SV{i:03d}` (`dss/core/data_helpers.py::generate_data`: SV001, SV002…) và tệp mẫu
`dữ liệu/*.csv` dùng `SV0001`. Câu "Em là SV001" đi nguyên văn tới AI. Tài liệu RAG (bài giảng, tài liệu
tải lên) đưa vào prompt cũng không qua bộ che mã số nào.

Cách sửa: mở rộng đúng hàm khử PII đã có (`sanitize_conversation_turn_for_provider`, qua `mask_student_ids`)
— che dạng chuẩn "SV/MSSV + chữ số" và danh sách mã SV có trong dữ liệu đang nạp (nếu nơi gọi có);
`prompt_security.build_secure_rag_prompt` che mã SV trong bối cảnh và tài liệu RAG (không che số trần ở
tài liệu để giữ số hiệu văn bản quy chế). Mã học phần, mã lớp, năm học, điểm số không bị che.

Kiểm bằng hành vi: gọi hàm thật; hai test đầu-cuối chạy tab Tư vấn AI thật (AppTest) và trang Giải thích bài
học thật với cổng gọi LLM giả ghi lại prompt gửi đi; không gọi mạng.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from dss.services import privacy_service, prompt_security
from dss.services.privacy_service import sanitize_conversation_turn_for_provider

MASK = "[MSSV_ẨN_DANH]"


# --------------------------------------------------------------------------- (1) mã SV bị che
@pytest.mark.parametrize(
    "text, raw",
    [
        ("Em là SV001, em nên ôn gì?", "SV001"),
        ("tài khoản của em là sv001", "sv001"),
        ("Mã sinh viên SV0001 trong tệp mẫu", "SV0001"),
        ("Bạn SV-012 cùng nhóm", "SV-012"),
        ("Mã SV_120 bị lỗi", "SV_120"),
        ("Em là SV 001 ạ", "SV 001"),
        ("MSSV: 4821 của em", "4821"),
        ("MSSV 123 của em", "123"),
        ("mã SV2051012345 dài", "SV2051012345"),
        ("mã SV2024001 dài", "SV2024001"),
        ("mã số 2051012345 dạng số", "2051012345"),
    ],
)
def test_student_id_forms_are_masked_in_free_text(text, raw):
    """Mọi dạng mã SV có trong dữ liệu/sinh dữ liệu của app bị che trong văn bản tự do gửi AI."""
    out = sanitize_conversation_turn_for_provider(text)
    assert raw not in out
    assert MASK in out


def test_ids_from_the_loaded_dataset_are_masked_even_without_a_standard_prefix():
    """Trường dùng mã không theo dạng SV+số (vd. B21DCCN123): che theo danh sách mã SV đang nạp."""
    out = sanitize_conversation_turn_for_provider(
        "Em là B21DCCN123, bạn b21dccn124 hỏi giúp", known_student_ids=["B21DCCN123", "B21DCCN124", None, ""]
    )
    assert "B21DCCN123" not in out and "b21dccn124" not in out
    assert out.count(MASK) == 2


# --------------------------------------------------------------------------- (2) không che nhầm
@pytest.mark.parametrize(
    "text",
    [
        "Môn INT3405 và CS101 học kỳ 1 năm học 2024-2025",
        "Lớp D21CQCN01, điểm giữa kỳ 8.5, điểm danh 90%",
        "Toàn lớp (180 SV): 12 rủi ro cao",
        "(SV: 6.20, TB lớp: 7.10)",
        "Có 120 SV đăng ký, SV năm 3 nên học gì",
        "SV 2024 tham gia hội thảo",
        "Tệp CSV001 và báo cáo TSV1234",
    ],
)
def test_course_codes_years_and_scores_are_not_masked(text):
    assert sanitize_conversation_turn_for_provider(text) == text


def test_short_or_numeric_known_ids_do_not_mask_scores_or_years():
    """Mã quá ngắn trong dữ liệu (vd. "7", "12") hoặc số ngắn không được che nhầm điểm/năm trong câu."""
    text = "Em được 7 điểm, lớp 12 bạn, năm 2024"
    assert privacy_service.mask_student_ids(text, known_student_ids=["7", "12", "2024"]) == text


def test_rag_documents_keep_regulation_numbers_but_lose_student_ids():
    """Tài liệu RAG: che mã SV, giữ số hiệu văn bản (số trần) và mã học phần."""
    prompt = prompt_security.build_secure_rag_prompt(
        system_instructions="Hệ thống",
        student_context="Đang học bài: Hồi quy (môn INT3405), bạn SV002 cùng nhóm",
        retrieved_chunks=[
            {
                "title": "Danh sách nhóm SV001",
                "content": "Theo Quyết định 123456/QĐ-ĐHBK, SV001 và B21DCCN123 làm bài INT3405.",
            }
        ],
        user_query="Em là sv003",
        known_student_ids=["B21DCCN123"],
    )
    for raw in ("SV001", "SV002", "sv003", "B21DCCN123"):
        assert raw not in prompt
    assert "123456/QĐ-ĐHBK" in prompt and "INT3405" in prompt


# --------------------------------------------------------------------------- (3) đầu-cuối
def test_advisor_chat_end_to_end_sends_no_student_id_to_the_llm():
    """Tab Tư vấn AI thật: câu hỏi, lịch sử và tài liệu RAG nhắc mã SV; prompt gửi Gateway không còn mã nào."""
    from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

    df = pd.DataFrame(
        [
            {"student_id": sid, "diem_giua_ky": g, "ty_le_diem_danh": 0.8, "diem_ky_nay": g, "diem_ky_sau": g}
            for sid, g in (("SV001", 8.0), ("B21DCCN123", 5.0), ("SV0002", 7.0))
        ]
    )
    history = [
        {"role": "user", "content": "Em là B21DCCN123, học cùng nhóm với SV001."},
        {"role": "assistant", "content": "Chào em.", "sources": [], "hallucinated": False},
    ]
    chunks = [{"id": "d1", "title": "Nhóm SV0002", "content": "SV001 và sv0002 làm bài INT3405.", "source": "kb"}]
    with advisor_session(df=df, student_id="B21DCCN123", initial_history=history, rag_chunks=chunks) as harness:
        turn = harness.turn(f"{GENERAL_QUESTION} Em là b21dccn123, bạn SV001 và SV 001 nói môn INT3405 khó.")
    prompt = turn.prompt
    for raw in ("SV001", "SV 001", "SV0002", "sv0002", "B21DCCN123", "b21dccn123"):
        assert raw not in prompt, raw
    assert MASK in prompt.split("<user_query>", 1)[1]
    assert "INT3405" in prompt


def test_lesson_explainer_end_to_end_sends_no_student_id_to_the_llm(monkeypatch):
    """Trang Giải thích bài học: câu hỏi và đoạn bài giảng có mã SV; prompt gửi Gateway không còn mã nào."""
    from dss.services import cms_lecture_repository, engine_gateway, learning_explainer, llm_service
    from dss.services.llm_gateway import LLMGateway

    prompts: list[str] = []
    lesson = SimpleNamespace(ai_enabled=True, title="Hồi quy tuyến tính", explanation_notes=[], faq=[])
    chunk = {
        "content": "Ví dụ: SV001 có điểm 8.5 ở môn INT3405.",
        "metadata": {"title": "Hồi quy tuyến tính", "course_id": "C1", "lesson_id": "L1"},
    }

    def _fake_stream(self, prompt, **kwargs):
        prompts.append(prompt)
        return iter(["Trả lời."])

    monkeypatch.setattr(engine_gateway, "enabled", lambda: False)
    monkeypatch.setattr(cms_lecture_repository, "get_lesson", lambda lesson_id: lesson)
    monkeypatch.setattr(cms_lecture_repository, "retrieve_lesson_content", lambda *a, **k: [dict(chunk)])
    monkeypatch.setattr(
        llm_service,
        "resolve_auto_provider",
        lambda llm: {"provider_key": "groq", "model_name": "test-model", "api_key": "test-only"},
    )
    monkeypatch.setattr(LLMGateway, "stream_generate", _fake_stream)

    learning_explainer.generate_explanation(
        object(), "Em là SV002, giải thích hồi quy giúp em?", "C1", "L1", "T1", "Standard", user_id="sv_pseudonym"
    )
    [prompt] = prompts
    assert "SV001" not in prompt and "SV002" not in prompt
    assert "8.5" in prompt and "INT3405" in prompt


def test_quick_question_and_career_evidence_paths_mask_short_ids():
    """Hộp "Hỏi nhanh AI" và bằng chứng hướng nghiệp dùng cùng hàm khử PII."""
    prompt = privacy_service.build_quick_question_prompt("cao", 6.0, "Môn của SV001", "Em là SV002 thì sao?")
    assert "SV001" not in prompt and "SV002" not in prompt
