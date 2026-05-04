"""Add CV guideline fields: nationality, experience location/voluntary, education school fields.

Revision ID: 20260425_02
Revises: 20260425_01
Create Date: 2026-04-25 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20260425_02"
down_revision = "20260425_01"
branch_labels = None
depends_on = None


def upgrade():
    # ── Users: nationality ─────────────────────────────────────────────────
    op.add_column(
        "users",
        sa.Column("nationality", sa.String(length=100), nullable=True),
    )

    # ── Experience: company location + voluntary flag ──────────────────────
    op.add_column(
        "experience",
        sa.Column("location", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "experience",
        sa.Column(
            "is_voluntary",
            sa.Boolean(),
            nullable=True,
            server_default=sa.false(),
        ),
    )

    # ── Education: edu_type, location, award, school qualification fields ──
    op.add_column(
        "education",
        sa.Column(
            "edu_type",
            sa.String(length=20),
            nullable=True,
            server_default=sa.text("'university'"),
        ),
    )
    op.add_column(
        "education",
        sa.Column("location", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "education",
        sa.Column("award", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "education",
        sa.Column("a_levels", sa.Text(), nullable=True),
    )
    op.add_column(
        "education",
        sa.Column("as_levels", sa.Text(), nullable=True),
    )
    op.add_column(
        "education",
        sa.Column("gcses", sa.Text(), nullable=True),
    )

    # Back-fill edu_type for existing rows:
    # rows that have a degree or fyp_title are universities; the rest are schools.
    op.execute(
        """
        UPDATE education
        SET edu_type = CASE
            WHEN degree IS NOT NULL AND degree != '' THEN 'university'
            WHEN fyp_title IS NOT NULL AND fyp_title != '' THEN 'university'
            ELSE 'school'
        END
        WHERE edu_type IS NULL OR edu_type = 'university'
        """
    )

    # For legacy school rows that used the old single-field `quals` column,
    # copy quals into a_levels so the CV renders it under A-Levels / Qualifications.
    op.execute(
        """
        UPDATE education
        SET a_levels = quals
        WHERE edu_type = 'school'
          AND (quals IS NOT NULL AND quals != '')
          AND (a_levels IS NULL OR a_levels = '')
        """
    )


def downgrade():
    op.drop_column("education", "gcses")
    op.drop_column("education", "as_levels")
    op.drop_column("education", "a_levels")
    op.drop_column("education", "award")
    op.drop_column("education", "location")
    op.drop_column("education", "edu_type")
    op.drop_column("experience", "is_voluntary")
    op.drop_column("experience", "location")
    op.drop_column("users", "nationality")
