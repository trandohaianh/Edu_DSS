"""Gọi nhà cung cấp AI (Hugging Face, Gemini, Groq, Ollama, OpenAI) qua lớp `MultiAIProvider`.

Tên tệp giữ vì lý do lịch sử (mọi nơi đang `from dss.core.models import ...`). Các phần khác của
`MultiAIProvider` nằm ở module riêng và được ghép vào lớp qua mixin:
- `dss.core.ai_catalog`: danh mục tên model theo nhà cung cấp (`AI_MODEL_CATALOG`).
- `dss.core.ai_provider_errors`: nhận diện lỗi nhà cung cấp, thử lại khi bị 429.
- `dss.core.ai_knowledge_base`: kho tri thức mẫu viết sẵn (`KnowledgeBaseMixin`).
- `dss.core.ai_retrieval`: embedding và tìm tài liệu RAG (`RetrievalMixin`).
- `dss.core.ai_advice`: dựng prompt và sinh lời khuyên cá nhân hoá (`AdviceMixin`).
Module này giữ phần gọi nhà cung cấp, kiểm tra Ollama và đọc khoá API; các tên ở trên được
re-export để đường import cũ không đổi. Test patch `GEMINI_AVAILABLE`, `genai`, `openai`,
`_check_ollama_running`, `list_ollama_models` trên chính module này, nên `call_ai_provider` và các
hàm Ollama phải ở lại đây.
"""

from __future__ import annotations

import json
import os

import streamlit as st

import dss.config as dss_config
from dss.config import (
    GEMINI_AVAILABLE,
    GROQ_AVAILABLE,
    OLLAMA_AVAILABLE,
    OPENAI_AVAILABLE,
    Groq,
    genai,
    openai,
    requests,
)
from dss.core.ai_advice import AdviceMixin
from dss.core.ai_catalog import (
    _GEMINI_THINKING_LEVEL_BY_MODEL,  # noqa: F401 -- re-export cho đường import cũ
    AI_MODEL_CATALOG,
    _get_model_list,  # noqa: F401 -- re-export cho đường import cũ
    _resolve_gemini_thinking_level,
)
from dss.core.ai_knowledge_base import KnowledgeBaseMixin
from dss.core.ai_provider_errors import (
    _call_with_rate_limit_retry,
    _is_billing_required_error,
    _is_model_unavailable_error,
    _is_rate_limit_error,
    _is_timeout_error,
)
from dss.core.ai_retrieval import RetrievalMixin
from dss.core.logging_config import get_logger
from dss.core.observability import observed
from dss.core.warehouse import VectorStore
from dss.security.prompt_boundary import AI_SYSTEM_POLICY, prompt_within_limit

_logger = get_logger(__name__)


# Thời gian chờ tối đa (giây) cho MỖI lần gọi provider AI cloud. Trước đây
# genai.Client/Groq/OpenAI được tạo không có timeout (OpenAI/Groq mặc định 600s,
# Gemini không giới hạn) — 1 model bị treo (đã gặp thật với gemini-flash-latest
# > 90s) làm treo luôn giao diện. Hết thời gian chờ -> thử model dự phòng kế tiếp.
LLM_TIMEOUT_SECONDS = float(os.environ.get("DSS_LLM_TIMEOUT", "60") or 60)

_OLLAMA_DEFAULT_URL = "http://localhost:11434"
# Kết quả kiểm tra Ollama dùng CHUNG cho cả server (không theo từng phiên):
# "đang chạy" giữ 30s, "chưa chạy" giữ 120s. Trên Windows, gọi 1 cổng localhost
# không có dịch vụ tốn ~0.8s (localhost -> thử cả IPv6 + IPv4 = ~1.6s) — kiểm tra
# lặp lại theo từng phiên làm mọi lượt chạy lại của trang Trợ lý AI chậm đi.
_OLLAMA_UP_TTL_SECONDS = 30
_OLLAMA_DOWN_TTL_SECONDS = 120
_OLLAMA_STATUS: dict = {}


def ollama_base_url() -> str:
    """URL server Ollama — đọc OLLAMA_BASE_URL (đã có trong .env.example) hoặc
    OLLAMA_HOST (biến chuẩn của Ollama CLI), mặc định localhost:11434. Chạy app
    trong Docker thì đặt OLLAMA_BASE_URL=http://host.docker.internal:11434.
    Có OLLAMA_API_KEY mà không đặt URL -> dùng Ollama Cloud (https://ollama.com)."""
    url = (os.environ.get("OLLAMA_BASE_URL") or os.environ.get("OLLAMA_HOST") or "").strip()
    if not url:
        url = "https://ollama.com" if os.environ.get("OLLAMA_API_KEY", "").strip() else _OLLAMA_DEFAULT_URL
    if not url.startswith(("http://", "https://")):
        url = f"http://{url}"
    # Ollama mặc định chỉ nghe 127.0.0.1 — "localhost" khiến máy thử IPv6 (::1)
    # trước, mất thêm 1 lượt timeout vô ích mỗi lần kiểm tra/gọi.
    url = url.replace("://localhost", "://127.0.0.1")
    return url.rstrip("/")


def _ollama_headers() -> dict:
    key = os.environ.get("OLLAMA_API_KEY", "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def list_ollama_models(base_url=None, timeout=2.0) -> list:
    """Tên các model đã `ollama pull` trên server (rỗng nếu server không chạy)."""
    try:
        resp = requests.get(
            f"{(base_url or ollama_base_url()).rstrip('/')}/api/tags", headers=_ollama_headers(), timeout=timeout
        )
        if resp.status_code == 200:
            return [m.get("name") for m in resp.json().get("models", []) if m.get("name")]
    except Exception:
        pass
    return []


def resolve_ollama_model(requested=None, base_url=None) -> str:
    """Chọn model Ollama THẬT SỰ đã cài: model được yêu cầu (khớp cả khi thiếu
    tag ':latest') -> model đầu tiên trong AI_MODEL_CATALOG đã cài -> model đầu
    tiên server có. Không có gì để chọn thì trả về model yêu cầu/mặc định để
    server báo lỗi rõ ràng."""
    installed = list_ollama_models(base_url)
    wanted = [m for m in ([requested] if requested else []) + AI_MODEL_CATALOG["ollama"] if m]
    for name in wanted:
        for inst in installed:
            if inst == name or inst == f"{name}:latest" or inst.split(":")[0] == name:
                return inst
    if installed:
        return installed[0]
    return requested or AI_MODEL_CATALOG["ollama"][0]


def _check_ollama_running(base_url=None, timeout=None):
    """Kiểm tra Ollama có THỰC SỰ đang chạy tại base_url hay không (khác với biến
    OLLAMA_AVAILABLE — biến đó chỉ kiểm tra thư viện `requests` có cài được không,
    không hề kiểm tra server Ollama thật). Kết quả lưu dùng chung cho cả server
    theo base_url, CÓ HẠN (xem _OLLAMA_UP/DOWN_TTL_SECONDS) — vừa không kiểm tra
    lại mỗi lượt chạy, vừa nhận ra Ollama mới được bật sau tối đa 2 phút."""
    import time as _time

    base_url = (base_url or ollama_base_url()).rstrip("/")
    if timeout is None:
        # Server local trả lời trong vài ms — không chờ lâu khi Ollama chưa bật.
        timeout = 0.8 if ("localhost" in base_url or "127.0.0.1" in base_url) else 3.0
    cached = _OLLAMA_STATUS.get(base_url)
    if cached:
        ttl = _OLLAMA_UP_TTL_SECONDS if cached[0] else _OLLAMA_DOWN_TTL_SECONDS
        if _time.time() - cached[1] < ttl:
            return cached[0]
    running = False
    try:
        resp = requests.get(f"{base_url}/api/tags", headers=_ollama_headers(), timeout=timeout)
        running = resp.status_code == 200
    except Exception:
        running = False
    _OLLAMA_STATUS[base_url] = (running, _time.time())
    return running


class MultiAIProvider(KnowledgeBaseMixin, RetrievalMixin, AdviceMixin):
    """
    HF / Gemini / Groq / Ollama + RAG (embedding nhẹ mặc định: all-MiniLM-L6-v2).

    Thực tế: HF local mặc định Qwen2.5-1.5B (CPU). Đặt DSS_HF_MODEL nếu cần model lớn + đủ GPU/RAM.
    RAG có thể tắt trong UI nếu máy yếu (tránh OOM).
    """

    def __init__(self, data_warehouse=None):
        """Khởi tạo MultiAIProvider.

        embedding_model: Lưu mô hình embedding hiện tại (để tái sử dụng)
        _current_embedding_model: Tên mô hình embedding đang được sử dụng
        knowledge_base: Kho tài liệu học tập để tìm kiếm bằng RAG
        data_warehouse: Kho dữ liệu để lấy dữ liệu lịch sử cho RAG
        vector_store: Vector store để cache embeddings
        """
        self.embedding_model = (
            None  # Mô hình embedding hiện tại (dss_config.SentenceTransformer hoặc tuple tokenizer+model)
        )
        self._current_embedding_model = None  # Tên mô hình embedding đang dùng (để cache)
        self.knowledge_base = (
            self._init_enhanced_knowledge_base()
        )  # Khởi tạo knowledge base với 19 tài liệu học tập (doc_001 đến doc_019)
        self.data_warehouse = data_warehouse  # Kho dữ liệu
        self.vector_store = VectorStore()  # Vector store để cache embeddings

    def get_api_key_from_secrets(self, provider_name):
        """
        Lấy API key từ Streamlit secrets hoặc environment variables.
        Ưu tiên secrets (an toàn hơn), sau đó là environment variables.

        Parameters:
        -----------
        provider_name : str
            Tên provider: "huggingface", "gemini", "groq", "ollama"

        Returns:
        --------
        str : API key nếu tìm thấy, chuỗi rỗng nếu không

        Quy trình:
        1. Thử lấy từ Streamlit secrets (ưu tiên - an toàn nhất)
        2. Thử các tên key thay thế (HF_TOKEN, GEMINI_API_KEY, etc.)
        3. Fallback: Lấy từ environment variables
        4. Trả về chuỗi rỗng nếu không tìm thấy
        """
        try:
            # Bước 1: Thử lấy từ Streamlit secrets (cho Hugging Face Spaces)
            # Streamlit secrets là cách an toàn nhất để lưu API keys
            if hasattr(st, 'secrets') and st.secrets is not None:
                secrets_dict = st.secrets.to_dict()  # Chuyển secrets thành dictionary
                key_name = f"{provider_name.upper()}_API_KEY"  # Tạo tên key mặc định
                if key_name in secrets_dict:
                    return secrets_dict[key_name]  # Trả về key nếu tìm thấy

                # Bước 2: Thử với các tên key thay thế (vì mỗi provider có thể có nhiều tên)
                alt_names = {
                    "huggingface": ["HF_TOKEN", "HUGGINGFACE_TOKEN", "HF_API_KEY"],  # Các tên key cho Hugging Face
                    "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],  # Các tên key cho Gemini
                    "groq": ["GROQ_API_KEY"],  # Tên key cho Groq
                    "ollama": ["OLLAMA_API_KEY"],  # Ollama thường không cần key (chạy local)
                    "openai": ["OPENAI_API_KEY"],  # Tên key cho OpenAI
                }
                if provider_name.lower() in alt_names:  # Kiểm tra provider có trong danh sách không
                    for alt in alt_names[provider_name.lower()]:  # Duyệt qua các tên thay thế
                        if alt in secrets_dict:  # Nếu tìm thấy trong secrets
                            return secrets_dict[alt]  # Trả về key
        except Exception:
            # Nếu có lỗi khi đọc secrets (ví dụ: không có secrets), bỏ qua
            pass

        # Bước 3: Fallback - lấy từ environment variables (cho môi trường local)
        env_keys = {
            "huggingface": ["HF_TOKEN", "HUGGINGFACE_TOKEN"],  # Environment variables cho Hugging Face
            "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],  # Environment variables cho Gemini
            "groq": ["GROQ_API_KEY"],  # Environment variables cho Groq
            "ollama": ["OLLAMA_API_KEY"],  # Environment variables cho Ollama
            "openai": ["OPENAI_API_KEY"],  # Environment variables cho OpenAI
        }
        if provider_name.lower() in env_keys:  # Kiểm tra provider có trong danh sách không
            for key in env_keys[provider_name.lower()]:  # Duyệt qua các tên environment variable
                value = os.getenv(key, "")  # Lấy giá trị từ environment variable
                if value:  # Nếu tìm thấy giá trị
                    return value  # Trả về key

        return ""  # Trả về chuỗi rỗng nếu không tìm thấy key nào

    @observed(
        "ai.provider",
        metadata=lambda self, prompt, provider="huggingface", model_name=None, **kwargs: {
            "provider": provider,
            "model": model_name or "default",
        },
    )
    def call_ai_provider(self, prompt, provider="huggingface", model_name=None, **kwargs):
        """
        Gọi AI provider để tạo phản hồi (Streaming).
        Hỗ trợ: huggingface, gemini, groq, ollama
        """
        if not prompt_within_limit(prompt):
            yield "Yêu cầu AI rỗng hoặc vượt giới hạn độ dài. Vui lòng rút gọn nội dung."
            return
        provider = provider.lower()
        if provider == "huggingface" and not dss_config.local_hf_enabled():
            # Chặn tải/chạy mô hình cục bộ (Qwen 7B ~15 GB) khi chưa bật rõ ràng. Bắt đầu
            # bằng "Lỗi" để LLMGateway coi là provider thất bại và chuyển provider kế tiếp.
            yield (
                "Lỗi Hugging Face: AI chạy tại chỗ đang tắt trên máy chủ này "
                "(quản trị viên bật bằng EDUDSS_ENABLE_LOCAL_HF=1 nếu máy đủ RAM/GPU)."
            )
            return
        if provider == "huggingface":
            dss_config._ensure_local_llm_libs()

        if provider == "huggingface" and dss_config.HF_AVAILABLE:
            hf_token = kwargs.get("hf_token", self.get_api_key_from_secrets("huggingface"))
            # Mặc định nhẹ cho CPU; đặt DSS_HF_MODEL (env) nếu có GPU/RAM lớn (vd. Llama-8B).
            model_name = model_name or os.environ.get("DSS_HF_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
            try:
                if not dss_config.TORCH_AVAILABLE:
                    yield "Lỗi Hugging Face: cần cài PyTorch (torch) để chạy model cục bộ."
                    return
                try:
                    from threading import Thread

                    from transformers import TextIteratorStreamer
                except ImportError:
                    yield "Lỗi Hugging Face: thiếu TextIteratorStreamer (transformers quá cũ?)."
                    return
                if not getattr(self, "hf_tokenizer", None) or getattr(self, "_hf_loaded_name", None) != model_name:
                    self.hf_tokenizer = dss_config.AutoTokenizer.from_pretrained(model_name, token=hf_token)
                    load_kw = dict(
                        token=hf_token,
                        low_cpu_mem_usage=True,
                    )
                    if dss_config.torch.cuda.is_available():
                        load_kw["torch_dtype"] = "auto"
                        load_kw["device_map"] = "auto"
                    else:
                        load_kw["torch_dtype"] = dss_config.torch.float32
                        load_kw["device_map"] = None
                    try:
                        self.hf_model = dss_config.AutoModelForCausalLM.from_pretrained(model_name, **load_kw)
                    except Exception as load_err:
                        for attr in ("hf_model", "hf_tokenizer"):
                            if hasattr(self, attr):
                                delattr(self, attr)
                        self._hf_loaded_name = None
                        _logger.warning(
                            "Hugging Face model load failed (model=%s): %s", model_name, type(load_err).__name__
                        )
                        yield "Lỗi Hugging Face: không tải được model — thử model nhỏ hơn hoặc dùng Groq/Gemini."
                        return
                    if load_kw.get("device_map") is None:
                        self.hf_model = self.hf_model.to("cpu")
                    self._hf_loaded_name = model_name
                inputs = self.hf_tokenizer(
                    f"{AI_SYSTEM_POLICY}\n\n{prompt}", return_tensors="pt", truncation=True, max_length=2048
                )
                inputs = {k: v.to(self.hf_model.device) for k, v in inputs.items()}
                streamer = TextIteratorStreamer(self.hf_tokenizer, skip_prompt=True, skip_special_tokens=True)
                gen_kw = dict(
                    **inputs,
                    streamer=streamer,
                    max_new_tokens=min(int(kwargs.get("max_new_tokens", 1000)), 1500),
                    temperature=0.7,
                    do_sample=True,
                    top_p=0.9,
                    pad_token_id=getattr(self.hf_tokenizer, "pad_token_id", None)
                    or getattr(self.hf_tokenizer, "eos_token_id", None),
                )
                thread = Thread(target=self.hf_model.generate, kwargs=gen_kw)
                thread.start()
                for new_text in streamer:
                    yield new_text
            except Exception as e:
                _logger.warning("Hugging Face provider failed: error_type=%s", type(e).__name__)
                yield "Lỗi Hugging Face: không thể hoàn tất yêu cầu."

        elif provider == "gemini" and GEMINI_AVAILABLE:
            api_key = kwargs.get("api_key") or self.get_api_key_from_secrets("gemini")
            if not api_key:
                yield "Lỗi Gemini: chưa tìm thấy API key. Vui lòng nhập key hoặc cấu hình GEMINI_API_KEY/GOOGLE_API_KEY."
                return
            # Thử lần lượt model được truyền vào trước, rồi tới danh sách dự phòng
            # trong AI_MODEL_CATALOG — khi Google đổi tên/khai tử 1 model, hệ thống tự
            # chuyển sang model kế tiếp thay vì phải sửa code (xem _is_model_unavailable_error).
            candidates = ([model_name] if model_name else []) + [
                m for m in AI_MODEL_CATALOG["gemini"] if m != model_name
            ]
            last_err = None
            for candidate_model in candidates:
                any_output = False
                try:
                    client = genai.Client(
                        api_key=api_key,
                        http_options=genai.types.HttpOptions(timeout=int(LLM_TIMEOUT_SECONDS * 1000)),
                    )
                    # Các model Gemini 3.x có bước "suy nghĩ" (thinking) ẩn trước khi trả lời, và
                    # token dùng cho bước này bị trừ CHUNG vào max_output_tokens — tệ hơn, mức suy
                    # nghĩ mặc định tỉ lệ THUẬN với max_output_tokens (cho ngân sách càng lớn, model
                    # càng nghĩ nhiều), nên chỉ tăng max_output_tokens không giải quyết được (đã xác
                    # nhận qua thực tế: tăng 3000 -> 16384 vẫn bị cắt ngang). Cách xử lý đúng là chủ
                    # động khống chế mức suy nghĩ bằng thinking_level — model Pro chỉ hỗ trợ LOW/HIGH,
                    # các model Flash hỗ trợ thêm MINIMAL (ít token suy nghĩ nhất). Mức hỗ trợ
                    # KHÁC NHAU theo từng model cụ thể (không suy đoán được qua tên) — dùng bảng
                    # tường minh _GEMINI_THINKING_LEVEL_BY_MODEL (đã gọi thử thật để xác nhận);
                    # model lạ/chưa xác minh thì KHÔNG gửi thinking_config (an toàn hơn đoán bừa).
                    gen_config_kwargs = {"max_output_tokens": 8192, "system_instruction": AI_SYSTEM_POLICY}
                    thinking_level = _resolve_gemini_thinking_level(candidate_model)
                    if thinking_level:
                        gen_config_kwargs["thinking_config"] = genai.types.ThinkingConfig(thinking_level=thinking_level)
                    response = _call_with_rate_limit_retry(
                        client.models.generate_content_stream,
                        model=candidate_model,
                        contents=prompt,
                        config=genai.types.GenerateContentConfig(**gen_config_kwargs),
                    )
                    usage_metadata = None
                    for chunk in response:
                        # SDK mới (google.genai): .text trả về None gọn gàng khi chunk không có
                        # phần văn bản hợp lệ (vd. chunk chỉ mang metadata) và tự loại phần "suy
                        # nghĩ" ra khỏi .text — không cần try/except như SDK cũ.
                        usage_metadata = getattr(chunk, "usage_metadata", None) or usage_metadata
                        text = chunk.text
                        if text:
                            any_output = True
                            yield text
                    # Số token thật (gồm token suy nghĩ) từ chunk cuối -> chi phí khớp hoá đơn.
                    from dss.services import llm_usage

                    llm_usage.from_gemini("gemini", candidate_model, usage_metadata)
                    return
                except Exception as e:
                    last_err = e
                    if _is_billing_required_error(e):
                        # KHÁC HẲN rate-limit tạm thời — tài khoản hết hạn mức thanh toán/tín
                        # dụng, retry/đổi model không giải quyết được. Chỉ log LOẠI lỗi.
                        _logger.warning(
                            "Gemini billing/quota het han muc (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "💳 Hệ thống AI (Gemini) hiện không thể dùng do tài khoản đã hết hạn mức thanh toán/tín dụng. "
                            "Vui lòng liên hệ Admin để nạp thêm hoặc chọn nguồn AI khác."
                        )
                        return
                    if not any_output and _is_rate_limit_error(e):
                        # Đã thử lại (exponential backoff) qua _call_with_rate_limit_retry
                        # nhưng vẫn bị giới hạn tần suất — báo thân thiện, không lộ lỗi thô.
                        # Chỉ log LOẠI lỗi (không log str(e) đầy đủ — một số SDK có thể vô
                        # tình chèn thông tin request vào message lỗi).
                        _logger.warning(
                            "Gemini rate-limit sau khi đã retry (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "⏳ Hệ thống AI (Gemini) đang bị giới hạn tần suất truy cập. "
                            "Đã tự động thử lại nhiều lần nhưng chưa thành công — vui lòng thử lại sau ít phút."
                        )
                        return
                    if any_output or not (_is_model_unavailable_error(e) or _is_timeout_error(e)):
                        # Đã lỡ trả ra nội dung (không đổi model giữa chừng) hoặc lỗi không
                        # liên quan tên model (sai key/hết quota...) — thử model khác vô ích.
                        # KHÔNG bao giờ đưa str(e) thô ra người dùng — SDK có thể vô tình chèn
                        # thông tin request/key vào message lỗi. Chi tiết đầy đủ chỉ vào log kỹ thuật.
                        _logger.exception("Lỗi Gemini (model=%s)", candidate_model)
                        yield "⚠️ Hệ thống AI (Gemini) hiện gặp sự cố. Vui lòng thử lại sau hoặc chọn nguồn AI khác."
                        return
            _logger.error(
                "Gemini: hết danh sách model dự phòng (%s). Lỗi cuối: %s",
                ", ".join(candidates),
                type(last_err).__name__ if last_err else "—",
            )
            yield f"Lỗi Gemini: không gọi được model nào trong danh sách dự phòng ({', '.join(candidates)}). Vui lòng thử lại sau."

        elif provider == "groq" and GROQ_AVAILABLE:
            api_key = kwargs.get("api_key") or self.get_api_key_from_secrets("groq")
            if not api_key:
                yield "Lỗi Groq: chưa tìm thấy API key. Vui lòng nhập key hoặc cấu hình GROQ_API_KEY."
                return
            candidates = ([model_name] if model_name else []) + [m for m in AI_MODEL_CATALOG["groq"] if m != model_name]
            last_err = None
            for candidate_model in candidates:
                any_output = False
                try:
                    client = Groq(api_key=api_key, timeout=LLM_TIMEOUT_SECONDS, max_retries=0)
                    stream = _call_with_rate_limit_retry(
                        client.chat.completions.create,
                        model=candidate_model,
                        messages=[
                            # Dùng tiếng Anh thuần ASCII cho system prompt — chuỗi tiếng Việt có dấu
                            # ở đây từng khiến client Groq/httpx trên Windows crash với
                            # "UnicodeEncodeError: 'ascii' codec can't encode character...". Ngôn ngữ
                            # đầu ra vẫn là tiếng Việt vì đã được yêu cầu rõ trong nội dung prompt chính.
                            {"role": "system", "content": AI_SYSTEM_POLICY},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.7,
                        # Đã xác nhận qua thực tế: 3000 token bị cắt ngang giữa chừng với báo cáo
                        # nhiều tuần chi tiết — model hỗ trợ tới 65.536 token nên nâng lên 8192.
                        max_tokens=8192,
                        stream=True,
                    )
                    stream_usage = None
                    for chunk in stream:
                        # Chunk cuối mang usage (OpenAI: stream_options include_usage, choices rỗng;
                        # Groq: x_groq.usage) — không đọc choices[0] khi danh sách rỗng.
                        stream_usage = (
                            getattr(chunk, "usage", None)
                            or getattr(getattr(chunk, "x_groq", None), "usage", None)
                            or stream_usage
                        )
                        choices = getattr(chunk, "choices", None) or []
                        if choices and choices[0].delta.content is not None:
                            any_output = True
                            yield choices[0].delta.content
                    from dss.services import llm_usage

                    llm_usage.from_openai_compatible("groq", candidate_model, stream_usage)
                    return
                except Exception as e:
                    last_err = e
                    if _is_billing_required_error(e):
                        _logger.warning(
                            "Groq billing/quota het han muc (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "💳 Hệ thống AI (Groq) hiện không thể dùng do tài khoản đã hết hạn mức thanh toán/tín dụng. "
                            "Vui lòng liên hệ Admin để nạp thêm hoặc chọn nguồn AI khác."
                        )
                        return
                    if not any_output and _is_rate_limit_error(e):
                        _logger.warning(
                            "Groq rate-limit sau khi đã retry (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "⏳ Hệ thống AI (Groq) đang bị giới hạn tần suất truy cập. "
                            "Đã tự động thử lại nhiều lần nhưng chưa thành công — vui lòng thử lại sau ít phút."
                        )
                        return
                    if any_output or not (_is_model_unavailable_error(e) or _is_timeout_error(e)):
                        _logger.exception("Lỗi Groq (model=%s)", candidate_model)
                        yield "⚠️ Hệ thống AI (Groq) hiện gặp sự cố. Vui lòng thử lại sau hoặc chọn nguồn AI khác."
                        return
            _logger.error(
                "Groq: hết danh sách model dự phòng (%s). Lỗi cuối: %s",
                ", ".join(candidates),
                type(last_err).__name__ if last_err else "—",
            )
            yield f"Lỗi Groq: không gọi được model nào trong danh sách dự phòng ({', '.join(candidates)}). Vui lòng thử lại sau."

        elif provider == "openai" and OPENAI_AVAILABLE:
            api_key = kwargs.get("api_key") or self.get_api_key_from_secrets("openai")
            if not api_key:
                yield "Lỗi OpenAI: chưa tìm thấy API key. Vui lòng nhập key hoặc cấu hình OPENAI_API_KEY."
                return
            candidates = ([model_name] if model_name else []) + [
                m for m in AI_MODEL_CATALOG["openai"] if m != model_name
            ]
            last_err = None
            for candidate_model in candidates:
                any_output = False
                try:
                    client = openai.OpenAI(api_key=api_key, timeout=LLM_TIMEOUT_SECONDS, max_retries=0)
                    stream = _call_with_rate_limit_retry(
                        client.chat.completions.create,
                        model=candidate_model,
                        messages=[
                            # Dùng tiếng Anh thuần ASCII cho system prompt, đồng bộ với nhánh Groq —
                            # tránh mọi rủi ro encoding tương tự dù OpenAI chưa ghi nhận lỗi này.
                            {"role": "system", "content": AI_SYSTEM_POLICY},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.7,
                        # Đã xác nhận qua thực tế với Groq: 3000 token bị cắt ngang giữa chừng với
                        # báo cáo nhiều tuần chi tiết — nâng lên 8192 cho cả OpenAI để tránh lặp lại.
                        max_tokens=8192,
                        stream=True,
                        stream_options={"include_usage": True},
                    )
                    stream_usage = None
                    for chunk in stream:
                        # Chunk cuối mang usage (OpenAI: stream_options include_usage, choices rỗng;
                        # Groq: x_groq.usage) — không đọc choices[0] khi danh sách rỗng.
                        stream_usage = (
                            getattr(chunk, "usage", None)
                            or getattr(getattr(chunk, "x_groq", None), "usage", None)
                            or stream_usage
                        )
                        choices = getattr(chunk, "choices", None) or []
                        if choices and choices[0].delta.content is not None:
                            any_output = True
                            yield choices[0].delta.content
                    from dss.services import llm_usage

                    llm_usage.from_openai_compatible("openai", candidate_model, stream_usage)
                    return
                except Exception as e:
                    last_err = e
                    if _is_billing_required_error(e):
                        _logger.warning(
                            "OpenAI billing/quota het han muc (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "💳 Hệ thống AI (OpenAI) hiện không thể dùng do tài khoản đã hết hạn mức thanh toán/tín dụng. "
                            "Vui lòng liên hệ Admin để nạp thêm hoặc chọn nguồn AI khác."
                        )
                        return
                    if not any_output and _is_rate_limit_error(e):
                        _logger.warning(
                            "OpenAI rate-limit sau khi đã retry (model=%s): %s", candidate_model, type(e).__name__
                        )
                        yield (
                            "⏳ Hệ thống AI (OpenAI) đang bị giới hạn tần suất truy cập. "
                            "Đã tự động thử lại nhiều lần nhưng chưa thành công — vui lòng thử lại sau ít phút."
                        )
                        return
                    if any_output or not (_is_model_unavailable_error(e) or _is_timeout_error(e)):
                        _logger.exception("Lỗi OpenAI (model=%s)", candidate_model)
                        yield "⚠️ Hệ thống AI (OpenAI) hiện gặp sự cố. Vui lòng thử lại sau hoặc chọn nguồn AI khác."
                        return
            _logger.error(
                "OpenAI: hết danh sách model dự phòng (%s). Lỗi cuối: %s",
                ", ".join(candidates),
                type(last_err).__name__ if last_err else "—",
            )
            yield f"Lỗi OpenAI: không gọi được model nào trong danh sách dự phòng ({', '.join(candidates)}). Vui lòng thử lại sau."

        elif provider == "ollama" and OLLAMA_AVAILABLE:
            # `or` (không chỉ .get mặc định) — 1 số nơi gọi truyền base_url=""
            # tường minh; khi đó dùng URL cấu hình trong .env (ollama_base_url()).
            base_url = (kwargs.get("base_url") or ollama_base_url()).rstrip("/")
            if not _check_ollama_running(base_url):
                yield (
                    f"Lỗi Ollama: không kết nối được tới {base_url}. Hãy cài và mở Ollama "
                    "(https://ollama.com/download) hoặc đặt OLLAMA_BASE_URL trong .env."
                )
                return
            model_name = resolve_ollama_model(model_name, base_url)
            try:
                response = requests.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model_name,
                        "messages": [
                            {"role": "system", "content": AI_SYSTEM_POLICY},
                            {"role": "user", "content": prompt},
                        ],
                        "stream": True,
                        "keep_alive": "30m",  # giữ model trong RAM -> lần hỏi sau không phải nạp lại
                    },
                    headers=_ollama_headers(),
                    stream=True,
                    timeout=(5, 300),  # 5s kết nối; tối đa 300s chờ giữa 2 token (CPU chậm)
                )
                if response.status_code == 200:
                    for line in response.iter_lines():
                        if not line:
                            continue
                        json_resp = json.loads(line)
                        if json_resp.get("error"):
                            yield f"Lỗi Ollama: {str(json_resp['error'])[:200]}"
                            return
                        chunk = (json_resp.get("message") or {}).get("content") or json_resp.get("response")
                        if chunk:
                            yield chunk
                elif response.status_code == 404:
                    yield (
                        f"Lỗi Ollama: chưa có model '{model_name}' trên máy. "
                        f"Chạy lệnh `ollama pull {model_name}` rồi thử lại."
                    )
                elif response.status_code in (401, 403):
                    yield "Lỗi Ollama: OLLAMA_API_KEY không hợp lệ hoặc thiếu quyền."
                else:
                    yield f"Lỗi Ollama: HTTP {response.status_code}"
            except requests.exceptions.ConnectionError:
                yield (
                    f"Lỗi Ollama: không kết nối được tới {base_url}. Hãy cài và mở Ollama "
                    "(https://ollama.com/download) hoặc đặt OLLAMA_BASE_URL trong .env."
                )
            except Exception as e:
                _logger.warning("Ollama provider failed: error_type=%s", type(e).__name__)
                yield "Lỗi Ollama: không thể hoàn tất yêu cầu."
        else:
            yield "Provider không khả dụng hoặc chưa được cấu hình đúng."
