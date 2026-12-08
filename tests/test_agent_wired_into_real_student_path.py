"""FINAL REMAINING-GAPS CLOSURE — Section 5: Agent phải nằm trên ĐƯỜNG THẬT của khung chat sinh viên, không chỉ
tồn tại cho unit test/demo: Student UI (ai_advisor.py) -> ai_router.build_gpa_calculation_reply -> agent.run_gpa_
calculation (authorize() thật) -> Calculator -> Validator.

- Tab Tư vấn AI phải truyền danh tính THẬT đã giả danh hoá (`privacy_service.generate_pseudonym`) và vai trò THẬT
  của phiên — không để rơi về giá trị mặc định ("unknown_caller", "Sinh viên"), nếu không authorize() của Agent
  chỉ kiểm tra một danh tính giả.
- `build_gpa_calculation_reply` phải lấy con số từ kết quả của Agent, không gọi thẳng Calculator (đường vòng).

Hai test đầu chạy tab thật bằng AppTest (tests/fixtures/ai_advisor_app.py) với spy trên `agent.run_gpa_calculation`."""

from __future__ import annotations

import pytest

from dss.services import agent, ai_router, gpa_calculator, privacy_service, validator
from dss.services.gpa_calculator import CalculatorResult
from tests.fixtures.ai_advisor_app import LECTURER_ROLE, STUDENT_ROLE, advisor_session

# 4 số theo thứ tự: GPA hiện tại, tín chỉ đã học, GPA mục tiêu, tín chỉ còn lại -> cần 9.00.
GPA_QUESTION = "GPA của em là 6.0, đã học 20 tín chỉ, muốn đạt 7.5 với 20 tín chỉ còn lại thì cần bao nhiêu?"


@pytest.mark.parametrize("role", [STUDENT_ROLE, LECTURER_ROLE], ids=["student", "lecturer"])
def test_ai_advisor_passes_real_pseudonym_and_role_to_gpa_agent(monkeypatch, role):
    """Vai trò Giảng viên chứng minh `role` được truyền thật (Sinh viên trùng giá trị mặc định của hàm)."""
    agent_calls = []
    real_run = agent.run_gpa_calculation

    def spy(request):
        agent_calls.append(request)
        return real_run(request)

    monkeypatch.setattr(agent, "run_gpa_calculation", spy)
    with advisor_session(role=role) as harness:
        turn = harness.turn(GPA_QUESTION)
        subject = str(harness.selected_student(turn.at))

    assert len(agent_calls) == 1, "Câu hỏi GPA trong chat phải đi qua agent.run_gpa_calculation"
    request = agent_calls[0]
    assert request.user_id == privacy_service.generate_pseudonym(subject)
    assert request.user_id not in ("unknown_caller", subject), "Không dùng danh tính mặc định hay mã sinh viên thật"
    assert request.role == role
    assert request.intent == ai_router.INTENT_GPA_CALCULATION
    assert "9.00" in turn.reply["content"]


def test_build_gpa_calculation_reply_uses_agent_result_not_calculator_directly(monkeypatch):
    """Agent giả trả về con số 8.76 (khác kết quả thật 9.00), Calculator bị chặn: câu trả lời phải mang đúng con số
    của Agent — chứng tỏ hàm đi qua Agent và không tự gọi Calculator."""
    agent_calls = []

    def fake_agent(request):
        agent_calls.append(request)
        return agent.AgentResult(
            intent=request.intent,
            decision=CalculatorResult(status="ok", value=8.764, rounded_value=8.76, feasible=True),
            validator_result=validator.ValidationResult(status=validator.STATUS_PASS),
        )

    def calculator_must_not_be_called(**kwargs):
        raise AssertionError("ai_router gọi thẳng Calculator, bỏ qua Agent")

    monkeypatch.setattr(agent, "run_gpa_calculation", fake_agent)
    monkeypatch.setattr(gpa_calculator, "compute_required_remaining_gpa", calculator_must_not_be_called)

    reply = ai_router.build_gpa_calculation_reply(GPA_QUESTION, user_id="pseudo_student_x", role=STUDENT_ROLE)

    assert len(agent_calls) == 1
    request = agent_calls[0]
    assert request.user_id == "pseudo_student_x" and request.role == STUDENT_ROLE
    assert request.authorized_context == {
        "current_gpa": 6.0,
        "credits_done": 20.0,
        "target_gpa": 7.5,
        "credits_remaining": 20.0,
    }
    assert "8.76" in reply
    assert "9.00" not in reply


def test_end_to_end_student_chat_question_reaches_agent_authorization():
    """Test thật (không phải source-inspection): gọi build_gpa_calculation_
    reply() với 1 câu hỏi thật, xác nhận kết quả PHẢN ÁNH đã đi qua
    agent.authorize() + Validator (không chỉ format trùng khớp ngẫu nhiên)."""
    reply = ai_router.build_gpa_calculation_reply(
        "current_gpa 6.0 credits_done 20 target_gpa 7.5 credits_remaining 20",
        user_id="pseudo_student_real_path_test",
        role="Sinh viên",
    )
    assert reply is not None
    assert "9.0" in reply or "9.00" in reply
    assert "công thức xác định" in reply
