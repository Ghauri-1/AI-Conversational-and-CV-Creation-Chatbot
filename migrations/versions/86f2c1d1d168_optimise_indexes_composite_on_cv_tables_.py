"""optimise indexes: composite on cv tables, partial on cv_profile

Revision ID: 86f2c1d1d168
Revises: 74f780f9450a
Create Date: 2026-04-26 02:14:02.465809

"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "86f2c1d1d168"
down_revision = "74f780f9450a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        -- -------------------------------------------------------
        -- conversations: ownership check by (id, user_id)
        -- -------------------------------------------------------
        CREATE INDEX IF NOT EXISTS ix_conversations_id_user
            ON conversations (id, user_id);

        -- -------------------------------------------------------
        -- certifications: drop singles, add composite (user_id, conv_id)
        -- -------------------------------------------------------
        DROP INDEX IF EXISTS ix_certifications_user_id;
        DROP INDEX IF EXISTS ix_certifications_conv_id;
        CREATE INDEX IF NOT EXISTS ix_certifications_user_conv
            ON certifications (user_id, conv_id);

        -- -------------------------------------------------------
        -- achievements: drop singles, add composite (user_id, conv_id)
        -- -------------------------------------------------------
        DROP INDEX IF EXISTS ix_achievements_user_id;
        DROP INDEX IF EXISTS ix_achievements_conv_id;
        CREATE INDEX IF NOT EXISTS ix_achievements_user_conv
            ON achievements (user_id, conv_id);

        -- -------------------------------------------------------
        -- languages: drop singles, add composite (user_id, conv_id)
        -- -------------------------------------------------------
        DROP INDEX IF EXISTS ix_languages_user_id;
        DROP INDEX IF EXISTS ix_languages_conv_id;
        CREATE INDEX IF NOT EXISTS ix_languages_user_conv
            ON languages (user_id, conv_id);

        -- -------------------------------------------------------
        -- cv_profile: drop singles, add composite + partial for NULL conv_id
        -- -------------------------------------------------------
        DROP INDEX IF EXISTS ix_cv_profile_user_id;
        DROP INDEX IF EXISTS ix_cv_profile_conv_id;
        CREATE INDEX IF NOT EXISTS ix_cv_profile_user_conv
            ON cv_profile (user_id, conv_id);
        CREATE INDEX IF NOT EXISTS ix_cv_profile_user_global
            ON cv_profile (user_id)
            WHERE conv_id IS NULL;

        -- -------------------------------------------------------
        -- experience: add (user_id, conv_id, is_voluntary) for in-Python split
        -- -------------------------------------------------------
        CREATE INDEX IF NOT EXISTS ix_experience_user_conv_voluntary
            ON experience (user_id, conv_id, is_voluntary);

        -- -------------------------------------------------------
        -- education: add (user_id, conv_id, edu_type) for in-Python split
        -- -------------------------------------------------------
        CREATE INDEX IF NOT EXISTS ix_education_user_conv_type
            ON education (user_id, conv_id, edu_type);

        -- -------------------------------------------------------
        -- activities: delete by (user_id, category) without conv_id
        -- -------------------------------------------------------
        CREATE INDEX IF NOT EXISTS ix_activities_user_category
            ON activites_and_interests (user_id, category);
    """
    )


def downgrade():
    op.execute(
        """
        DROP INDEX IF EXISTS ix_conversations_id_user;

        DROP INDEX IF EXISTS ix_certifications_user_conv;
        CREATE INDEX IF NOT EXISTS ix_certifications_user_id ON certifications (user_id);
        CREATE INDEX IF NOT EXISTS ix_certifications_conv_id ON certifications (conv_id);

        DROP INDEX IF EXISTS ix_achievements_user_conv;
        CREATE INDEX IF NOT EXISTS ix_achievements_user_id ON achievements (user_id);
        CREATE INDEX IF NOT EXISTS ix_achievements_conv_id ON achievements (conv_id);

        DROP INDEX IF EXISTS ix_languages_user_conv;
        CREATE INDEX IF NOT EXISTS ix_languages_user_id ON languages (user_id);
        CREATE INDEX IF NOT EXISTS ix_languages_conv_id ON languages (conv_id);

        DROP INDEX IF EXISTS ix_cv_profile_user_conv;
        DROP INDEX IF EXISTS ix_cv_profile_user_global;
        CREATE INDEX IF NOT EXISTS ix_cv_profile_user_id ON cv_profile (user_id);
        CREATE INDEX IF NOT EXISTS ix_cv_profile_conv_id ON cv_profile (conv_id);

        DROP INDEX IF EXISTS ix_experience_user_conv_voluntary;
        DROP INDEX IF EXISTS ix_education_user_conv_type;
        DROP INDEX IF EXISTS ix_activities_user_category;
    """
    )
