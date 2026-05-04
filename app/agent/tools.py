from app.extensions import db
from app.models.models import (
    Users,
    CvProfile,
    Experience,
    Education,
    Projects,
    ActivitiesAndInterests,
    References,
    Certifications,
    Achievements,
    Languages,
)
from app.services.cv_profile_rules import normalize_profile_summary
import string
import re


# ── Helpers ───────────────────────────────────────────────────────────────────


def _split(detail: str, index: int, fallback: str = "") -> str:
    """Split pipe-separated string and return part at index."""
    if not detail:
        return fallback
    parts = [p.strip() for p in detail.split("|")]
    return parts[index] if index < len(parts) else fallback


def _norm_pipe_text(detail: str) -> str:
    """Normalize pipe-separated content for stable duplicate comparisons."""
    if not detail:
        return ""
    parts = [p.strip().lower() for p in str(detail).split("|")]
    return " | ".join(parts)


def _norm_text(detail: str | None) -> str:
    if not detail:
        return ""
    text = " ".join(str(detail).strip().lower().split())
    return text.translate(str.maketrans("", "", string.punctuation))


def _norm_reference_text(detail: str | None) -> str:
    text = _norm_text(detail)
    if text in {"available on request", "available upon request"}:
        return "available on request"
    return text


def _achievement_duplicate_key(detail: str | None) -> str:
    """Normalize achievement text while ignoring standalone year tokens."""
    text = _norm_text(detail)
    text = re.sub(r"\b(19|20)\d{2}\b", "", text)
    return " ".join(text.split())


def _language_duplicate_key(detail: str | None) -> str:
    """Treat same language as duplicate regardless of proficiency wording."""
    primary = _split(str(detail or ""), 0)
    key = _norm_text(primary)
    return key or _norm_text(detail)


def _year_key(value: str | None) -> str:
    text = str(value or "")
    match = re.search(r"\b(19|20)\d{2}\b", text)
    if match:
        return match.group(0)
    return _norm_text(text)


def _education_duplicate_key(detail: str, edu_type: str | None = None) -> tuple:
    inferred_type = (
        "school" if _looks_like_school(detail) else (edu_type or "university")
    )
    inferred_type = inferred_type.strip().lower()
    if inferred_type == "school":
        institute, start_raw, end_raw, _qualification, _location = (
            _school_fields_from_detail(detail)
        )
        institute = _norm_text(institute)
        start_year = _year_key(start_raw)
        end_year = _year_key(end_raw)
        # For school rows, institute + date range is the most stable practical key.
        return ("school", institute, start_year, end_year)

    institute = _norm_text(_split(detail, 0))
    start_year = _year_key(_split(detail, 1))
    end_year = _year_key(_split(detail, 2))
    if inferred_type == "school":
        qualification = _norm_text(_split(detail, 3))
        return ("school", institute, start_year, end_year, qualification)
    degree = _norm_text(_split(detail, 3))
    return ("university", institute, start_year, end_year, degree)


def _project_duplicate_key(detail: str) -> tuple:
    name = _norm_text(_split(detail, 0))
    date = _year_key(_split(detail, 1))
    point_1 = _norm_text(_split(detail, 2))
    point_2 = _norm_text(_split(detail, 3))
    return (name, date, point_1, point_2)


def _split_certification_entries(detail: str) -> list[str]:
    parts = [p.strip() for p in str(detail or "").split("|")]
    while parts and not parts[-1]:
        parts.pop()

    if len(parts) <= 3:
        return [" | ".join(parts).strip(" |")]

    grouped = []
    for idx in range(0, len(parts), 3):
        chunk = parts[idx : idx + 3]
        if any(chunk):
            grouped.append(" | ".join(chunk).strip(" |"))
    return grouped or [str(detail or "").strip()]


def _is_empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, list):
        return len(value) == 0
    return False


def _merge_if_missing(row, field: str, incoming) -> bool:
    if _is_empty(incoming):
        return False
    existing = getattr(row, field, None)
    if _is_empty(existing):
        setattr(row, field, incoming)
        return True
    return False


def _merge_skills_if_missing(
    row: Experience, incoming_skills: list[str] | None
) -> bool:
    if not incoming_skills:
        return False
    existing = row.skills if isinstance(row.skills, list) else []
    merged = list(existing)
    changed = False
    existing_norm = {_norm_text(item) for item in existing}
    for skill in incoming_skills:
        if _norm_text(skill) in existing_norm:
            continue
        merged.append(skill)
        existing_norm.add(_norm_text(skill))
        changed = True
    if changed:
        row.skills = merged
    return changed


def _upsert_merge_experience(existing: Experience, detail: str) -> bool:
    incoming = Experience()
    _apply_experience(incoming, detail)
    changed = False
    changed = _merge_if_missing(existing, "location", incoming.location) or changed
    changed = _merge_if_missing(existing, "end_date", incoming.end_date) or changed
    changed = _merge_if_missing(existing, "point_1", incoming.point_1) or changed
    changed = _merge_if_missing(existing, "point_2", incoming.point_2) or changed
    changed = _merge_if_missing(existing, "point_3", incoming.point_3) or changed
    changed = _merge_if_missing(existing, "point_4", incoming.point_4) or changed
    changed = _merge_if_missing(existing, "point_5", incoming.point_5) or changed
    changed = _merge_skills_if_missing(existing, incoming.skills) or changed
    if incoming.is_current and not existing.is_current:
        existing.is_current = True
        changed = True
    return changed


def _upsert_merge_education(
    existing: Education, detail: str, category: str | None
) -> bool:
    incoming = Education()
    _apply_education(incoming, detail, category)
    changed = False
    fields = [
        "location",
        "grade",
        "fyp_title",
        "fyp_description",
        "modules",
        "award",
        "quals",
        "a_levels",
        "as_levels",
        "gcses",
    ]
    for field in fields:
        changed = (
            _merge_if_missing(existing, field, getattr(incoming, field, None))
            or changed
        )
    return changed


def _upsert_merge_project(existing: Projects, detail: str) -> bool:
    incoming = Projects()
    _apply_project(incoming, detail)
    changed = False
    changed = _merge_if_missing(existing, "date", incoming.date) or changed
    changed = _merge_if_missing(existing, "point_1", incoming.point_1) or changed
    changed = _merge_if_missing(existing, "point_2", incoming.point_2) or changed
    return changed


def _get_user(email: str):
    return Users.query.filter_by(email=email).first()


def _get_id(row):
    """Get primary key value from a model row."""
    pk = row.__mapper__.primary_key_from_instance(row)
    return pk[0] if pk else None


# ── Serializers: model row → dict ────────────────────────────────────────────


def _serialize(row) -> dict:
    if isinstance(row, Experience):
        end = "Present" if row.is_current else (row.end_date or "")
        skills_str = (
            ", ".join(row.skills)
            if isinstance(row.skills, list)
            else (row.skills or "")
        )
        detail = " | ".join(
            [
                row.role or "",
                row.company or "",
                row.start_date or "",
                end,
                row.point_1 or "",
                row.point_2 or "",
                row.point_3 or "",
                row.point_4 or "",  # index 7
                row.point_5 or "",  # index 8
                skills_str,  # index 9
                row.location or "",  # index 10
            ]
        )

    elif isinstance(row, Education):
        edu_type = row.edu_type or (
            "school" if (row.a_levels or row.gcses) else "university"
        )
        if edu_type == "school":
            # Format: Name | Start | End | A-Levels | AS-Levels | GCSEs | Location
            detail = " | ".join(
                [
                    row.institute_name or "",
                    row.start_year or "",
                    row.end_year or "",
                    row.a_levels or row.quals or "",
                    row.as_levels or "",
                    row.gcses or "",
                    row.location or "",
                ]
            )
        else:
            # University: Name | Start | End | Degree | Grade | FYP | FYPDesc | Modules | Award | Location
            detail = " | ".join(
                [
                    row.institute_name or "",
                    row.start_year or "",
                    row.end_year or "",
                    row.degree or "",
                    row.grade or "",
                    row.fyp_title or "",
                    row.fyp_description or "",
                    row.modules or "",
                    row.award or "",  # index 8
                    row.location or "",  # index 9
                ]
            )

    elif isinstance(row, Projects):
        detail = " | ".join(
            [
                row.name or "",
                row.date or "",
                row.point_1 or "",
                row.point_2 or "",
            ]
        )

    elif isinstance(row, ActivitiesAndInterests):
        detail = row.detail or ""

    elif isinstance(row, References):
        detail = row.detail or ""

    elif isinstance(row, Certifications):
        detail = row.detail or ""

    elif isinstance(row, Achievements):
        detail = row.detail or ""

    elif isinstance(row, Languages):
        detail = row.detail or ""

    else:
        detail = ""

    row_id = _get_id(row)
    payload = {
        "row_id": str(row_id) if row_id else None,
        "detail": detail.strip(" |"),
    }
    if isinstance(row, ActivitiesAndInterests):
        payload["category"] = row.category or "transferable_skills"
    elif isinstance(row, Education):
        payload["edu_type"] = row.edu_type or "university"
    elif isinstance(row, Experience):
        payload["is_voluntary"] = bool(row.is_voluntary)
    return payload


# ── Parsers: pipe string → model columns ─────────────────────────────────────


def _apply_experience(row: Experience, detail: str):
    parts = [p.strip() for p in str(detail or "").split("|")]

    def _looks_like_date_token(value: str) -> bool:
        v = (value or "").strip().lower()
        if not v:
            return False
        if v in {"present", "current", "ongoing"}:
            return True
        if re.search(r"\b(19|20)\d{2}\b", v):
            return True
        months = (
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "sept",
            "oct",
            "nov",
            "dec",
        )
        return any(m in v for m in months)

    row.role = parts[0] if len(parts) > 0 else ""
    row.company = parts[1] if len(parts) > 1 else ""

    # Supported formats:
    # 1) Legacy: Role | Company | Start | End | P1 | P2 | P3 | P4 | P5 | Skills | Location
    # 2) Newer:  Role | Company | Location | Start | End | P1 | P2 | P3 | P4 | P5 | Skills
    is_newer_layout = (
        len(parts) >= 5
        and not _looks_like_date_token(parts[2])
        and _looks_like_date_token(parts[3])
    )

    if is_newer_layout:
        row.location = parts[2]
        row.start_date = parts[3]
        end = parts[4]
        payload = parts[5:]
        if len(payload) >= 2 and "," in payload[-1]:
            bullets = payload[:-1]
            skills_raw = payload[-1]
        else:
            bullets = payload
            skills_raw = ""
        row.point_1 = bullets[0] if len(bullets) > 0 else ""
        row.point_2 = bullets[1] if len(bullets) > 1 else ""
        row.point_3 = bullets[2] if len(bullets) > 2 else ""
        row.point_4 = bullets[3] if len(bullets) > 3 else None
        row.point_5 = bullets[4] if len(bullets) > 4 else None
    else:
        row.start_date = parts[2] if len(parts) > 2 else ""
        end = parts[3] if len(parts) > 3 else ""
        row.point_1 = parts[4] if len(parts) > 4 else ""
        row.point_2 = parts[5] if len(parts) > 5 else ""
        row.point_3 = parts[6] if len(parts) > 6 else ""
        row.point_4 = parts[7] if len(parts) > 7 else None
        row.point_5 = parts[8] if len(parts) > 8 else None
        skills_raw = parts[9] if len(parts) > 9 else ""
        row.location = parts[10] if len(parts) > 10 else ""

    row.is_current = end.lower() == "present"
    row.end_date = None if row.is_current else end
    row.skills = (
        [s.strip() for s in skills_raw.split(",") if s.strip()] if skills_raw else []
    )


_SCHOOL_CONTENT_PATTERNS = (
    "a-level",
    "a level",
    "as-level",
    "as level",
    "gcse",
    "btec",
    "sixth form",
    "college",
    "academy",
)


_GCSE_PLACEHOLDER_SNIPPETS = (
    "gcse",
    "n subjects",
    "xas",
    "ybs",
    "zcs",
)


def _looks_like_school(detail: str) -> bool:
    """Return True if the pipe-string content strongly suggests a school entry."""
    lower = detail.lower()
    # Position 3 (index 3) — the qualifications field — is the most reliable signal
    pos3 = _split(detail, 3).lower()
    if any(
        pat in pos3
        for pat in ("a-level", "a level", "as-level", "as level", "gcse", "btec")
    ):
        return True
    # Alternate format sometimes starts with qualification label first:
    # "A Levels | School Name | Start | End | Grades ..."
    pos0 = _split(detail, 0).lower()
    if any(
        pat in pos0
        for pat in ("a-level", "a level", "as-level", "as level", "gcse", "btec")
    ):
        return True
    # Institution name (position 0) heuristic
    pos0 = _split(detail, 0).lower()
    if any(
        pat in pos0
        for pat in ("sixth form", "college", "academy", "school", "high school")
    ):
        return True
    return False


def _school_fields_from_detail(detail: str) -> tuple[str, str, str, str, str]:
    """Parse school detail from either canonical or alternate order.

    Canonical expected:
      Name | Start | End | A-Levels | AS-Levels | GCSEs | Location

    Alternate seen in model output:
      A Levels | Name | Start | End | Grades | ... | Location
    """
    parts = [p.strip() for p in str(detail or "").split("|")]

    qual_first = _split(detail, 0)
    is_alt = (
        any(
            token in qual_first.lower()
            for token in ("a-level", "a level", "as-level", "as level", "gcse", "btec")
        )
        and len(parts) >= 5
    )

    if is_alt:
        institute = parts[1] if len(parts) > 1 else ""
        start_year = parts[2] if len(parts) > 2 else ""
        end_year = parts[3] if len(parts) > 3 else ""
        grades = parts[4] if len(parts) > 4 else ""
        if (
            grades
            and "a-level" in qual_first.lower()
            and "a-level" not in grades.lower()
        ):
            qualification = f"A-Levels: {grades}"
        else:
            qualification = grades or qual_first
        location = ""
        for candidate in reversed(parts[5:]):
            if candidate:
                location = candidate
                break
        return institute, start_year, end_year, qualification, location

    institute = _split(detail, 0)
    start_year = _split(detail, 1)
    end_year = _split(detail, 2)
    qualification = _split(detail, 3)
    location = _split(detail, 6)
    return institute, start_year, end_year, qualification, location


def _is_placeholder_gcse_text(value: str | None) -> bool:
    """Detect model-generated GCSE placeholder text from prompt examples."""
    if not value:
        return False
    low = value.strip().lower()
    return all(token in low for token in _GCSE_PLACEHOLDER_SNIPPETS)


def _apply_education(row: Education, detail: str, edu_type: str | None = None):
    # Determine edu_type: content-based detection wins over explicit param to prevent
    # LLM mis-classification (e.g. passing category='university' for a sixth form entry)
    if _looks_like_school(detail):
        row.edu_type = "school"
    elif edu_type:
        row.edu_type = edu_type.strip().lower()
    elif not row.edu_type:
        parts_count = len([p for p in detail.split("|")])
        row.edu_type = "university" if parts_count >= 9 else "school"

    row.institute_name = _split(detail, 0)
    row.start_year = _split(detail, 1)
    row.end_year = _split(detail, 2)

    if row.edu_type == "school":
        # Handle both canonical and qualification-first school layouts.
        qual_first = _split(detail, 0)
        is_alt = any(
            token in qual_first.lower()
            for token in ("a-level", "a level", "as-level", "as level", "gcse", "btec")
        )
        institute, start_year, end_year, qualification, location = (
            _school_fields_from_detail(detail)
        )
        row.institute_name = institute
        row.start_year = start_year
        row.end_year = end_year
        row.a_levels = qualification
        row.as_levels = "" if is_alt else _split(detail, 4)
        gcses_raw = "" if is_alt else _split(detail, 5)
        row.gcses = None if _is_placeholder_gcse_text(gcses_raw) else gcses_raw
        row.location = location
        row.quals = None
        row.degree = None
        row.grade = None
        row.fyp_title = None
        row.fyp_description = None
        row.modules = None
        row.award = None
    else:
        # University: Name | Start | End | Degree | Grade | FYP | FYPDesc | Modules | Award | Location
        parts = [p.strip() for p in detail.split("|")]
        if len(parts) >= 5:
            row.degree = _split(detail, 3)
            row.grade = _split(detail, 4)
            row.fyp_title = _split(detail, 5)
            row.fyp_description = _split(detail, 6)
            row.modules = _split(detail, 7)
            row.award = _split(detail, 8)
            row.location = _split(detail, 9)
        else:
            # Legacy 4-part fallback
            row.quals = _split(detail, 3)
        row.a_levels = None
        row.as_levels = None
        row.gcses = None


def _apply_project(row: Projects, detail: str):
    row.name = _split(detail, 0)
    row.date = _split(detail, 1)
    row.point_1 = _split(detail, 2)
    row.point_2 = _split(detail, 3)


def _normalise_activity_category(category: str | None) -> str:
    if not category:
        return "transferable_skills"

    normalized = str(category).strip().lower().replace(" ", "_").replace("&", "and")
    aliases = {
        "transferable_skills": "transferable_skills",
        "transferable_skill": "transferable_skills",
        "skill": "transferable_skills",
        "skills": "transferable_skills",
        "additional_skills": "transferable_skills",
        "interest": "interests",
        "interests": "interests",
        "positions_of_responsibility": "positions_of_responsibility",
        "position_of_responsibility": "positions_of_responsibility",
        "positions": "positions_of_responsibility",
        "position": "positions_of_responsibility",
        "responsibility": "positions_of_responsibility",
        "responsibilities": "positions_of_responsibility",
        "volunteering": "interests",
        "voluntary": "interests",
        "leisure": "interests",
    }
    return aliases.get(normalized, "transferable_skills")


def _extract_activity_category_from_detail(detail: str) -> tuple[str, str | None]:
    """Extract category when model appends it as the final pipe token in detail."""
    parts = [p.strip() for p in str(detail or "").split("|")]
    if not parts:
        return "", None

    last = parts[-1]
    normalized_last = str(last).strip().lower().replace(" ", "_").replace("&", "and")
    valid = {"transferable_skills", "interests", "positions_of_responsibility"}
    if normalized_last in valid:
        content = " | ".join(parts[:-1]).strip(" |")
        return content, normalized_last
    return str(detail or ""), None


def _apply_activity(
    row: ActivitiesAndInterests, detail: str, category: str | None = None
):
    extracted_detail, extracted_category = _extract_activity_category_from_detail(
        detail
    )
    effective_category = category or extracted_category
    row.category = _normalise_activity_category(effective_category)
    row.detail = extracted_detail or detail


def _apply_reference(row: References, detail: str):
    row.detail = detail


def _apply_certification(row: Certifications, detail: str):
    row.detail = detail


def _apply_achievement(row: Achievements, detail: str):
    row.detail = detail


def _apply_language(row: Languages, detail: str):
    row.detail = detail


_APPLY = {
    Experience: _apply_experience,
    Education: _apply_education,
    Projects: _apply_project,
    ActivitiesAndInterests: _apply_activity,
    References: _apply_reference,
    Certifications: _apply_certification,
    Achievements: _apply_achievement,
    Languages: _apply_language,
}


# ── Personal info ─────────────────────────────────────────────────────────────


def upsert_personal_info(email: str, fields: dict, conv_id=None):
    user = Users.query.filter_by(email=email).first()
    if not user:
        return False, "User not found"

    if conv_id is not None and isinstance(conv_id, str):
        from uuid import UUID as _UUID

        conv_id = _UUID(conv_id)

    # Find or create the CvProfile row for this user+conv
    q = CvProfile.query.filter_by(user_id=user.id)
    if conv_id is not None:
        q = q.filter_by(conv_id=conv_id)
    else:
        q = q.filter(CvProfile.conv_id.is_(None))
    profile = q.first()

    if profile is None:
        profile = CvProfile(user_id=user.id, conv_id=conv_id)
        db.session.add(profile)
        changed = True
    else:
        changed = False

    field_map = {
        "name": "name",
        "phone": "phone",
        "location": "location",
        "linkedin": "linkedin",
        "nationality": "nationality",
        "summary": "summary",
    }
    for ai_field, col in field_map.items():
        if ai_field not in fields or not fields[ai_field]:
            continue
        incoming = str(fields[ai_field]).strip()
        if ai_field == "summary":
            incoming = normalize_profile_summary(incoming)
        existing = str(getattr(profile, col, "") or "").strip()
        if incoming != existing:
            setattr(profile, col, incoming)
            changed = True

    if not changed:
        return True, "Personal info unchanged"

    db.session.commit()
    return True, "Personal info updated"


def get_personal_info(email: str, conv_id=None):
    user = Users.query.filter_by(email=email).first()
    if not user:
        return False, "User not found"

    if conv_id is not None and isinstance(conv_id, str):
        from uuid import UUID as _UUID

        conv_id = _UUID(conv_id)

    # Prefer CvProfile (conv-scoped, then user-global), fall back to Users
    profile = None
    if conv_id is not None:
        profile = CvProfile.query.filter_by(user_id=user.id, conv_id=conv_id).first()
    if profile is None:
        profile = (
            CvProfile.query.filter_by(user_id=user.id)
            .filter(CvProfile.conv_id.is_(None))
            .first()
        )

    def _pick(cv_val, auth_val):
        return cv_val if cv_val else (auth_val or "Not set")

    return True, {
        "name": _pick(profile.name if profile else None, user.name or user.username),
        "email": user.email or "Not set",  # always from auth
        "phone": _pick(profile.phone if profile else None, user.phone),
        "location": _pick(profile.location if profile else None, user.address),
        "linkedin": _pick(profile.linkedin if profile else None, user.linkedin),
        "nationality": _pick(
            profile.nationality if profile else None, user.nationality
        ),
        "summary": _pick(profile.summary if profile else None, user.summary),
    }


# ── CRUD ──────────────────────────────────────────────────────────────────────


def get_data(email: str, name_of_table, conv_id=None):
    user = _get_user(email)
    if not user:
        return False, "User not found"

    query = name_of_table.query.filter_by(user_id=user.id)
    if conv_id is not None:
        if isinstance(conv_id, str):
            from uuid import UUID as _UUID

            conv_id = _UUID(conv_id)
        query = query.filter_by(conv_id=conv_id)
    rows = query.order_by(name_of_table.created_at.asc(), name_of_table.id.asc()).all()
    if not rows:
        return False, "No data found"

    return True, [_serialize(row) for row in rows]


def add_data(
    email: str,
    name_of_table,
    new_detail: str,
    conv_id=None,
    category: str | None = None,
):
    user = _get_user(email)
    if not user:
        return False, "User not found"

    apply_fn = _APPLY.get(name_of_table)
    if apply_fn is None:
        return False, f"Unknown table: {name_of_table}"
    if name_of_table is ActivitiesAndInterests and not category:
        new_detail, extracted_category = _extract_activity_category_from_detail(
            new_detail
        )
        category = extracted_category
        if not category:
            return False, "Category is required for Activities and Interests"

    if conv_id is not None and isinstance(conv_id, str):
        from uuid import UUID as _UUID

        conv_id = _UUID(conv_id)

    # ── Duplicate-prevention checks ───────────────────────────────────────
    if name_of_table is ActivitiesAndInterests:
        normed_cat = _normalise_activity_category(category)
        norm_detail = _norm_text(new_detail)
        dup_q = ActivitiesAndInterests.query.filter_by(user_id=user.id)
        if conv_id is not None:
            dup_q = dup_q.filter_by(conv_id=conv_id)
        for row in dup_q.all():
            if _norm_text(row.detail) == norm_detail:
                existing_cat = row.category or normed_cat
                if existing_cat == normed_cat:
                    return True, (
                        f"Entry already exists in '{normed_cat}' — skipped duplicate."
                    )
                # Categories are independent: same detail can exist under a
                # different category (e.g., interests vs positions_of_responsibility).
                continue

    elif name_of_table in (References, Certifications, Achievements, Languages):
        candidate_details = [new_detail]
        if name_of_table is Certifications:
            candidate_details = _split_certification_entries(new_detail)
        dup_q = name_of_table.query.filter_by(user_id=user.id)
        if conv_id is not None:
            dup_q = dup_q.filter_by(conv_id=conv_id)
        existing_norms = set()
        for row in dup_q.all():
            row_detail = row.detail or ""
            if name_of_table is References:
                existing_norms.add(_norm_reference_text(row_detail))
            elif name_of_table is Certifications:
                for item in _split_certification_entries(row_detail):
                    existing_norms.add(_norm_text(_split(item, 0)))
            elif name_of_table is Achievements:
                existing_norms.add(_achievement_duplicate_key(row_detail))
            elif name_of_table is Languages:
                existing_norms.add(_language_duplicate_key(row_detail))
            else:
                existing_norms.add(_norm_text(row_detail))

        candidate_norms = []
        for detail in candidate_details:
            if name_of_table is References:
                candidate_norms.append(_norm_reference_text(detail))
            elif name_of_table is Certifications:
                candidate_norms.append(_norm_text(_split(detail, 0)))
            elif name_of_table is Achievements:
                candidate_norms.append(_achievement_duplicate_key(detail))
            elif name_of_table is Languages:
                candidate_norms.append(_language_duplicate_key(detail))
            else:
                candidate_norms.append(_norm_text(detail))

        if candidate_norms and all(norm in existing_norms for norm in candidate_norms):
            label = name_of_table.__tablename__.rstrip("s").capitalize()
            return True, f"{label} already exists — skipped duplicate."

    elif name_of_table is Experience:
        # Upsert key: same role + company + start date
        probe = Experience()
        _apply_experience(probe, new_detail)
        role_new = (probe.role or "").strip().lower()
        company_new = (probe.company or "").strip().lower()
        start_new = (probe.start_date or "").strip().lower()
        if role_new and company_new:
            dup_q = Experience.query.filter_by(user_id=user.id)
            if conv_id is not None:
                dup_q = dup_q.filter_by(conv_id=conv_id)
            for row in dup_q.all():
                if (
                    (row.company or "").strip().lower() == company_new
                    and (row.role or "").strip().lower() == role_new
                    and (row.start_date or "").strip().lower() == start_new
                ):
                    merged = _upsert_merge_experience(row, new_detail)
                    if merged:
                        db.session.commit()
                        return (
                            True,
                            "Merged with existing Experience entry (filled missing fields).",
                        )
                    return True, "Experience entry already exists — no changes needed."

    elif name_of_table is Projects:
        # Upsert by semantic key so punctuation/date variants don't duplicate rows.
        new_key = _project_duplicate_key(new_detail)
        dup_q = Projects.query.filter_by(user_id=user.id)
        if conv_id is not None:
            dup_q = dup_q.filter_by(conv_id=conv_id)
        for row in dup_q.all():
            existing_detail = _serialize(row).get("detail") or ""
            if _project_duplicate_key(existing_detail) == new_key:
                merged = _upsert_merge_project(row, new_detail)
                if merged:
                    db.session.commit()
                    return (
                        True,
                        "Merged with existing Project entry (filled missing fields).",
                    )
                return True, "Project already exists — no changes needed."
            if new_key[0] and _norm_text(row.name or "") == new_key[0]:
                merged = _upsert_merge_project(row, new_detail)
                if merged:
                    db.session.commit()
                    return (
                        True,
                        "Merged with existing Project entry (filled missing fields).",
                    )
                return True, "Project already exists — no changes needed."

    elif name_of_table is Education:
        # Upsert by stable semantic key.
        dedupe_key = _education_duplicate_key(new_detail, category)
        dup_q = Education.query.filter_by(user_id=user.id)
        if conv_id is not None:
            dup_q = dup_q.filter_by(conv_id=conv_id)
        for row in dup_q.all():
            existing_detail = _serialize(row).get("detail") or ""
            existing_key = _education_duplicate_key(existing_detail, row.edu_type)
            if existing_key == dedupe_key:
                merged = _upsert_merge_education(row, new_detail, category)
                if merged:
                    db.session.commit()
                    return (
                        True,
                        "Merged with existing Education entry (filled missing fields).",
                    )
                return True, "Education entry already exists — no changes needed."
    # ─────────────────────────────────────────────────────────────────────

    if name_of_table is Certifications:
        entries = _split_certification_entries(new_detail)
        dup_q = Certifications.query.filter_by(user_id=user.id)
        if conv_id is not None:
            dup_q = dup_q.filter_by(conv_id=conv_id)
        existing_names = {
            _norm_text(_split(row.detail or "", 0))
            for row in dup_q.all()
            if _split(row.detail or "", 0)
        }

        added_count = 0
        for entry in entries:
            entry_name = _norm_text(_split(entry, 0))
            if entry_name and entry_name in existing_names:
                continue
            new_row = Certifications(user_id=user.id, conv_id=conv_id)
            _apply_certification(new_row, entry)
            db.session.add(new_row)
            if entry_name:
                existing_names.add(entry_name)
            added_count += 1

        skipped_count = max(0, len(entries) - added_count)
        if added_count == 0:
            return True, "Certification already exists — no changes needed."
        db.session.commit()
        if added_count == 1 and skipped_count == 0:
            return True, "Added successfully"
        if skipped_count == 0:
            return True, f"Added successfully ({added_count} certifications)"
        return True, (
            f"Upserted certifications: added {added_count}, unchanged {skipped_count}."
        )

    new_row = name_of_table(user_id=user.id, conv_id=conv_id)
    if name_of_table in (ActivitiesAndInterests, Education):
        apply_fn(new_row, new_detail, category)
    else:
        apply_fn(new_row, new_detail)
    db.session.add(new_row)
    db.session.commit()

    return True, "Added successfully"


def update_data(
    email: str, name_of_table, row_id, new_detail: str, category: str | None = None
):
    user = _get_user(email)
    if not user:
        return False, "User not found"

    row = db.session.get(name_of_table, row_id)
    if not row:
        return False, "Row not found"

    if row.user_id != user.id:
        return False, "Permission denied"

    apply_fn = _APPLY.get(name_of_table)
    if apply_fn is None:
        return False, f"Unknown table: {name_of_table}"
    if name_of_table is ActivitiesAndInterests and not category:
        return False, "Category is required for Activities and Interests"

    if name_of_table in (ActivitiesAndInterests, Education):
        apply_fn(row, new_detail, category)
    else:
        apply_fn(row, new_detail)
    db.session.commit()

    return True, "Updated successfully"


def delete_data(email: str, name_of_table, row_id):
    user = _get_user(email)
    if not user:
        return False, "User not found"

    row = db.session.get(name_of_table, row_id)
    if not row:
        return False, "Row not found"

    if row.user_id != user.id:
        return False, "Permission denied"

    db.session.delete(row)
    db.session.commit()

    return True, "Deleted successfully"


# ── Patch: modify a single column on an existing row ─────────────────────────

_PATCH_ALLOWED_FIELDS = {
    Experience: {
        "role",
        "company",
        "location",
        "start_date",
        "end_date",
        "is_current",
        "is_voluntary",
        "point_1",
        "point_2",
        "point_3",
        "point_4",
        "point_5",
        "skills",
    },
    Education: {
        "institute_name",
        "edu_type",
        "location",
        "start_year",
        "end_year",
        "degree",
        "grade",
        "fyp_title",
        "fyp_description",
        "modules",
        "award",
        "quals",
        "a_levels",
        "as_levels",
        "gcses",
    },
    Projects: {"name", "date", "point_1", "point_2"},
    ActivitiesAndInterests: {"detail", "category"},
    References: {"detail"},
    Certifications: {"detail"},
    Achievements: {"detail"},
    Languages: {"detail"},
}


def patch_cv_field(email: str, name_of_table, row_id, field: str, value: str):
    """Set one column on an existing CV row without touching the other columns."""
    user = _get_user(email)
    if not user:
        return False, "User not found"

    row = db.session.get(name_of_table, row_id)
    if not row:
        return False, "Row not found"

    if row.user_id != user.id:
        return False, "Permission denied"

    allowed = _PATCH_ALLOWED_FIELDS.get(name_of_table, set())
    if field not in allowed:
        return False, (
            f"Field '{field}' is not patchable on {name_of_table.__tablename__}. "
            f"Allowed fields: {sorted(allowed)}"
        )

    if field == "skills":
        # Accept comma-separated string, store as deduplicated JSON list
        raw_skills = [s.strip() for s in value.split(",") if s.strip()] if value else []
        seen_lower: set[str] = set()
        deduped: list[str] = []
        for s in raw_skills:
            key = s.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                deduped.append(s)
        setattr(row, field, deduped)
    elif field in ("is_current", "is_voluntary"):
        flag = str(value).strip().lower() in ("true", "yes", "1", "present")
        setattr(row, field, flag)
        if field == "is_current" and flag:
            row.end_date = None
    else:
        setattr(row, field, value if value else None)

    db.session.commit()
    return True, f"Field '{field}' updated successfully."


# ── Bulk-delete all activities of one category ────────────────────────────────


def delete_activities_by_category(email: str, category: str, user_id=None):
    """Delete every ActivitiesAndInterests row for a user that matches *category*.
    Rows of the other category are NEVER touched.
    """
    user = _get_user(email)
    if not user:
        return False, "User not found"

    normalised = _normalise_activity_category(category)
    rows = ActivitiesAndInterests.query.filter_by(
        user_id=user.id, category=normalised
    ).all()

    if not rows:
        return True, f"No {normalised} entries found (nothing to delete)."

    count = len(rows)
    for row in rows:
        db.session.delete(row)
    db.session.commit()
    return True, f"Deleted {count} {normalised} entry/entries."
