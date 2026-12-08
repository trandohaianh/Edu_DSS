"""Phản hồi sau bài làm: câu sai, chủ đề cần củng cố và lộ trình ôn tập.

Mọi con số ở đây tính bằng mã tất định từ đề đã xuất bản (bất biến theo phiên bản) và bài làm
đã lưu; không gọi LLM. Đáp án đúng và giải thích chỉ trả cho chính sinh viên làm bài, và chỉ khi
sinh viên đã dùng hết lượt, giảng viên đã đóng bài hoặc lớp đã đóng. Trong lúc còn lượt, sinh viên
chỉ biết câu nào sai và thuộc chủ đề nào.

Hai mốc chia ba mức nắm vững (Chưa đạt / Cần củng cố / Đã vững) do Admin của từng trường đặt
(bảng `lp_school_settings`); trường chưa đặt thì dùng 6 và 8 trên thang 10.
"""

from __future__ import annotations

import math
import unicodedata
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from dss.platform.context import Actor
from dss.platform.models import Assessment, Attempt, ClassPlan, SchoolSetting
from dss.platform.store import audit, platform_session
from dss.services.classroom_service import ADMIN, STUDENT, ensure_own_school, require_class_access
from dss.services.learning_plan import resource_id_for_topic

LEVEL_NOT_MET = "not_met"
LEVEL_DEVELOPING = "developing"
LEVEL_MASTERED = "mastered"
LEVEL_LABELS = {
    LEVEL_NOT_MET: "Chưa đạt",
    LEVEL_DEVELOPING: "Cần củng cố",
    LEVEL_MASTERED: "Đã vững",
}
_LEVEL_RANK = {LEVEL_NOT_MET: 0, LEVEL_DEVELOPING: 1, LEVEL_MASTERED: 2}
REVIEW_AFTER_DAYS = 7
# Chủ đề có ít hơn số câu này được gắn nhãn "cần thêm bằng chứng".
THIN_EVIDENCE_BELOW = 3

RELEASE_CLOSED = "closed"
RELEASE_CLASS_CLOSED = "class_closed"
RELEASE_ATTEMPTS_USED = "attempts_used"


def _threshold(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")
    return float(value)


@dataclass(frozen=True)
class MasteryThresholds:
    """Dưới `not_met_below` là Chưa đạt; từ `mastered_from` là Đã vững; ở giữa là Cần củng cố."""

    not_met_below: float = 6.0
    mastered_from: float = 8.0

    def __post_init__(self) -> None:
        low = _threshold(self.not_met_below, "not_met_below")
        high = _threshold(self.mastered_from, "mastered_from")
        if not 0 < low < high <= 10:
            raise ValueError("Mastery thresholds need 0 < not_met_below < mastered_from <= 10.")
        object.__setattr__(self, "not_met_below", low)
        object.__setattr__(self, "mastered_from", high)

    def level(self, score: float) -> str:
        if score < self.not_met_below:
            return LEVEL_NOT_MET
        if score < self.mastered_from:
            return LEVEL_DEVELOPING
        return LEVEL_MASTERED

    def to_dict(self) -> dict:
        return {"not_met_below": self.not_met_below, "mastered_from": self.mastered_from}


DEFAULT_THRESHOLDS = MasteryThresholds()


def topic_key(value) -> str:
    """Khoá gom chủ đề: bỏ khác biệt hoa thường, khoảng trắng và cách tổ hợp dấu Unicode."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFC", str(value or "")).casefold())
    return " ".join(text.split())


def format_score(value: float) -> str:
    """5.3846 -> "5,4"; 6.0 -> "6" (dấu phẩy thập phân kiểu Việt Nam)."""
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def review_due_at(submitted_at: datetime, days: int = REVIEW_AFTER_DAYS) -> datetime:
    """Mốc kiểm tra lại gợi ý theo quy tắc; không phải hạn bắt buộc."""
    if submitted_at.tzinfo is None:
        submitted_at = submitted_at.replace(tzinfo=UTC)
    return submitted_at + timedelta(days=days)


def question_results(questions: list, answers: list, *, released: bool) -> list[dict]:
    """Kết quả từng câu; đáp án đúng và giải thích chỉ có khi `released`."""
    if len(questions) != len(answers):
        raise ValueError("Answers must match the assessment questions.")
    results = []
    for number, (question, answer) in enumerate(zip(questions, answers, strict=True), start=1):
        item = {
            "number": number,
            "question_id": question["question_id"],
            "topic": question["topic_id"].strip(),
            "text": question["text"],
            "options": list(question["options"]),
            "chosen_index": answer,
            "is_correct": answer == question["correct_answer_index"],
        }
        if released:
            item["correct_index"] = question["correct_answer_index"]
            item["explanation"] = question.get("explanation", "")
        results.append(item)
    return results


def topic_results(results: list[dict], thresholds: MasteryThresholds = DEFAULT_THRESHOLDS) -> list[dict]:
    """Gom câu theo chủ đề, xếp theo ưu tiên ôn: mức thấp trước, nhiều câu sai trước, điểm thấp trước."""
    groups: dict[str, dict] = {}
    for item in results:
        group = groups.setdefault(
            topic_key(item["topic"]),
            {"topic": item["topic"], "correct": 0, "total": 0, "wrong_numbers": [], "first": item["number"]},
        )
        group["total"] += 1
        if item["is_correct"]:
            group["correct"] += 1
        else:
            group["wrong_numbers"].append(item["number"])
    topics = []
    for group in groups.values():
        score = round(group["correct"] / group["total"] * 10, 4)
        topics.append(
            {
                "topic": group["topic"],
                "correct": group["correct"],
                "total": group["total"],
                "wrong": len(group["wrong_numbers"]),
                "wrong_numbers": group["wrong_numbers"],
                "score": score,
                "level": thresholds.level(score),
                "thin_evidence": group["total"] < THIN_EVIDENCE_BELOW,
                "first": group["first"],
            }
        )
    topics.sort(key=lambda topic: (_LEVEL_RANK[topic["level"]], -topic["wrong"], topic["score"], topic["first"]))
    for topic in topics:
        del topic["first"]
    return topics


def roadmap_activities(topics: list[dict], thresholds: MasteryThresholds, *, course_id: str, resources) -> list[dict]:
    """Mỗi chủ đề chưa vững thành một bước, giữ thứ tự ưu tiên; học liệu chỉ lấy bản đã duyệt đúng học phần, chủ đề."""
    steps = []
    for topic in topics:
        if topic["level"] == LEVEL_MASTERED:
            continue
        resource_ids = sorted(
            {
                resource_id
                for item in resources or ()
                if (resource_id := resource_id_for_topic(item, course_id, topic["topic"])) is not None
            }
        )
        steps.append(
            {
                "topic_id": topic["topic"],
                "level": topic["level"],
                "objective": f"Ôn chủ đề {topic['topic']}",
                "method": (
                    "Xem lại các câu sai, đọc học liệu đã duyệt rồi kiểm tra lại."
                    if resource_ids
                    else "Xem lại các câu sai; hỏi giảng viên nên đọc học liệu nào cho chủ đề này."
                ),
                "duration_minutes": None,
                "frequency_per_week": None,
                "approved_resource_ids": resource_ids,
                "reason": f"{topic['correct']}/{topic['total']} câu đúng ({format_score(topic['score'])}/10)",
                "expected_outcome": (
                    f"Đạt từ {format_score(thresholds.mastered_from)}/10 ở chủ đề {topic['topic']} khi kiểm tra lại."
                ),
                "wrong_question_numbers": list(topic["wrong_numbers"]),
                "correct_count": topic["correct"],
                "total_count": topic["total"],
                "score": topic["score"],
                "thin_evidence": topic["thin_evidence"],
            }
        )
    return steps


def apply_roadmap(payload: dict, *, questions, answers, thresholds, course_id, resources, submitted_at) -> dict:
    """Thay phần hoạt động của kế hoạch lớp học bằng lộ trình theo chủ đề, kèm ngưỡng đã dùng và mốc ôn lại."""
    topics = topic_results(question_results(questions, answers, released=False), thresholds)
    activities = roadmap_activities(topics, thresholds, course_id=course_id, resources=resources)
    used = {resource_id for activity in activities for resource_id in activity["approved_resource_ids"]}
    details = {}
    for item in resources or ():
        if isinstance(item, dict) and item.get("resource_id") in used:
            details[item["resource_id"]] = {
                key: item[key] for key in ("title", "lesson_id", "document_id") if isinstance(item.get(key), str)
            }
    payload.update(
        activities=activities,
        priority_topics=[activity["topic_id"] for activity in activities],
        resource_details=details,
        mastery_thresholds=thresholds.to_dict(),
        next_review_at=review_due_at(submitted_at).isoformat(),
        # Chỉ giữ dữ liệu còn thiếu cho chẩn đoán; học liệu và lịch đã nói rõ trong từng bước.
        missing_evidence=list(
            dict.fromkeys(
                item for diagnosis in payload.get("diagnoses", []) for item in diagnosis.get("missing_evidence", [])
            )
        ),
    )
    return payload


def school_thresholds(session, school_id: str) -> tuple[MasteryThresholds, bool]:
    """Ngưỡng của trường trong phiên CSDL đang mở; trả (ngưỡng, có phải mặc định không)."""
    row = session.get(SchoolSetting, str(school_id))
    if row is None:
        return DEFAULT_THRESHOLDS, True
    try:
        return MasteryThresholds(row.not_met_below, row.mastered_from), False
    except ValueError:
        return DEFAULT_THRESHOLDS, True


def get_mastery_thresholds(actor: Actor) -> dict:
    with platform_session(actor.school_id, actor=actor) as session:
        thresholds, is_default = school_thresholds(session, actor.school_id)
    return {**thresholds.to_dict(), "is_default": is_default}


def set_mastery_thresholds(actor: Actor, not_met_below, mastered_from) -> dict:
    if actor.role != ADMIN:
        raise PermissionError("School administrator access is required.")
    thresholds = MasteryThresholds(not_met_below, mastered_from)
    with platform_session(actor.school_id, write=True, actor=actor) as session:
        ensure_own_school(session, actor)
        row = session.get(SchoolSetting, actor.school_id)
        before = None
        if row is None:
            row = SchoolSetting(school_id=actor.school_id, **thresholds.to_dict(), updated_by=actor.username)
            session.add(row)
        else:
            before = {"not_met_below": row.not_met_below, "mastered_from": row.mastered_from}
            row.not_met_below, row.mastered_from = thresholds.not_met_below, thresholds.mastered_from
            row.updated_by, row.updated_at = actor.username, datetime.now(UTC)
        session.flush()
        audit(
            session,
            actor,
            "school.mastery_thresholds_updated",
            actor.school_id,
            school_id=actor.school_id,
            details={"before": before, "after": thresholds.to_dict()},
        )
    return {**thresholds.to_dict(), "is_default": False}


def _iso(value):
    if value is None:
        return None
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).isoformat()


def _saved_thresholds(plan: dict | None) -> MasteryThresholds | None:
    saved = (plan or {}).get("mastery_thresholds")
    if not isinstance(saved, dict):
        return None
    try:
        return MasteryThresholds(saved.get("not_met_below"), saved.get("mastered_from"))
    except ValueError:
        return None


def get_attempt_review(actor: Actor, attempt_id: str) -> dict:
    """Xem lại một lượt làm của chính sinh viên: từng câu, chủ đề, lộ trình đã lưu."""
    if actor.role != STUDENT or not actor.student_id:
        raise PermissionError("An enrolled student is required.")
    with platform_session(actor.school_id, actor=actor) as session:
        attempt = session.get(Attempt, str(attempt_id))
        if attempt is None or attempt.school_id != actor.school_id or attempt.student_code != actor.student_id:
            raise PermissionError("Attempt review is unavailable.")
        classroom = require_class_access(session, actor, attempt.class_id)
        assessment = session.get(Assessment, attempt.assessment_id)
        if assessment is None or assessment.school_id != actor.school_id or assessment.class_id != classroom.id:
            raise PermissionError("Attempt review is unavailable.")
        used = session.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.school_id == actor.school_id,
                Attempt.class_id == classroom.id,
                Attempt.assessment_id == assessment.id,
                Attempt.student_code == actor.student_id,
            )
        )
        if assessment.status == "closed":
            reason = RELEASE_CLOSED
        elif classroom.status != "active":
            reason = RELEASE_CLASS_CLOSED
        elif used >= assessment.max_attempts:
            reason = RELEASE_ATTEMPTS_USED
        else:
            reason = None
        plan_row = session.scalar(
            select(ClassPlan).where(ClassPlan.school_id == actor.school_id, ClassPlan.attempt_id == attempt.id)
        )
        current, _ = school_thresholds(session, actor.school_id)
        questions, answers = deepcopy(assessment.questions), list(attempt.answers)
        plan = None
        if plan_row is not None:
            plan = {
                "id": plan_row.id,
                "version": plan_row.version,
                "created_at": _iso(plan_row.created_at),
                "plan": deepcopy(plan_row.plan),
                "completion": deepcopy(plan_row.completion),
            }
        summary = {
            "attempt": {
                "id": attempt.id,
                "assessment_id": attempt.assessment_id,
                "score": attempt.score,
                "correct_count": attempt.correct_count,
                "total_count": attempt.total_count,
                "submitted_at": _iso(attempt.submitted_at),
            },
            "assessment": {
                "id": assessment.id,
                "title": assessment.title,
                "version": assessment.version,
                "status": assessment.status,
                "max_attempts": assessment.max_attempts,
            },
            "attempts_used": used,
        }
    # Một lượt làm luôn hiện theo ngưỡng đã dùng khi lập kế hoạch của lượt đó (nếu có).
    thresholds = _saved_thresholds(plan["plan"] if plan else None) or current
    results = question_results(questions, answers, released=reason is not None)
    return {
        **summary,
        "released": reason is not None,
        "release_reason": reason,
        "thresholds": thresholds.to_dict(),
        "questions": results,
        "topics": topic_results(results, thresholds),
        "plan": plan,
    }
