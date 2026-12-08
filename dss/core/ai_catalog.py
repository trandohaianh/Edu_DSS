"""Danh mục tên mô hình AI theo nhà cung cấp và mức "thinking" đã kiểm chứng của Gemini.

Tách từ `dss/core/models.py`; đường import cũ `from dss.core.models import ...` vẫn dùng được.
"""

from __future__ import annotations

import os


# Danh sách tên model theo THỨ TỰ ƯU TIÊN cho mỗi provider — NƠI DUY NHẤT cần sửa
# khi một hãng đổi tên/khai tử model (trước đây tên model bị hardcode rải rác ở
# nhiều chỗ trong call_ai_provider + các selectbox UI, mỗi lần provider đổi tên là
# phải dò sửa từng nơi). `call_ai_provider` tự động thử lần lượt các tên trong danh
# sách khi tên đầu bị lỗi "không tìm thấy/khai tử" (xem _is_model_unavailable_error).
def _get_model_list(provider_key: str, default_list: list) -> list:
    """Cho phép người dùng cấu hình tên model mới nhất qua file .env (VD: GEMINI_MODEL=gemini-2.0-flash)
    mà không cần phải sửa code khi các hãng AI nâng cấp đời mô hình mới."""
    env_model = os.environ.get(f"{provider_key.upper()}_MODEL")
    if env_model and env_model.strip():
        m = env_model.strip()
        return [m] + [x for x in default_list if x != m]
    return default_list


# CẬP NHẬT 2026-09: "gemini-1.5-flash"/"gemini-2.0-flash"/"gemini-1.5-pro" và
# "llama-3.3-70b-versatile"/"llama-3.1-8b-instant"/"mixtral-8x7b-32768"/"gemma2-9b-it"
# đã hoàn toàn không còn gọi được (404 NOT_FOUND) — xác nhận qua audit thực tế
# (gọi thật API, không đoán tên) ngày 2026-09-14, xem ghi chú trong
# _GEMINI_THINKING_LEVEL_BY_MODEL bên dưới. Danh sách mới đã được gọi thử THẬT
# và xác nhận trả lời thành công với đúng cặp key hiện có trong .env.
AI_MODEL_CATALOG = {
    # flash-lite đứng ĐẦU (mặc định): đo thật 2026-10-12 cùng 1 câu tư vấn — flash-lite
    # 4.0s, flash 66.5s (63.9s mới ra chữ đầu tiên), chất lượng trả lời tương đương.
    "gemini": _get_model_list("gemini", ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-pro-latest"]),
    "groq": _get_model_list(
        "groq", ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "groq/compound-mini", "qwen/qwen3.6-27b"]
    ),
    "openai": _get_model_list("openai", ["gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo"]),
    "huggingface": _get_model_list(
        "huggingface", ["Qwen/Qwen2.5-7B-Instruct", "meta-llama/Llama-3.1-8B-Instruct", "google/gemma-2b-it"]
    ),
    "ollama": _get_model_list("ollama", ["qwen2.5:7b", "llama3.2", "llama3", "mistral"]),
}


# Mục 4 (audit 2026-09-14) — cấu hình TƯỜNG MINH theo TỪNG model đã gọi thử
# thật và biết chắc hỗ trợ mức thinking nào, KHÔNG suy đoán qua substring tên
# model (heuristic cũ `"LOW" if "pro" in model.lower() else "MINIMAL"` đã gây
# lỗi thật: "gemini-flash-latest" không hỗ trợ MINIMAL, chỉ hỗ trợ LOW —
# 400 INVALID_ARGUMENT khi đoán sai). Model KHÔNG có trong bảng này ->
# _resolve_gemini_thinking_level() trả về None -> KHÔNG gửi thinking_config,
# an toàn hơn là đoán bừa.
_GEMINI_THINKING_LEVEL_BY_MODEL = {
    "gemini-flash-latest": "LOW",  # xác nhận qua audit: KHÔNG hỗ trợ MINIMAL
    "gemini-flash-lite-latest": "MINIMAL",  # xác nhận qua audit: hỗ trợ cả MINIMAL và LOW
    "gemini-pro-latest": "LOW",  # dòng Pro chỉ hỗ trợ LOW/HIGH, không có MINIMAL
    "gemini-2.5-flash": "MINIMAL",
    "gemini-2.5-pro": "LOW",
    "gemini-2.5-flash-lite": "MINIMAL",
}


def _resolve_gemini_thinking_level(model_name: str):
    """Trả về thinking_level đã XÁC NHẬN phù hợp cho đúng model này, hoặc None
    nếu model không nằm trong danh sách đã kiểm chứng (khi đó lời gọi sẽ KHÔNG
    kèm thinking_config thay vì đoán bừa và có nguy cơ 400 INVALID_ARGUMENT)."""
    return _GEMINI_THINKING_LEVEL_BY_MODEL.get(model_name)
