from datetime import datetime
from pathlib import Path
import html as _html
import re
from app.services.cv_profile_rules import normalize_profile_summary

from app.models.models import (
    Achievements,
    ActivitiesAndInterests,
    Certifications,
    CvProfile,
    Education,
    Experience,
    Languages,
    Projects,
    References,
    Users,
)

TEMPLATE_PATH = (
    Path(__file__).parent.resolve().parents[1] / "templates" / "cv_template.html"
)

_MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_DEFAULT_REFEREES_TEXT = (
    "Names and addresses of 2 referees will be made available upon request."
)


# ── Scalar helpers ────────────────────────────────────────────────────────────


def _safe(value, fallback: str = "") -> str:
    if value is None:
        return fallback
    return str(value).strip()


def _e(text) -> str:
    """HTML-escape a value for safe injection into the template."""
    return _html.escape(str(text or ""), quote=True)


def _date_sort_key(value: str):
    if not value:
        return (0, 0)
    text = str(value).strip().lower()
    if not text:
        return (0, 0)
    if text in {"present", "current", "now", "ongoing"}:
        now = datetime.utcnow()
        return (now.year, now.month)
    year_match = re.search(r"(19|20)\d{2}", text)
    if not year_match:
        return (0, 0)
    year = int(year_match.group(0))
    month = 12
    for name, num in _MONTH_MAP.items():
        if re.search(rf"\b{name}\b", text):
            month = num
            break
    return (year, month)


def _year_sort_value(value: str | None) -> int:
    if not value:
        return 0
    text = str(value).strip().lower()
    if not text:
        return 0
    if text in {"present", "current", "now", "ongoing", "expected"}:
        return 9999
    year_match = re.search(r"(19|20)\d{2}", text)
    return int(year_match.group(0)) if year_match else 0


def _edu_sort_key(row):
    return (
        _year_sort_value(row.end_year),
        _year_sort_value(row.start_year),
        row.created_at or row.updated_at,
        row.id,
    )


def _exp_sort_key(row):
    return (
        1 if row.is_current else 0,
        _date_sort_key(row.end_date),
        _date_sort_key(row.start_date),
        row.created_at or row.updated_at,
    )


def _proj_sort_key(row):
    return (
        _date_sort_key(row.date),
        row.created_at or row.updated_at,
        row.id,
    )


def _is_placeholder_gcse_text(value: str | None) -> bool:
    if not value:
        return False
    low = str(value).strip().lower()
    return (
        "gcse" in low
        and "n subjects" in low
        and "xas" in low
        and "ybs" in low
        and "zcs" in low
    )


# ── HTML section renderers ────────────────────────────────────────────────────


def _render_exp_entry(exp) -> str:
    end = "Present" if exp.is_current else (_safe(exp.end_date) or "")
    loc_html = (
        f', <span class="entry-location">{_e(exp.location)}</span>'
        if exp.location
        else ""
    )
    bullets = []
    for pt in [
        exp.point_1,
        exp.point_2,
        exp.point_3,
        getattr(exp, "point_4", None),
        getattr(exp, "point_5", None),
    ]:
        if pt and str(pt).strip():
            bullets.append(f"          <li>{_e(str(pt).strip())}</li>")
    bullets_html = "\n".join(bullets)
    return (
        f'\n      <div class="entry">'
        f'\n        <div class="entry-header">'
        f'\n          <span class="entry-org">{_e(exp.company or "")}{loc_html}</span>'
        f'\n          <span class="entry-dates">{_e(exp.start_date or "")} \u2013 {_e(end)}</span>'
        f"\n        </div>"
        f'\n        <p class="entry-role">{_e(exp.role or "")}</p>'
        f'\n        <ul class="entry-bullets">\n{bullets_html}\n        </ul>'
        f"\n      </div>"
    )


def _render_edu_entry(edu) -> str:
    edu_type = edu.edu_type or "university"
    dates = f"{_safe(edu.start_year)} \u2013 {_safe(edu.end_year)}"
    loc_html = (
        f', <span class="entry-location">{_e(edu.location)}</span>'
        if edu.location
        else ""
    )
    lines = []

    if edu_type == "school":
        a_levels = _safe(edu.a_levels or edu.quals)
        as_levels = _safe(edu.as_levels)
        gcses = _safe(edu.gcses)
        if _is_placeholder_gcse_text(gcses):
            gcses = ""
        if a_levels:
            lines.append(f'        <p class="edu-detail">{_e(a_levels)}</p>')
        if as_levels:
            lines.append(f'        <p class="edu-detail">{_e(as_levels)}</p>')
        if gcses:
            lines.append(f'        <p class="edu-detail">{_e(gcses)}</p>')
    else:
        degree_str = _safe(edu.degree)
        grade_str = _safe(edu.grade)
        if degree_str:
            grade_part = f" \u2014 {_e(grade_str)}" if grade_str else ""
            lines.append(
                f'        <p class="entry-role">{_e(degree_str)}{grade_part}</p>'
            )
        if edu.fyp_title:
            desc_part = f": {_e(edu.fyp_description)}" if edu.fyp_description else ""
            lines.append(
                f'        <p class="edu-detail">Final Year Project: {_e(edu.fyp_title)}{desc_part}</p>'
            )
        if edu.modules:
            lines.append(
                f'        <p class="edu-detail">Modules: {_e(edu.modules)}</p>'
            )
        if edu.award:
            lines.append(f'        <p class="edu-detail">{_e(edu.award)}</p>')

    inner = "\n".join(lines)
    return (
        f'\n      <div class="entry">'
        f'\n        <div class="entry-header">'
        f'\n          <span class="entry-org">{_e(edu.institute_name or "")}{loc_html}</span>'
        f'\n          <span class="entry-dates">{dates}</span>'
        f"\n        </div>"
        f"\n{inner}"
        f"\n      </div>"
    )


def _render_proj_entry(proj) -> str:
    date_html = f' <span class="proj-date">{_e(proj.date)}</span>' if proj.date else ""
    bullets = []
    for pt in [proj.point_1, proj.point_2]:
        if pt and str(pt).strip():
            bullets.append(f"          <li>{_e(str(pt).strip())}</li>")
    bullets_html = "\n".join(bullets)
    return (
        f'\n      <div class="entry">'
        f'\n        <p class="entry-role">{_e(proj.name or "")}{date_html}</p>'
        f'\n        <ul class="entry-bullets">\n{bullets_html}\n        </ul>'
        f"\n      </div>"
    )


def _render_skills_grid(skills: list) -> str:
    if not skills:
        return ""
    items = "\n        ".join(
        f'<span class="skill-item">{_e(s)}</span>' for s in skills if s
    )
    return f'      <div class="skills-grid">\n        {items}\n      </div>'


def _render_act_list(items: list) -> str:
    if not items:
        return ""
    lis = "\n          ".join(f"<li>{_e(item)}</li>" for item in items if item)
    return f'        <ul class="act-list">\n          {lis}\n        </ul>'


def _render_cert_items(details: list) -> str:
    if not details:
        return ""
    parts_html = []
    for d in details:
        parts = [p.strip() for p in d.split("|")]
        name = parts[0] if parts else d
        meta = " \u2014 ".join(p for p in parts[1:] if p)
        if meta:
            parts_html.append(
                f'      <p class="cert-item">'
                f"<strong>{_e(name)}</strong>"
                f' <span class="cert-meta">{_e(meta)}</span>'
                f"</p>"
            )
        else:
            parts_html.append(f'      <p class="cert-item">{_e(name)}</p>')
    return "\n".join(parts_html)


def _render_plain_list(details: list) -> str:
    if not details:
        return ""
    lis = "\n          ".join(f"<li>{_e(d)}</li>" for d in details if d)
    return f'        <ul class="act-list">\n          {lis}\n        </ul>'


def _render_refs(refs) -> str:
    parts = []
    for r in refs:
        d = _safe(r.detail)
        if d:
            parts.append(f'      <p class="ref-text">{_e(d)}</p>')
    return "\n".join(parts)


# ── Data builder ──────────────────────────────────────────────────────────────


def _build_data(user_id: int, conv_id=None) -> dict:
    from uuid import UUID as _UUID

    user = Users.query.get(user_id)
    _conv_id = _UUID(conv_id) if isinstance(conv_id, str) else conv_id

    # Resolve CV personal info: CvProfile (conv-scoped) → CvProfile (user-global) → Users fallback
    cv_profile = None
    if _conv_id is not None:
        cv_profile = CvProfile.query.filter_by(
            user_id=user_id, conv_id=_conv_id
        ).first()
    if cv_profile is None:
        cv_profile = (
            CvProfile.query.filter_by(user_id=user_id)
            .filter(CvProfile.conv_id.is_(None))
            .first()
        )

    def _cv_field(cv_attr: str, auth_attr: str) -> str:
        """Return CV profile value if set, otherwise fall back to Users column."""
        cv_val = _safe(getattr(cv_profile, cv_attr, None)) if cv_profile else ""
        return cv_val or (_safe(getattr(user, auth_attr, None)) if user else "")

    def _cv_query(model_cls):
        q = model_cls.query.filter_by(user_id=user_id)
        if _conv_id is not None:
            q = q.filter_by(conv_id=_conv_id)
        return q.order_by(model_cls.id).all()

    all_exps = _cv_query(Experience)
    all_exps.sort(key=_exp_sort_key, reverse=True)
    exps = [e for e in all_exps if not e.is_voluntary]
    vol_exps = [e for e in all_exps if e.is_voluntary]

    edus = _cv_query(Education)
    all_edus = sorted(edus, key=_edu_sort_key, reverse=True)

    projs = _cv_query(Projects)
    projs.sort(key=_proj_sort_key, reverse=True)
    acts = _cv_query(ActivitiesAndInterests)
    refs = _cv_query(References)
    certs = _cv_query(Certifications)
    achievements = _cv_query(Achievements)
    languages = _cv_query(Languages)

    # Unique skills across all experience (preserve insertion order)
    all_skills: list = []
    for exp in all_exps:
        raw = exp.skills
        if not raw:
            continue
        skill_list = (
            raw
            if isinstance(raw, list)
            else [s.strip() for s in str(raw).split(",") if s.strip()]
        )
        for s in skill_list:
            if s and s not in all_skills:
                all_skills.append(s)

    transferable = [
        _safe(r.detail)
        for r in acts
        if r.category == "transferable_skills" and _safe(r.detail)
    ]
    interests = [
        _safe(r.detail) for r in acts if r.category == "interests" and _safe(r.detail)
    ]
    positions = [
        _safe(r.detail)
        for r in acts
        if r.category == "positions_of_responsibility" and _safe(r.detail)
    ]
    volunteering = [
        _safe(r.detail)
        for r in acts
        if r.category == "volunteering" and _safe(r.detail)
    ]
    cert_details = [_safe(r.detail) for r in certs if _safe(r.detail)]
    achievement_details = [_safe(r.detail) for r in achievements if _safe(r.detail)]
    language_details = [_safe(r.detail) for r in languages if _safe(r.detail)]
    refs_html = _render_refs(refs)
    if not refs_html:
        refs_html = f'      <p class="ref-text">{_e(_DEFAULT_REFEREES_TEXT)}</p>'

    return {
        # ── Personal info (scalar): CvProfile first, Users as fallback ────────
        "FULL_NAME": _cv_field("name", "name")
        or (_safe(user.username) if user else ""),
        "LOCATION": _cv_field("location", "address"),
        "PHONE": _cv_field("phone", "phone"),
        "EMAIL": _safe(user.email) if user else "",  # always from auth
        "LINKEDIN": _cv_field("linkedin", "linkedin"),
        "NATIONALITY": _cv_field("nationality", "nationality"),
        "PROFILE_SUMMARY": normalize_profile_summary(_cv_field("summary", "summary")),
        # ── Dynamic HTML blocks ────────────────────────────────────────────
        "EXP_ENTRIES_HTML": "".join(_render_exp_entry(e) for e in exps),
        "VOL_ENTRIES_HTML": "".join(_render_exp_entry(e) for e in vol_exps),
        "EDU_ENTRIES_HTML": "".join(_render_edu_entry(e) for e in all_edus),
        "PROJ_ENTRIES_HTML": "".join(_render_proj_entry(p) for p in projs),
        "SKILLS_HTML": _render_skills_grid(all_skills),
        "TRANSFERABLE_HTML": _render_act_list(transferable),
        "POSITIONS_HTML": _render_act_list(positions),
        "INTERESTS_HTML": _render_act_list(interests),
        "VOLUNTEERING_HTML": _render_act_list(volunteering),
        "CERTS_HTML": _render_cert_items(cert_details),
        "ACHIEVEMENTS_HTML": _render_plain_list(achievement_details),
        "LANGUAGES_HTML": _render_plain_list(language_details),
        "REFS_HTML": refs_html,
        # ── Section visibility flags (internal, not replaced in template) ─
        "_has_exp": bool(exps),
        "_has_vol": bool(vol_exps),
        "_has_edu": bool(all_edus),
        "_has_proj": bool(projs),
        "_has_skills": bool(all_skills),
        "_has_transferable": bool(transferable),
        "_has_positions": bool(positions),
        "_has_volunteering": bool(volunteering),
        "_has_interests": bool(interests),
        "_has_acts": bool(positions or volunteering or interests),
        "_has_certs": bool(cert_details),
        "_has_achievements": bool(achievement_details),
        "_has_languages": bool(language_details),
        "_has_refs": bool(refs_html),
    }


# ── Styles ────────────────────────────────────────────────────────────────────


def _hidden() -> str:
    return 'style="display:none"'


def _compute_styles(data: dict) -> dict:
    def _s(visible: bool) -> str:
        return "" if visible else _hidden()

    return {
        "STYLE_PHONE": _s(bool(data["PHONE"])),
        "STYLE_EMAIL": _s(bool(data["EMAIL"])),
        "STYLE_LOCATION": _s(bool(data["LOCATION"])),
        "STYLE_LINKEDIN": _s(bool(data["LINKEDIN"])),
        "STYLE_NATIONALITY": _s(bool(data["NATIONALITY"])),
        "STYLE_ABOUT": _s(bool(data["PROFILE_SUMMARY"])),
        "STYLE_ABOUT_DIV": _s(bool(data["PROFILE_SUMMARY"])),
        "STYLE_EDU": _s(data["_has_edu"]),
        "STYLE_EDU_DIV": _s(data["_has_edu"]),
        "STYLE_EXP": _s(data["_has_exp"]),
        "STYLE_EXP_DIV": _s(data["_has_exp"]),
        "STYLE_VOL": _s(data["_has_vol"]),
        "STYLE_VOL_DIV": _s(data["_has_vol"]),
        "STYLE_PROJ": _s(data["_has_proj"]),
        "STYLE_PROJ_DIV": _s(data["_has_proj"]),
        "STYLE_SKILLS": _s(data["_has_skills"]),
        "STYLE_SKILLS_DIV": _s(data["_has_skills"]),
        "STYLE_CERTS": _s(data["_has_certs"]),
        "STYLE_CERTS_DIV": _s(data["_has_certs"]),
        "STYLE_TRANSFERABLE": _s(data["_has_transferable"]),
        "STYLE_TRANSFERABLE_DIV": _s(data["_has_transferable"]),
        "STYLE_ACT": _s(data["_has_acts"]),
        "STYLE_ACT_DIV": _s(data["_has_acts"]),
        "STYLE_POSITIONS": _s(data["_has_positions"]),
        "STYLE_VOLUNTEERING": _s(data["_has_volunteering"]),
        "STYLE_INTERESTS": _s(data["_has_interests"]),
        "STYLE_ACHIEVEMENTS": _s(data["_has_achievements"]),
        "STYLE_ACHIEVEMENTS_DIV": _s(data["_has_achievements"]),
        "STYLE_LANGUAGES": _s(data["_has_languages"]),
        "STYLE_LANGUAGES_DIV": _s(data["_has_languages"]),
        "STYLE_REFS": _s(data["_has_refs"]),
        "STYLE_REFS_DIV": _s(data["_has_refs"]),
    }


# ── Template filler ───────────────────────────────────────────────────────────


def _fill_template(user_id: int, conv_id=None, perf_mode: str | None = None) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    data = _build_data(user_id, conv_id=conv_id)
    is_fast_mode = (perf_mode or "").strip().lower() == "fast"
    data["FONT_LINK_HTML"] = (
        ""
        if is_fast_mode
        else (
            '<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700;900&family=Source+Serif+4:ital,opsz,wght@0,8..60,300;0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet" />'
        )
    )
    data.update(_compute_styles(data))
    for key, value in data.items():
        if not key.startswith("_"):  # skip internal boolean flags
            template = template.replace("{{" + key + "}}", str(value))
    return template


def build_cv_text(user_id: int, conv_id=None) -> str:
    data = _build_data(user_id, conv_id=conv_id)
    sections: list[str] = []

    header_lines = [
        line
        for line in [
            _safe(data.get("FULL_NAME")),
            _safe(data.get("LOCATION")),
            _safe(data.get("PHONE")),
            _safe(data.get("EMAIL")),
            _safe(data.get("LINKEDIN")),
            _safe(data.get("NATIONALITY")),
        ]
        if line
    ]
    if header_lines:
        sections.append("\n".join(header_lines))

    summary = _safe(data.get("PROFILE_SUMMARY"))
    if summary:
        sections.append(f"Professional Summary\n{summary}")

    def _cv_query(model_cls):
        from uuid import UUID as _UUID

        _conv_id = _UUID(conv_id) if isinstance(conv_id, str) else conv_id
        q = model_cls.query.filter_by(user_id=user_id)
        if _conv_id is not None:
            q = q.filter_by(conv_id=_conv_id)
        return q.order_by(model_cls.id).all()

    all_exps = _cv_query(Experience)
    all_exps.sort(key=_exp_sort_key, reverse=True)
    exps = [e for e in all_exps if not e.is_voluntary]
    vol_exps = [e for e in all_exps if e.is_voluntary]

    if exps:
        exp_lines = []
        for exp in exps:
            end = "Present" if exp.is_current else _safe(exp.end_date)
            header = " | ".join(
                filter(
                    None,
                    [
                        _safe(exp.role),
                        _safe(exp.company),
                        _safe(exp.location),
                        f"{_safe(exp.start_date)} - {end}".strip(" -"),
                    ],
                )
            )
            bullets = [
                _safe(pt)
                for pt in [
                    exp.point_1,
                    exp.point_2,
                    exp.point_3,
                    exp.point_4,
                    exp.point_5,
                ]
                if _safe(pt)
            ]
            skills = exp.skills or []
            if not isinstance(skills, list):
                skills = [s.strip() for s in str(skills).split(",") if s.strip()]
            entry = [header] + [f"- {bullet}" for bullet in bullets]
            if skills:
                entry.append("Skills: " + ", ".join(skills))
            exp_lines.append("\n".join(line for line in entry if line))
        sections.append("Experience\n" + "\n\n".join(exp_lines))

    if vol_exps:
        vol_lines = []
        for exp in vol_exps:
            end = "Present" if exp.is_current else _safe(exp.end_date)
            header = " | ".join(
                filter(
                    None,
                    [
                        _safe(exp.role),
                        _safe(exp.company),
                        _safe(exp.location),
                        f"{_safe(exp.start_date)} - {end}".strip(" -"),
                    ],
                )
            )
            bullets = [
                _safe(pt)
                for pt in [
                    exp.point_1,
                    exp.point_2,
                    exp.point_3,
                    exp.point_4,
                    exp.point_5,
                ]
                if _safe(pt)
            ]
            vol_lines.append(
                "\n".join([header] + [f"- {bullet}" for bullet in bullets if bullet])
            )
        sections.append("Voluntary Experience\n" + "\n\n".join(vol_lines))

    edus = _cv_query(Education)
    all_edus = sorted(edus, key=_edu_sort_key, reverse=True)
    if all_edus:
        edu_lines = []
        for edu in all_edus:
            base = " | ".join(
                filter(
                    None,
                    [
                        _safe(edu.institute_name),
                        _safe(edu.location),
                        f"{_safe(edu.start_year)} - {_safe(edu.end_year)}".strip(" -"),
                    ],
                )
            )
            details = []
            if (edu.edu_type or "university") == "school":
                for value in [edu.a_levels or edu.quals, edu.as_levels, edu.gcses]:
                    cleaned = _safe(value)
                    if cleaned and not _is_placeholder_gcse_text(cleaned):
                        details.append(cleaned)
            else:
                for value in [
                    edu.degree,
                    edu.grade,
                    edu.fyp_title,
                    edu.fyp_description,
                    edu.modules,
                    edu.award,
                ]:
                    cleaned = _safe(value)
                    if cleaned:
                        details.append(cleaned)
            edu_lines.append("\n".join([base] + [f"- {detail}" for detail in details]))
        sections.append("Education\n" + "\n\n".join(edu_lines))

    projs = _cv_query(Projects)
    projs.sort(key=_proj_sort_key, reverse=True)
    if projs:
        proj_lines = []
        for proj in projs:
            header = " | ".join(filter(None, [_safe(proj.name), _safe(proj.date)]))
            bullets = [
                f"- {_safe(pt)}" for pt in [proj.point_1, proj.point_2] if _safe(pt)
            ]
            proj_lines.append("\n".join([header] + bullets))
        sections.append("Projects\n" + "\n\n".join(proj_lines))

    all_skills = []
    for exp in all_exps:
        raw = exp.skills
        if not raw:
            continue
        skill_list = (
            raw
            if isinstance(raw, list)
            else [s.strip() for s in str(raw).split(",") if s.strip()]
        )
        for skill in skill_list:
            if skill and skill not in all_skills:
                all_skills.append(skill)
    if all_skills:
        sections.append("Technical Skills\n" + ", ".join(all_skills))

    acts = _cv_query(ActivitiesAndInterests)
    grouped_acts = {
        "Transferable Skills": [
            r.detail
            for r in acts
            if r.category == "transferable_skills" and _safe(r.detail)
        ],
        "Positions of Responsibility": [
            r.detail
            for r in acts
            if r.category == "positions_of_responsibility" and _safe(r.detail)
        ],
        "Volunteering": [
            r.detail for r in acts if r.category == "volunteering" and _safe(r.detail)
        ],
        "Interests": [
            r.detail for r in acts if r.category == "interests" and _safe(r.detail)
        ],
    }
    for title, items in grouped_acts.items():
        if items:
            sections.append(
                title
                + "\n"
                + "\n".join(f"- {_safe(item)}" for item in items if _safe(item))
            )

    for title, model_cls in [
        ("Certifications", Certifications),
        ("Achievements", Achievements),
        ("Languages", Languages),
    ]:
        rows = _cv_query(model_cls)
        details = [_safe(row.detail) for row in rows if _safe(row.detail)]
        if details:
            sections.append(
                title + "\n" + "\n".join(f"- {detail}" for detail in details)
            )

    reference_rows = _cv_query(References)
    reference_details = [
        _safe(row.detail) for row in reference_rows if _safe(row.detail)
    ]
    if reference_details:
        sections.append(
            "References\n" + "\n".join(f"- {detail}" for detail in reference_details)
        )
    else:
        sections.append("References\n- " + _DEFAULT_REFEREES_TEXT)

    return "\n\n".join(section for section in sections if section.strip())


def build_cv_preview(user_id: int, conv_id=None) -> dict:
    data = _build_data(user_id, conv_id=conv_id)
    has_structured_sections = any(
        data.get(key)
        for key in [
            "_has_exp",
            "_has_vol",
            "_has_edu",
            "_has_proj",
            "_has_skills",
            "_has_transferable",
            "_has_positions",
            "_has_interests",
            "_has_certs",
            "_has_achievements",
            "_has_languages",
            "_has_refs",
        ]
    )
    has_personal_cv_content = any(
        _safe(data.get(key))
        for key in ["PROFILE_SUMMARY", "LOCATION", "PHONE", "LINKEDIN", "NATIONALITY"]
    )
    has_content = bool(has_structured_sections or has_personal_cv_content)

    sections = []
    section_map = [
        ("_has_exp", "experience"),
        ("_has_edu", "education"),
        ("_has_proj", "projects"),
        ("_has_skills", "skills"),
        ("_has_certs", "certifications"),
        ("_has_achievements", "achievements"),
        ("_has_languages", "languages"),
    ]
    for key, label in section_map:
        if data.get(key):
            sections.append(label)

    preview_text = _safe(data.get("PROFILE_SUMMARY"))
    if not preview_text and data.get("_has_exp"):
        preview_text = "Includes work experience entries and skills."
    if not preview_text and data.get("_has_proj"):
        preview_text = "Includes project history and outcomes."
    if not preview_text and data.get("_has_edu"):
        preview_text = "Includes education history and qualifications."
    if not preview_text and has_personal_cv_content:
        preview_text = "Includes CV profile details and contact information."

    preview_text = preview_text[:180].strip()
    if preview_text and len(preview_text) == 180:
        preview_text = preview_text.rstrip() + "..."

    return {
        "has_content": has_content,
        "summary": preview_text,
        "sections": sections,
        "full_name": _safe(data.get("FULL_NAME")),
    }
