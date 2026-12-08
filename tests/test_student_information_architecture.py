"""Audit 2026-09 — Special Student Role Audit + Student Information Architecture:
Sinh viên phải thấy mục tiêu học tập (Nhóm học tập của bạn / Dự đoán kết quả học tập / Hướng nghiệp /
Giải thích bài học), không phải thuật ngữ kỹ thuật ML (Clustering / Training pipeline / CDSS / CMS / SHAP).
Giảng viên/Admin vẫn thấy tiêu đề và công cụ kỹ thuật đầy đủ vì họ thực sự cấu hình/huấn luyện.

Đây là test hồi quy cho lớp trình bày (tiêu đề, nhãn, expander, thẻ KPI). Mỗi test dựng THẬT trang bằng
AppTest — cả `dss/main.py` (đăng nhập giả, xem tests/fixtures/main_app_d.py) hoặc riêng từng tab với dữ liệu
nhỏ — rồi kiểm chữ mà trình duyệt nhận được theo từng vai trò, không đọc mã nguồn.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from tests.fixtures.main_app_d import (
    AI_TAB,
    LECTURER,
    ML_HUB_TAB,
    STUDENT,
    expander_labels,
    find_block,
    page_titles,
    rendered_strings,
    rendered_text,
    run_main,
    run_script,
    sidebar_menu,
)

_ML_GLOSSARY = "Quy trình thực hiện & từ điển thuật ngữ"


# --------------------------------------------------------------------------- khung app (dss/main.py)
@pytest.fixture(scope="module")
def main_views(tmp_path_factory):
    """Chạy main.py cho Sinh viên và Giảng viên: trang Huấn luyện — Dự đoán, rồi bấm mục "Trợ lý AI" ở menu."""
    df = pd.DataFrame({"student_id": ["SV1", "SV2", "SV3"], "diem_giua_ky": [6.0, 7.0, 8.0]})
    views = {}
    with pytest.MonkeyPatch.context() as mp:
        for role, username, student_id in ((STUDENT, "sv1", "SV1"), (LECTURER, "gv1", None)):
            at, calls = run_main(
                mp,
                tmp_path_factory.mktemp("main"),
                role=role,
                username=username,
                student_id=student_id,
                df=df,
                nav=ML_HUB_TAB,
            )
            assert not at.exception, at.exception
            view = {
                "ml_titles": page_titles(at.main),
                "ml_text": rendered_text(at.main),
                "ml_expanders": expander_labels(at.main),
                "menu": sidebar_menu(at.sidebar),
            }
            at.button(key=f"nav_btn_{AI_TAB}").click().run()
            assert not at.exception, at.exception
            radio = at.radio(key="llm_nav_radio")
            view["ai_sub_tabs"] = list(radio.options)
            radio.set_value("🧭 Tư vấn — Định hướng").run()
            assert not at.exception, at.exception
            view["advisory_calls"] = [kwargs for _args, kwargs in calls.get("student_advisory_tab", [])]
            views[role] = view
    return views


def test_ml_hub_page_title_follows_role(main_views):
    student, lecturer = main_views[STUDENT], main_views[LECTURER]
    assert student["ml_titles"] == ["Dự đoán kết quả học tập của bạn"]
    assert lecturer["ml_titles"] == ["Huấn luyện & Dự đoán"]


def test_ml_hub_hides_pipeline_badge_and_ml_glossary_from_student(main_views):
    """Badge nhắc 'pipeline CV' và expander từ điển thuật ngữ ML (GridSearchCV, overfitting, data leakage...)
    chỉ dành cho người thật sự huấn luyện mô hình (Giảng viên/Admin)."""
    student, lecturer = main_views[STUDENT], main_views[LECTURER]
    assert _ML_GLOSSARY not in student["ml_expanders"]
    for jargon in ("pipeline CV", "GridSearchCV", "data leakage", "overfitting"):
        assert jargon not in student["ml_text"], jargon
    assert _ML_GLOSSARY in lecturer["ml_expanders"]
    assert "pipeline CV" in lecturer["ml_text"] and "GridSearchCV" in lecturer["ml_text"]


def test_ai_assistant_sub_tabs_use_goal_labels_for_student(main_views):
    student, lecturer = main_views[STUDENT], main_views[LECTURER]
    assert student["ai_sub_tabs"] == ["Kế hoạch học tập", "Hướng nghiệp", "Giải thích bài học"]
    assert not any(tech in label for label in student["ai_sub_tabs"] for tech in ("LLM", "CMS"))
    # Giảng viên giữ nhãn đầy đủ của trang; nhãn mục tiêu chỉ dành cho Sinh viên.
    assert len(lecturer["ai_sub_tabs"]) == 3
    assert not set(student["ai_sub_tabs"]) & set(lecturer["ai_sub_tabs"])
    # Nhãn chỉ đổi cách hiển thị: chọn "Hướng nghiệp" vẫn mở đúng trang hướng nghiệp của vai trò đó.
    assert [call["role"] for call in student["advisory_calls"]] == [STUDENT]
    assert [call["role"] for call in lecturer["advisory_calls"]] == [LECTURER]


def test_sidebar_groups_consultation_history_with_ai_assistant_for_student(main_views):
    """'Lịch sử tư vấn' là lịch sử các lượt dùng Trợ lý AI — phải nằm cùng nhóm TRỢ LÝ AI với mục Trợ lý AI,
    không thuộc nhóm 'HỌC TẬP & PHÂN TÍCH'."""
    group_of = {label: group for group, label in main_views[STUDENT]["menu"]}
    assert group_of["Lịch sử tư vấn"] == "TRỢ LÝ AI"
    assert group_of["Trợ lý AI"] == "TRỢ LÝ AI"
    assert group_of["Dự đoán kết quả"] == "HỌC TẬP & PHÂN TÍCH"


# --------------------------------------------------------------------------- Phân cụm — Gợi ý
_CLUSTER_SCRIPT = """
import streamlit as st
from dss.tabs.clustering import clustering_hybrid_tab

clustering_hybrid_tab(
    st.session_state["_t_df"], None, role=st.session_state["_t_role"], current_student_id=st.session_state["_t_sid"]
)
"""
_CLUSTER_FEATURES = ["diem_giua_ky", "ty_le_diem_danh", "so_gio_hoc_tuan", "gpa_previous"]


def _cluster_data():
    """12 sinh viên, 2 nhóm rõ rệt (cụm 0 điểm cao, cụm 1 điểm thấp), các cột không trùng lặp nhau."""
    rng = np.random.default_rng(7)
    n = 12
    high = np.arange(n) < 6
    df = pd.DataFrame(
        {
            "student_id": [f"SV{i:03d}" for i in range(n)],
            "diem_giua_ky": np.where(high, 8.5, 4.5) + rng.normal(0, 0.8, n),
            "ty_le_diem_danh": np.clip(np.where(high, 0.92, 0.62) + rng.normal(0, 0.08, n), 0, 1),
            "so_gio_hoc_tuan": rng.uniform(2, 14, n),
            "gpa_previous": np.where(high, 3.3, 2.3) + rng.normal(0, 0.4, n),
        }
    )
    results = df.copy()
    results["cluster"] = np.where(high, 0, 1)
    return df, results


def _render_cluster(directory, role, *, selected, x_rows=None):
    df, results = _cluster_data()
    x = ((df[selected] - df[selected].mean()) / df[selected].std()).to_numpy()
    if x_rows is not None:
        x = x[:x_rows]
    at = run_script(
        directory,
        _CLUSTER_SCRIPT,
        session={
            "_t_df": df,
            "_t_role": role,
            "_t_sid": "SV001",
            "cluster_results_df": results,
            "cluster_selected_cols": selected,
            "cluster_X_processed": x,
            "cluster_k_optimal": 2,
        },
    )
    assert not at.exception, at.exception
    return {
        "titles": page_titles(at.main),
        "text": rendered_text(at.main),
        "expanders": expander_labels(at.main),
        "metrics": {m.label: m.value for m in at.metric},
        "captions": [c.value for c in at.caption],
        "warnings": [w.value for w in at.warning],
        "selected": list(at.session_state["cluster_selected_cols"]),
    }


@pytest.fixture(scope="module")
def cluster_views(tmp_path_factory):
    directory = tmp_path_factory.mktemp("cluster")
    # Sinh viên: 2 đặc trưng (biểu đồ cột đối sánh). Giảng viên: tự chọn đặc trưng mặc định (radar).
    return {
        "student": _render_cluster(directory, STUDENT, selected=_CLUSTER_FEATURES[:2]),
        "student_stale": _render_cluster(directory, STUDENT, selected=_CLUSTER_FEATURES[:2], x_rows=10),
        "lecturer": _render_cluster(directory, LECTURER, selected=_CLUSTER_FEATURES),
    }


def test_clustering_page_title_and_technical_guide_follow_role(cluster_views):
    student, lecturer = cluster_views["student"], cluster_views["lecturer"]
    assert student["titles"] == ["Nhóm học tập của bạn"]
    assert not any(label.startswith("Hướng dẫn chi tiết từng bước") for label in student["expanders"])
    assert lecturer["titles"] == ["Phân cụm & Gợi ý"]
    assert any(label.startswith("Hướng dẫn chi tiết từng bước") for label in lecturer["expanders"])


def test_clustering_student_kpis_show_own_group_not_cluster_count(cluster_views):
    """Thẻ KPI 'Số cụm (k)' chỉ dành Giảng viên/Admin — Sinh viên xem nhóm học tập của chính mình."""
    student, lecturer = cluster_views["student"]["metrics"], cluster_views["lecturer"]["metrics"]
    assert student.get("Nhóm học tập của bạn") == "Cụm 0"
    assert "Số cụm (k)" not in student and "Dataset" not in student
    assert lecturer.get("Số cụm (k)") == "2"


def test_clustering_student_view_has_no_cosine_or_kmeans_button_jargon(cluster_views):
    """Mục bạn học tương tự hiển thị cho Sinh viên không nhắc 'cosine'; khi dữ liệu phân cụm đã cũ, Sinh viên
    được bảo liên hệ Giảng viên chứ không được chỉ tới nút 'Chạy Phân cụm K-Means' mà họ không có quyền bấm."""
    student, stale = cluster_views["student"], cluster_views["student_stale"]
    assert "Bạn học có hồ sơ tương tự" in student["text"]
    assert "cosine" not in student["text"].lower()
    assert "Chạy Phân cụm K-Means" not in student["text"]
    assert any("liên hệ Giảng viên" in w for w in stale["warnings"]), stale["warnings"]
    assert "Chạy Phân cụm K-Means" not in stale["text"]
    # Đối chứng: nút đó chỉ có ở trang của Giảng viên.
    assert "Chạy Phân cụm K-Means" in cluster_views["lecturer"]["text"]


def test_clustering_legend_has_no_english_jargon_parentheticals(cluster_views):
    """'(Cluster Profiles)', '(Grouped Bar Chart)', '(Benchmark)' là chú thích tiếng Anh kỹ thuật không cần thiết."""
    assert len(cluster_views["lecturer"]["selected"]) >= 3, "Cần ≥ 3 đặc trưng để dựng biểu đồ radar"
    for name in ("student", "lecturer"):
        text = cluster_views[name]["text"]
        assert "Chú thích đồ thị" in text
        for jargon in ("(Cluster Profiles)", "(Grouped Bar Chart)", "(Benchmark)"):
            assert jargon not in text, (name, jargon)


def test_clustering_interpretation_panel_uses_feature_labels_not_raw_columns(cluster_views):
    """Thẻ 'Diễn giải cụm' (Giảng viên/Admin) từng hiện thẳng tên cột ("Mạnh: final_score, gpa_previous")
    thay vì nhãn thân thiện qua feature_label() — phát hiện qua ảnh chụp màn hình thật."""
    from dss.core.data_helpers import feature_label

    lecturer = cluster_views["lecturer"]
    # Bộ lọc hiển thị có thể bỏ emoji đầu dòng ("✅ Mạnh:" -> "Mạnh:"), nên so khớp phần chữ.
    lines = [(m.group(1), m.group(2)) for c in lecturer["captions"] if (m := re.match(r"^\W*(Mạnh|Yếu):(.*)$", c))]
    assert {kind for kind, _ in lines} == {"Mạnh", "Yếu"}, lecturer["captions"]
    labels = {feature_label(c) for c in lecturer["selected"]}
    for _kind, shown in lines:
        assert {part.strip() for part in shown.split(",")} <= labels, shown
        assert not any(col in shown for col in lecturer["selected"]), shown


# --------------------------------------------------------------------------- Hướng nghiệp
_ADVISORY_SCRIPT = """
import streamlit as st
from dss.tabs.advisory import student_advisory_tab

student_advisory_tab(st.session_state["_t_df"], role=st.session_state["_t_role"], current_student_id="SV001")
"""


def test_advisory_page_title_follows_role_without_cdss_name(tmp_path, monkeypatch):
    """Đã bỏ tên hệ thống tiếng Anh '(Career Decision Support System)' / 'CDSS' khỏi tiêu đề CẢ hai vai trò."""
    monkeypatch.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
    df = pd.DataFrame({"student_id": ["SV001", "SV002"], "diem_giua_ky": [7.0, 5.0], "ty_le_diem_danh": [0.9, 0.7]})
    titles = {}
    for role in (STUDENT, LECTURER):
        at = run_script(tmp_path, _ADVISORY_SCRIPT, session={"_t_df": df, "_t_role": role}, timeout=60)
        assert not at.exception, at.exception
        titles[role] = page_titles(at.main)
        page = " ".join(rendered_strings(at.main)[:3])
        assert "Career Decision Support System" not in page and "CDSS" not in page
    assert titles == {STUDENT: ["Hướng nghiệp của bạn"], LECTURER: ["Định hướng nghề nghiệp"]}


# --------------------------------------------------------------------------- Giải thích bài học
_EXPLAINER_SCRIPT = """
import streamlit as st
from dss.tabs.learning_explainer_tab import learning_explainer_tab

learning_explainer_tab(None, role=st.session_state["_t_role"], current_student_id="SV001", llm_integration=None)
"""


def _lesson():
    return SimpleNamespace(
        course_id="CS301",
        title="Hồi quy tuyến tính",
        lesson_id="L1",
        topic_id="T1",
        ai_enabled=True,
        learning_outcome="Hiểu hồi quy tuyến tính",
        socratic_allowed=False,
        quiz_allowed=True,
        supplementary_allowed=False,
    )


def test_learning_explainer_page_title_follows_role_without_cms_acronym(tmp_path, monkeypatch):
    """Đã bỏ '(CMS)' khỏi tiêu đề CẢ Giảng viên/Admin lẫn Sinh viên."""
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    titles = {}
    for role in (STUDENT, LECTURER):
        at = run_script(tmp_path, _EXPLAINER_SCRIPT, session={"_t_role": role}, timeout=60)
        assert not at.exception, at.exception
        titles[role] = page_titles(at.main)
    assert titles == {STUDENT: ["Giải thích bài học"], LECTURER: ["Giải thích bài giảng"]}


def test_learning_explainer_student_empty_state_has_no_cms_wording(tmp_path, monkeypatch):
    """`CMS_ONLY`/`CMS_PLUS_SUPPLEMENTARY` là hằng nội bộ — nhưng chữ Sinh viên đọc được không nhắc "CMS"."""
    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))  # kho bài giảng trống
    at = run_script(tmp_path, _EXPLAINER_SCRIPT, session={"_t_role": STUDENT})
    assert not at.exception, at.exception
    text = rendered_text(at.main)
    assert "Chưa có bài giảng nào để giải thích." in text
    assert "CMS" not in text


def test_learning_explainer_quiz_without_lesson_content_has_no_cms_wording(tmp_path, monkeypatch):
    """Bài học chưa đủ nội dung để tạo quiz: thông báo cho Sinh viên không nhắc "CMS"."""
    from dss.tabs import learning_explainer_tab as let

    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(
        let,
        "cms_repository",
        SimpleNamespace(list_lessons=lambda: [_lesson()], retrieve_lesson_content=lambda *a, **k: []),
    )
    at = run_script(tmp_path, _EXPLAINER_SCRIPT, session={"_t_role": STUDENT})
    assert not at.exception, at.exception
    at.button(key="explainer_gen_quiz").click().run()
    assert not at.exception, at.exception
    assert [w.value for w in at.warning] == ["Chưa đủ nội dung bài giảng để tạo câu hỏi luyện tập cho bài này."]
    assert "CMS" not in rendered_text(at.main)


# --------------------------------------------------------------------------- Trợ lý AI
_AI_SCRIPT = """
import streamlit as st
from dss.tabs.ai_advisor import ai_advisor_tab

ai_advisor_tab(None, None, role=st.session_state["_t_role"], current_student_id="SV001")
"""


def test_ai_advisor_page_title_follows_role_without_llm_rag_names(tmp_path, monkeypatch):
    """Tiêu đề trang khớp nhãn điều hướng 'Kế hoạch học tập' của Sinh viên; Giảng viên/Admin thấy 'Tư vấn'
    (không còn 'Tư vấn — AI (LLM)' và '(RAG)' — tên công nghệ nội bộ)."""
    from dss.tabs import learning_plan_workspace

    monkeypatch.delenv("EDUDSS_ENGINE_URL", raising=False)
    monkeypatch.setattr(learning_plan_workspace, "render_learning_plan_workspace", lambda df: None)
    titles, headers = {}, {}
    for role in (STUDENT, LECTURER):
        at = run_script(tmp_path, _AI_SCRIPT, session={"_t_role": role})
        assert not at.exception, at.exception
        titles[role] = page_titles(at.main)
        headers[role] = rendered_text(at.main)
    assert titles == {STUDENT: ["Kế hoạch học tập của bạn"], LECTURER: ["Tư vấn"]}
    for text in headers.values():
        assert "(LLM)" not in text and "(RAG)" not in text


# --------------------------------------------------------------------------- Trang chủ Sinh viên
_HOME_SCRIPT = """
import streamlit as st
from dss.tabs.home import _render_student_home_dashboard

_render_student_home_dashboard(st.session_state["_t_wh"], "SV001", st.session_state["_t_df"])
"""


class _FakePipeline:
    def predict(self, frame):
        return np.array([7.2] * len(frame))


def test_home_student_factor_card_has_no_shap_wording(tmp_path, monkeypatch):
    """'SHAP' là tên thuật toán giải thích mô hình — thẻ 'Yếu tố ảnh hưởng' trên Trang chủ Sinh viên không nhắc
    tới, cả khi đã có phân tích lẫn khi chưa có mô hình."""
    from dss.core.warehouse import DataWarehouse
    from dss.tabs import home

    df = pd.DataFrame(
        {
            "student_id": ["SV001", "SV002", "SV003"],
            "diem_giua_ky": [6.0, 7.5, 8.0],
            "ty_le_diem_danh": [0.7, 0.9, 0.95],
            "diem_ky_sau": [6.5, 7.8, 8.3],
        }
    )
    features = ["diem_giua_ky", "ty_le_diem_danh"]
    explanation = [SimpleNamespace(feature_names=features, values=[0.4, -0.3])]
    session = {"_t_df": df, "_t_wh": DataWarehouse(base_path=str(tmp_path / "wh"))}
    cards = {}
    for state in ("with_model", "no_model"):
        resolved = (
            {"status": "ok", "hub_type": "reg", "feature_cols": features, "pipeline": _FakePipeline()}
            if state == "with_model"
            else {"status": "empty"}
        )
        monkeypatch.setattr(home, "resolve_production_for_prediction", lambda *a, _r=resolved, **k: _r)
        monkeypatch.setattr(home, "compute_shap_local_explanation", lambda *a, **k: (explanation, None))
        at = run_script(tmp_path, _HOME_SCRIPT, session=session)
        assert not at.exception, at.exception
        card = find_block(at.main, "student_home_card_factors")
        assert card is not None
        cards[state] = rendered_text(card)
        assert "SHAP" not in rendered_text(at.main), state
    assert "Yếu tố ảnh hưởng đến điểm dự báo" in cards["with_model"]
    assert "Đang kéo điểm của bạn xuống" in cards["with_model"]  # có phân tích thật
    assert "Chưa có phân tích yếu tố ảnh hưởng." in cards["no_model"]
