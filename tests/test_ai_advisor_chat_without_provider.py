"""Khung chat Tư vấn AI (dss/tabs/ai_advisor.py) khi CHƯA có nhà cung cấp AI nào.

Lỗi cũ (sửa 06/12/2026): câu hỏi được giữ ở trạng thái "chờ xác nhận" rồi `st.rerun()`, nhưng lượt chạy
lại xử lý lại đúng câu hỏi đó (thêm lại vào lịch sử, truy xuất RAG lại, rồi lại `st.rerun()`), nên trang
chạy lại không dừng và hai nút "Tiếp tục với chế độ mô phỏng" / "Quay lại" không bao giờ dùng được. Lỗi
xảy ra ở cả DEMO_SYNTHETIC lẫn REAL_LMS.

Kiểm bằng hành vi: dựng tab thật bằng AppTest (khung `tests/fixtures/ai_advisor_app.py`), gõ câu hỏi vào
ô chat, đếm số lần tra provider / truy xuất RAG và đọc lịch sử chat. Bộ đếm cắt vòng lặp sau vài lần tra
provider để test đỏ nhanh thay vì chờ AppTest hết giờ.
"""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from tests.fixtures.ai_advisor_app import GENERAL_QUESTION, advisor_session

_LOOP_GUARD = "chat-rerun-loop-guard"
_MAX_PROVIDER_LOOKUPS = 6
_SECOND_QUESTION = "Em cần cải thiện điều gì?"


@contextmanager
def _no_provider_chat(mode: str):
    """Tab Tư vấn AI của Sinh viên, không provider nào sẵn sàng, chạy ở chế độ `mode`."""
    from dss.services import llm_service
    from dss.tabs import ai_advisor

    lookups = {"count": 0}
    demo_plans: list = []

    def _no_provider(_llm_integration):
        lookups["count"] += 1
        if lookups["count"] > _MAX_PROVIDER_LOOKUPS:
            raise RuntimeError(_LOOP_GUARD)
        return None

    with advisor_session(provider=None) as harness, pytest.MonkeyPatch.context() as mp:
        mp.setenv("EDUDSS_MODE", mode)
        mp.setenv("EDUDSS_PSEUDONYM_KEY", "k" * 40)
        mp.setattr(llm_service, "resolve_auto_provider", _no_provider)
        mp.setattr(
            ai_advisor,
            "_build_demo_study_plan",
            lambda *a, **k: demo_plans.append(a) or ("Kế hoạch mô phỏng", []),
        )
        harness.lookups = lookups
        harness.demo_plans = demo_plans
        yield harness


def _user_questions(history) -> list[str]:
    return [m["content"] for m in history if m["role"] == "user"]


def _button_keys(at) -> set:
    return {b.key for b in at.button}


def _click(at, key):
    at.button(key=key).click().run()
    assert not at.exception, [e.message for e in at.exception]
    return at


def test_demo_mode_question_waits_for_user_choice_without_rerun_loop():
    with _no_provider_chat("DEMO_SYNTHETIC") as harness:
        at = harness.ask(GENERAL_QUESTION)

        # Câu hỏi được ghi và xử lý ĐÚNG MỘT lần, rồi trang dừng lại chờ người dùng chọn.
        assert _user_questions(harness.history(at)) == [GENERAL_QUESTION]
        assert len(harness.rag_calls) == 1
        assert harness.lookups["count"] == 1
        assert {"chat_confirm_demo", "chat_cancel_demo"} <= _button_keys(at)
        assert harness.gateway_calls == [] and harness.demo_plans == []

        # "Quay lại": bỏ câu hỏi đang chờ, không xử lý lại.
        at = _click(at, "chat_cancel_demo")
        assert "chat_confirm_demo" not in _button_keys(at)
        assert len(harness.rag_calls) == 1
        assert _user_questions(harness.history(at)) == [GENERAL_QUESTION]

        # Câu hỏi mới rồi "Tiếp tục với chế độ mô phỏng": trả lời mô phỏng đúng một lần.
        at = harness.ask(_SECOND_QUESTION, at)
        assert _user_questions(harness.history(at)) == [GENERAL_QUESTION, _SECOND_QUESTION]
        assert "chat_confirm_demo" in _button_keys(at)
        at = _click(at, "chat_confirm_demo")
        history = harness.history(at)
        assert len(harness.demo_plans) == 1
        assert _user_questions(history) == [GENERAL_QUESTION, _SECOND_QUESTION]
        assert history[-1]["role"] == "assistant" and "Kế hoạch mô phỏng" in history[-1]["content"]
        assert "chat_confirm_demo" not in _button_keys(at)


def test_real_lms_question_shows_unavailable_notice_without_rerun_loop():
    with _no_provider_chat("REAL_LMS") as harness:
        at = harness.ask(GENERAL_QUESTION)

        assert _user_questions(harness.history(at)) == [GENERAL_QUESTION]
        assert len(harness.rag_calls) == 1
        assert harness.lookups["count"] == 1
        assert any("Trợ lý AI hiện chưa khả dụng" in w.value for w in at.warning)
        assert "chat_cancel_unavailable" in _button_keys(at)
        assert "chat_confirm_demo" not in _button_keys(at)

        at = _click(at, "chat_cancel_unavailable")
        assert not any("Trợ lý AI hiện chưa khả dụng" in w.value for w in at.warning)
        assert len(harness.rag_calls) == 1
        assert harness.demo_plans == [] and harness.gateway_calls == []
