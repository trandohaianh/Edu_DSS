"""Hồi quy cho các lỗi bảo mật sửa ở bước 7 (21/11/2026, nhóm A).

Mỗi test ứng với một phát hiện của đợt rà soát; xem docs/security/SECURITY_CHECKLIST.md.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import pytest

APP = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ chèn công thức Excel/CSV
def test_export_neutralizes_formula_cells_but_keeps_numbers():
    from dss.security.export_safety import neutralize_cell, safe_for_spreadsheet

    for bad in ("=HYPERLINK(\"http://x\",\"bấm\")", "+1+1", "-cmd", "@SUM(A1)", "\t=1"):
        assert neutralize_cell(bad).startswith("'")
    for ok in ("-5.2", "Bình thường", "", 3, None, "— không có"):
        assert neutralize_cell(ok) == ok
    df = pd.DataFrame({"=evil": ["=1+1", "an toàn"], "n": [-3, 4]})
    out = safe_for_spreadsheet(df)
    assert list(out.columns) == ["'=evil", "n"]
    assert out["'=evil"].tolist() == ["'=1+1", "an toàn"]
    assert out["n"].tolist() == [-3, 4]
    assert df.loc[0, "=evil"] == "=1+1"  # không sửa dữ liệu gốc


def test_lecturer_workbook_contains_no_formula():
    from dss.services import lecturer_reports as lr

    if lr._excel_engine() is None:
        pytest.skip("Không có xlsxwriter/openpyxl")
    data = lr.build_report_workbook({"x": pd.DataFrame({"Mã SV": ['=HYPERLINK("http://a","b")']})})
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "<f>" not in sheet


# ------------------------------------------------------------------ XSS
def test_badge_and_citation_always_escape():
    from dss.tabs import ui_kit

    assert "<script>" not in ui_kit.badge_html("<script>alert(1)</script>")
    assert "&lt;img" in ui_kit.source_citation_badge('<img src=x onerror="alert(1)">', section="Bài <b>")


def test_ai_plan_keeps_only_br_tags():
    from dss.tabs.ui_kit import markdown_keep_br_only

    out = markdown_keep_br_only('| a<br>b | <img src=x onerror=alert(1)> | c<BR/>d |\n> trích dẫn & ghi chú')
    assert out.count("<br>") == 2
    assert "<img" not in out and "&lt;img" in out
    assert "> trích dẫn &amp; ghi chú" in out


_XSS = "<img src=x onerror=alert(1)>"
_XSS_ESCAPED = "&lt;img src=x onerror=alert(1)&gt;"


def _assert_escaped(at, *, at_least: int) -> None:
    """Mã độc chỉ được xuất hiện ở dạng đã thoát trong các khối markdown cho phép HTML."""
    from tests.fixtures.tab_apps_c import unsafe_html

    html_blocks = unsafe_html(at)
    raw = [h for h in html_blocks if _XSS in h]
    assert not raw, f"Còn chèn thô dữ liệu vào HTML: {raw}"
    escaped = [h for h in html_blocks if _XSS_ESCAPED in h]
    assert len(escaped) >= at_least, f"Không thấy dữ liệu được hiển thị (đã thoát) ở các vị trí cần kiểm: {escaped}"


def test_warehouse_event_stream_and_training_history_escape_untrusted_values(monkeypatch):
    """Rà soát chỉ ra: sự kiện LMS (mã SV, mô tả) và tên mô hình trong lịch sử huấn luyện được chèn vào HTML."""
    from types import SimpleNamespace

    from dss.services.lms_live_sync import lms_live_sync_manager
    from tests.fixtures.tab_apps_c import FakeWarehouse, run_tab

    event = SimpleNamespace(
        source="Moodle", student_id=_XSS, event_type="grade", description=_XSS, timestamp="10:00", status="processed"
    )
    monkeypatch.setattr(lms_live_sync_manager, "get_event_history", lambda limit=5: [event])
    wh = FakeWarehouse(history={"training": [{"model_name": _XSS, "training_id": "t1", "trained_at": "hôm nay"}]})
    at = run_tab("dss.tabs.warehouse_tab", "warehouse_tab", (wh,), {"role": "Admin"}, login_role="Admin")
    assert not at.exception
    _assert_escaped(at, at_least=2)  # 1 dòng sự kiện + 1 mục lịch sử huấn luyện


def test_eda_correlation_card_escapes_target_column_name():
    from tests.fixtures.tab_apps_c import run_tab

    df = pd.DataFrame({"diem_giua_ky": [5.0, 6.5, 7.0, 8.5, 9.0], _XSS: [5.5, 6.0, 7.5, 8.0, 9.5]})
    at = run_tab(
        "dss.tabs.eda",
        "data_exploration_tab",
        (df,),
        login_role="Giảng viên / CVHT",
        session={"target_for_analysis": _XSS},
    )
    assert not at.exception
    _assert_escaped(at, at_least=1)


def test_ai_advisor_weaknesses_and_sources_escape_untrusted_values(monkeypatch):
    """Điểm yếu suy ra từ tên cột dữ liệu và tên nguồn RAG của câu trả lời AI đều được chèn vào HTML."""
    from dss.tabs import ai_advisor
    from tests.fixtures.tab_apps_c import render_ai_advisor

    monkeypatch.setattr(ai_advisor, "is_weakness", lambda col, value, avg: value < avg)
    df = pd.DataFrame(
        {"student_id": ["SV001", "SV002", "SV003"], "diem_ky_sau": [5.0, 7.0, 8.0], _XSS: [1.0, 8.0, 9.0]}
    )
    df.attrs["data_source_type"] = "uploaded"
    chat = [{"role": "assistant", "content": "Trả lời mẫu", "sources": [_XSS]}]
    at = render_ai_advisor(
        monkeypatch,
        df,
        role="Giảng viên / CVHT",
        session={"ai_chat_history_Giảng viên / CVHT_SV001": chat},
    )
    assert not at.exception
    _assert_escaped(at, at_least=2)  # danh sách điểm yếu + thẻ nguồn tham khảo


# ------------------------------------------------------------------ phân quyền
def test_undeclared_tab_is_hidden_from_everyone():
    from dss.core.roles import ROLES, filter_tabs_for_role

    for role in [*ROLES, "Platform Admin"]:
        assert "🧪 Trang chưa khai báo" not in filter_tabs_for_role(["🧪 Trang chưa khai báo"], role)


@pytest.mark.parametrize("fn_name", ["render_risk_analysis_tab", "render_reports_tab"])
def test_lecturer_pages_refuse_students_at_function_level(as_role, fn_name):
    from dss.tabs import lecturer_pages

    as_role("Sinh viên", student_id="SV001")
    with pytest.raises(PermissionError):
        getattr(lecturer_pages, fn_name)(None, None)


def test_lecturer_history_refuses_admin(as_role):
    from dss.tabs import lecturer_pages

    as_role("Admin")
    with pytest.raises(PermissionError):
        lecturer_pages.render_consultation_history_tab(None, "admin")


# ------------------------------------------------------------------ seed demo trong production
@pytest.mark.parametrize("env", [None, "production"])
def test_demo_seed_refuses_production(monkeypatch, env):
    from dss.db import seed

    if env is None:
        monkeypatch.delenv("EDUDSS_ENV", raising=False)
    else:
        monkeypatch.setenv("EDUDSS_ENV", env)

    def _never():
        raise AssertionError("Không được mở kết nối CSDL khi seed bị từ chối")

    monkeypatch.setattr(seed, "session_scope", _never)
    with pytest.raises(SystemExit):
        seed.run_seed()


# ------------------------------------------------------------------ log
def test_usernames_are_hashed_in_logs():
    from dss.security.log_redaction import redact_text

    out = redact_text("Đăng nhập thất bại (sai mật khẩu): username=nguyenvana role=Sinh viên")
    assert "nguyenvana" not in out
    assert re.search(r"username=u#[0-9a-f]{10}", out)
    assert redact_text("username=nguyenvana") == redact_text("username=NguyenVanA")  # cùng mã băm


# ------------------------------------------------------------------ triển khai
def test_proxy_overwrites_real_ip_and_app_reads_it():
    for caddy in ("deploy/production/Caddyfile", "deploy/standalone/Caddyfile", "deploy/cloud/edudss.caddy"):
        assert "header_up X-Real-IP {remote_host}" in (APP / caddy).read_text(encoding="utf-8"), caddy
    for compose in (
        "deploy/production/docker-compose.prod.yml",
        "deploy/standalone/docker-compose.yml",
        "deploy/cloud/docker-compose.yml",
    ):
        text = (APP / compose).read_text(encoding="utf-8")
        assert "EDUDSS_CLIENT_IP_HEADER: X-Real-IP" in text, compose
        assert re.search(r"image: caddy:[0-9.]+-alpine@sha256:[0-9a-f]{64}", text), f"{compose}: Caddy chưa ghim"


# ------------------------------------------------------------------ Hướng nghiệp qua cổng AI
class _CareerChatHarness:
    """Cộng tác viên giả cho khung chat hướng nghiệp: ghi THỨ TỰ các bước (hạn ngạch -> gọi AI -> lọc)."""

    ANSWER = "Bạn nên học SQL trước."
    GUARDED = "[đã qua bộ lọc] Bạn nên học SQL trước."

    def __init__(self, monkeypatch, *, quota_error: str | None = None):
        from dss.core import init_app
        from dss.services import llm_gateway, llm_service, output_guard, token_tracker

        self.events: list[str] = []
        harness = self

        class _LLM:
            def call_ai_provider(self, prompt, provider=None, **kwargs):
                harness.events.append("call")
                return iter([harness.ANSWER])

        class _Gateway:
            def __init__(self, llm):
                pass

            def check_quota_and_rate_limit(self, user_id, role, prompt=""):
                harness.events.append("quota")
                if quota_error:
                    raise llm_gateway.GatewayError(quota_error)

        def _guard(stream, role, request_type="advisor"):
            harness.events.append("guard")
            "".join(stream)
            return iter([harness.GUARDED])

        # advisory.py lấy đối tượng AI qua init_app.get_llm_integration (nạp lúc gọi).
        monkeypatch.setattr(init_app, "get_llm_integration", lambda: _LLM(), raising=False)
        monkeypatch.setattr(
            llm_service,
            "resolve_auto_provider",
            lambda llm: {"provider_key": "gemini", "model_name": "gemini-test", "api_key": "test-only"},
        )
        monkeypatch.setattr(llm_gateway, "LLMGateway", _Gateway)
        monkeypatch.setattr(output_guard, "guard_stream", _guard)
        monkeypatch.setattr(token_tracker, "record_usage", lambda **kwargs: None)

    def ask(self):
        from dss.services.career_knowledge_base import list_roles
        from dss.services.career_profile import StudentCareerProfile
        from dss.services.career_scoring import rank_careers
        from tests.fixtures.tab_apps_c import find_button, run_tab

        profile = StudentCareerProfile.build_from_row("SV001", {"student_id": "SV001", "diem_ky_nay": 7.0})
        ranked = rank_careers(profile, list_roles(), top_k=3)
        at = run_tab(
            "dss.tabs.advisory",
            "_render_ai_chat_section",
            (profile, ranked, "Sinh viên", "SV001"),
            login_role="Sinh viên",
            login_student_id="SV001",
        )
        assert not at.exception
        find_button(at, key="career_quick_q_0").click().run()
        assert not at.exception
        history = at.session_state[f"career_chat_{profile.student_pseudonym}"]
        assert [m["role"] for m in history] == ["user", "assistant"]
        return history[-1]["content"]


def test_career_chat_goes_through_quota_budget_and_output_guard(monkeypatch):
    harness = _CareerChatHarness(monkeypatch)
    answer = harness.ask()
    assert harness.events == ["quota", "call", "guard"], "Phải kiểm hạn ngạch/ngân sách TRƯỚC khi gọi AI"
    assert answer == harness.GUARDED, "Câu trả lời hiển thị phải là bản đã qua bộ lọc lời khuyên có hại"


def test_career_chat_over_quota_never_calls_the_provider(monkeypatch):
    harness = _CareerChatHarness(monkeypatch, quota_error="Đã chạm trần ngân sách AI tháng này.")
    answer = harness.ask()
    assert harness.events == ["quota"], "Hết hạn ngạch thì không được gọi nhà cung cấp AI"
    assert answer.startswith("⚠️ Đã chạm trần ngân sách AI tháng này.")
