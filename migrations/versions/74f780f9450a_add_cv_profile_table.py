"""add cv_profile table

Revision ID: 74f780f9450a
Revises: f7296845184d
Create Date: 2026-04-26 02:08:01.897068

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "74f780f9450a"
down_revision = "f7296845184d"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    conn.execute(
        sa.text(
            """
        CREATE TABLE IF NOT EXISTS cv_profile (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            conv_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
            name VARCHAR(200),
            phone VARCHAR(50),
            location VARCHAR(255),
            linkedin VARCHAR(255),
            nationality VARCHAR(100),
            summary TEXT,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        )
    """
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_cv_profile_user_id ON cv_profile(user_id)"
        )
    )
    conn.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_cv_profile_conv_id ON cv_profile(conv_id)"
        )
    )


def downgrade():
    op.drop_index("ix_cv_profile_conv_id", table_name="cv_profile")
    op.drop_index("ix_cv_profile_user_id", table_name="cv_profile")
    op.drop_table("cv_profile")
