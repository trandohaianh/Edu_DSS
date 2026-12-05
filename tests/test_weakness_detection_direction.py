"""A-4: luật phát hiện "điểm yếu" cũ ("col_val < avg_val * 0.9") áp dụng cho
MỌI cột số, kể cả cột mà giá trị THẤP mới là TỐT (vd. ngay_hoat_dong_gan_nhat —
số ngày từ lần hoạt động gần nhất, càng thấp càng tốt) và bí danh/target
(final_score). Sinh viên hoạt động TÍCH CỰC hơn trung bình lớp (ít ngày hơn) bị
gắn nhầm thành "điểm yếu".

Test cuối chạy tab Tư vấn AI thật bằng AppTest (tests/fixtures/ai_advisor_app.py) và đọc khối "Phân tích điểm yếu"."""

from __future__ import annotations

from dss.core.data_helpers import feature_label, is_weakness
from tests.fixtures.ai_advisor_app import advisor_session, sample_students


def test_lower_is_better_column_flags_high_value_not_low_value():
    # Sinh viên hoạt động TÍCH CỰC hơn TB lớp (2 ngày < TB 5 ngày) -> KHÔNG PHẢI điểm yếu.
    assert is_weakness("ngay_hoat_dong_gan_nhat", col_val=2.0, avg_val=5.0) is False
    # Sinh viên LÂU không hoạt động hơn TB lớp (10 ngày > TB 5 ngày, +100%) -> ĐÚNG là điểm yếu.
    assert is_weakness("ngay_hoat_dong_gan_nhat", col_val=10.0, avg_val=5.0) is True


def test_higher_is_better_column_unchanged_from_old_threshold():
    assert is_weakness("diem_giua_ky", col_val=5.0, avg_val=7.0) is True  # ~29% dưới TB
    assert is_weakness("diem_giua_ky", col_val=6.8, avg_val=7.0) is False  # trong ngưỡng


def test_undeclared_column_never_flagged_as_weakness():
    # Bí danh/target (final_score) hoặc cột chưa khai báo chiều -> không được dùng
    # làm căn cứ điểm yếu, dù giá trị lệch xa trung bình.
    assert is_weakness("final_score", col_val=2.0, avg_val=9.0) is False
    assert is_weakness("some_unknown_column", col_val=2.0, avg_val=9.0) is False


def test_ai_advisor_weakness_panel_respects_direction_and_skips_target_alias():
    """SV1 (đăng nhập): `diem_giua_ky` 5.0 < TB 7.0 -> điểm yếu thật. `ngay_hoat_dong_gan_nhat` 2 ngày < TB ~5.67
    (càng thấp càng tốt) và `final_score` 2.0 (bí danh target) đều thấp hơn 90% TB lớp — luật cũ gắn nhầm cả hai."""
    df = sample_students()
    df["final_score"] = [8.0, 2.0, 7.5]
    with advisor_session(df=df) as harness:
        at = harness.app()

    panel = [str(m.value) for m in at.markdown if str(m.value).startswith("- **")]
    assert len(panel) == 1, panel
    weaknesses = panel[0]
    assert f"**{feature_label('diem_giua_ky')}** (SV: **5.00**" in weaknesses
    assert f"**{feature_label('ngay_hoat_dong_gan_nhat')}** (SV:" not in weaknesses
    assert f"**{feature_label('final_score')}** (SV:" not in weaknesses
