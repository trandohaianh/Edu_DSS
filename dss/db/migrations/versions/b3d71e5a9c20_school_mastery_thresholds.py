"""Ngưỡng mức nắm vững theo chủ đề do từng trường đặt (phản hồi sau bài làm).

Chỉ THÊM một bảng mới `lp_school_settings` (một dòng cho mỗi trường), không sửa bảng cũ,
nên bản app cũ vẫn chạy được trên schema mới. Trường chưa có dòng thì app dùng mốc mặc định 6 và 8.
RLS ép buộc như các bảng `lp_*`: mọi người trong trường đọc được; chỉ Admin của chính trường ghi.

Revision ID: b3d71e5a9c20
Revises: 7b9e2c4f1a30
"""

import sqlalchemy as sa
from alembic import op

revision = "b3d71e5a9c20"
down_revision = "7b9e2c4f1a30"
branch_labels = None
depends_on = None

TABLE = "lp_school_settings"
SCHOOL = "current_setting('app.organization_id', true)"
ROLE = "current_setting('app.actor_role', true)"
POLICIES = ("school_settings_read", "school_settings_insert", "school_settings_update")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("school_id", sa.String(64), sa.ForeignKey("lp_schools.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("not_met_below", sa.Float(), nullable=False),
        sa.Column("mastered_from", sa.Float(), nullable=False),
        sa.Column("updated_by", sa.String(255), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "not_met_below > 0 AND not_met_below < mastered_from AND mastered_from <= 10",
            name="ck_lp_school_settings_mastery",
        ),
    )
    op.execute(sa.text(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY"))
    own_school = f"school_id = {SCHOOL}"
    admin_write = f"{own_school} AND {ROLE} = 'Admin'"
    op.execute(sa.text(f"CREATE POLICY school_settings_read ON {TABLE} FOR SELECT USING ({own_school})"))
    op.execute(sa.text(f"CREATE POLICY school_settings_insert ON {TABLE} FOR INSERT WITH CHECK ({admin_write})"))
    op.execute(
        sa.text(
            f"CREATE POLICY school_settings_update ON {TABLE} FOR UPDATE USING ({admin_write}) WITH CHECK ({admin_write})"
        )
    )


def downgrade() -> None:
    for name in POLICIES:
        op.execute(sa.text(f"DROP POLICY {name} ON {TABLE}"))
    op.drop_table(TABLE)
