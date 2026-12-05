"""Audit 2026-09-15 (Issue FUNC-PLAN-001) — LearningPlanGenerator.generate_plan()
tồn tại và có test riêng (tests/adaptive_learning/test_adaptive_learning.py) từ
trước nhưng KHÔNG có điểm gọi thật nào trong dss/tabs/ai_advisor.py: `import
learning_plan_generator, StudentLearningPlan` (dòng 43) nhưng .generate_plan()
chưa từng được gọi — "Kế hoạch học tập 4 tuần" hiển thị cho người dùng luôn
dùng report_service.build_demo_study_plan() (heuristic đơn giản), kể cả khi
provider AI thật đã sẵn sàng.

Test này khoá lại 2 việc:
1. Tab Tư vấn AI THẬT SỰ gọi learning_plan_generator.generate_plan() khi bấm "Tạo Kế hoạch Học tập" với provider
   AI thật (không chỉ import rồi để đó), checklist tuần dựng từ chính kế hoạch đó, và nhánh này KHÔNG rơi về
   _build_demo_study_plan(); bộ dựng demo chỉ chạy ở nhánh Demo người dùng đã xác nhận. Chạy tab thật bằng
   AppTest (tests/fixtures/ai_advisor_app.py) với spy trên hai hàm này.
2. Bộ chuyển đổi `_week_plan_from_structured_plan()` cho ra đúng hình dạng
   week_plan mà checklist/lưu/xuất đã dùng, và bằng chứng (evidence/reason) là
   TÍNH TỪ ĐÚNG plan trả về — không bịa.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from dss.services import privacy_service
from dss.services.learning_plan import LearningPlanGenerator, learning_plan_generator
from dss.services.learning_profile import StudentLearningProfile
from dss.tabs import ai_advisor
from tests.fixtures.ai_advisor_app import LOGGED_IN_STUDENT, advisor_session, rendered_texts

MARK_TOPIC = "Chủ đề ưu tiên lấy từ kế hoạch có cấu trúc"
MARK_EVIDENCE = "Bằng chứng lấy từ kế hoạch có cấu trúc"
AI_PLAN_TEXT = "Kế hoạch tư vấn do AI viết."


@pytest.fixture()
def plan_spies(monkeypatch):
    """Spy trên generate_plan (vẫn chạy hàm thật, chỉ đánh dấu chủ đề/bằng chứng để truy vết trên giao diện) và
    trên bộ dựng kế hoạch demo."""
    spies = SimpleNamespace(generate_calls=[], demo_calls=[])
    real_generate = LearningPlanGenerator.generate_plan
    real_demo = ai_advisor._build_demo_study_plan

    def spy_generate(self, profile, *args, **kwargs):
        spies.generate_calls.append(profile)
        plan = real_generate(self, profile, *args, **kwargs)
        return dataclasses.replace(plan, priority_topics=[MARK_TOPIC], evidence_used=[MARK_EVIDENCE])

    def spy_demo(*args, **kwargs):
        spies.demo_calls.append(args)
        return real_demo(*args, **kwargs)

    monkeypatch.setattr(LearningPlanGenerator, "generate_plan", spy_generate)
    monkeypatch.setattr(ai_advisor, "_build_demo_study_plan", spy_demo)
    return spies


def test_real_provider_plan_is_built_by_generate_plan_for_the_logged_in_student(plan_spies):
    """Regression cho chính lỗi đã audit: import tồn tại nhưng không có điểm gọi."""
    with advisor_session(plan_provider_ready=True, answer=AI_PLAN_TEXT) as harness:
        at = harness.click_generate_plan()
        gateway_calls = list(harness.gateway_calls)
    texts = rendered_texts(at)
    assert not any("Chưa tạo được kế hoạch học tập" in t for t in texts)

    assert len(plan_spies.generate_calls) == 1, "Nhánh provider thật phải gọi learning_plan_generator.generate_plan"
    profile = plan_spies.generate_calls[0]
    assert isinstance(profile, StudentLearningProfile)
    assert profile.student_pseudonym == privacy_service.generate_pseudonym(LOGGED_IN_STUDENT)

    labels = [cb.label for cb in at.checkbox]
    assert len(labels) == 4 and all(MARK_TOPIC in label for label in labels), labels
    assert any(MARK_EVIDENCE in t for t in texts), "Bằng chứng của kế hoạch có cấu trúc phải được hiển thị"
    # Văn bản tư vấn tự do vẫn do LLM (qua Gateway) sinh ra.
    assert [c["request_type"] for c in gateway_calls] == ["advisor_plan"]
    assert AI_PLAN_TEXT in texts


def test_real_provider_plan_never_falls_back_to_demo_builder(plan_spies):
    with advisor_session(plan_provider_ready=True, answer=AI_PLAN_TEXT) as harness:
        at = harness.click_generate_plan()
    assert plan_spies.demo_calls == []
    assert not any("Chế độ mô phỏng" in t for t in rendered_texts(at))


def test_demo_builder_runs_only_after_user_confirms_demo_mode(plan_spies):
    """Nhánh Demo tường minh (nút chính khi AI chưa sẵn sàng) vẫn dùng _build_demo_study_plan — nhưng CHỈ sau khi
    người dùng bấm xác nhận, và không gọi LLM hay generate_plan."""
    with advisor_session(plan_provider_ready=False) as harness:
        at = harness.click_generate_plan()
        assert plan_spies.demo_calls == [], "Chưa xác nhận thì không được tự rơi vào Demo"
        assert any("AI trực tuyến hiện chưa sẵn sàng" in t for t in rendered_texts(at))
        at.button(key="confirm_demo_mode").click().run()
        assert not at.exception
        assert harness.gateway_calls == []
    assert len(plan_spies.demo_calls) == 1
    assert any("Kế hoạch học tập (Chế độ mô phỏng)" in t for t in rendered_texts(at))
    assert plan_spies.generate_calls == []


def _fake_profile(pseudonym="stu_test", quiz_avg=4.0, assignment_avg=5.0, accuracy=0.5):
    from dss.services.learning_profile import AcademicEvidence, QuestionLevelEvidence

    return StudentLearningProfile(
        student_pseudonym=pseudonym,
        course_id="COURSE_X",
        academic=AcademicEvidence(quiz_average=quiz_avg, assignment_average=assignment_avg),
        question_level=QuestionLevelEvidence(accuracy_rate=accuracy),
    )


def test_week_plan_adapter_shape_matches_checklist_expectations():
    profile = _fake_profile()
    plan = learning_plan_generator.generate_plan(profile)
    week_plan = ai_advisor._week_plan_from_structured_plan(plan, weeks=4)

    assert len(week_plan) == 4
    for i, wp in enumerate(week_plan, start=1):
        assert wp["week"] == i
        assert isinstance(wp["topic"], str) and wp["topic"]
        assert isinstance(wp["action"], str) and wp["action"]
        assert wp["done"] is False


def test_week_plan_adapter_traces_back_to_real_plan_evidence_not_invented():
    """Hành động mỗi tuần phải chứa đúng `reason`/`expected_outcome` LẤY TỪ
    plan.activities thật (không phải chuỗi tự bịa) — kiểm tra bằng cách đối
    chiếu ngược lại đúng field của activity tương ứng."""
    profile = _fake_profile(quiz_avg=3.0, assignment_avg=3.5, accuracy=0.3)
    plan = learning_plan_generator.generate_plan(profile)
    week_plan = ai_advisor._week_plan_from_structured_plan(plan, weeks=len(plan.activities))

    for i, wp in enumerate(week_plan):
        act = plan.activities[i % len(plan.activities)]
        assert act.reason in wp["action"]
        assert act.expected_outcome in wp["action"]


def test_week_plan_adapter_handles_plan_with_no_activities_without_inventing_data():
    """Nếu plan (giả lập) không có activities, KHÔNG được bịa hành động —
    dùng đúng câu trung lập 'Ôn tập chủ đề: <topic>'."""
    from dss.services.learning_plan import StudentLearningPlan

    empty_plan = StudentLearningPlan(
        plan_id="p1",
        student_pseudonym="s1",
        version=1,
        created_at="",
        valid_until="",
        strengths=[],
        weaknesses=["Chủ đề A"],
        diagnoses=[],
        priority_topics=[],
        activities=[],
        assessment_plan="",
        success_metrics={},
        evidence_used=[],
        confidence=0.5,
        next_review_at="",
    )
    week_plan = ai_advisor._week_plan_from_structured_plan(empty_plan, weeks=2)
    assert all("Ôn tập chủ đề" in wp["action"] for wp in week_plan)
    assert all(wp["topic"] == "Chủ đề A" for wp in week_plan)
