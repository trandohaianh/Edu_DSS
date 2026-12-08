"""Giới hạn tài nguyên tính toán khi nhiều người dùng chung một máy chủ (audit 2026-12).

Huấn luyện ML chạy ngay trong luồng của phiên Streamlit. Trước đây mọi chỗ song song dùng MỌI nhân CPU và không
giới hạn số lần huấn luyện cùng lúc, nên MỘT người bấm "Huấn luyện" chiếm hết CPU và giao diện của mọi người khác
đứng theo. Module này là chỗ DUY NHẤT quyết định:

- ``get_n_jobs()``: số nhân mỗi lần tính toán ML được dùng (``EDUDSS_N_JOBS``, mặc định ``min(2, số nhân)``).
- ``training_slot()``: số lần huấn luyện chạy cùng lúc (``EDUDSS_MAX_CONCURRENT_TRAININGS``, mặc định 1). Hết chỗ
  thì ném ``TrainingBusyError`` NGAY (không xếp hàng, không chặn) để giao diện báo "đang bận, thử lại sau".

Chỗ huấn luyện là các tệp khoá ``<data_root>/locks/training_slot_<i>.lock`` giữ bằng khoá tệp KHÔNG CHỜ của hệ
điều hành, nên giới hạn áp dụng cho mọi tiến trình/bản sao app dùng chung thư mục dữ liệu trên cùng máy (bản
production chạy nhiều bản app sau Caddy). Tiến trình chết thì hệ điều hành tự trả khoá. Không mở được tệp khoá
(ổ chỉ đọc, ...) thì vẫn giới hạn trong tiến trình và ghi cảnh báo.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Optional

_logger = logging.getLogger(__name__)

DEFAULT_N_JOBS = 2
DEFAULT_MAX_CONCURRENT_TRAININGS = 1
_MAX_SLOTS = 32

BUSY_MESSAGE = (
    "Hệ thống đang bận huấn luyện mô hình cho người dùng khác. "
    "Vui lòng thử lại sau ít phút — cấu hình bạn đã chọn vẫn được giữ nguyên."
)


class TrainingBusyError(RuntimeError):
    """Đã đủ số lần huấn luyện chạy cùng lúc; người gọi nên báo người dùng thử lại sau."""

    def __init__(self, message: str = BUSY_MESSAGE) -> None:
        super().__init__(message)


def _cpu_count() -> int:
    return max(1, os.cpu_count() or 1)


def get_n_jobs() -> int:
    """Số nhân cho ``n_jobs`` của scikit-learn/XGBoost/LightGBM/GridSearchCV.

    ``EDUDSS_N_JOBS``: số dương (tối đa bằng số nhân của máy) hoặc ``-1`` (mọi nhân — chỉ hợp khi một người dùng).
    Không đặt / không hợp lệ: ``min(2, số nhân)``."""
    cpus = _cpu_count()
    raw = os.environ.get("EDUDSS_N_JOBS", "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value == -1:
            return -1
        if value >= 1:
            return min(value, cpus)
        _logger.warning("EDUDSS_N_JOBS=%r không hợp lệ; dùng mặc định.", raw)
    return min(DEFAULT_N_JOBS, cpus)


def max_concurrent_trainings() -> int:
    raw = os.environ.get("EDUDSS_MAX_CONCURRENT_TRAININGS", "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value >= 1:
            return min(value, _MAX_SLOTS)
        _logger.warning("EDUDSS_MAX_CONCURRENT_TRAININGS=%r không hợp lệ; dùng mặc định.", raw)
    return DEFAULT_MAX_CONCURRENT_TRAININGS


# Chỗ đang giữ TRONG tiến trình này (khoá tệp của HĐH không phải lúc nào cũng loại trừ giữa hai handle của cùng
# một tiến trình, nên tự theo dõi thêm ở đây).
_state_lock = threading.Lock()
_held_in_process: set[int] = set()


def _slot_path(index: int) -> Optional[Path]:
    try:
        from dss.core.data_root import get_data_root

        return get_data_root() / "locks" / f"training_slot_{index}.lock"
    except Exception:  # noqa: BLE001 - không xác định được thư mục dữ liệu: chỉ giới hạn trong tiến trình
        return None


def _try_os_lock(f: IO) -> bool:
    """Khoá tệp không chờ: True nếu giành được."""
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _os_unlock(f: IO) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _acquire_slot() -> tuple[int, Optional[IO]]:
    limit = max_concurrent_trainings()
    with _state_lock:
        for index in range(limit):
            if index in _held_in_process:
                continue
            path = _slot_path(index)
            handle = None
            if path is not None:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    handle = open(path, "a+")  # noqa: SIM115 - giữ mở suốt thời gian giữ chỗ
                except OSError as exc:
                    _logger.warning(
                        "Không mở được tệp khoá huấn luyện %s (%s); chỉ giới hạn trong tiến trình.", path, exc
                    )
                    handle = None
                if handle is not None and not _try_os_lock(handle):
                    handle.close()
                    continue  # tiến trình khác đang giữ chỗ này
            _held_in_process.add(index)
            return index, handle
    raise TrainingBusyError()


def _release_slot(index: int, handle: Optional[IO]) -> None:
    with _state_lock:
        try:
            if handle is not None:
                try:
                    _os_unlock(handle)
                finally:
                    handle.close()
        finally:
            _held_in_process.discard(index)


_thread_state = threading.local()


@contextlib.contextmanager
def training_slot() -> Iterator[None]:
    """Giữ một chỗ huấn luyện trong suốt khối ``with``; hết chỗ thì ném ``TrainingBusyError`` ngay.

    Lồng nhau trong cùng một luồng (giao diện giành chỗ rồi gọi service cũng giành chỗ) chỉ tính một chỗ."""
    depth = getattr(_thread_state, "depth", 0)
    if depth:
        _thread_state.depth = depth + 1
        try:
            yield
        finally:
            _thread_state.depth -= 1
        return
    index, handle = _acquire_slot()
    _thread_state.depth = 1
    try:
        yield
    finally:
        _thread_state.depth = 0
        _release_slot(index, handle)
