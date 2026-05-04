"""Add ON DELETE CASCADE to conversation foreign keys.

Revision ID: 20260424_01
Revises:
Create Date: 2026-04-24 11:00:00.000000
"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "20260424_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("messages_conv_id_fkey", "messages", type_="foreignkey")
    op.create_foreign_key(
        "messages_conv_id_fkey",
        "messages",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("experience_conv_id_fkey", "experience", type_="foreignkey")
    op.create_foreign_key(
        "experience_conv_id_fkey",
        "experience",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("education_conv_id_fkey", "education", type_="foreignkey")
    op.create_foreign_key(
        "education_conv_id_fkey",
        "education",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("projects_conv_id_fkey", "projects", type_="foreignkey")
    op.create_foreign_key(
        "projects_conv_id_fkey",
        "projects",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "activites_and_interests_conv_id_fkey",
        "activites_and_interests",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "activites_and_interests_conv_id_fkey",
        "activites_and_interests",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("references_conv_id_fkey", "references", type_="foreignkey")
    op.create_foreign_key(
        "references_conv_id_fkey",
        "references",
        "conversations",
        ["conv_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade():
    op.drop_constraint("messages_conv_id_fkey", "messages", type_="foreignkey")
    op.create_foreign_key(
        "messages_conv_id_fkey",
        "messages",
        "conversations",
        ["conv_id"],
        ["id"],
    )

    op.drop_constraint("experience_conv_id_fkey", "experience", type_="foreignkey")
    op.create_foreign_key(
        "experience_conv_id_fkey",
        "experience",
        "conversations",
        ["conv_id"],
        ["id"],
    )

    op.drop_constraint("education_conv_id_fkey", "education", type_="foreignkey")
    op.create_foreign_key(
        "education_conv_id_fkey",
        "education",
        "conversations",
        ["conv_id"],
        ["id"],
    )

    op.drop_constraint("projects_conv_id_fkey", "projects", type_="foreignkey")
    op.create_foreign_key(
        "projects_conv_id_fkey",
        "projects",
        "conversations",
        ["conv_id"],
        ["id"],
    )

    op.drop_constraint(
        "activites_and_interests_conv_id_fkey",
        "activites_and_interests",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "activites_and_interests_conv_id_fkey",
        "activites_and_interests",
        "conversations",
        ["conv_id"],
        ["id"],
    )

    op.drop_constraint("references_conv_id_fkey", "references", type_="foreignkey")
    op.create_foreign_key(
        "references_conv_id_fkey",
        "references",
        "conversations",
        ["conv_id"],
        ["id"],
    )
