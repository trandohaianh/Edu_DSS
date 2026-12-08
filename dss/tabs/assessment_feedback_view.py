"""Phản hồi sau bài làm trong trang Lớp học: câu sai, chủ đề cần củng cố, lộ trình ôn tập.

Tab chỉ trình bày; mọi con số, mức nắm vững và việc mở đáp án do `assessment_feedback` tính bằng
mã tất định. Nội dung giảng viên soạn (chủ đề, câu hỏi, lựa chọn, giải thích) được thoát ký tự
Markdown trước khi hiển thị để hiện đúng nguyên văn.
"""

from __future__ import annotations

import re
from datetime import datetime

import streamlit as st

from dss.services import assessment_feedback as feedback
from dss.services import classroom_learning_service as learning

_RELEASE_TEXT = {
    feedback.RELEASE_CLOSED: "Giảng viên đã đóng bài nên đáp án và giải thích đã được mở.",
    feedback.RELEASE_CLASS_CLOSED: "Lớp đã đóng nên đáp án và giải thích đã được mở.",
    feedback.RELEASE_ATTEMPTS_USED: "Bạn đã dùng hết lượt nên đáp án và giải thích đã được mở.",
}
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]<>()#+|$~!])")


def _md(value) -> str:
    """Thoát ký tự Markdown để nội dung giảng viên soạn hiện nguyên văn."""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", str(value or ""))


def _date(value: str) -> str:
    return datetime.fromisoformat(value).strftime("%d/%m/%Y")


def render_mastery_thresholds(actor) -> None:
    """Admin trường đặt hai mốc chia mức nắm vững; mốc thứ nhất cũng là ngưỡng cờ hỗ trợ của giảng viên."""
    current = feedback.get_mastery_thresholds(actor)
    with st.expander("Ngưỡng mức nắm vững của trường"):
        st.caption(
            "Điểm từng chủ đề (thang 10) dưới mốc thứ nhất là Chưa đạt, từ mốc thứ hai là Đã vững, ở giữa là "
            "Cần củng cố. Giảng viên thấy cờ \"Cần xem xét hỗ trợ\" khi sinh viên có chủ đề Chưa đạt. "
            "Ngưỡng mới áp dụng cho kế hoạch lập sau khi lưu; kế hoạch đã lưu giữ ngưỡng lúc lập."
        )
        if current["is_default"]:
            st.caption("Trường đang dùng mức mặc định: 6 và 8.")
        with st.form("mastery_thresholds"):
            low = st.number_input(
                "Dưới mốc này là Chưa đạt",
                min_value=0.5,
                max_value=9.5,
                step=0.5,
                format="%.1f",
                value=min(max(float(current["not_met_below"]), 0.5), 9.5),
                key="mastery_not_met_below",
            )
            high = st.number_input(
                "Từ mốc này là Đã vững",
                min_value=1.0,
                max_value=10.0,
                step=0.5,
                format="%.1f",
                value=min(max(float(current["mastered_from"]), 1.0), 10.0),
                key="mastery_mastered_from",
            )
            if st.form_submit_button("Lưu ngưỡng"):
                if low >= high:
                    st.warning("Mốc Chưa đạt cần nhỏ hơn mốc Đã vững.")
                else:
                    feedback.set_mastery_thresholds(actor, low, high)
                    st.rerun()


def _attempt_labels(attempts, assessments) -> dict:
    """Nhãn từng lượt: lượt thứ mấy của bài đó, điểm, ngày nộp, tên bài (tên đứng cuối vì màn hẹp cắt đuôi)."""
    titles = {item["id"]: item["title"] for item in assessments}
    seen: dict[str, int] = {}
    labels = {}
    for item in reversed(attempts):
        seen[item["assessment_id"]] = seen.get(item["assessment_id"], 0) + 1
        title = titles.get(item["assessment_id"], "Bài đã lưu")
        labels[item["id"]] = (
            f"Lượt {seen[item['assessment_id']]} · {feedback.format_score(item['score'])}/10 · "
            f"{_date(item['submitted_at'])} · {title}"
        )
    return labels


def _summary(review) -> None:
    attempt, assessment = review["attempt"], review["assessment"]
    weak = sum(topic["level"] != feedback.LEVEL_MASTERED for topic in review["topics"])
    st.caption(f"{_md(assessment['title'])} · v{assessment['version']} · nộp ngày {_date(attempt['submitted_at'])}")
    left, middle, right = st.columns(3)
    left.metric("Điểm", f"{feedback.format_score(attempt['score'])}/10")
    middle.metric("Câu sai", f"{attempt['total_count'] - attempt['correct_count']}/{attempt['total_count']}")
    right.metric("Chủ đề cần ôn", weak)
    if review["released"]:
        st.caption(_RELEASE_TEXT[review["release_reason"]])
    else:
        st.caption(
            f"Đã dùng {review['attempts_used']}/{assessment['max_attempts']} lượt của bài này. Đáp án và giải thích "
            "của giảng viên sẽ hiện khi bạn dùng hết lượt hoặc khi giảng viên đóng bài."
        )


def _question_body(item, released: bool) -> None:
    st.markdown(_md(item["text"]))
    options = item["options"]
    if not released:
        st.markdown(f"Bạn đã chọn: **{_md(options[item['chosen_index']])}** (chưa đúng)")
        return
    lines = []
    for index, option in enumerate(options):
        marks = []
        if index == item["correct_index"]:
            marks.append("**Đáp án đúng**")
        if index == item["chosen_index"]:
            marks.append("Bạn chọn")
        lines.append(f"- {_md(option)}" + (" ← " + " · ".join(marks) if marks else ""))
    st.markdown("\n".join(lines))
    if item.get("explanation", "").strip():
        st.markdown(f"**Giải thích của giảng viên:** {_md(item['explanation'])}")
    else:
        st.caption("Giảng viên chưa thêm giải thích cho câu này.")


def _questions(review) -> None:
    wrong = [item for item in review["questions"] if not item["is_correct"]]
    right = [item for item in review["questions"] if item["is_correct"]]
    if not wrong:
        st.success("Bạn làm đúng tất cả các câu của lượt này.")
    for item in wrong:
        with st.expander(f"Câu {item['number']} · {_md(item['topic'])}"):
            _question_body(item, review["released"])
    if right:
        with st.expander(f"Câu làm đúng ({len(right)})"):
            st.markdown("\n".join(f"- Câu {item['number']} · {_md(item['topic'])}" for item in right))


def _topics(review) -> None:
    st.subheader("Chủ đề cần củng cố")
    thresholds = review["thresholds"]
    st.caption(
        f"Dưới {feedback.format_score(thresholds['not_met_below'])}/10 là Chưa đạt, từ "
        f"{feedback.format_score(thresholds['mastered_from'])}/10 là Đã vững. Chủ đề yếu nhất đứng đầu."
    )
    st.dataframe(
        [
            {
                "Chủ đề": topic["topic"],
                "Đúng / tổng": f"{topic['correct']}/{topic['total']}",
                "Điểm / 10": round(topic["score"], 1),
                "Mức": feedback.LEVEL_LABELS[topic["level"]],
                "Ghi chú": "Ít câu hỏi, cần thêm bằng chứng" if topic["thin_evidence"] else "",
            }
            for topic in review["topics"]
        ],
        hide_index=True,
        column_config={
            "Điểm / 10": st.column_config.ProgressColumn("Điểm / 10", format="%.1f", min_value=0, max_value=10)
        },
    )


def _resources(actor, plan_id, plan, index, activity) -> None:
    for resource_id in activity.get("approved_resource_ids", []):
        detail = plan.get("resource_details", {}).get(resource_id, {})
        resource_key = f"plan_resource_{plan_id}_{index}_{resource_id}"
        with st.expander("Học liệu: " + _md(detail.get("title", resource_id))):
            if st.button("Đọc học liệu", key=resource_key + "_open"):
                st.session_state[resource_key] = True
            if st.session_state.get(resource_key):
                try:
                    resource = learning.get_plan_resource(actor, plan_id, resource_id)
                    if resource["kind"] == "cms_lesson":
                        st.markdown(resource["content"], unsafe_allow_html=False)
                    else:
                        st.link_button("Mở tài liệu được duyệt", resource["url"])
                except (PermissionError, LookupError) as exc:
                    st.warning(str(exc))


def _step(activity, index: int) -> None:
    if "topic_id" not in activity:
        # Kế hoạch lập trước khi có lộ trình theo chủ đề: giữ cách hiển thị cũ.
        st.write(activity["objective"])
        st.caption(activity["method"])
        return
    level = feedback.LEVEL_LABELS.get(activity.get("level"), "")
    st.markdown(f"**Bước {index + 1} · {_md(activity['topic_id'])}** · {level}")
    numbers = ", ".join(str(number) for number in activity.get("wrong_question_numbers", []))
    st.caption(f"Kết quả: {activity['reason']}. Câu cần xem lại: {numbers or 'không có'}.")
    st.caption(f"{activity['method']} Mục tiêu: {activity['expected_outcome']}")
    if activity.get("thin_evidence"):
        st.caption("Chủ đề này có ít câu hỏi nên kết quả mới là tín hiệu ban đầu.")


def _roadmap(actor, review) -> None:
    st.subheader("Lộ trình ôn tập")
    record = review["plan"]
    if record is None:
        st.caption("Lượt làm này chưa có kế hoạch học tập đã lưu.")
        return
    plan, plan_id = record["plan"], record["id"]
    activities = plan.get("activities", [])
    if not activities:
        st.success(
            f"Mọi chủ đề đều đạt từ {feedback.format_score(review['thresholds']['mastered_from'])}/10. "
            "Hãy giữ nhịp ôn tập để không quên."
        )
    for index, activity in enumerate(activities):
        with st.container(border=True):
            _step(activity, index)
            _resources(actor, plan_id, plan, index, activity)
            before = bool(record.get("completion", {}).get(str(index), False))
            after = st.checkbox("Đã hoàn thành bước này", value=before, key=f"class_plan_{plan_id}_{index}")
        if before != after:
            learning.set_plan_activity_completed(actor, plan_id, index, after)
            st.rerun()
    due = (
        plan.get("next_review_at")
        or feedback.review_due_at(datetime.fromisoformat(review["attempt"]["submitted_at"])).isoformat()
    )
    st.info(
        f"Mốc kiểm tra lại: {_date(due)}. Khi đó hãy làm lại bài (nếu còn lượt) hoặc bài mới của giảng viên để "
        f"xem các chủ đề đã đạt từ {feedback.format_score(review['thresholds']['mastered_from'])}/10 chưa."
    )
    st.caption("Tiến độ do bạn tự đánh dấu; mức nắm vững chỉ thay đổi qua bài làm tiếp theo.")
    with st.expander("Kế hoạch này dựa trên dữ liệu nào?"):
        source = plan.get("source_assessment", {})
        st.caption(f"Bài đánh giá: {_md(source.get('title', ''))} · v{source.get('version', '')}")
        for item in plan.get("evidence_used", []):
            st.markdown(f"- {_md(item)}")
        for message in plan.get("missing_evidence", []):
            st.caption("Chưa có: " + _md(message))


def render_attempt_review(actor, class_id, assessments) -> list:
    """Ba phần phản hồi cho một lượt làm của sinh viên; mặc định là lượt mới nhất."""
    attempts = learning.list_my_attempts(actor, class_id)
    if not attempts:
        return attempts
    st.subheader("Kết quả bài làm")
    selected = attempts[0]["id"]
    if len(attempts) > 1:
        labels = _attempt_labels(attempts, assessments)
        # Khoá gồm số lượt để sau khi nộp thêm bài, trang tự chuyển về lượt mới nhất.
        selected = st.selectbox(
            "Lượt làm",
            [item["id"] for item in attempts],  # mới nhất trước, nên mặc định là lượt mới nhất
            format_func=labels.get,
            key=f"attempt_review_{class_id}_{len(attempts)}",
        )
    review = feedback.get_attempt_review(actor, selected)
    _summary(review)
    _questions(review)
    _topics(review)
    _roadmap(actor, review)
    return attempts
