"""Phản hồi sau bài làm: câu sai, chủ đề cần củng cố, lộ trình ôn tập và ngưỡng của trường."""

import unicodedata
from datetime import UTC, datetime, timedelta

import pytest

from dss.platform.context import Actor
from dss.platform.store import reset_platform_engines
from dss.services import assessment_feedback as feedback
from dss.services import classroom_learning_service as learning
from dss.services import classroom_service as classes


@pytest.fixture
def context(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUDSS_ENV", "test")
    monkeypatch.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
    monkeypatch.setenv("EDUDSS_PLATFORM_STORE", "local")
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("EDUDSS_ORGANIZATION_ID", "1")
    monkeypatch.setenv("EDUDSS_REQUIRE_PROGRAM_ALLOCATION", "0")
    reset_platform_engines()
    admin = Actor("1", "admin", "Admin")
    teacher = Actor("1", "teacher", "Giảng viên / CVHT")
    student = Actor("1", "student", "Sinh viên", "SV1")
    other = Actor("1", "student2", "Sinh viên", "SV2")
    classroom = classes.create_class(admin, "CSDL01", "CSDL", "Cơ sở dữ liệu", "HK1-2026")
    classes.assign_teacher(admin, classroom["id"], teacher.username)
    for actor in (student, other):
        classes.enroll_student(admin, classroom["id"], actor.student_id)
    monkeypatch.setattr(learning, "_load_resources", lambda actor, course_id: [])
    yield {"admin": admin, "teacher": teacher, "student": student, "other": other, "class": classroom}
    reset_platform_engines()


def _question(number, topic, correct=0, explanation=""):
    return {
        "question_id": f"Q{number}",
        "topic_id": topic,
        "text": f"Câu hỏi {number} về {topic}",
        "options": ["Phương án A", "Phương án B", "Phương án C", "Phương án D"],
        "correct_answer_index": correct,
        "explanation": explanation,
    }


# Đề minh hoạ 13 câu: Chuẩn hoá 1/4 đúng, Giao tác 0/1, SQL JOIN 3/5, Chỉ mục 3/3.
TOPICS = [
    "SQL JOIN",
    "SQL JOIN",
    "Chuẩn hoá",
    "SQL JOIN",
    "Chuẩn hoá",
    "Chuẩn hoá",
    "SQL JOIN",
    "Chỉ mục",
    "Chuẩn hoá",
    "SQL JOIN",
    "Chỉ mục",
    "Giao tác",
    "Chỉ mục",
]
WRONG = {2, 3, 6, 7, 9, 12}


def _sample():
    questions = [_question(i + 1, topic, explanation=f"Giải thích {i + 1}") for i, topic in enumerate(TOPICS)]
    answers = [1 if i + 1 in WRONG else 0 for i in range(len(TOPICS))]
    return questions, answers


def publish(context, questions, *, maximum=2):
    draft = learning.create_assessment(context["teacher"], context["class"]["id"], "Kiểm tra", questions, maximum)
    return learning.publish_assessment(context["teacher"], draft["id"])


def submit(context, assessment, answers, key="first", actor=None):
    return learning.submit_attempt(actor or context["student"], assessment["id"], answers, key)


# ---------------------------------------------------------------- quy tắc thuần


def test_default_thresholds_keep_current_review_line_of_six_and_mastery_of_eight():
    thresholds = feedback.DEFAULT_THRESHOLDS
    assert (thresholds.not_met_below, thresholds.mastered_from) == (6.0, 8.0)
    assert [thresholds.level(value) for value in (0, 5.99, 6, 7.99, 8, 10)] == [
        "not_met",
        "not_met",
        "developing",
        "developing",
        "mastered",
        "mastered",
    ]
    assert feedback.LEVEL_LABELS == {"not_met": "Chưa đạt", "developing": "Cần củng cố", "mastered": "Đã vững"}


@pytest.mark.parametrize(
    "not_met_below, mastered_from",
    [(6, 6), (8, 6), (0, 8), (-1, 8), (6, 10.5), (True, 8), (float("nan"), 8), ("6", 8), (6, None)],
)
def test_thresholds_reject_values_that_cannot_order_three_levels(not_met_below, mastered_from):
    with pytest.raises(ValueError):
        feedback.MasteryThresholds(not_met_below, mastered_from)


def test_topic_key_ignores_case_spacing_and_unicode_composition():
    composed = "Chuẩn hoá"
    decomposed = unicodedata.normalize("NFD", composed)
    assert decomposed != composed
    assert feedback.topic_key(f"  {decomposed.upper()}  ") == feedback.topic_key(composed)
    assert feedback.topic_key("SQL   JOIN") == feedback.topic_key("sql join")


def test_question_results_hide_answer_key_until_released():
    questions, answers = _sample()
    hidden = feedback.question_results(questions, answers, released=False)
    assert [item["number"] for item in hidden if not item["is_correct"]] == sorted(WRONG)
    assert hidden[1]["chosen_index"] == 1 and hidden[1]["topic"] == "SQL JOIN"
    assert all("correct_index" not in item and "explanation" not in item for item in hidden)
    shown = feedback.question_results(questions, answers, released=True)
    assert shown[1]["correct_index"] == 0 and shown[1]["explanation"] == "Giải thích 2"


def test_topics_are_ranked_by_level_then_wrong_count_then_score():
    questions, answers = _sample()
    topics = feedback.topic_results(feedback.question_results(questions, answers, released=False))
    assert [(t["topic"], t["correct"], t["total"], t["level"]) for t in topics] == [
        ("Chuẩn hoá", 1, 4, "not_met"),
        ("Giao tác", 0, 1, "not_met"),
        ("SQL JOIN", 3, 5, "developing"),
        ("Chỉ mục", 3, 3, "mastered"),
    ]
    by_topic = {t["topic"]: t for t in topics}
    assert by_topic["Chuẩn hoá"]["score"] == 2.5 and by_topic["Chuẩn hoá"]["wrong_numbers"] == [3, 6, 9]
    assert by_topic["Giao tác"]["thin_evidence"] is True
    assert by_topic["Chỉ mục"]["thin_evidence"] is False


def test_topic_groups_merge_spelling_variants_under_first_label():
    questions = [_question(1, "Sources"), _question(2, " sources "), _question(3, "cases")]
    topics = feedback.topic_results(feedback.question_results(questions, [0, 1, 0], released=False))
    assert {t["topic"]: (t["correct"], t["total"]) for t in topics} == {"Sources": (1, 2), "cases": (1, 1)}


def test_school_thresholds_change_levels_and_roadmap_membership():
    questions, answers = _sample()
    results = feedback.question_results(questions, answers, released=False)
    lenient = feedback.MasteryThresholds(5, 6)
    topics = feedback.topic_results(results, lenient)
    assert {t["topic"]: t["level"] for t in topics}["SQL JOIN"] == "mastered"
    steps = feedback.roadmap_activities(topics, lenient, course_id="CSDL", resources=[])
    assert [step["topic_id"] for step in steps] == ["Chuẩn hoá", "Giao tác"]


def test_roadmap_steps_carry_wrong_questions_exact_resources_and_target():
    questions, answers = _sample()
    topics = feedback.topic_results(feedback.question_results(questions, answers, released=False))
    resources = [
        {
            "resource_id": "cms:normal-forms",
            "status": "APPROVED",
            "source_kind": "cms_lesson",
            "verified_cms": True,
            "course_id": "CSDL",
            "topic_id": "chuẩn hoá",
            "title": "Phụ thuộc hàm và các dạng chuẩn",
        },
        {
            "resource_id": "cms:other-course",
            "status": "APPROVED",
            "source_kind": "cms_lesson",
            "verified_cms": True,
            "course_id": "KHAC",
            "topic_id": "SQL JOIN",
            "title": "Học phần khác",
        },
    ]
    steps = feedback.roadmap_activities(topics, feedback.DEFAULT_THRESHOLDS, course_id="CSDL", resources=resources)
    assert [step["topic_id"] for step in steps] == ["Chuẩn hoá", "Giao tác", "SQL JOIN"]
    first, second, third = steps
    assert first["wrong_question_numbers"] == [3, 6, 9]
    assert first["approved_resource_ids"] == ["cms:normal-forms"]
    assert second["approved_resource_ids"] == [] and third["approved_resource_ids"] == []
    assert "8/10" in first["expected_outcome"]
    assert all(step["duration_minutes"] is None and step["frequency_per_week"] is None for step in steps)


def test_review_is_due_seven_days_after_submission():
    submitted = datetime(2026, 12, 7, 3, 0, tzinfo=UTC)
    assert feedback.review_due_at(submitted) == submitted + timedelta(days=7)
    # SQLite trả thời điểm không kèm múi giờ; app lưu mọi thời điểm theo UTC.
    assert feedback.review_due_at(submitted.replace(tzinfo=None)) == submitted + timedelta(days=7)


# ------------------------------------------------------ xem lại bài làm đã lưu


def test_student_sees_wrong_questions_but_not_answer_key_while_attempts_remain(context):
    questions, answers = _sample()
    attempt = submit(context, publish(context, questions), answers)["attempt"]
    review = feedback.get_attempt_review(context["student"], attempt["id"])
    assert review["released"] is False and review["release_reason"] is None
    assert (review["attempts_used"], review["assessment"]["max_attempts"]) == (1, 2)
    assert [q["number"] for q in review["questions"] if not q["is_correct"]] == sorted(WRONG)
    assert all("correct_index" not in q and "explanation" not in q for q in review["questions"])
    assert [t["topic"] for t in review["topics"]][:3] == ["Chuẩn hoá", "Giao tác", "SQL JOIN"]


def test_answer_key_opens_after_last_attempt(context):
    questions, answers = _sample()
    assessment = publish(context, questions)
    submit(context, assessment, answers)
    second = submit(context, assessment, answers, key="second")["attempt"]
    review = feedback.get_attempt_review(context["student"], second["id"])
    assert review["released"] is True and review["release_reason"] == "attempts_used"
    assert review["questions"][2]["correct_index"] == 0
    assert review["questions"][2]["explanation"] == "Giải thích 3"


def test_answer_key_opens_when_teacher_closes_assessment_or_class(context):
    questions, answers = _sample()
    assessment = publish(context, questions)
    attempt = submit(context, assessment, answers)["attempt"]
    learning.close_assessment(context["teacher"], assessment["id"])
    review = feedback.get_attempt_review(context["student"], attempt["id"])
    assert review["released"] is True and review["release_reason"] == "closed"

    other_assessment = publish(context, questions)
    other_attempt = submit(context, other_assessment, answers, key="class-closed")["attempt"]
    classes.set_class_status(context["admin"], context["class"]["id"], "closed")
    review = feedback.get_attempt_review(context["student"], other_attempt["id"])
    assert review["released"] is True and review["release_reason"] == "class_closed"


def test_only_the_owning_student_can_open_an_attempt_review(context):
    questions, answers = _sample()
    attempt = submit(context, publish(context, questions), answers)["attempt"]
    foreign = Actor("2", "student", "Sinh viên", "SV1")
    for actor in (context["other"], context["teacher"], context["admin"], foreign):
        with pytest.raises(PermissionError):
            feedback.get_attempt_review(actor, attempt["id"])
    with pytest.raises(PermissionError):
        feedback.get_attempt_review(context["student"], "missing-attempt")


# ------------------------------------------------- kế hoạch lưu theo bài làm


def test_saved_plan_is_the_roadmap_with_threshold_snapshot_and_review_date(context):
    questions, answers = _sample()
    result = submit(context, publish(context, questions), answers)
    plan = result["plan"]["plan"]
    assert plan["mastery_thresholds"] == {"not_met_below": 6.0, "mastered_from": 8.0}
    assert [a["topic_id"] for a in plan["activities"]] == ["Chuẩn hoá", "Giao tác", "SQL JOIN"]
    assert plan["priority_topics"] == ["Chuẩn hoá", "Giao tác", "SQL JOIN"]
    submitted = datetime.fromisoformat(result["attempt"]["submitted_at"])
    assert datetime.fromisoformat(plan["next_review_at"]) == submitted + timedelta(days=7)
    assert not any(line.startswith("Học liệu đã duyệt") for line in plan["missing_evidence"])
    review = feedback.get_attempt_review(context["student"], result["attempt"]["id"])
    assert review["plan"]["id"] == result["plan"]["id"]


def test_all_topics_mastered_leaves_no_roadmap_step(context):
    questions, answers = _sample()
    plan = submit(context, publish(context, questions), [0] * len(answers))["plan"]["plan"]
    assert plan["activities"] == [] and plan["priority_topics"] == []


def test_submitted_topic_scores_group_spelling_variants(context):
    questions = [_question(1, "Sources"), _question(2, " sources "), _question(3, "cases")]
    attempt = submit(context, publish(context, questions), [0, 1, 0])["attempt"]
    assert attempt["topic_scores"] == {"Sources": 5, "cases": 10}


# ------------------------------------------------------- ngưỡng của từng trường


def test_school_admin_sets_thresholds_used_by_new_plans_and_teacher_flag(context):
    assert feedback.get_mastery_thresholds(context["teacher"]) == {
        "not_met_below": 6.0,
        "mastered_from": 8.0,
        "is_default": True,
    }
    questions = [_question(1, "Sources"), _question(2, "Sources"), _question(3, "cases")]
    assessment = publish(context, questions, maximum=3)
    submit(context, assessment, [0, 1, 0])
    progress = learning.get_class_progress(context["teacher"], context["class"]["id"])["students"][0]
    assert progress["needs_review"] is True  # Sources 5/10 dưới mốc mặc định 6

    saved = feedback.set_mastery_thresholds(context["admin"], 5, 6.5)
    assert saved == {"not_met_below": 5.0, "mastered_from": 6.5, "is_default": False}
    assert feedback.get_mastery_thresholds(context["student"])["not_met_below"] == 5.0
    progress = learning.get_class_progress(context["teacher"], context["class"]["id"])["students"][0]
    assert progress["needs_review"] is False  # 5/10 không còn dưới mốc 5 của trường
    plan = submit(context, assessment, [0, 1, 0], key="after-change")["plan"]["plan"]
    assert plan["mastery_thresholds"] == {"not_met_below": 5.0, "mastered_from": 6.5}
    assert [(a["topic_id"], a["level"]) for a in plan["activities"]] == [("Sources", "developing")]


def test_only_school_admin_can_change_thresholds_and_values_are_validated(context):
    for actor in (context["teacher"], context["student"]):
        with pytest.raises(PermissionError):
            feedback.set_mastery_thresholds(actor, 5, 7)
    with pytest.raises(ValueError):
        feedback.set_mastery_thresholds(context["admin"], 8, 7)
    other_school = Actor("2", "admin", "Admin")
    feedback.set_mastery_thresholds(other_school, 4, 9)
    assert feedback.get_mastery_thresholds(context["admin"])["is_default"] is True
    assert feedback.get_mastery_thresholds(other_school)["not_met_below"] == 4.0
