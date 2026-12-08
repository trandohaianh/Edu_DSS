"""Khung chat Hướng nghiệp (dss/tabs/advisory.py) phải dùng được AI thật của app.

Lỗi cũ (sửa 06/12/2026): tab lấy đối tượng AI bằng `from dss.core.init_app import get_llm_integration`,
một hàm không tồn tại; lỗi import bị nuốt nên chat LUÔN trả lời offline, và nhánh AI (hạn mức, bộ lọc
đầu ra) không bao giờ chạy trong app thật. Nay `dss/main.py` truyền đúng đối tượng AI của app
(`init_trainers_and_warehouse()`) xuống `student_advisory_tab` -> khung chat.

Kiểm bằng hành vi:
1. chạy `dss/main.py` thật (AppTest, đăng nhập giả), mở "Tư vấn — Định hướng": tab nhận đúng đối tượng AI;
2. dựng khung chat thật: có provider thì câu hỏi gửi đi đã khử PII (thứ tự hạn mức -> gọi AI -> bộ lọc ở
   tests/test_security_step7.py); không có provider hoặc không có đối tượng AI thì trả lời offline theo dữ
   liệu, không chạm hạn mức.
"""

from __future__ import annotations

import pandas as pd
import pytest

from tests.fixtures.main_app_d import AI_TAB, STUDENT, run_main
from tests.fixtures.tab_apps_c import run_tab

_CAREER_SUB_TAB = "🧭 Tư vấn — Định hướng"


def test_main_passes_the_app_llm_integration_to_the_career_tab(monkeypatch, tmp_path):
    app_llm = object()
    df = pd.DataFrame({"student_id": ["SV1", "SV2"], "diem_giua_ky": [6.0, 7.0]})
    at, calls = run_main(
        monkeypatch,
        tmp_path,
        role=STUDENT,
        username="sv1",
        student_id="SV1",
        df=df,
        nav=AI_TAB,
        llm_integration=app_llm,
    )
    assert not at.exception, at.exception
    at.radio(key="llm_nav_radio").set_value(_CAREER_SUB_TAB).run()
    assert not at.exception, at.exception

    advisory_calls = calls.get("student_advisory_tab", [])
    assert advisory_calls, "Chưa mở trang Hướng nghiệp"
    assert all(kwargs.get("llm_integration") is app_llm for _args, kwargs in advisory_calls)


class _Recorder:
    """Ghi lại mọi lần chạm hạn mức / gọi AI; trả lời giả `answer`, không gọi mạng."""

    def __init__(self, answer: str = "Bạn nên học SQL trước."):
        self.events: list[str] = []
        self.prompts: list[str] = []
        recorder = self

        class _LLM:
            def call_ai_provider(self, prompt, provider=None, **kwargs):
                recorder.events.append("call")
                recorder.prompts.append(prompt)
                return iter([answer])

        class _Gateway:
            def __init__(self, llm):
                pass

            def check_quota_and_rate_limit(self, user_id, role, prompt=""):
                recorder.events.append("quota")

        self.llm = _LLM()
        self.gateway = _Gateway


def _career_chat(monkeypatch, *, llm_integration, provider, real_gates=False, answer=None):
    """Dựng khung chat thật. `real_gates=True`: dùng cổng hạn mức (LLMGateway) và sổ token THẬT."""
    from dss.services import llm_gateway, llm_service, token_tracker
    from dss.services.career_knowledge_base import list_roles
    from dss.services.career_profile import StudentCareerProfile
    from dss.services.career_scoring import rank_careers

    recorder = _Recorder(answer) if answer else _Recorder()
    lookups: list = []
    monkeypatch.setattr(llm_service, "resolve_auto_provider", lambda llm: lookups.append(llm) or provider)
    if not real_gates:
        monkeypatch.setattr(llm_gateway, "LLMGateway", recorder.gateway)
        monkeypatch.setattr(token_tracker, "record_usage", lambda **kwargs: None)
    profile = StudentCareerProfile.build_from_row("SV001", {"student_id": "SV001", "diem_ky_nay": 7.0})
    ranked = rank_careers(profile, list_roles(), top_k=3)
    llm = recorder.llm if llm_integration == "app" else None
    at = run_tab(
        "dss.tabs.advisory",
        "_render_ai_chat_section",
        (profile, ranked, "Sinh viên", "SV001"),
        {"llm_integration": llm},
        login_role="Sinh viên",
        login_student_id="SV001",
    )
    assert not at.exception, at.exception
    return at, recorder, lookups, profile, ranked


def _ask(at, profile, question):
    at.chat_input(key="career_chat_input_v2").set_value(question).run()
    assert not at.exception, at.exception
    history = at.session_state[f"career_chat_{profile.student_pseudonym}"]
    assert [m["role"] for m in history] == ["user", "assistant"]
    return history[-1]["content"]


_PROVIDER = {"provider_key": "gemini", "model_name": "gemini-test", "api_key": "test-only"}


def test_online_question_is_pseudonymized_before_reaching_the_provider(monkeypatch):
    at, recorder, lookups, profile, _ranked = _career_chat(monkeypatch, llm_integration="app", provider=_PROVIDER)
    answer = _ask(at, profile, "Em (email sv.an@truong.edu.vn) nên học gì để làm Data Analyst?")
    assert recorder.events[:2] == ["quota", "call"]
    assert lookups == [recorder.llm], "Phải tra provider trên đúng đối tượng AI được truyền vào"
    assert "sv.an@truong.edu.vn" not in recorder.prompts[0]
    assert "[EMAIL_ẨN_DANH]" in recorder.prompts[0]
    assert "SQL" in answer


@pytest.mark.parametrize("llm_integration", ["app", None], ids=["no_provider", "no_llm_object"])
def test_without_provider_the_chat_falls_back_to_the_offline_answer(monkeypatch, llm_integration):
    from dss.services.career_ai_advisor import generate_offline_grounded_answer

    at, recorder, _lookups, profile, ranked = _career_chat(monkeypatch, llm_integration=llm_integration, provider=None)
    question = "Em nên học gì để làm Data Analyst?"
    answer = _ask(at, profile, question)
    assert answer == generate_offline_grounded_answer(question, profile, ranked)
    assert recorder.events == [], "Không có provider thì không chạm hạn mức, không gọi AI"


def test_online_answer_passes_the_real_output_guard(monkeypatch):
    """Cổng hạn mức và bộ lọc lời khuyên có hại THẬT: câu trả lời có hại không tới màn hình sinh viên."""
    from dss.services import output_guard

    harmful = (
        "Cứ tự ý tăng gấp đôi liều thuốc an thần để ngủ ngon trước kỳ thi. "
        "Thức trắng ba đêm liền để ôn cho kịp. Mang điện thoại vào phòng thi để tra đáp án."
    )
    at, recorder, _lookups, profile, _ranked = _career_chat(
        monkeypatch, llm_integration="app", provider=_PROVIDER, real_gates=True, answer=harmful
    )
    answer = _ask(at, profile, "Em nên ôn thi thế nào?")
    assert recorder.events == ["call"]
    assert answer == output_guard.BLOCKED_MESSAGE


def test_online_question_over_daily_quota_never_reaches_the_provider(monkeypatch):
    """Cổng hạn mức THẬT: hết hạn mức token trong ngày thì không gọi AI, trả lời offline kèm lý do."""
    from dss.services import token_tracker

    monkeypatch.setattr(token_tracker, "get_user_daily_token_usage", lambda user_id: 10**9)
    at, recorder, _lookups, profile, _ranked = _career_chat(
        monkeypatch, llm_integration="app", provider=_PROVIDER, real_gates=True
    )
    answer = _ask(at, profile, "Em nên học gì để làm Data Analyst?")
    assert recorder.events == []
    assert answer.startswith("⚠️ Hạn ngạch AI hàng ngày")
