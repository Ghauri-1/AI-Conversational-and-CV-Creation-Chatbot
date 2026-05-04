from sqlalchemy import func
from flask_login import UserMixin
from sqlalchemy.dialects.postgresql import UUID
from app.models.abstract import CommonModel, SurrogatePK, db


class Users(CommonModel, SurrogatePK, UserMixin):
    """
    User model for authentication and profile management.
    Stores user credentials and profile information.

    Fields:
    - username (string, required): Unique username for the user.
    - name (string): Full name of the user.
    - phone (string): Contact phone number.
    - address (string): Residential address.
    - email (string, required): Unique email address for the user.
    - password (string, required): Hashed password for authentication.
    - provider_id (string): Unique identifier from OAuth provider (e.g., Google).
    - summary (string): Brief summary or bio of the user.
    - linkedin (string): URL to the user's LinkedIn profile.

    Relationships:
    - experiences: One-to-many relationship with Experience model.
    - educations: One-to-many relationship with Education model.
    - projects: One-to-many relationship with Projects model.
    - activities: One-to-many relationship with ActivitiesAndInterests model.
    - references: One-to-many relationship with References model.
    - conversation: One-to-many relationship with Conversations model.

    """

    __tablename__ = "users"

    username = db.Column(db.String(100), unique=True, nullable=False)
    name = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    address = db.Column(db.String(255))
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=True)
    provider_id = db.Column(db.String(255), unique=True, nullable=True)
    summary = db.Column(db.String)
    linkedin = db.Column(db.String(255), nullable=True)
    nationality = db.Column(db.String(100), nullable=True)

    experiences = db.relationship("Experience", back_populates="user")
    educations = db.relationship("Education", back_populates="user")
    projects = db.relationship("Projects", back_populates="user")
    activities = db.relationship("ActivitiesAndInterests", back_populates="user")
    references = db.relationship("References", back_populates="user")
    certifications = db.relationship("Certifications", back_populates="user")
    achievements = db.relationship("Achievements", back_populates="user")
    languages = db.relationship("Languages", back_populates="user")
    conversation = db.relationship("Conversations", back_populates="user")
    cv_profiles = db.relationship("CvProfile", back_populates="user")


class Conversations(CommonModel, SurrogatePK):
    """
    Conversations model for managing user conversations.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - title (string): Title of the conversation.

    Relationships:
    - messages: One-to-many relationship with Messages model.
    - experiences: One-to-many relationship with Experience model.
    - educations: One-to-many relationship with Education model.
    - projects: One-to-many relationship with Projects model.
    - activities: One-to-many relationship with ActivitiesAndInterests model.
    - references: One-to-many relationship with References model.
    - user: Many-to-one relationship with Users model.
    """

    __tablename__ = "conversations"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    title = db.Column(db.String(255), default="CV Chat")

    messages = db.relationship(
        "Messages",
        back_populates="conversation",
        passive_deletes=True,
    )
    experiences = db.relationship(
        "Experience",
        back_populates="conversation",
        passive_deletes=True,
    )
    educations = db.relationship(
        "Education",
        back_populates="conversation",
        passive_deletes=True,
    )
    projects = db.relationship(
        "Projects",
        back_populates="conversation",
        passive_deletes=True,
    )
    activities = db.relationship(
        "ActivitiesAndInterests",
        back_populates="conversation",
        passive_deletes=True,
    )
    references = db.relationship(
        "References",
        back_populates="conversation",
        passive_deletes=True,
    )
    certifications = db.relationship(
        "Certifications",
        back_populates="conversation",
        passive_deletes=True,
    )
    achievements = db.relationship(
        "Achievements",
        back_populates="conversation",
        passive_deletes=True,
    )
    languages = db.relationship(
        "Languages",
        back_populates="conversation",
        passive_deletes=True,
    )
    cv_profiles = db.relationship(
        "CvProfile",
        back_populates="conversation",
        passive_deletes=True,
    )
    user = db.relationship("Users", back_populates="conversation")


class Messages(CommonModel, SurrogatePK):
    """
    Messages model for managing individual messages within a conversation.

    Fields:
    - conv_id (UUID, required): Foreign key to the Conversations model.
    - timestamp (datetime): Timestamp of when the message was created.
    - role (string, required): Role of the message sender (e.g., user, assistant).
    - detail (string, required): Content of the message.

    Relationships:
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "messages"

    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    timestamp = db.Column(db.DateTime(timezone=True), server_default=func.now())
    role = db.Column(db.String, nullable=False)
    detail = db.Column(db.String, nullable=False)

    conversation = db.relationship("Conversations", back_populates="messages")


class Experience(CommonModel, SurrogatePK):
    """
    Experience model for managing user work experiences.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - conv_id (UUID): Foreign key to the Conversations model.
    - role (string): Role or position held by the user.
    - company (string): Company or organization name.
    - experience_description (string): Description of the experience.
    - start_date (string): Start date of the experience.
    - end_date (string): End date of the experience.
    - is_current (boolean): Indicates if the experience is current.
    - point_1 (string): Additional detail or achievement.
    - point_2 (string): Additional detail or achievement.
    - point_3 (string): Additional detail or achievement.
    - skills (JSON): Skills associated with the experience.

    Relationships:
    - user: Many-to-one relationship with Users model.
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "experience"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )

    role = db.Column(db.String(120))
    company = db.Column(db.String(120))
    location = db.Column(db.String(120), nullable=True)
    experience_description = db.Column(db.String, nullable=True)
    start_date = db.Column(db.String(20))
    end_date = db.Column(db.String(20))
    is_current = db.Column(db.Boolean, default=False)
    is_voluntary = db.Column(db.Boolean, default=False)
    point_1 = db.Column(db.String, nullable=True)
    point_2 = db.Column(db.String, nullable=True)
    point_3 = db.Column(db.String, nullable=True)
    point_4 = db.Column(db.String, nullable=True)
    point_5 = db.Column(db.String, nullable=True)
    skills = db.Column(db.JSON, nullable=True)

    user = db.relationship("Users", back_populates="experiences")
    conversation = db.relationship("Conversations", back_populates="experiences")


class Education(CommonModel, SurrogatePK):
    """
    Education model for managing user educational background.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - conv_id (UUID): Foreign key to the Conversations model.
    - institute_name (string): Name of the educational institute.
    - institute_description (string): Description of the institute.
    - start_year (string): Start year of the education.
    - end_year (string): End year of the education.
    - degree (string): Degree obtained.
    - grade (string): Grade or GPA.
    - fyp_title (string): Title of the final year project.
    - fyp_description (string): Description of the final year project.
    - modules (string): Modules or courses taken.
    - quals (string): Additional qualifications.

    Relationships:
    - user: Many-to-one relationship with Users model.
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "education"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )

    edu_type = db.Column(
        db.String(20), nullable=True, default="university"
    )  # 'university' | 'school'
    institute_name = db.Column(db.String(200))
    location = db.Column(db.String(120), nullable=True)
    institute_description = db.Column(db.String, nullable=True)
    start_year = db.Column(db.String)
    end_year = db.Column(db.String)
    degree = db.Column(db.String(120), nullable=True)
    grade = db.Column(db.String(50), nullable=True)
    fyp_title = db.Column(db.String(255), nullable=True)
    fyp_description = db.Column(db.String, nullable=True)
    modules = db.Column(db.String, nullable=True)
    award = db.Column(db.String(255), nullable=True)
    quals = db.Column(db.String, nullable=True)
    a_levels = db.Column(db.String, nullable=True)
    as_levels = db.Column(db.String, nullable=True)
    gcses = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="educations")
    conversation = db.relationship("Conversations", back_populates="educations")


class Projects(CommonModel, SurrogatePK):
    """
    Projects model for managing user projects.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - conv_id (UUID): Foreign key to the Conversations model.
    - name (string): Name of the project.
    - date (string): Date of the project.
    - point_1 (string): Additional detail or achievement.
    - point_2 (string): Additional detail or achievement.

    Relationships:
    - user: Many-to-one relationship with Users model.
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "projects"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    name = db.Column(db.String(200), nullable=True)
    date = db.Column(db.String(20), nullable=True)
    point_1 = db.Column(db.String, nullable=True)
    point_2 = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="projects")
    conversation = db.relationship("Conversations", back_populates="projects")


class ActivitiesAndInterests(CommonModel, SurrogatePK):
    """
    ActivitiesAndInterests model for managing user activities and interests.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - conv_id (UUID): Foreign key to the Conversations model.
    - category (string): Category of the activity or interest.
    - detail (string): Details of the activity or interest.

    Relationships:
    - user: Many-to-one relationship with Users model.
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "activites_and_interests"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    category = db.Column(db.String(32), nullable=False, default="transferable_skills")
    detail = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="activities")
    conversation = db.relationship("Conversations", back_populates="activities")


class References(CommonModel, SurrogatePK):
    """
    References model for managing user references.

    Fields:
    - user_id (UUID, required): Foreign key to the Users model.
    - conv_id (UUID): Foreign key to the Conversations model.
    - detail (string): Details of the reference.

    Relationships:
    - user: Many-to-one relationship with Users model.
    - conversation: Many-to-one relationship with Conversations model.
    """

    __tablename__ = "references"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    detail = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="references")
    conversation = db.relationship("Conversations", back_populates="references")


class Certifications(CommonModel, SurrogatePK):
    __tablename__ = "certifications"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    detail = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="certifications")
    conversation = db.relationship("Conversations", back_populates="certifications")


class Achievements(CommonModel, SurrogatePK):
    __tablename__ = "achievements"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    detail = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="achievements")
    conversation = db.relationship("Conversations", back_populates="achievements")


class Languages(CommonModel, SurrogatePK):
    __tablename__ = "languages"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    detail = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="languages")
    conversation = db.relationship("Conversations", back_populates="languages")


class CvProfile(CommonModel, SurrogatePK):
    """
    Per-conversation CV personal information.
    Stores CV-specific contact details separately from auth credentials.
    Falls back to Users table if a field is absent.

    Fields:
    - user_id: FK to Users (required)
    - conv_id: FK to Conversations with CASCADE delete (optional — NULL means global for user)
    - name, phone, location, linkedin, nationality, summary: CV personal details
    """

    __tablename__ = "cv_profile"

    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id"), nullable=False)
    conv_id = db.Column(
        UUID(as_uuid=True),
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
    )
    name = db.Column(db.String(200), nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    location = db.Column(db.String(255), nullable=True)
    linkedin = db.Column(db.String(255), nullable=True)
    nationality = db.Column(db.String(100), nullable=True)
    summary = db.Column(db.String, nullable=True)

    user = db.relationship("Users", back_populates="cv_profiles")
    conversation = db.relationship("Conversations", back_populates="cv_profiles")
