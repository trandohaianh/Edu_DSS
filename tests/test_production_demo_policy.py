"""Audit 2026-09 — Production Demo Policy correction: "explicitly labeled Demo"
or "user-confirmed Demo" is NOT sufficient for production. In EDUDSS_MODE=
REAL_LMS, no demo/simulated/synthetic path may be reachable — only an honest
NOT_CONFIGURED/UNAVAILABLE state. DEMO_SYNTHETIC (default, dev/test) keeps
100% of its existing behavior; these tests only assert the NEW REAL_LMS gate.

Classification (see conversation for full per-file investigation):
- ai_advisor.py 3 demo call sites -> WERE PRODUCTION_REACHABLE -> now gated
- main.py synthetic auto-bootstrap -> WAS PRODUCTION_REACHABLE (root cause of
  most downstream "Demo" labels) -> now gated
- warehouse_tab.py 2 sample/sync buttons -> WERE PRODUCTION_REACHABLE -> now gated
- advisory.py "Hồ sơ minh họa (dữ liệu mô phỏng)" badge (profile section) ->
  honest data-provenance label reflecting df.attrs['data_source_type'], not a
  demo-mode feature -> INTERNAL_ONLY, no gating needed (verified: only shows
  "DEMO" when data actually is synthetic, which after the main.py fix can no
  longer happen in REAL_LMS)
- advisory.py Career Advisor's LMS/CMS-backed ranking/profile-enrichment path
  (get_lms_repository()/get_cms_repository(), both called with NO mode arg ->
  always defaulted to MODE_DEMO regardless of EDUDSS_MODE) -> CORRECTION: this
  WAS mis-classified earlier as "INTERNAL_ONLY" — re-investigated after a live
  screenshot showed raw engineering-status badges ("LMS Connector: IMPLEMENTED",
  "Tích hợp ngoài: FUTURE REAL INTEGRATION", "CMS Repository: IMPLEMENTED",
  "Học liệu mở: PARTIAL") rendering directly on the Student Career Advisor page.
  Root cause: RealConnectorLMSRepository.get_student_learning_summary() itself
  silently delegates to DemoLMSRepository internally (no real LMS integration
  exists yet) -> WAS PRODUCTION_REACHABLE silent demo fallback -> now gated:
  the whole feature shows an honest "chưa khả dụng" message in REAL_LMS mode;
  the raw IMPLEMENTED/PARTIAL/FUTURE REAL INTEGRATION badges (dev/thesis
  progress notes, not user-facing information) are removed entirely and the
  block is hidden from Sinh viên regardless of mode.
- ml_hub.py synthetic banner -> same as above, INTERNAL_ONLY; also fixed a
  hardcoded raw column name inside its message text
- knowledge_base.py "Tri thức Mẫu (Demo)" tab -> Admin-only inspection view;
  the actual retrieval-time exclusion of unverified demo docs from student-
  facing RAG in REAL_LMS mode already existed (core/models.py:
  find_relevant_documents_rag, verified intact: status=="APPROVED" and
  source_verified required) -> INTERNAL_ONLY, no gating needed

Follow-up audit (2026-09, user-supplied verified facts pass):
- llm_gateway.py LLMGateway.stream_generate() had TWO more PRODUCTION_REACHABLE
  demo-fallback paths, found only by reading runtime behavior (not source
  scanning alone): (1) semaphore-acquire timeout under concurrency pressure ->
  silently switched the whole fallback chain to ["demo"]; (2) full provider
  chain exhaustion (no provider had a usable key) -> same canned "Chế độ Cố
  vấn Sư phạm Demo" text. Both were reachable regardless of EDUDSS_MODE, and
  both were disclosed as "Demo" in the text -- which the corrected policy says
  is NOT sufficient. Both now gated: in REAL_LMS, yield an honest
  unavailable/overloaded message and return, instead of fabricated content.
- admin_settings.py "Tích hợp LMS & CMS Giáo dục" block was WORSE than a
  labeled demo -- it claimed "🟢 Trực tuyến (Live Webhook & REST Connector sẵn
  sàng)" with a fabricated webhook URL and a fake "Secret Key" as if a real LMS
  connection existed, with NO "demo"/"giả lập" disclosure anywhere near it,
  while its only button just called generate_lms_data() (synthetic). This was
  misleading in EVERY environment, not only REAL_LMS -> rewritten to an honest
  "chưa kết nối LMS/CMS ngoài thực tế" status; the sync button (renamed to
  make clear it loads simulated data) is now hidden entirely in REAL_LMS mode.
- warehouse_tab.py "LMS Realtime Live Push & Webhook Stream" panel already
  disclosed "giả lập" honestly in its own labels, but can overwrite the
  CURRENTLY OPEN dataset with random fake grades/attendance -- too invasive to
  leave reachable in REAL_LMS even with honest labeling -> now hidden in
  REAL_LMS mode.

Cách kiểm: các tab được dựng THẬT bằng AppTest (cả `dss/main.py` với đăng nhập giả — xem
tests/fixtures/main_app_d.py) ở hai chế độ REAL_LMS và DEMO_SYNTHETIC; test khẳng định đường Demo/mô phỏng
biến mất (nút không tồn tại, hàm sinh nội dung giả không được gọi) ở REAL_LMS, và vẫn còn ở DEMO_SYNTHETIC
(đối chứng: chính điều kiện chế độ quyết định, không phải nút bị xoá hẳn).
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from tests.fixtures.main_app_d import (
    ADMIN,
    LECTURER,
    STUDENT,
    expander_labels,
    rendered_text,
    run_main,
    run_script,
)


@pytest.fixture()
def real_lms_env(monkeypatch):
    monkeypatch.setenv("EDUDSS_MODE", "REAL_LMS")
    yield
    monkeypatch.delenv("EDUDSS_MODE", raising=False)


@pytest.fixture()
def demo_synthetic_env(monkeypatch):
    monkeypatch.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
    yield
    monkeypatch.delenv("EDUDSS_MODE", raising=False)


def test_ai_advisor_is_production_environment_detects_real_lms(real_lms_env):
    from dss.tabs.ai_advisor import _is_production_environment

    assert _is_production_environment() is True


def test_ai_advisor_is_production_environment_false_for_demo_synthetic(demo_synthetic_env):
    from dss.tabs.ai_advisor import _is_production_environment

    assert _is_production_environment() is False


def test_ai_advisor_is_production_environment_defaults_to_false_when_unset(monkeypatch):
    monkeypatch.delenv("EDUDSS_MODE", raising=False)
    from dss.tabs.ai_advisor import _is_production_environment

    assert _is_production_environment() is False


# Khoá bút danh giả (>= 32 byte) cho chế độ vận hành: REAL_LMS/production từ chối chạy khi thiếu khoá.
_TEST_PSEUDONYM_KEY = "k" * 40


# --------------------------------------------------------------------------- Trợ lý AI: 3 lối vào kế hoạch demo
_AI_ADVISOR_SCRIPT = """
import streamlit as st
from dss.tabs.ai_advisor import ai_advisor_tab

ai_advisor_tab(st.session_state["_t_df"], st.session_state["_t_llm"], role=st.session_state["_auth_role"], wh=None)
"""


class _NoProviderLLM:
    """llm_integration giả: không có khoá API nào (không provider nào sẵn sàng), không gọi mạng."""

    data_warehouse = None

    def get_api_key_from_secrets(self, provider):
        return None

    def _build_rag_query_from_weaknesses(self, weaknesses, student_profile=None):
        return "ke hoach hoc tap"


_RERUN_GUARD = "rerun-loop-guard"
_MAX_PROVIDER_LOOKUPS_PER_ACTION = 3


@pytest.fixture()
def ai_advisor_app(monkeypatch, tmp_path):
    """Tab Trợ lý AI của Giảng viên khi CHƯA có provider AI nào.

    Lưu ý hành vi hiện tại: khi chưa có provider, câu hỏi chat được giữ ở trạng thái "chờ" rồi `st.rerun()`;
    lần chạy lại xử lý lại đúng câu hỏi đó nên vòng chạy lại không tự dừng tới khi người dùng bấm nút. Bộ đếm
    `resolve_auto_provider` dưới đây cắt vòng đó sau vài lần (ném lỗi có dấu `_RERUN_GUARD`) để AppTest dừng
    được và đọc trang của lần chạy cuối; test vẫn đúng nếu sau này vòng lặp được sửa."""
    from dss.tabs import ai_advisor, learning_plan_workspace

    demo_calls: list = []
    lookups = {"count": 0}

    def _no_provider(_llm):
        lookups["count"] += 1
        if lookups["count"] > _MAX_PROVIDER_LOOKUPS_PER_ACTION:
            raise RuntimeError(_RERUN_GUARD)
        return None

    monkeypatch.setenv("EDUDSS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("EDUDSS_PSEUDONYM_KEY", _TEST_PSEUDONYM_KEY)
    monkeypatch.delenv("EDUDSS_ENGINE_URL", raising=False)
    monkeypatch.setattr(
        ai_advisor, "_build_demo_study_plan", lambda *a, **k: demo_calls.append(a) or ("Kế hoạch mô phỏng", [])
    )
    monkeypatch.setattr(ai_advisor, "_check_ollama_running", lambda: False)
    monkeypatch.setattr(ai_advisor, "predict_for_student", lambda *a, **k: {"value": 6.0, "source": "observed"})
    monkeypatch.setattr(ai_advisor.llm_service, "resolve_auto_provider", _no_provider)
    monkeypatch.setattr(
        ai_advisor.rag_service,
        "retrieve_unified_context",
        lambda *a, **k: {"status": "NO_RELEVANT_EVIDENCE", "message": None, "chunks": []},
    )
    monkeypatch.setattr(learning_plan_workspace, "render_learning_plan_workspace", lambda df: None)
    df = pd.DataFrame(
        {
            "student_id": ["SV001", "SV002", "SV003"],
            "diem_ky_nay": [5.0, 7.0, 8.0],
            "diem_giua_ky": [4.5, 7.0, 8.5],
            "ty_le_diem_danh": [0.6, 0.9, 0.95],
        }
    )

    def _check(at):
        unexpected = [e.message for e in at.exception if _RERUN_GUARD not in e.message]
        assert not unexpected, unexpected
        return at

    def open_tab(mode):
        monkeypatch.setenv("EDUDSS_MODE", mode)
        lookups["count"] = 0
        return _check(
            run_script(
                tmp_path,
                _AI_ADVISOR_SCRIPT,
                session={
                    "_t_df": df,
                    "_t_llm": _NoProviderLLM(),
                    "_authenticated": True,
                    "_auth_username": "gv1",
                    "_auth_role": LECTURER,
                },
                timeout=60,
            )
        )

    def click(at, key):
        lookups["count"] = 0
        return _check(at.button(key=key).click().run())

    return SimpleNamespace(open=open_tab, click=click, demo_calls=demo_calls)


def _button_keys(at):
    return {b.key for b in at.button}


def test_ai_advisor_demo_plan_paths_are_closed_in_real_lms(ai_advisor_app):
    """Cả 3 lối vào kế hoạch demo (_build_demo_study_plan) của tab Trợ lý AI — nút "Tạo kế hoạch nhanh (Demo)",
    nút "Tạo Kế hoạch Học tập" khi AI chưa sẵn sàng, khung chat khi AI chưa sẵn sàng — đều chỉ còn thông báo
    trung thực "chưa khả dụng" ở REAL_LMS, không có nút đề nghị chế độ mô phỏng."""
    app = ai_advisor_app
    at = app.open("REAL_LMS")
    assert "run_llm_demo" not in _button_keys(at)

    at = app.click(at, "run_llm")
    assert any("chưa khả dụng" in w.value for w in at.warning), [w.value for w in at.warning]
    assert "confirm_demo_mode" not in _button_keys(at)

    at = app.click(at, "sugg_q_2")
    assert any("Trợ lý AI hiện chưa khả dụng" in w.value for w in at.warning)
    assert "chat_cancel_unavailable" in _button_keys(at)
    assert "chat_confirm_demo" not in _button_keys(at)
    assert app.demo_calls == []


def test_ai_advisor_demo_plan_needs_explicit_choice_in_demo_synthetic(ai_advisor_app):
    """Đối chứng DEMO_SYNTHETIC: 3 lối vào vẫn còn, và chỉ sinh kế hoạch mô phỏng khi người dùng tự chọn."""
    app = ai_advisor_app
    at = app.open("DEMO_SYNTHETIC")
    assert app.demo_calls == []

    at = app.click(at, "run_llm_demo")
    assert len(app.demo_calls) == 1

    at = app.click(at, "run_llm")
    assert len(app.demo_calls) == 1, "Chưa xác nhận thì không được tự rơi vào chế độ mô phỏng"
    at = app.click(at, "confirm_demo_mode")
    assert len(app.demo_calls) == 2

    at = app.click(at, "sugg_q_2")
    assert len(app.demo_calls) == 2
    at = app.click(at, "chat_confirm_demo")
    assert not at.exception, [e.message for e in at.exception]
    assert len(app.demo_calls) == 3


# --------------------------------------------------------------------------- main.py: tự nạp dữ liệu mô phỏng
@pytest.mark.parametrize(
    ("env", "synthetic_expected"),
    [
        ({"EDUDSS_MODE": "REAL_LMS"}, False),
        ({"EDUDSS_ENV": "production", "EDUDSS_MODE": None, "EDUDSS_PSEUDONYM_KEY": _TEST_PSEUDONYM_KEY}, False),
        ({"EDUDSS_MODE": "DEMO_SYNTHETIC"}, True),
    ],
    ids=["real_lms", "env_production", "demo_synthetic"],
)
def test_main_bootstraps_synthetic_dataset_only_when_allowed(monkeypatch, tmp_path, env, synthetic_expected):
    """dss/main.py: phiên chưa có dữ liệu chỉ được tự nạp bộ dữ liệu mô phỏng khi chế độ cho phép; ở
    production/REAL_LMS phải báo trung thực "chưa có dữ liệu" thay vì âm thầm tạo dữ liệu giả cho phiên đó."""
    at, calls = run_main(monkeypatch, tmp_path, role=ADMIN, username="admin1", env=env)
    assert not at.exception, at.exception
    if synthetic_expected:
        assert calls["generate_data"] == [((), {"n_students": 20000, "random_state": 42})]
        assert at.session_state["current_dataset_id"] == "sample_data_lms_scale_v1"
    else:
        assert "generate_data" not in calls
        assert at.session_state["current_df"] is None
        assert any("Chưa kết nối dữ liệu LMS" in i.value for i in at.info)


# --------------------------------------------------------------------------- Kho dữ liệu
_WAREHOUSE_SCRIPT = """
import streamlit as st
from dss.core.warehouse import DataWarehouse
from dss.tabs.warehouse_tab import warehouse_tab

warehouse_tab(DataWarehouse(base_path=st.session_state["_t_wh"]), role="Admin")
"""


@pytest.fixture()
def warehouse_views(monkeypatch, tmp_path):
    views = {}
    for mode in ("REAL_LMS", "DEMO_SYNTHETIC"):
        monkeypatch.setenv("EDUDSS_MODE", mode)
        at = run_script(
            tmp_path,
            _WAREHOUSE_SCRIPT,
            session={"_t_wh": str(tmp_path / "wh"), "_authenticated": True, "_auth_role": ADMIN, "_auth_username": "a"},
        )
        assert not at.exception, at.exception
        views[mode] = {
            "buttons": _button_keys(at),
            "expanders": expander_labels(at.main),
            "text": rendered_text(at.main),
        }
    return views


def test_warehouse_tab_sample_and_sync_buttons_hidden_in_real_lms(warehouse_views):
    """Hai nút nạp dữ liệu mẫu/giả lập là công cụ DEV/TEST — người dùng thật không được có cách tự bơm dữ liệu
    tổng hợp vào phiên làm việc, kể cả Giảng viên/Admin."""
    real, demo = warehouse_views["REAL_LMS"], warehouse_views["DEMO_SYNTHETIC"]
    assert not {"wh_sample_data_btn", "wh_sync_lms_btn"} & real["buttons"]
    assert "nạp dữ liệu mẫu/giả lập đã bị tắt" in real["text"]
    assert {"wh_sample_data_btn", "wh_sync_lms_btn"} <= demo["buttons"]


def test_knowledge_base_demo_docs_excluded_from_retrieval_in_real_lms_mode():
    """Xác nhận lại (KHÔNG audit lại từ đầu) rằng cơ chế loại trừ tài liệu demo
    chưa duyệt khỏi truy xuất RAG trong REAL_LMS vẫn còn nguyên vẹn — đây là
    lý do tab "Tri thức Mẫu (Demo)" ở knowledge_base.py được xếp loại
    INTERNAL_ONLY (chỉ Admin xem, không phải đường dẫn Demo lộ ra người dùng)."""
    import dss.config as dss_config

    dss_config._ensure_local_llm_libs()
    from dss.core.models import MultiAIProvider

    provider = MultiAIProvider()
    docs = provider.knowledge_base["documents"]
    unverified_or_draft = [d for d in docs if d.get("status") != "APPROVED" or not d.get("source_verified")]
    assert len(unverified_or_draft) > 0, "Cần có ít nhất 1 tài liệu chưa duyệt để test này có ý nghĩa"

    results = provider.find_relevant_documents_rag("cách học tập hiệu quả", top_k=19, mode="REAL_LMS")
    result_ids = {r.get("id") for r in results}
    unverified_ids = {d["id"] for d in unverified_or_draft}
    assert result_ids.isdisjoint(unverified_ids), "Tài liệu demo chưa duyệt vẫn lọt vào kết quả truy xuất REAL_LMS"


def test_is_production_environment_moved_to_shared_data_helpers():
    """`is_production_environment()` giờ có 1 điểm định nghĩa DUY NHẤT ở
    dss/core/data_helpers.py — ai_advisor.py và advisory.py đều import lại từ
    đây (không định nghĩa lặp), tránh lệch định nghĩa "production" giữa các
    module khi audit sau này."""
    from dss.core.data_helpers import is_production_environment
    from dss.tabs.advisory import _is_production_environment as advisory_ref
    from dss.tabs.ai_advisor import _is_production_environment as ai_advisor_ref

    assert ai_advisor_ref is is_production_environment
    assert advisory_ref is is_production_environment


# --------------------------------------------------------------------------- Hướng nghiệp
_ADVISORY_SCRIPT = """
import streamlit as st
from dss.tabs.advisory import student_advisory_tab

student_advisory_tab(st.session_state["_t_df"], role=st.session_state["_t_role"], current_student_id="SV001")
"""
_ADVISORY_DF = pd.DataFrame(
    {"student_id": ["SV001", "SV002"], "diem_giua_ky": [7.0, 5.0], "ty_le_diem_danh": [0.9, 0.7]}
)


@pytest.fixture(scope="module")
def advisory_demo_views(tmp_path_factory):
    """Trang hướng nghiệp dựng đầy đủ ở DEMO_SYNTHETIC cho Sinh viên và Giảng viên."""
    directory = tmp_path_factory.mktemp("advisory")
    views = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("EDUDSS_MODE", "DEMO_SYNTHETIC")
        for role in (STUDENT, LECTURER):
            at = run_script(directory, _ADVISORY_SCRIPT, session={"_t_df": _ADVISORY_DF, "_t_role": role}, timeout=60)
            assert not at.exception, at.exception
            views[role] = {"text": rendered_text(at.main), "tabs": len(at.tabs)}
    return views


def test_advisory_career_advisor_blocked_in_real_lms_mode(real_lms_env, tmp_path, monkeypatch):
    """Career Advisor phụ thuộc get_lms_repository()/get_cms_repository() — RealConnectorLMSRepository hiện vẫn tự
    uỷ quyền sang DemoLMSRepository bên trong (chưa có kết nối LMS thật). Hiển thị dữ liệu đó như Hướng nghiệp
    thật trong REAL_LMS là 1 đường dẫn Demo ẩn (silent fallback) — phải bị chặn TRƯỚC khi đọc dữ liệu/xếp hạng."""
    from dss.tabs import advisory

    def _must_not_run(*_a, **_k):
        raise AssertionError("REAL_LMS không được chạm tới nguồn LMS/CMS mô phỏng hay xếp hạng nghề")

    monkeypatch.setenv("EDUDSS_PSEUDONYM_KEY", _TEST_PSEUDONYM_KEY)
    for name in ("get_lms_repository", "get_cms_repository", "rank_careers", "enrich_career_profile_with_lms_cms"):
        monkeypatch.setattr(advisory, name, _must_not_run)
    for role in (STUDENT, LECTURER):
        at = run_script(tmp_path, _ADVISORY_SCRIPT, session={"_t_df": _ADVISORY_DF, "_t_role": role})
        assert not at.exception, at.exception
        assert any("chưa khả dụng" in w.value for w in at.warning), role
        assert not at.tabs and not at.selectbox, role


def test_advisory_lms_cms_badges_no_longer_leak_raw_engineering_status(advisory_demo_views):
    """Badge "LMS Connector: IMPLEMENTED"/"Tích hợp ngoài: FUTURE REAL INTEGRATION"/"CMS Repository: IMPLEMENTED"/
    "Học liệu mở: PARTIAL" là ghi chú tiến độ phát triển (dev/thesis), không phải thông tin cho người dùng cuối —
    không được hiển thị cho vai trò nào."""
    for role, view in advisory_demo_views.items():
        assert view["tabs"] >= 7, role  # trang dựng đầy đủ (7 tab chính, có tab lồng bên trong)
        for banned in ("IMPLEMENTED", "FUTURE REAL INTEGRATION", "PARTIAL", "LMS Connector", "CMS Repository"):
            assert banned not in view["text"], (role, banned)


def test_advisory_lms_cms_data_source_block_hidden_from_student(advisory_demo_views):
    """Khối 'Nguồn dữ liệu học tập' / 'Nguồn nội dung khuyến nghị' (nguồn gốc dữ liệu LMS/CMS) chỉ dành Giảng
    viên/Admin — Sinh viên không cần thấy (không có giá trị hành động, chỉ có ý nghĩa vận hành/quản trị)."""
    student, lecturer = advisory_demo_views[STUDENT]["text"], advisory_demo_views[LECTURER]["text"]
    for block in ("Nguồn dữ liệu học tập", "Nguồn nội dung khuyến nghị"):
        assert block in lecturer, block
        assert block not in student, block


def test_llm_gateway_semaphore_timeout_honest_in_real_lms(monkeypatch, real_lms_env):
    """Bug tìm được bằng cách đọc runtime behavior (không chỉ source): khi hết
    chỗ trong hàng đợi đồng thời (MAX_CONCURRENT_REQUESTS), gateway TRƯỚC ĐÂY
    luôn âm thầm chuyển sang chuỗi provider ["demo"] và trả về 1 kế hoạch học
    tập bịa đặt — dù có nhãn "Demo" nhưng vẫn là nội dung không có thật, không
    được phép trong REAL_LMS theo yêu cầu chỉnh sửa chính sách Demo."""
    from dss.services import llm_gateway

    gw = llm_gateway.LLMGateway()
    monkeypatch.setattr(llm_gateway._GATEWAY_SEMAPHORE, "acquire", lambda timeout=None: False)

    chunks = list(
        gw.stream_generate(
            prompt="Cần kế hoạch học tập môn Toán",
            user_id="sv_test_overload",
            role="Sinh viên",
        )
    )
    full_text = "".join(chunks)
    assert "quá tải" in full_text.lower()
    assert "Demo" not in full_text
    assert "Kế hoạch học tập khuyến nghị" not in full_text


def test_llm_gateway_provider_chain_exhausted_honest_in_real_lms(monkeypatch, real_lms_env):
    """Khi TOÀN BỘ chuỗi fallback provider không có key hợp lệ (kể cả demo
    candidate cuối cùng), REAL_LMS phải nhận thông báo trung thực, không phải
    kế hoạch học tập bịa đặt gắn nhãn 'Demo'."""
    from dss.services import llm_gateway

    gw = llm_gateway.LLMGateway()
    monkeypatch.setattr(
        gw,
        "resolve_active_provider_and_model",
        lambda **kwargs: ("demo", None, None),
    )
    chunks = list(
        gw.stream_generate(
            prompt="Cần kế hoạch học tập môn Toán",
            user_id="sv_test_no_provider",
            role="Sinh viên",
        )
    )
    full_text = "".join(chunks)
    assert "chưa khả dụng" in full_text.lower()
    assert "Kế hoạch học tập khuyến nghị" not in full_text


def test_llm_gateway_demo_fallback_unchanged_in_demo_synthetic_mode(demo_synthetic_env):
    """Đối chứng: hành vi Demo fallback trong DEMO_SYNTHETIC (mặc định, dev/
    test) phải giữ nguyên 100% như trước — chỉ REAL_LMS mới bị chặn."""
    from dss.services import llm_gateway

    gw = llm_gateway.LLMGateway()
    chunks = list(
        gw.stream_generate(
            prompt="Cần kế hoạch học tập môn Toán",
            user_id="sv_test_demo_ok",
            role="Sinh viên",
            provider="demo",
        )
    )
    full_text = "".join(chunks)
    assert "Kế hoạch học tập" in full_text or "khuyến nghị" in full_text


def test_llm_gateway_overload_message_does_not_claim_personalization(demo_synthetic_env, monkeypatch):
    """E-2: khi hết chỗ hàng đợi (DEMO_SYNTHETIC), thông báo chuyển sang Demo
    Mode TRƯỚC ĐÂY ghi "...Demo Mode cá nhân hóa..." — nội dung demo phía sau
    KHÔNG hề phụ thuộc student_weaknesses/predicted_gpa (cố định 100%), nên chữ
    "cá nhân hóa" là bịa đặt, không đúng bản chất phản hồi."""
    from dss.services import llm_gateway

    gw = llm_gateway.LLMGateway()
    monkeypatch.setattr(llm_gateway._GATEWAY_SEMAPHORE, "acquire", lambda timeout=None: False)

    chunks = list(
        gw.stream_generate(
            prompt="Cần kế hoạch học tập môn Toán",
            user_id="sv_test_overload_demo",
            role="Sinh viên",
        )
    )
    full_text = "".join(chunks)
    assert "demo mode cá nhân hóa" not in full_text.lower()


def test_llm_gateway_demo_text_discloses_it_is_generic_not_personalized(demo_synthetic_env):
    """E-2: nội dung demo_text (kế hoạch 4 tuần cố định) phải tự ghi rõ ngay từ
    đầu là KHÔNG được tạo riêng cho sinh viên này — trước đây chỉ có 1 ghi chú mơ
    hồ ở cuối ("tạo tự động bởi hệ thống gợi ý quy tắc nội bộ"), không nói rõ là
    KHÔNG cá nhân hóa / không có mô hình AI khả dụng."""
    from dss.services import llm_gateway

    gw = llm_gateway.LLMGateway()
    chunks = list(
        gw.stream_generate(
            prompt="Cần kế hoạch học tập môn Toán",
            user_id="sv_test_demo_disclosure",
            role="Sinh viên",
            provider="demo",
        )
    )
    full_text = "".join(chunks)
    assert "không có mô hình ai khả dụng" in full_text.lower()
    assert "không được tạo cho riêng bạn" in full_text.lower() or "không được tạo riêng" in full_text.lower()


_INTEGRATION_SCRIPT = """
from dss.tabs.admin_settings import admin_integration_tab

admin_integration_tab()
"""


@pytest.mark.parametrize("mode", ["DEMO_SYNTHETIC", "REAL_LMS"])
def test_admin_integration_page_no_longer_claims_fake_live_connection(monkeypatch, tmp_path, mode):
    """Trang tích hợp TRƯỚC ĐÂY hiển thị "🟢 Trực tuyến (Live Webhook & REST Connector sẵn sàng)" kèm 1 webhook
    URL + Secret Key GIẢ — như đã có kết nối LMS thật trong khi nút hành động chỉ nạp dữ liệu mô phỏng. Đây là
    claim sai sự thật ở MỌI môi trường; nút nạp dữ liệu mô phỏng chỉ còn ở chế độ không phải production."""
    monkeypatch.setenv("EDUDSS_MODE", mode)
    at = run_script(
        tmp_path, _INTEGRATION_SCRIPT, session={"_authenticated": True, "_auth_role": ADMIN, "_auth_username": "a"}
    )
    assert not at.exception, at.exception
    text = rendered_text(at.main)
    assert "chưa kết nối với một LMS/CMS bên ngoài thực tế" in text
    for fake_claim in ("Trực tuyến", "Live Webhook", "Secret Key", "edudss_live_secret_2026"):
        assert fake_claim not in text, fake_claim
    sync_buttons = [b for b in at.button if b.key == "admin_lms_sync_btn"]
    if mode == "REAL_LMS":
        assert not sync_buttons
        assert "Đã tắt trong môi trường vận hành" in text
    else:
        assert [b.label for b in sync_buttons] == ["Nạp dữ liệu LMS mô phỏng"]


def test_warehouse_tab_lms_live_push_panel_hidden_in_real_lms_mode(warehouse_views):
    """Panel 'LMS Realtime Live Push' đã ghi rõ 'giả lập' nhưng ghi đè trực tiếp lên dataset đang mở bằng giá trị
    ngẫu nhiên — không phù hợp để bật trong REAL_LMS dù có gắn nhãn, vì có thể làm hỏng dữ liệu lớp học thật."""
    real, demo = warehouse_views["REAL_LMS"], warehouse_views["DEMO_SYNTHETIC"]
    assert not any("LMS Realtime Live Push" in label for label in real["expanders"])
    assert not {"wh_push_moodle_btn", "wh_push_canvas_btn"} & real["buttons"]
    assert any("LMS Realtime Live Push" in label for label in demo["expanders"])
    assert {"wh_push_moodle_btn", "wh_push_canvas_btn"} <= demo["buttons"]


def test_synthetic_gates_close_for_env_production_not_only_real_lms(monkeypatch):
    """C1.1: the same gates must also close when production is selected via EDUDSS_ENV."""
    from dss.core.runtime_mode import synthetic_data_allowed

    monkeypatch.delenv("EDUDSS_MODE", raising=False)
    monkeypatch.setenv("EDUDSS_ENV", "production")
    assert synthetic_data_allowed() is False
    monkeypatch.setenv("EDUDSS_ENV", "development")
    assert synthetic_data_allowed() is True
