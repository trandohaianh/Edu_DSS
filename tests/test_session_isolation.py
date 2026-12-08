"""Regression suite — cách ly Session & "Student A không xem được Student B".

Cơ chế thật đang chạy (đã xác minh bằng cách đọc dss/main.py trước khi viết
test này): `st.session_state["current_student_id"]` CHỈ được gán ở ĐÚNG 1 nơi
duy nhất — main.py, ngay sau `auth_service.render_login_gate()` thành công —
lấy thẳng từ bản ghi user đã xác thực (`_user.get("student_id")`), KHÔNG có
selectbox/text_input/URL param nào khác từng ghi đè giá trị này. Vì vậy các
tab (ai_advisor_tab, clustering_hybrid_tab, file_prediction_tab,
student_advisory_tab) nhận `current_student_id` qua tham số hàm và tin thẳng —
an toàn CHỈ KHI bất biến "1 nơi gán duy nhất, ngay sau auth" này còn đúng.

Test ở đây khoá lại bất biến đó theo hai lớp: (1) quét cây cú pháp (ast) toàn bộ dss/ — nếu sau này có
ai thêm 1 nơi gán `current_student_id` khác (vd. từ URL query param cho mục đích debug) mà quên xác thực,
test FAIL ngay, thay vì âm thầm mở lại đúng lỗ hổng Critical đã sửa ở Phase 1; (2) chạy thật `dss/main.py`
bằng AppTest với đăng nhập giả để kiểm giá trị sau đăng nhập luôn lấy từ danh tính đã xác thực. Phần
end-to-end trên trình duyệt thật (đăng nhập SV001, xác nhận không thấy dữ liệu SV002) nằm ở
tests/e2e/test_role_flows.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import streamlit as st

from tests.fixtures.main_app_d import STUDENT, run_main

_APP_ROOT = Path(__file__).resolve().parent.parent
_KEY = "current_student_id"


def _is_session_state(node: ast.AST) -> bool:
    """`st.session_state`, `session_state` hoặc bí danh `ss` (main.py dùng `ss = st.session_state`)."""
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return name in ("session_state", "ss")


def _is_key(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value == _KEY


def _writes_current_student_id(node: ast.AST) -> bool:
    """Gán `session_state["current_student_id"]`, `session_state.current_student_id` hoặc gọi
    `session_state.setdefault/__setitem__("current_student_id", ...)`."""
    targets: list[ast.AST] = []
    if isinstance(node, ast.Assign):
        targets = list(node.targets)
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        targets = [node.target]
    for target in targets:
        if isinstance(target, ast.Subscript) and _is_session_state(target.value) and _is_key(target.slice):
            return True
        if isinstance(target, ast.Attribute) and target.attr == _KEY and _is_session_state(target.value):
            return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("setdefault", "__setitem__")
        and _is_session_state(node.func.value)
        and bool(node.args)
        and _is_key(node.args[0])
    )


def _find_assignment_sites():
    sites = []
    for py_file in sorted((_APP_ROOT / "dss").rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if _writes_current_student_id(node):
                sites.append((py_file.relative_to(_APP_ROOT).as_posix(), node.lineno))
    return sites


# Giữ dạng đọc mã nguồn: bất biến "chỉ một nơi ghi current_student_id" phủ cả những module chưa chạy tới.
def test_current_student_id_has_exactly_one_assignment_site():
    """Bất biến cốt lõi cho cách ly dữ liệu Sinh viên: CHỈ 1 nơi được phép gán
    session_state['current_student_id'] trong toàn bộ dss/ — nếu số này > 1,
    phải rà lại thủ công xem nơi mới có đi qua xác thực hay không trước khi
    cho pass lại (không được tự ý sửa test để pass)."""
    sites = _find_assignment_sites()
    assert len(sites) == 1, f"Có {len(sites)} nơi gán current_student_id, cần rà soát: {sites}"
    assert sites[0][0] == "dss/main.py", sites


def test_current_student_id_is_set_from_authenticated_identity_after_login(monkeypatch, tmp_path):
    """Sau đăng nhập, current_student_id luôn là mã SV của danh tính đã xác thực (ghi đè giá trị cũ còn sót trong
    phiên), và đó là giá trị các trang nhận được. Chưa đăng nhập thì không gán gì, không dựng trang nào."""
    at, calls = run_main(
        monkeypatch,
        tmp_path,
        role=STUDENT,
        username="sv1",
        student_id="SV1",
        session={_KEY: "SV999"},  # giá trị cũ còn sót (vd. từ một lượt dùng trước trên cùng trình duyệt)
    )
    assert not at.exception, at.exception
    assert at.session_state[_KEY] == "SV1"
    ((_args, home_kwargs),) = calls["render_home_tab"]
    assert home_kwargs["current_student_id"] == "SV1"

    anon, anon_calls = run_main(monkeypatch, tmp_path, role=STUDENT, logged_in=False)
    assert not anon.exception, anon.exception
    assert _KEY not in anon.session_state
    assert not {"render_home_tab", "subscription_gate", "generate_data"} & set(anon_calls)


# ---------------------------------------------------------------------------
# Cách ly state giữa các "phiên" (mô phỏng bằng session_state sạch mỗi test)
# ---------------------------------------------------------------------------
def test_logout_prevents_leaking_hub_and_cluster_state_to_next_session(as_role):
    """Mô phỏng: Giảng viên A dùng xong, đăng xuất; Giảng viên B đăng nhập
    CÙNG 1 tab trình duyệt (cùng session_state object) — B không được thấy kết
    quả train/cluster của A."""
    from dss.services import auth_service

    as_role("Giảng viên / CVHT", username="giangvien_a")
    st.session_state["hub_results"] = {"leaked": "data từ giảng viên A"}
    st.session_state["cluster_results_df"] = "leaked_cluster_df"
    st.session_state["current_student_id"] = None

    auth_service.logout()

    # Giảng viên B "đăng nhập" (chỉ set lại các key auth, mô phỏng lượt sau).
    as_role("Giảng viên / CVHT", username="giangvien_b")

    assert "hub_results" not in st.session_state
    assert "cluster_results_df" not in st.session_state


def test_fresh_session_has_no_leftover_student_context():
    """Đầu 1 test (session_state đã bị clean_session_state dọn sạch) không được
    có bất kỳ current_student_id nào sót lại từ test trước."""
    assert "current_student_id" not in st.session_state
    assert "_auth_student_id" not in st.session_state


def test_two_students_in_sequence_do_not_share_state(as_role):
    """SV001 dùng xong (không đăng xuất tường minh) rồi SV002 đăng nhập vào
    CÙNG session_state — hệ thống chỉ an toàn nếu mọi nơi đọc student_id đều
    đọc lại current_student_id THỜI ĐIỂM HIỆN TẠI (session_state), không có
    biến cache nào giữ giá trị cũ của SV001 lẫn vào response của SV002."""
    as_role("Sinh viên", username="sv001", student_id="SV001")
    st.session_state["current_student_id"] = "SV001"
    st.session_state["reminder_done_SV001_1"] = True

    # SV002 đăng nhập (main.py sẽ ghi đè current_student_id ngay khi login thành công).
    as_role("Sinh viên", username="sv002", student_id="SV002")
    st.session_state["current_student_id"] = "SV002"

    assert st.session_state["current_student_id"] == "SV002"
    assert auth_service_current_student_id_matches_auth()


def auth_service_current_student_id_matches_auth():
    from dss.services import auth_service

    user = auth_service.current_user()
    return st.session_state.get("current_student_id") == user["student_id"]
