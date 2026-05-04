"""Add indexes for CV and chat query performance.

Revision ID: 20260425_01
Revises: 20260424_02
Create Date: 2026-04-25 10:30:00.000000
"""

from alembic import op


revision = "20260425_01"
down_revision = "20260424_02"
branch_labels = None
depends_on = None


def upgrade():
    # Conversation list and latest-conversation queries.
    op.create_index(
        "ix_conversations_user_created_at",
        "conversations",
        ["user_id", "created_at"],
        unique=False,
    )

    # Chat history query: messages by conversation ordered by timestamp.
    op.create_index(
        "ix_messages_conv_timestamp",
        "messages",
        ["conv_id", "timestamp"],
        unique=False,
    )

    # CV data fetches by user and optional conversation scope.
    op.create_index(
        "ix_experience_user_conv",
        "experience",
        ["user_id", "conv_id"],
        unique=False,
    )
    op.create_index(
        "ix_education_user_conv",
        "education",
        ["user_id", "conv_id"],
        unique=False,
    )
    op.create_index(
        "ix_projects_user_conv",
        "projects",
        ["user_id", "conv_id"],
        unique=False,
    )
    op.create_index(
        "ix_activities_user_conv",
        "activites_and_interests",
        ["user_id", "conv_id"],
        unique=False,
    )
    op.create_index(
        "ix_references_user_conv",
        "references",
        ["user_id", "conv_id"],
        unique=False,
    )

    # Category-sensitive delete/update operations in activities table.
    op.create_index(
        "ix_activities_user_conv_category",
        "activites_and_interests",
        ["user_id", "conv_id", "category"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_activities_user_conv_category", table_name="activites_and_interests"
    )
    op.drop_index("ix_references_user_conv", table_name="references")
    op.drop_index("ix_activities_user_conv", table_name="activites_and_interests")
    op.drop_index("ix_projects_user_conv", table_name="projects")
    op.drop_index("ix_education_user_conv", table_name="education")
    op.drop_index("ix_experience_user_conv", table_name="experience")
    op.drop_index("ix_messages_conv_timestamp", table_name="messages")
    op.drop_index("ix_conversations_user_created_at", table_name="conversations")
