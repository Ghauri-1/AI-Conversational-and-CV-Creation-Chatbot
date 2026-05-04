"""Add certifications, achievements, languages tables; add point_4/point_5 to experience

Revision ID: 20260426_01
Revises: 20260425_02
Create Date: 2026-04-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260426_01"
down_revision = "20260425_02"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    # ── experience: add point_4, point_5 (idempotent) ─────────────────────
    existing = {
        row[0]
        for row in conn.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='experience'"
            )
        )
    }
    if "point_4" not in existing:
        op.add_column("experience", sa.Column("point_4", sa.String(), nullable=True))
    if "point_5" not in existing:
        op.add_column("experience", sa.Column("point_5", sa.String(), nullable=True))

    # ── certifications table ───────────────────────────────────────────────
    conn.execute(
        sa.text(
            """
        CREATE TABLE IF NOT EXISTS certifications (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            conv_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
            detail VARCHAR,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        )
    """
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_certifications_user_id ON certifications(user_id)"
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_certifications_conv_id ON certifications(conv_id)"
        )
    )

    # ── achievements table ─────────────────────────────────────────────────
    conn.execute(
        sa.text(
            """
        CREATE TABLE IF NOT EXISTS achievements (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            conv_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
            detail VARCHAR,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        )
    """
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_achievements_user_id ON achievements(user_id)"
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_achievements_conv_id ON achievements(conv_id)"
        )
    )

    # ── languages table ────────────────────────────────────────────────────
    conn.execute(
        sa.text(
            """
        CREATE TABLE IF NOT EXISTS languages (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            conv_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
            detail VARCHAR,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        )
    """
        )
    )
    conn.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_languages_user_id ON languages(user_id)")
    )
    conn.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_languages_conv_id ON languages(conv_id)")
    )


def downgrade():
    op.drop_index("ix_languages_conv_id", table_name="languages")
    op.drop_index("ix_languages_user_id", table_name="languages")
    op.drop_table("languages")

    op.drop_index("ix_achievements_conv_id", table_name="achievements")
    op.drop_index("ix_achievements_user_id", table_name="achievements")
    op.drop_table("achievements")

    op.drop_index("ix_certifications_conv_id", table_name="certifications")
    op.drop_index("ix_certifications_user_id", table_name="certifications")
    op.drop_table("certifications")

    op.drop_column("experience", "point_5")
    op.drop_column("experience", "point_4")
