"""widen education start_year end_year to unbounded varchar

Revision ID: f7296845184d
Revises: 20260426_01
Create Date: 2026-04-26 01:56:54.437709

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "f7296845184d"
down_revision = "20260426_01"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "education", "start_year", type_=sa.String(), existing_nullable=True
    )
    op.alter_column("education", "end_year", type_=sa.String(), existing_nullable=True)


def downgrade():
    op.alter_column(
        "education", "start_year", type_=sa.String(10), existing_nullable=True
    )
    op.alter_column(
        "education", "end_year", type_=sa.String(10), existing_nullable=True
    )
