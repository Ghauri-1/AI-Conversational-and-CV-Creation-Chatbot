"""Add explicit category for activities and interests.

Revision ID: 20260424_02
Revises: 20260424_01
Create Date: 2026-04-24 16:45:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260424_02"
down_revision = "20260424_01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "activites_and_interests",
        sa.Column(
            "category",
            sa.String(length=32),
            nullable=True,
            server_default="transferable_skills",
        ),
    )

    op.execute(
        """
        WITH ranked AS (
            SELECT
                id,
                lower(coalesce(detail, '')) AS detail_lower,
                row_number() OVER (
                    PARTITION BY user_id, conv_id
                    ORDER BY created_at NULLS LAST, id
                ) AS position
            FROM activites_and_interests
        )
        UPDATE activites_and_interests AS target
        SET category = CASE
            WHEN ranked.detail_lower ~ '(communication|problem[- ]solving|teamwork|team collaboration|collaboration|leadership|adaptability|organisation|organization|interpersonal|presentation|analytical)'
                THEN 'transferable_skills'
            WHEN ranked.detail_lower ~ '(reading|chess|hiking|coding|travelling|traveling|music|gaming|photography|cooking|sports|fitness|movies|films|art|drawing|writing)'
                THEN 'interests'
            WHEN ranked.position <= 4
                THEN 'transferable_skills'
            ELSE 'interests'
        END
        FROM ranked
        WHERE target.id = ranked.id
        """
    )

    op.alter_column(
        "activites_and_interests",
        "category",
        existing_type=sa.String(length=32),
        nullable=False,
        server_default=None,
    )


def downgrade():
    op.drop_column("activites_and_interests", "category")
