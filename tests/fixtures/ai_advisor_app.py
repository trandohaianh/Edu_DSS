"""Khung AppTest dùng chung cho các test hành vi của tab Tư vấn AI (`dss.tabs.ai_advisor.ai_advisor_tab`).

Chạy ĐÚNG hàm `ai_advisor_tab` trong runtime Streamlit thật (AppTest, cùng tiến trình với pytest) với:
- dữ liệu nhỏ 3 sinh viên (cột tiếng Việt không dấu), sinh viên đăng nhập `SV1` nằm GIỮA bảng để lỗi
  "lấy nhầm dòng đầu/dòng cuối" lộ ra;
- đăng nhập giả trong `st.session_state`;
- cộng tác viên giả (không mạng, không LLM thật): LLM Gateway ghi lại tham số gọi, truy xuất RAG
  (`rag_service.retrieve_unified_context`) ghi lại tham số và trả về tài liệu do test chọn, bộ chọn
  provider tự động (`llm_service.resolve_auto_provider`).

Cách dùng trong test (thường trong fixture `scope="module"` để nhiều khẳng định dùng chung một lần chạy):

    with advisor_session(answer="...", rag_chunks=[...]) as harness:
        turn = harness.turn("Câu hỏi")      # turn.reply, turn.history, turn.gateway_calls, turn.rag_calls, turn.prompt
        at = harness.click_generate_plan()  # nút "Tạo Kế hoạch Học tập"
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

STUDENT_ROLE = "Sinh viên"
LECTURER_ROLE = "Giảng viên / CVHT"
LOGGED_IN_STUDENT = "SV1"
FAKE_PROVIDER = {"provider_key": "groq", "model_name": "fake-model", "api_key": "test-key", "label": "Groq"}
# Câu hỏi không khớp mẫu nào của ai_router -> ADVISOR_CHAT (đi đường RAG + LLM Gateway đầy đủ).
GENERAL_QUESTION = "Em nên ôn môn nào trước?"

# Script giữ ASCII: AppTest.from_string ghi tệp bằng bảng mã mặc định của hệ điều hành.
_SCRIPT = """
from tests.fixtures.ai_advisor_app import render_current_harness

render_current_harness()
"""

_CURRENT: Optional[AdvisorHarness] = None


def sample_students() -> pd.DataFrame:
    """3 sinh viên; SV1 (đăng nhập) ở giữa, mọi cột có giá trị KHÁC hẳn SV2/SV3.

    - `diem_ky_sau` (target thật) của SV1 = 9.5, khác `diem_ky_nay` = 6.0: lộ ngay nếu tab lấy target làm "dự đoán".
    - `ngay_hoat_dong_gan_nhat` (càng thấp càng tốt): SV1 = 2 ngày, thấp hơn TB lớp (~5.67) -> KHÔNG phải điểm yếu.
    - `diem_giua_ky`: SV1 = 5.0, TB lớp 7.0 -> điểm yếu thật.
    """
    return pd.DataFrame(
        [
            {
                "student_id": "SV2",
                "diem_giua_ky": 8.5,
                "ty_le_diem_danh": 0.50,
                "ngay_hoat_dong_gan_nhat": 9.0,
                "diem_ky_nay": 8.0,
                "diem_ky_sau": 8.2,
            },
            {
                "student_id": LOGGED_IN_STUDENT,
                "diem_giua_ky": 5.0,
                "ty_le_diem_danh": 0.90,
                "ngay_hoat_dong_gan_nhat": 2.0,
                "diem_ky_nay": 6.0,
                "diem_ky_sau": 9.5,
            },
            {
                "student_id": "SV3",
                "diem_giua_ky": 7.5,
                "ty_le_diem_danh": 0.70,
                "ngay_hoat_dong_gan_nhat": 6.0,
                "diem_ky_nay": 7.0,
                "diem_ky_sau": 7.1,
            },
        ]
    )


class FakeLLMIntegration:
    """Chỉ có đúng các thuộc tính tab được phép dùng; gọi tới đường cũ nào khác sẽ lỗi AttributeError."""

    def __init__(self, api_key: str = "") -> None:
        self._api_key = api_key
        self.data_warehouse = None

    def get_api_key_from_secrets(self, provider_key: str) -> str:
        return self._api_key

    def _build_rag_query_from_weaknesses(self, weaknesses, student_profile=None) -> str:
        return "truy-van-diem-yeu"


@dataclass
class AdvisorHarness:
    """Cấu hình một lần dựng tab + nơi ghi lại các lời gọi tới cộng tác viên giả."""

    role: str = STUDENT_ROLE
    student_id: Optional[str] = LOGGED_IN_STUDENT
    df: pd.DataFrame = field(default_factory=sample_students)
    provider: Optional[dict] = field(default_factory=lambda: dict(FAKE_PROVIDER))
    answer: str = "Câu trả lời giả từ AI."
    rag_chunks: list = field(default_factory=list)
    rag_status: str = "OK"
    rag_message: Optional[str] = None
    # True: provider cho nút "Tạo Kế hoạch Học tập" sẵn sàng thật (mặc định Admin = Groq, có khoá).
    plan_provider_ready: bool = False
    initial_history: Optional[list] = None
    gateway_calls: list = field(default_factory=list)
    rag_calls: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.llm = FakeLLMIntegration(api_key="test-key" if self.plan_provider_ready else "")

    # ------------------------------------------------------------------ vá cộng tác viên
    def install(self, mp: pytest.MonkeyPatch) -> None:
        from dss.services import admin_ai_config, engine_gateway, llm_service, rag_service
        from dss.tabs import ai_advisor, learning_plan_workspace

        harness = self

        class _FakeGateway:
            def __init__(self, llm_integration) -> None:
                self.llm_integration = llm_integration

            def stream_generate(self, **kwargs):
                harness.gateway_calls.append(kwargs)
                return iter([harness.answer])

        def _fake_retrieve(*args, **kwargs):
            harness.rag_calls.append({"args": args, "kwargs": kwargs})
            return {"chunks": list(harness.rag_chunks), "status": harness.rag_status, "message": harness.rag_message}

        mp.setattr(engine_gateway, "enabled", lambda: False)
        mp.setattr(learning_plan_workspace, "render_learning_plan_workspace", lambda df: None)
        mp.setattr(ai_advisor, "_check_ollama_running", lambda: False)
        mp.setattr(ai_advisor, "_LLMGateway", _FakeGateway)
        mp.setattr(rag_service, "retrieve_unified_context", _fake_retrieve)
        mp.setattr(llm_service, "resolve_auto_provider", lambda llm_integration: harness.provider)
        for flag in ("GEMINI_AVAILABLE", "OLLAMA_AVAILABLE", "OPENAI_AVAILABLE"):
            mp.setattr(ai_advisor, flag, False)
        mp.setattr(ai_advisor, "GROQ_AVAILABLE", self.plan_provider_ready)
        default_cfg = {"provider_key": "groq", "model_name": "fake-model"} if self.plan_provider_ready else None
        mp.setattr(admin_ai_config, "get_default_provider", lambda: default_cfg)

    # ------------------------------------------------------------------ chạy tab
    @property
    def chat_key(self) -> str:
        return f"ai_chat_history_{self.role}_{self.student_id}"

    def app(self) -> AppTest:
        """Dựng và chạy tab lần đầu (đã đăng nhập, lịch sử chat ban đầu nếu có)."""
        at = AppTest.from_string(_SCRIPT, default_timeout=30)
        at.session_state["_authenticated"] = True
        at.session_state["_auth_username"] = "user_test"
        at.session_state["_auth_role"] = self.role
        at.session_state["_auth_student_id"] = self.student_id if self.role == STUDENT_ROLE else None
        if self.initial_history is not None:
            at.session_state[self.chat_key] = [dict(m) for m in self.initial_history]
        at.run()
        assert not at.exception, at.exception
        return at

    def ask(self, question: str, at: Optional[AppTest] = None) -> AppTest:
        """Gõ một câu hỏi vào ô chat và chạy (kể cả lượt chạy lại do `st.rerun()`)."""
        at = at or self.app()
        at.chat_input(key="ai_chat_input").set_value(question).run()
        assert not at.exception, at.exception
        return at

    def turn(self, question: str, at: Optional[AppTest] = None) -> ChatTurn:
        """Hỏi một câu và chụp lại kết quả của RIÊNG lượt đó (lời gọi Gateway/RAG phát sinh, lịch sử, chữ hiển thị)."""
        gateway_before, rag_before = len(self.gateway_calls), len(self.rag_calls)
        at = self.ask(question, at)
        return ChatTurn(
            at=at,
            history=self.history(at),
            gateway_calls=self.gateway_calls[gateway_before:],
            rag_calls=self.rag_calls[rag_before:],
            texts=rendered_texts(at),
        )

    def click_generate_plan(self, at: Optional[AppTest] = None) -> AppTest:
        """Bấm nút chính "Tạo Kế hoạch Học tập" (key `run_llm`)."""
        at = at or self.app()
        at.button(key="run_llm").click().run()
        assert not at.exception, at.exception
        return at

    def history(self, at: AppTest) -> list:
        key = f"ai_chat_history_{self.role}_{self.selected_student(at)}"
        return [dict(m) for m in at.session_state[key]]

    def selected_student(self, at: AppTest) -> Any:
        if self.role == STUDENT_ROLE:
            return self.student_id
        return at.selectbox(key="llm_student_select").value


@dataclass
class ChatTurn:
    """Kết quả một lượt hỏi trong khung chat."""

    at: AppTest
    history: list
    gateway_calls: list
    rag_calls: list
    texts: list

    @property
    def reply(self) -> dict:
        return self.history[-1]

    @property
    def prompt(self) -> str:
        """Prompt duy nhất đã gửi tới LLM Gateway trong lượt này."""
        assert len(self.gateway_calls) == 1, self.gateway_calls
        return self.gateway_calls[0]["prompt"]


@contextmanager
def advisor_session(**kwargs) -> Iterator[AdvisorHarness]:
    """Dựng harness và vá cộng tác viên trong suốt khối `with` (dùng được trong fixture scope=module)."""
    global _CURRENT
    harness = AdvisorHarness(**kwargs)
    previous = _CURRENT  # cho phép lồng (fixture scope=module + một phiên riêng trong test)
    with pytest.MonkeyPatch.context() as mp:
        harness.install(mp)
        _CURRENT = harness
        try:
            yield harness
        finally:
            _CURRENT = previous


def render_current_harness() -> None:
    """Thân script AppTest: gọi tab thật với cấu hình của harness đang hoạt động."""
    from dss.tabs import ai_advisor

    harness = _CURRENT
    assert harness is not None, "Chưa có advisor_session() nào đang hoạt động"
    ai_advisor.ai_advisor_tab(
        harness.df, harness.llm, role=harness.role, current_student_id=harness.student_id, wh=None
    )


def rendered_texts(at: AppTest) -> list[str]:
    """Mọi chuỗi hiển thị dạng văn bản (markdown, caption, cảnh báo, thông báo...) của lần chạy cuối."""
    texts: list[str] = []
    for kind in ("markdown", "caption", "warning", "info", "success", "error"):
        texts.extend(str(el.value) for el in getattr(at, kind))
    for metric in at.metric:
        texts.append(f"{metric.label}: {metric.value}")
    return texts
