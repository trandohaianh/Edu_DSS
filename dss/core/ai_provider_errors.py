"""Nhận diện lỗi khi gọi nhà cung cấp AI (model bị khai tử, hết thời gian, cần thanh toán, bị giới hạn
tần suất) và thử lại có lùi dần khi gặp lỗi 429.

Tách từ `dss/core/models.py`; đường import cũ `from dss.core.models import ...` vẫn dùng được.
"""

from __future__ import annotations

from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential


def _is_model_unavailable_error(err_text):
    """True nếu lỗi có vẻ do TÊN MODEL không còn tồn tại/bị khai tử (nên đáng thử
    model kế tiếp trong AI_MODEL_CATALOG), False nếu là lỗi khác (sai API key, hết
    quota, mất mạng...) — thử model khác không giải quyết được các lỗi đó."""
    keywords = [
        "not found",
        "404",
        "does not exist",
        "decommissioned",
        "deprecated",
        "invalid model",
        "unknown model",
        "model_not_found",
    ]
    text = str(err_text).lower()
    return any(k in text for k in keywords)


def _is_timeout_error(err) -> bool:
    """True nếu lỗi là hết thời gian chờ (LLM_TIMEOUT_SECONDS) — model đang treo/
    quá tải; nên chuyển sang model dự phòng kế tiếp thay vì bắt người dùng chờ."""
    text = f"{type(err).__name__} {err}".lower()
    return any(k in text for k in ("timeout", "timed out", "deadline", "deadline_exceeded"))


def _is_billing_required_error(err) -> bool:
    """True nếu lỗi là do TÀI KHOẢN provider hết hạn mức thanh toán/tín dụng
    (vd. OpenAI "insufficient_quota"/"credit_balance_exhausted") — khác HẲN
    rate-limit tạm thời (audit 2026-09-14 xác nhận qua gọi thật: lỗi này cũng
    có mã 429 nhưng KHÔNG tự khỏi sau vài phút, thử lại/backoff vô ích, cần
    nạp thêm tiền/tín dụng vào tài khoản). Phải kiểm tra loại này TRƯỚC
    _is_rate_limit_error vì cùng có mã 429."""
    keywords = [
        "insufficient_quota",
        "credit_balance_exhausted",
        "no credits remaining",
        "add credits",
        "billing",
        "exceeded your current quota",
    ]
    text = str(err).lower()
    return any(k in text for k in keywords)


def _is_rate_limit_error(err) -> bool:
    """True nếu lỗi là do bị giới hạn tần suất truy cập (HTTP 429 / rate limit /
    quota) từ provider — khác hẳn lỗi tên model (xem _is_model_unavailable_error)
    hay lỗi cấu hình (sai key...). Loại lỗi này nên THỬ LẠI sau một khoảng chờ
    tăng dần (exponential backoff) thay vì đổi model hoặc báo lỗi ngay, vì cùng
    model đó vẫn hoạt động bình thường một khi hết bị giới hạn.

    LOẠI TRỪ lỗi hết hạn mức thanh toán (_is_billing_required_error) — cùng có
    mã 429 nhưng KHÔNG phải tạm thời, retry/backoff không giải quyết được."""
    if _is_billing_required_error(err):
        return False
    keywords = [
        "429",
        "rate limit",
        "rate_limit",
        "too many requests",
        "quota exceeded",
        "resource_exhausted",
        "resource exhausted",
    ]
    text = str(err).lower()
    return any(k in text for k in keywords)


def _call_with_rate_limit_retry(fn, *args, max_attempts=4, **kwargs):
    """Gọi fn(*args, **kwargs), tự động thử lại (exponential backoff, tối đa
    max_attempts lần) CHỈ KHI lỗi là rate limit (429) — các lỗi khác (sai API
    key, tên model không tồn tại...) ném ra ngay lần đầu vì chờ rồi thử lại
    không giải quyết được. Dùng cho bước "gửi yêu cầu" của mỗi provider cloud
    (Gemini/Groq/OpenAI) — KHÔNG dùng cho việc lặp qua từng chunk stream, vì
    một khi đã bắt đầu nhận dữ liệu thì không thể "thử lại" mà không lặp nội
    dung đã yield."""
    retryer = Retrying(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=1, max=20),
        retry=retry_if_exception(_is_rate_limit_error),
        reraise=True,
    )
    return retryer(fn, *args, **kwargs)
