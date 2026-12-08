"""Trang "Giải thích bài học" (dss/services/learning_explainer.py) phải khử thông tin cá nhân trong câu
sinh viên gõ trước khi gửi nhà cung cấp AI.

Lỗi cũ (sửa 07/12/2026): `generate_explanation` đưa nguyên văn câu hỏi vào `<user_query>`; câu trả lời của
sinh viên trong chế độ gợi mở (Socratic) cũng đi qua đường này. Sinh viên gõ email/SĐT/mã số/tên thì nhà
cung cấp AI nhận đủ. Chat Tư vấn AI và chat Hướng nghiệp đã khử từ trước bằng
`privacy_service.sanitize_conversation_turn_for_provider`.

Kiểm bằng hành vi: gọi hàm thật với bài giảng và kho nội dung giả (không nạp mô hình embedding), cổng
`LLMGateway.stream_generate` giả ghi lại prompt gửi đi; không gọi mạng.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dss.services import learning_explainer

EMAIL, PHONE = "sv.binh@truong.edu.vn", "0912345678"
PII_TEXT = f"Liên hệ em qua {EMAIL} hoặc số {PHONE}, mã SV2051012345, tên em là Trần Thị Bình"
RAW_PII = (EMAIL, PHONE, "2051012345", "Trần Thị Bình")
_CHUNK = {
    "content": "Hồi quy tuyến tính mô hình hoá quan hệ tuyến tính giữa biến đầu vào và biến mục tiêu.",
    "metadata": {"title": "Hồi quy tuyến tính", "course_id": "C1", "lesson_id": "L1"},
}


@pytest.fixture()
def sent_prompts(monkeypatch):
    """Bài giảng đã bật AI, kho nội dung trả một đoạn bài giảng, provider sẵn sàng; trả danh sách prompt gửi AI."""
    from dss.services import cms_lecture_repository, engine_gateway, llm_service
    from dss.services.llm_gateway import LLMGateway

    prompts: list[str] = []
    lesson = SimpleNamespace(ai_enabled=True, title="Hồi quy tuyến tính", explanation_notes=[], faq=[])

    def _fake_stream(self, prompt, **kwargs):
        prompts.append(prompt)
        return iter(["Hồi quy tuyến tính dự đoán biến mục tiêu từ biến đầu vào."])

    monkeypatch.setattr(engine_gateway, "enabled", lambda: False)
    monkeypatch.setattr(cms_lecture_repository, "get_lesson", lambda lesson_id: lesson)
    monkeypatch.setattr(cms_lecture_repository, "retrieve_lesson_content", lambda *a, **k: [dict(_CHUNK)])
    monkeypatch.setattr(
        llm_service,
        "resolve_auto_provider",
        lambda llm: {"provider_key": "groq", "model_name": "test-model", "api_key": "test-only"},
    )
    monkeypatch.setattr(LLMGateway, "stream_generate", _fake_stream)
    return prompts


def _user_query(prompt: str) -> str:
    return prompt.split("<user_query>", 1)[1]


def test_free_text_question_is_sanitized_before_it_reaches_the_provider(sent_prompts):
    result = learning_explainer.generate_explanation(
        object(),
        f"Giải thích hồi quy tuyến tính giúp em? {PII_TEXT}",
        "C1",
        "L1",
        "T1",
        explanation_level="Standard",
        user_id="sv_pseudonym",
    )

    assert result.has_cms_content is True
    [prompt] = sent_prompts
    assert [raw for raw in RAW_PII if raw in prompt] == []
    user_query = _user_query(prompt)
    assert "[EMAIL_ẨN_DANH]" in user_query and "[SĐT_ẨN_DANH]" in user_query
    assert "Giải thích hồi quy tuyến tính giúp em?" in user_query


def test_socratic_learner_answer_is_sanitized_before_it_reaches_the_provider(sent_prompts):
    session = learning_explainer.start_socratic_session("T1")
    learning_explainer.advance_socratic_session(
        object(),
        session,
        "answer",
        "C1",
        "L1",
        "Standard",
        learner_answer=f"Em nghĩ đó là đường thẳng khớp dữ liệu. {PII_TEXT}",
        user_id="sv_pseudonym",
    )

    [prompt] = sent_prompts
    assert [raw for raw in RAW_PII if raw in prompt] == []
    assert "Em nghĩ đó là đường thẳng khớp dữ liệu." in _user_query(prompt)
