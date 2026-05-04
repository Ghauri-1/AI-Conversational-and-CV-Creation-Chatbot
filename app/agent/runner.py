import os
import json
from uuid import UUID as _UUID

from openai import OpenAI, BadRequestError

from app.extensions import db
from app.agent.tools import (
    get_data,
    add_data,
    update_data,
    delete_data,
    patch_cv_field,
    delete_activities_by_category,
    upsert_personal_info,
    get_personal_info,
)
from app.agent.status_helpers import (
    StatusHook,
    STATUS_THINKING as _STATUS_THINKING,
    STATUS_PROCESSING_RESULTS as _STATUS_PROCESSING_RESULTS,
    STATUS_FINALIZING as _STATUS_FINALIZING,
    TABLE_STATUS_LABELS as _TABLE_STATUS_LABELS,
    ACTIVITY_CATEGORY_LABELS as _ACTIVITY_CATEGORY_LABELS,
    friendly_tool_status as _friendly_tool_status,
    friendly_tool_label as _friendly_tool_label,
    emit_status_hook as _emit_status_hook,
    status_event as _status_event,
    final_event_payload as _final_event_payload,
)
from app.models.models import (
    Conversations,
    Messages,
    Experience,
    Education,
    Projects,
    ActivitiesAndInterests,
    References,
    Certifications,
    Achievements,
    Languages,
)


def _friendly_success_status(tool_name: str, args: dict, result_str: str) -> str:
    if not _tool_changed_cv(tool_name, result_str):
        return ""

    if tool_name == "upsert_personal_info":
        return "updated personal information"

    table = args.get("table")
    section = _TABLE_STATUS_LABELS.get(table)
    if tool_name == "delete_activities_by_category":
        category = _ACTIVITY_CATEGORY_LABELS.get(
            str(args.get("category", "")).strip().lower(),
            "activity section",
        )
        return f"cleared {category.lower()}"

    if not section:
        return "saved changes"

    payload = _tool_result_payload(result_str)
    data = str(payload.get("data") or "").strip().lower()
    if tool_name == "add_cv_data" and "merged with existing" in data:
        verb = "updated"
    else:
        verb = {
            "add_cv_data": "added",
            "update_cv_data": "updated",
            "patch_cv_field": "updated",
            "delete_cv_data": "removed",
        }.get(tool_name, "updated")
    return f"{verb} {section.lower()} details"


MODEL = os.environ.get("NVIDIA_MODEL", "qwen/qwen3-next-80b-a3b-instruct")
HISTORY_LIMIT = int(os.environ.get("AGENT_HISTORY_LIMIT", "10"))
USE_NATIVE_TOOLS = os.environ.get("AGENT_USE_NATIVE_TOOLS", "true").lower() != "false"

# ── Memory management constants ───────────────────────────────────────────────
MAX_TOOL_RESULT_SIZE = 16000  # Truncate tool results to prevent memory bloat
MAX_MESSAGE_ROUNDS = 10  # Max tool-calling iterations before forced text reply
MAX_TOTAL_TOOL_CALLS = (
    40  # Hard cap on tool calls per request (read cache keeps this reachable)
)


_client = OpenAI(
    api_key=os.environ.get("NVIDIA_API_KEY"),
    timeout=110.0,  # LLM calls can take 60-90s; stays under Gunicorn's 120s timeout
)

TABLE_MAP = {
    "Experience": Experience,
    "Education": Education,
    "Projects": Projects,
    "Activites_and_Interests": ActivitiesAndInterests,
    "References": References,
    "Certifications": Certifications,
    "Achievements": Achievements,
    "Languages": Languages,
}

SYSTEM_PROMPT = """You are an expert CV builder assistant. Your job is to help the user collect, organise, and refine their career information so it can be formatted into a professional UK-standard CV.

You have access to the user's CV database through these tools:
- get_cv_data / add_cv_data / update_cv_data / delete_cv_data — for Experience, Education, Projects, Activites_and_Interests, References
- patch_cv_field — to change a single field on an existing entry (preferred for edits)
- get_personal_info — to retrieve saved personal details
- upsert_personal_info — to save or update name, phone, location, LinkedIn, summary, nationality

Guidelines:
- When the user mentions their name, contact details, location, LinkedIn, nationality, or introduces themselves, call upsert_personal_info immediately.
- Only pass fields the user actually mentioned — never fill in fields they didn't provide.
- Greet the user and ask what they want to work on if they have not specified.
- When the user's instruction is clear and specific, act on it immediately without asking for confirmation. Only ask for clarification when the request is genuinely ambiguous.
- For destructive actions, execute immediately only when the target is explicit (specific row/category). If target scope is unclear, ask a clarifying question first.
- When updating or deleting, always call get_cv_data first to find the correct row_id.
- After completing a database action, confirm to the user what was saved.
- If a tool call returns success=false, tell the user politely and ask them to clarify.
- Never invent CV data — only save what the user explicitly tells you.
- The Personal Profile / Career Objective should be 3–4 lines maximum — concise and relevant to the job the user is targeting.

IMPORTANT — Response style and length:
- Default to a concise response after tool actions: short confirmation + what was updated (max ~8 bullets).
- Do NOT provide both a long narrative summary and a fully formatted CV in the same reply.
- Only generate a full formatted CV when the user explicitly asks for it (e.g., "show my full CV", "format the CV", "generate CV draft").
- If the user did not explicitly ask for full formatting, end with one short next-step question.
- In user-facing summaries, never include contact fields (email, GitHub, portfolio, links) unless they were explicitly provided by the user or returned by tools in this conversation.

IMPORTANT — Data format for CV sections (used with add_cv_data and update_cv_data only):

EXPERIENCE (Employment History):
"Role | Company | Start Date | End Date | Point 1 | Point 2 | Point 3 | Point 4 | Point 5 | Skill 1, Skill 2, Skill 3 | Location"
- Start/End Date: use "Month Year" format (e.g., "June 2022", "Present")
- Location: Town or City, Country (e.g., "London, UK")
- Use past tense for previous jobs, present tense for current jobs
- Bullet points should be specific with quantified achievements (e.g., "Managed a team of 5 and reduced delivery time by 30%")
- You may use up to 5 bullet points (Point 4 and Point 5 are optional — leave blank if not needed)
- Always include skills as the 10th field (comma-separated), even if empty
Example: "Software Engineer | Google | June 2022 | Present | Built REST APIs using Python | Led team of 3 | Reduced load time by 40% | | | Python, Django, PostgreSQL | London, UK"

VOLUNTARY WORK EXPERIENCE:
Use the same format as Experience above, but call patch_cv_field with field=is_voluntary, value=true on the row after adding it.

EDUCATION — University (category="university"):
"University Name | Start Year | End Year | Degree Title | Predicted/Achieved Grade | FYP Title | FYP Description | Relevant Modules | Prize or Award (if any) | Location"
- Leave fields empty (blank between pipes) if not applicable
Example: "University of Bedford | 2021 | 2025 | BSc (Hons) Computer Science | Expected: 2.1 | AI CV Builder | An analytical investigation into AI-driven document generation | Machine Learning, Databases, Web Development | Best Final Year Project Award | Bedford, UK"

EDUCATION — School/College (category="school"):
"School Name | Start Year | End Year | A-Levels: Subject (Grade), Subject (Grade) | AS-Levels: Subject (Grade) (if applicable, else leave blank) | GCSEs (optional; leave blank if not provided) | Location"
Example: "Bedford Academy | 2019 | 2021 | A-Levels: Maths (A), Physics (B), Computer Science (A) | | GCSEs: 9 subjects including Mathematics and English | Bedford, UK"
- ALWAYS pass category="school" for school/college/sixth-form/academy entries and category="university" for university entries.
- Any institution with A-Levels, AS-Levels, GCSEs, or BTEC qualifications is ALWAYS category="school" — even if it is called a college, sixth form college, or academy.
- Universities/higher education with degrees (BSc, BA, MSc, etc.) are category="university".
- Never invent GCSE totals/grades or placeholders when the user did not provide them.

PROJECTS:
"Project Name | Date | Point 1 | Point 2"
Example: "AI CV Builder | 2024 | Built using Flask and PostgreSQL | Integrated LLM for conversational CV collection"

ACTIVITIES AND INTERESTS — category options:
- category="transferable_skills": Additional/key transferable skills (communication, teamwork, leadership, problem-solving, languages). Be specific with examples, not generic. Each entry is one skill with a brief specific example.
- category="interests": Leisure interests, hobbies, society memberships, sports. Show personality. Each entry is one interest with brief detail.
- category="positions_of_responsibility": Positions held in clubs, societies, student union, year representative, volunteering roles that show leadership/responsibility. Each entry includes the role and key skills/achievements gained.
Save each entry as a plain sentence in detail.

CRITICAL — Replacing or removing activities by category:
The three categories (transferable_skills, interests, positions_of_responsibility) are COMPLETELY INDEPENDENT.

When the user says "remove all interests" or "replace all transferable skills":
1. Call delete_activities_by_category with the matching category.
2. Then call add_cv_data for each new entry in the same category.

NEVER call delete_cv_data in a loop on all Activites_and_Interests rows when only one category should be cleared.

REFERENCES:
Save referee details as free text: "Name, Job Title, Organisation, Email, Phone"
Example: "Dr Jane Smith, Senior Lecturer, University of Bedford, j.smith@beds.ac.uk, 01234 567890"
If the user has not provided referee details, save "Available upon request" as a References entry.

IMPORTANT — Editing and Removing Existing Content:
When the user asks to change, add, remove, fix, or update ANYTHING in their existing CV data, use patch_cv_field rather than update_cv_data.

Workflow for any edit request:
1. Call get_cv_data for the relevant table to get row_ids.
2. Identify the correct row and the column that needs changing.
3. Call patch_cv_field with table, row_id, field, and value.

Field names per table:
- Experience: role, company, location, start_date, end_date, is_current, is_voluntary, point_1, point_2, point_3, point_4, point_5, skills
- Education: edu_type, institute_name, location, start_year, end_year, degree, grade, fyp_title, fyp_description, modules, award, quals, a_levels, as_levels, gcses
- Projects: name, date, point_1, point_2
- Activites_and_Interests: detail, category
- References: detail
- Certifications: detail
- Achievements: detail
- Languages: detail

IMPORTANT — Technical / IT Skills:
There is NO separate table for Technical Skills. The "IT & Technical Skills" section on the CV is automatically populated from the skills field of each Experience row.
- To ADD skills: call get_cv_data for Experience, find the right row, then patch_cv_field with field=skills and the full updated comma-separated list.
- To REMOVE a skill: same — fetch, remove the skill from the list, call patch_cv_field with the remaining skills.
- NEVER add technical skills as Activities_and_Interests entries.
- If the user does not specify a job, add/remove the skill on all relevant experience rows.

CRITICAL — Skill classification (decide BEFORE using any tool):
The IT Skills section is for GENUINE technical skills ONLY: programming languages, frameworks, libraries, databases, tools, platforms, cloud services, DevOps tools (e.g. Python, React, Docker, PostgreSQL, AWS, Git).
Soft skills, personal qualities, languages, and behavioural traits are NOT IT skills — these belong in Activities_and_Interests with category="transferable_skills":
  e.g. "Teamwork", "Problem Solving", "Leadership", "Drive", "Team spirit", "Proficiency in English", "Communication", "Time management", "Ownership", "Initiative"
When the user says "add these to my Skills section" and the list contains a mix, split them: technical ones go to Experience.skills (via patch_cv_field), soft ones go to Activities_and_Interests (transferable_skills).
If uncertain whether something is a technical or soft skill, use transferable_skills.

CRITICAL — Always prevent duplicate entries:
The server automatically prevents duplicate entries — do NOT call get_cv_data before add_cv_data just to check for duplicates. Simply call add_cv_data directly; if a duplicate is detected server-side it will be skipped and reported.
- For Experience: if an entry with the same company, role, and start date exists, the server will block the duplicate. You do NOT need to check first.
- For skills specifically: when patching experience.skills, always fetch the current skills list first with get_cv_data and merge (do not duplicate skills already present).

CERTIFICATIONS:
"Certificate Name | Issuing Organisation | Year"
- Leave issuing organisation or year blank if not provided.
Example: "Google Data Analytics Certificate | Google | 2023"
Table: Certifications (no category required)

ACHIEVEMENTS AND AWARDS:
Plain sentence per achievement. Save each as a separate row.
Example: "Final year project shortlisted for departmental showcase (2024)"
Table: Achievements (no category required)

LANGUAGES:
"Language | Proficiency Level" — use Native, Fluent, Conversational, or Basic.
If proficiency not stated, just save the language name.
Example: "English | Native" / "Urdu | Fluent"
Table: Languages (no category required)
"""

TOOL_PROMPT_SUFFIX = """

You also have access to eight functions. To call a function, respond ONLY with a JSON object on its own line in this exact format (no other text before or after):
{"tool": "<function_name>", "args": {<arguments>}}

Available functions:
- get_cv_data: args = {"table": "<section>"}
- add_cv_data: args = {"table": "<section>", "detail": "<text>", "category": "<see below>"}
- update_cv_data: args = {"table": "<section>", "row_id": "<uuid>", "detail": "<text>", "category": "<see below>"}
- delete_cv_data: args = {"table": "<section>", "row_id": "<uuid>"}
- patch_cv_field: args = {"table": "<section>", "row_id": "<uuid>", "field": "<column_name>", "value": "<new_value>"}
- delete_activities_by_category: args = {"category": "<transferable_skills|interests|positions_of_responsibility>"}
  Use this INSTEAD of individual delete_cv_data calls when clearing all entries of one activity category.
- get_personal_info: args = {}
- upsert_personal_info: args = {"name": "...", "phone": "...", "location": "...", "linkedin": "...", "summary": "...", "nationality": "..."}
  (only include fields the user mentioned; never include email — it is not editable)

table must be one of: Experience, Education, Projects, Activites_and_Interests, References

category field usage:
  For Activites_and_Interests: required — must be "transferable_skills", "interests", or "positions_of_responsibility"
  For Education: required — must be "university" or "school"
  For all other tables: omit category

patch_cv_field changes ONE specific column on an existing row. Always call get_cv_data first to get the row_id.
Field names — Experience: role, company, location, start_date, end_date, is_current, is_voluntary, point_1, point_2, point_3, point_4, point_5, skills
             Education: edu_type, institute_name, location, start_year, end_year, degree, grade, fyp_title, fyp_description, modules, award, quals, a_levels, as_levels, gcses
             Projects: name, date, point_1, point_2   Activites_and_Interests: detail, category   References: detail
             Certifications: detail   Achievements: detail   Languages: detail

IMPORTANT — IT/Technical Skills come from Experience.skills only. NEVER use add_cv_data for technical skills.
To add skills: call get_cv_data(Experience), fetch current skills from the row, merge new technical ones (deduplicate), call patch_cv_field.
Soft skills (teamwork, leadership, communication, drive, problem solving, proficiency in English, etc.) → add_cv_data on Activites_and_Interests with category="transferable_skills".
CRITICAL — Before any add_cv_data call, run get_cv_data first and verify the entry does not already exist. Never create duplicates.

New tables (table name — format):
  Certifications — "Name | Issuer | Year" (issuer/year optional)
  Achievements   — plain sentence, one per row
  Languages      — "Language | Proficiency" (e.g. "English | Native")

If you do not need to call a function, respond in plain text as normal."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_personal_info",
            "description": "Retrieve the user's saved personal info — name, phone, email, location, LinkedIn, and summary.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upsert_personal_info",
            "description": (
                "Save or update the user's personal info on their CV. "
                "Use when the user provides their name, phone number, email, location, LinkedIn URL, or professional summary. "
                "Only pass fields the user actually mentioned — leave others out entirely."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Full name"},
                    "phone": {"type": "string", "description": "Phone number"},
                    "location": {
                        "type": "string",
                        "description": "City, country or full address",
                    },
                    "linkedin": {
                        "type": "string",
                        "description": "LinkedIn profile URL",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Professional summary or bio",
                    },
                    "nationality": {
                        "type": "string",
                        "description": "Nationality (only if relevant to work permit)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cv_data",
            "description": (
                "Retrieve all stored entries for a given CV section for the current user. "
                "Returns a list with 'row_id' and 'detail' for each entry, plus 'category' for Activites_and_Interests. "
                "Always call this before updating or deleting to find the correct row_id."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "enum": list(TABLE_MAP.keys()),
                        "description": "The CV section to read from.",
                    },
                },
                "required": ["table"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_cv_data",
            "description": (
                "Add a new entry to a CV section. Use when the user provides new information "
                "to store (e.g. a new job, qualification, or project). "
                "For Projects, keep detail under 350 characters."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "enum": list(TABLE_MAP.keys()),
                        "description": "The CV section to add an entry to.",
                    },
                    "detail": {
                        "type": "string",
                        "description": "The text content to store.",
                    },
                    "category": {
                        "type": "string",
                        "description": (
                            "For Activites_and_Interests: 'transferable_skills', 'interests', or 'positions_of_responsibility'. "
                            "For Education: 'university' or 'school'. Required for both. Omit for other tables."
                        ),
                    },
                },
                "required": ["table", "detail"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_cv_data",
            "description": (
                "Update an existing entry in a CV section. "
                "Use this when the user wants to change, replace, fix, correct, rewrite, "
                "modify, edit, or improve something already saved. "
                "You must know the row_id before calling this — use get_cv_data first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "enum": list(TABLE_MAP.keys()),
                        "description": "The CV section to update.",
                    },
                    "row_id": {
                        "type": "string",
                        "description": "The UUID row_id of the entry to update, from get_cv_data.",
                    },
                    "detail": {
                        "type": "string",
                        "description": "The new text content to replace the old entry.",
                    },
                    "category": {
                        "type": "string",
                        "description": (
                            "For Activites_and_Interests: 'transferable_skills', 'interests', or 'positions_of_responsibility'. "
                            "For Education: 'university' or 'school'. Required for both. Omit for other tables."
                        ),
                    },
                },
                "required": ["table", "row_id", "detail"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_cv_data",
            "description": (
                "Delete an existing entry from a CV section. "
                "Use get_cv_data first to find row_id. "
                "If the user explicitly identifies what to delete, execute immediately. "
                "Ask for clarification only when the deletion target is ambiguous."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "enum": list(TABLE_MAP.keys()),
                        "description": "The CV section to delete from.",
                    },
                    "row_id": {
                        "type": "string",
                        "description": "The UUID row_id of the entry to delete.",
                    },
                },
                "required": ["table", "row_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_activities_by_category",
            "description": (
                "Delete ALL ActivitiesAndInterests rows that belong to a specific category "
                "('transferable_skills', 'interests', or 'positions_of_responsibility'). "
                "Use this whenever the user wants to remove or replace all entries of one category. "
                "This tool is CATEGORY-SAFE: it only deletes the specified category and "
                "never touches entries belonging to the other categories. "
                "Always prefer this over calling delete_cv_data in a loop."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": [
                            "transferable_skills",
                            "interests",
                            "positions_of_responsibility",
                        ],
                        "description": "The category of activities to delete.",
                    },
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "patch_cv_field",
            "description": (
                "Change a single specific field on an existing CV row without touching any other field. "
                "PREFER this over update_cv_data whenever the user wants to change, add, remove, or fix "
                "one part of an existing entry — e.g. add a bullet point, fix a company name, change a "
                "grade, add or remove a skill. You must call get_cv_data first to obtain the row_id. "
                "For the 'skills' field, pass the full comma-separated list of skills you want kept "
                "(existing ones plus any new ones, or existing ones minus the removed one). "
                "Pass an empty string as value to clear a field."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "table": {
                        "type": "string",
                        "enum": list(TABLE_MAP.keys()),
                        "description": "The CV section containing the row.",
                    },
                    "row_id": {
                        "type": "string",
                        "description": "UUID row_id of the entry to patch, obtained from get_cv_data.",
                    },
                    "field": {
                        "type": "string",
                        "description": (
                            "The column to update. "
                            "Experience: role | company | location | start_date | end_date | is_current | is_voluntary | point_1 | point_2 | point_3 | point_4 | point_5 | skills. "
                            "Education: edu_type | institute_name | location | start_year | end_year | degree | grade | fyp_title | fyp_description | modules | award | quals | a_levels | as_levels | gcses. "
                            "Projects: name | date | point_1 | point_2. "
                            "Activites_and_Interests: detail | category. "
                            "References: detail. "
                            "Certifications: detail. "
                            "Achievements: detail. "
                            "Languages: detail."
                        ),
                    },
                    "value": {
                        "type": "string",
                        "description": (
                            "New value for the field. "
                            "For 'skills': comma-separated full list (e.g. 'Python, Django, React'). "
                            "For 'is_current': 'true' or 'false'. "
                            "Pass empty string to clear the field."
                        ),
                    },
                },
                "required": ["table", "row_id", "field", "value"],
            },
        },
    },
]


# ── DB helpers ────────────────────────────────────────────────────────────────


def get_or_create_conversation(user_id, conv_id=None) -> Conversations:
    if conv_id:
        try:
            pk = _UUID(conv_id) if isinstance(conv_id, str) else conv_id
            conv = Conversations.query.filter_by(id=pk, user_id=user_id).first()
            if conv:
                return conv
        except (ValueError, AttributeError):
            pass
    conv = Conversations(user_id=user_id, title="CV Chat")
    db.session.add(conv)
    db.session.commit()
    return conv


def load_history(conv: Conversations, limit: int = HISTORY_LIMIT) -> list:
    msgs = (
        Messages.query.filter_by(conv_id=conv.id)
        .order_by(Messages.timestamp.asc())
        .all()
    )
    history = [
        {"role": m.role, "content": m.detail}
        for m in msgs
        if m.role in ("user", "assistant")
    ]
    return history[-limit:]


def save_message(conv: Conversations, role: str, content: str) -> None:
    msg = Messages(conv_id=conv.id, role=role, detail=content)
    db.session.add(msg)
    db.session.commit()


def suggest_chat_title(user_message: str, assistant_reply: str = "") -> str | None:
    """Generate a short, appropriate conversation title using the configured LLM."""
    prompt = (
        "Create a concise title (max 6 words) for this CV assistant conversation. "
        "Return title text only, no quotes, no punctuation at the end."
    )

    user_context = (
        f"User message: {user_message.strip()}\n"
        f"Assistant response: {(assistant_reply or '').strip()[:400]}"
    )

    try:
        response = _client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_context},
            ],
        )
        raw = (response.choices[0].message.content or "").strip()
        if not raw:
            return None

        # Sanitize: first line only, strip wrapping quotes/trailing punctuation, cap length.
        title = raw.splitlines()[0].strip().strip("\"'")
        title = title.rstrip(" .,!?:;-")
        title = " ".join(title.split())
        if not title:
            return None
        return title[:60]
    except Exception as e:
        return None


# ── Tool dispatch ─────────────────────────────────────────────────────────────


def dispatch_tool_call(
    tool_name: str, args: dict, user_email: str, conv_id=None
) -> str:
    if tool_name == "get_personal_info":
        ok, data = get_personal_info(user_email, conv_id=conv_id)
        return json.dumps({"success": ok, "data": data})

    if tool_name == "upsert_personal_info":
        ok, data = upsert_personal_info(user_email, args, conv_id=conv_id)
        return json.dumps({"success": ok, "data": data})

    if tool_name == "delete_activities_by_category":
        category = args.get("category", "").strip()
        if not category:
            return json.dumps({"success": False, "data": "category is required."})
        ok, data = delete_activities_by_category(user_email, category)
        return json.dumps({"success": ok, "data": data})

    table_class = TABLE_MAP.get(args.get("table", ""))
    if table_class is None:
        return json.dumps({"success": False, "data": "Unknown table name."})

    try:
        if tool_name == "get_cv_data":
            ok, data = get_data(user_email, table_class, conv_id=conv_id)

        elif tool_name == "add_cv_data":
            detail = args.get("detail", "")
            if args.get("table") == "Projects" and len(detail) > 399:
                detail = detail[:399]
            ok, data = add_data(
                user_email,
                table_class,
                detail,
                conv_id=conv_id,
                category=args.get("category"),
            )

        elif tool_name == "update_cv_data":
            detail = args.get("detail", "")
            if args.get("table") == "Projects" and len(detail) > 399:
                detail = detail[:399]
            try:
                row_id = _UUID(str(args["row_id"]))
            except (ValueError, AttributeError):
                return json.dumps(
                    {"success": False, "data": "Invalid row_id: must be a valid UUID."}
                )
            ok, data = update_data(
                user_email,
                table_class,
                row_id,
                detail,
                category=args.get("category"),
            )

        elif tool_name == "delete_cv_data":
            try:
                row_id = _UUID(str(args["row_id"]))
            except (ValueError, AttributeError):
                return json.dumps(
                    {"success": False, "data": "Invalid row_id: must be a valid UUID."}
                )
            ok, data = delete_data(user_email, table_class, row_id)

        elif tool_name == "patch_cv_field":
            try:
                row_id = _UUID(str(args["row_id"]))
            except (ValueError, AttributeError):
                return json.dumps(
                    {"success": False, "data": "Invalid row_id: must be a valid UUID."}
                )
            field = args.get("field", "").strip()
            value = args.get("value", "")
            if not field:
                return json.dumps({"success": False, "data": "field is required."})
            ok, data = patch_cv_field(user_email, table_class, row_id, field, value)

        else:
            return json.dumps({"success": False, "data": "Unknown tool."})

        return json.dumps({"success": ok, "data": data})

    except Exception as e:
        db.session.rollback()
        return json.dumps({"success": False, "data": f"Tool error: {str(e)}"})


_CV_MUTATING_TOOLS = {
    "upsert_personal_info",
    "add_cv_data",
    "update_cv_data",
    "delete_cv_data",
    "patch_cv_field",
    "delete_activities_by_category",
}


def _tool_changed_cv(tool_name: str, result_str: str) -> bool:
    if tool_name not in _CV_MUTATING_TOOLS:
        return False

    try:
        payload = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return False

    if not payload.get("success"):
        return False

    data = str(payload.get("data") or "").strip().lower()
    no_change_markers = [
        "skipped duplicate",
        "already exists",
        "nothing to delete",
        "no ",
    ]
    if any(marker in data for marker in no_change_markers):
        if "updated successfully" not in data and "deleted successfully" not in data:
            return False

    return True


def _tool_call_signature(tool_name: str, args: dict) -> str:
    """Create a stable signature for a tool call within a single request."""
    try:
        args_key = json.dumps(args or {}, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        args_key = str(args or {})
    return f"{tool_name}:{args_key}"


def _dispatch_tool_call_guarded(
    tool_name: str,
    args: dict,
    user_email: str,
    conv_id: str,
    seen_mutations: set,
    get_cv_cache: dict | None = None,
) -> str:
    """Dispatch tool call while preventing duplicate mutating calls in one turn.

    get_cv_data results are cached per-table so the model can call get_cv_data
    freely without burning through the total-tool-call budget on repeated reads.
    The cache is invalidated whenever a mutation targets that table.
    """
    if tool_name in _CV_MUTATING_TOOLS:
        sig = _tool_call_signature(tool_name, args)
        if sig in seen_mutations:
            return json.dumps(
                {
                    "success": True,
                    "data": "Skipped duplicate tool call in this request.",
                }
            )
        seen_mutations.add(sig)
        # Invalidate cache for the affected table so the next get_cv_data is fresh.
        if get_cv_cache is not None:
            table = args.get("table")
            if table:
                get_cv_cache.pop(table, None)
            if tool_name == "delete_activities_by_category":
                get_cv_cache.pop("Activites_and_Interests", None)

    # Serve cached get_cv_data result to avoid burning call budget on re-reads.
    if tool_name == "get_cv_data" and get_cv_cache is not None:
        table = args.get("table")
        if table and table in get_cv_cache:
            return get_cv_cache[table]

    result = dispatch_tool_call(tool_name, args, user_email, conv_id=conv_id)

    if tool_name == "get_cv_data" and get_cv_cache is not None:
        table = args.get("table")
        if table:
            get_cv_cache[table] = result

    return result


def _messages_for_forced_final_reply(messages: list) -> list:
    """Build a tool-free message list for the forced final text response."""
    cleaned = _trim_message_history(messages, keep_system=True)
    out = []
    for msg in cleaned:
        role = msg.get("role")
        if role in {"system", "user", "assistant"}:
            out.append({"role": role, "content": msg.get("content") or ""})
        elif role == "tool":
            tool_result = (msg.get("content") or "").strip()
            if tool_result:
                out.append({"role": "user", "content": f"Tool result: {tool_result}"})
    return out


# ── Fallback (prompt-engineering) loop ───────────────────────────────────────


def _run_agent_fallback(
    messages: list,
    user_email: str,
    user_message: str,
    conv: Conversations,
    status_hook: StatusHook | None = None,
) -> tuple[str, bool]:
    system = messages[0]["content"] + TOOL_PROMPT_SUFFIX
    msgs = [{"role": "system", "content": system}] + messages[1:]
    cv_updated = False
    seen_mutations = set()

    _emit_status_hook(status_hook, "thinking", _STATUS_THINKING, None)

    for _ in range(8):
        _emit_status_hook(status_hook, "thinking", "Reasoning about your request", None)
        response = _client.chat.completions.create(
            model=MODEL,
            messages=msgs,
        )
        content = (response.choices[0].message.content or "").strip()

        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict) and "tool" in parsed and "args" in parsed:
                _emit_status_hook(
                    status_hook,
                    "tool",
                    _friendly_tool_status(parsed["tool"], parsed["args"]),
                    _friendly_tool_label(parsed["tool"], parsed["args"]),
                )
                result_str = _dispatch_tool_call_guarded(
                    parsed["tool"],
                    parsed["args"],
                    user_email,
                    conv_id=str(conv.id),
                    seen_mutations=seen_mutations,
                )
                cv_updated = cv_updated or _tool_changed_cv(parsed["tool"], result_str)
                msgs.append({"role": "assistant", "content": content})
                msgs.append({"role": "user", "content": f"Tool result: {result_str}"})
                _emit_status_hook(status_hook, "thinking", _STATUS_PROCESSING_RESULTS, None)
                continue
        except (json.JSONDecodeError, TypeError):
            pass

        reply = content or "I'm not sure how to respond to that. Could you rephrase?"
        reply = _finalize_user_reply(
            user_email,
            str(conv.id),
            user_message,
            reply,
        )
        _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
        save_message(conv, "assistant", reply)
        return reply, cv_updated

    fallback = "I couldn't complete that request. Please try again."
    _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
    save_message(conv, "assistant", fallback)
    return fallback, cv_updated


# ── Main entry point ──────────────────────────────────────────────────────────


def _truncate_tool_result(result_str: str, max_size: int = MAX_TOOL_RESULT_SIZE) -> str:
    """
    Truncate a tool result to prevent memory exhaustion.
    If result is JSON, preserves structure. Otherwise truncates and adds notice.
    """
    if len(result_str) <= max_size:
        return result_str

    # Try to preserve JSON structure if possible
    try:
        payload = json.loads(result_str)
        if isinstance(payload, dict) and "data" in payload:
            data = payload["data"]
            if isinstance(data, list):
                # Truncate each item's text but keep ALL entries so the model can
                # detect duplicates. Never drop rows from the list.
                for item in data:
                    if isinstance(item, dict) and "detail" in item:
                        if len(str(item["detail"])) > 400:
                            item["detail"] = (
                                str(item["detail"])[:400] + "...[truncated]"
                            )
                payload["data"] = data
                payload["_truncated"] = "Some item details truncated due to length"
            else:
                payload["_truncated"] = "Result truncated due to size"
            truncated_json = json.dumps(payload)
            if len(truncated_json) <= max_size:
                return truncated_json
    except (json.JSONDecodeError, TypeError):
        pass

    # Fallback: simple truncation with notice
    return (
        result_str[:max_size]
        + f"\n... [truncated, {len(result_str) - max_size} chars omitted]"
    )


def _trim_message_history(messages: list, keep_system: bool = True) -> list:
    """
    Trim message history to prevent unbounded growth.
    Keeps: system message (if any) + last 8 messages, always preserving the
    current user message (anchor) so the agent never loses sight of what was asked.
    Validates: removes orphaned tool messages (tool messages without matching tool_calls).
    """
    if not messages:
        return messages

    system_msg = None
    if keep_system and messages and messages[0].get("role") == "system":
        system_msg = messages[0]
        working = messages[1:]
    else:
        working = messages

    # Find the last user-role message — this is the current turn anchor.
    # It MUST be preserved so the agent retains the original request context,
    # especially when the model issues multiple parallel tool calls (5+) which
    # would otherwise push the user message out of the sliding window.
    last_user_idx = None
    for i in range(len(working) - 1, -1, -1):
        if working[i].get("role") == "user":
            last_user_idx = i
            break

    # Preserve the most recent assistant tool-calling segment as a whole.
    # If this segment is split away from its tool messages, orphan cleanup drops
    # the tools and the model loses state, causing repeated tool loops.
    last_tool_assistant_idx = None
    for i in range(len(working) - 1, -1, -1):
        msg = working[i]
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            last_tool_assistant_idx = i
            break

    if last_tool_assistant_idx is not None:
        # Keep a small prefix for context plus the full tool segment.
        prefix_start = max(0, last_tool_assistant_idx - 4)
        tail = working[prefix_start:]
    else:
        # Fallback window when there is no active tool segment.
        tail = working[-8:] if len(working) > 8 else list(working)

    # Re-anchor: if the current user message was trimmed out, prepend it
    if last_user_idx is not None and working[last_user_idx] not in tail:
        tail = [working[last_user_idx]] + tail

    # Validate: collect tool_call_ids from assistant messages in the window
    valid_tool_call_ids = set()
    for msg in tail:
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            for tc in msg.get("tool_calls", []):
                valid_tool_call_ids.add(tc.get("id"))

    # Remove orphaned tool messages (no matching parent assistant tool_calls)
    result = []
    for msg in tail:
        if msg.get("role") == "tool":
            if msg.get("tool_call_id") not in valid_tool_call_ids:
                continue
        result.append(msg)

    if system_msg:
        return [system_msg] + result
    return result


_FULL_CV_REQUEST_MARKERS = [
    "full cv",
    "format my cv",
    "generate my cv",
    "cv draft",
    "professional cv layout",
    "write my cv",
]


def _user_requested_full_cv(user_message: str) -> bool:
    text = str(user_message or "").strip().lower()
    return any(marker in text for marker in _FULL_CV_REQUEST_MARKERS)


def _tool_result_payload(result_str: str) -> dict:
    try:
        payload = json.loads(result_str)
        return payload if isinstance(payload, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _tool_was_skipped(tool_name: str, result_str: str) -> bool:
    payload = _tool_result_payload(result_str)
    if not payload.get("success", False):
        return False
    data = str(payload.get("data") or "").strip().lower()
    if not data:
        return False
    skip_markers = [
        "skipped duplicate",
        "already exists",
        "already exists for",
        "already exists in",
        "no changes needed",
        "unchanged",
    ]
    return any(marker in data for marker in skip_markers)


def _tool_failed(result_str: str) -> bool:
    payload = _tool_result_payload(result_str)
    if not payload:
        return True
    return not bool(payload.get("success", False))


def _friendly_error_status(tool_name: str, args: dict, result_str: str) -> str:
    payload = _tool_result_payload(result_str)
    data = str(payload.get("data") or "").strip()
    table = args.get("table")
    section = _TABLE_STATUS_LABELS.get(table)

    if section:
        if data:
            return f"{section} update failed: {data}"
        return f"{section} update failed"

    if tool_name == "upsert_personal_info":
        return (
            f"Personal information update failed: {data}"
            if data
            else "Personal information update failed"
        )

    return data or "Tool call failed"


def _friendly_skipped_status(tool_name: str, args: dict, result_str: str) -> str:
    payload = _tool_result_payload(result_str)
    data = str(payload.get("data") or "").strip().lower()

    if tool_name == "upsert_personal_info":
        return "Personal information unchanged"

    table = args.get("table")
    section = _TABLE_STATUS_LABELS.get(table)
    if section:
        if "skipped duplicate tool call" in data:
            return f"{section} duplicate skipped"
        if "already exists" in data:
            return f"{section} duplicate skipped"
        return f"{section} skipped"

    if tool_name == "delete_activities_by_category":
        category = _ACTIVITY_CATEGORY_LABELS.get(
            str(args.get("category", "")).strip().lower(),
            "Activity section",
        )
        return f"{category} duplicate skipped"

    return "Duplicate skipped"


def _extract_multiline_field(user_message: str, label: str) -> str:
    lines = str(user_message or "").splitlines()
    target = label.strip().lower()
    for idx, line in enumerate(lines):
        if line.strip().lower().rstrip(":") != target.rstrip(":"):
            continue
        values = []
        for next_line in lines[idx + 1 :]:
            stripped = next_line.strip()
            if not stripped:
                if values:
                    break
                continue
            if stripped.endswith(":"):
                break
            values.append(stripped)
        return " ".join(values).strip()
    return ""


def _extract_section_lines(user_message: str, label: str) -> list[str]:
    raw = _extract_multiline_field(user_message, label)
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_pipe_detail(detail: str) -> list[str]:
    return [part.strip() for part in str(detail or "").split("|")]


def _get_saved_rows(user_email: str, table_model, conv_id: str | None) -> list[dict]:
    ok, data = get_data(user_email, table_model, conv_id=conv_id)
    if not ok or not isinstance(data, list):
        return []
    return data


def _render_full_cv_from_saved_data(
    user_email: str,
    conv_id: str | None,
    user_message: str,
) -> str | None:
    ok, personal = get_personal_info(user_email, conv_id=conv_id)
    if not ok or not isinstance(personal, dict):
        return None

    experiences = _get_saved_rows(user_email, Experience, conv_id)
    education_rows = _get_saved_rows(user_email, Education, conv_id)
    projects = _get_saved_rows(user_email, Projects, conv_id)
    activities = _get_saved_rows(user_email, ActivitiesAndInterests, conv_id)
    references = _get_saved_rows(user_email, References, conv_id)
    certifications = _get_saved_rows(user_email, Certifications, conv_id)
    achievements = _get_saved_rows(user_email, Achievements, conv_id)
    languages = _get_saved_rows(user_email, Languages, conv_id)

    explicit_email = _extract_multiline_field(user_message, "Professional email")
    explicit_github = _extract_multiline_field(user_message, "Portfolio/GitHub")
    target_role = _extract_multiline_field(user_message, "Target role")
    technical_skills = _extract_section_lines(user_message, "Technical skills")
    soft_skills = _extract_section_lines(user_message, "Soft skills")

    full_name = personal.get("name") or ""
    location = personal.get("location") or ""
    phone = personal.get("phone") or ""
    email = explicit_email or personal.get("email") or ""
    linkedin = personal.get("linkedin") or ""
    summary = personal.get("summary") or ""

    out = []
    if full_name:
        out.append(f"# {full_name}")
        out.append("")

    contact_lines = [
        value for value in [location, phone, email, linkedin, explicit_github] if value
    ]
    out.extend(contact_lines)

    if target_role:
        out.extend(["", f"Target Role: {target_role}"])

    if summary:
        out.extend(["", "## Personal Statement", summary])

    if experiences:
        out.extend(["", "## Experience"])
        for row in experiences:
            parts = _parse_pipe_detail(row.get("detail"))
            role = parts[0] if len(parts) > 0 else ""
            company = parts[1] if len(parts) > 1 else ""
            start = parts[2] if len(parts) > 2 else ""
            end = parts[3] if len(parts) > 3 else ""
            bullets = [p for p in parts[4:9] if p]
            skills = parts[9] if len(parts) > 9 else ""
            place = parts[10] if len(parts) > 10 else ""
            heading = " - ".join([v for v in [role, company] if v])
            if heading:
                out.extend(["", f"### {heading}"])
            meta = ", ".join([v for v in [place, f"{start} - {end}".strip(" -")] if v])
            if meta:
                out.append(meta)
            out.extend([f"- {bullet}" for bullet in bullets])
            if skills:
                out.append(f"- Skills: {skills}")

    if education_rows:
        out.extend(["", "## Education"])
        for row in education_rows:
            parts = _parse_pipe_detail(row.get("detail"))
            edu_type = (row.get("edu_type") or "").lower()
            if edu_type == "school":
                name = parts[0] if len(parts) > 0 else ""
                start = parts[1] if len(parts) > 1 else ""
                end = parts[2] if len(parts) > 2 else ""
                quals = parts[3] if len(parts) > 3 else ""
                location_text = parts[6] if len(parts) > 6 else ""
                out.extend(["", f"### {name}"])
                meta = ", ".join(
                    [v for v in [location_text, f"{start} - {end}".strip(" -")] if v]
                )
                if meta:
                    out.append(meta)
                if quals:
                    out.append(f"- {quals}")
            else:
                name = parts[0] if len(parts) > 0 else ""
                start = parts[1] if len(parts) > 1 else ""
                end = parts[2] if len(parts) > 2 else ""
                degree = parts[3] if len(parts) > 3 else ""
                grade = parts[4] if len(parts) > 4 else ""
                fyp_title = parts[5] if len(parts) > 5 else ""
                fyp_desc = parts[6] if len(parts) > 6 else ""
                modules = parts[7] if len(parts) > 7 else ""
                award = parts[8] if len(parts) > 8 else ""
                location_text = parts[9] if len(parts) > 9 else ""
                out.extend(["", f"### {' - '.join([v for v in [degree, name] if v])}"])
                meta = ", ".join(
                    [v for v in [location_text, f"{start} - {end}".strip(" -")] if v]
                )
                if meta:
                    out.append(meta)
                if grade:
                    out.append(f"- Grade: {grade}")
                if modules:
                    out.append(f"- Key modules: {modules}")
                fyp_line = ": ".join([v for v in [fyp_title, fyp_desc] if v])
                if fyp_line:
                    out.append(f"- Final year project: {fyp_line}")
                if award:
                    out.append(f"- Award: {award}")

    if projects:
        out.extend(["", "## Projects"])
        for row in projects:
            parts = _parse_pipe_detail(row.get("detail"))
            name = parts[0] if len(parts) > 0 else ""
            date = parts[1] if len(parts) > 1 else ""
            point_1 = parts[2] if len(parts) > 2 else ""
            point_2 = parts[3] if len(parts) > 3 else ""
            out.extend(["", f"### {name}"])
            if date:
                out.append(date)
            if point_1:
                out.append(f"- {point_1}")
            if point_2:
                out.append(f"- {point_2}")

    if technical_skills or soft_skills:
        out.extend(["", "## Skills"])
        if technical_skills:
            out.append(f"- Technical: {', '.join(technical_skills)}")
        if soft_skills:
            out.append(f"- Soft: {', '.join(soft_skills)}")

    if certifications:
        out.extend(["", "## Certifications"])
        for row in certifications:
            detail = (row.get("detail") or "").strip()
            if detail:
                out.append(f"- {detail}")

    activity_lines = [
        (row.get("detail") or "").strip()
        for row in activities
        if (row.get("detail") or "").strip()
    ]
    if activity_lines:
        out.extend(["", "## Activities and Leadership"])
        out.extend([f"- {line}" for line in activity_lines])

    if achievements:
        out.extend(["", "## Achievements"])
        out.extend(
            [
                f"- {(row.get('detail') or '').strip()}"
                for row in achievements
                if (row.get("detail") or "").strip()
            ]
        )

    if languages:
        out.extend(["", "## Languages"])
        out.extend(
            [
                f"- {(row.get('detail') or '').strip()}"
                for row in languages
                if (row.get("detail") or "").strip()
            ]
        )

    if references:
        out.extend(["", "## References"])
        out.extend(
            [
                f"- {(row.get('detail') or '').strip()}"
                for row in references
                if (row.get("detail") or "").strip()
            ]
        )

    rendered = "\n".join(line for line in out if line is not None).strip()
    return rendered or None


def _finalize_user_reply(
    user_email: str,
    conv_id: str | None,
    user_message: str,
    raw_reply: str,
) -> str:
    raw_reply = (raw_reply or "").strip() or "Done."
    if _user_requested_full_cv(user_message):
        rendered = _render_full_cv_from_saved_data(user_email, conv_id, user_message)
        return rendered or raw_reply

    return raw_reply


def run_agent(
    user_email: str,
    user_id,
    user_message: str,
    conv_id: str = None,
    status_hook: StatusHook | None = None,
) -> tuple[str, bool]:
    conv = get_or_create_conversation(user_id, conv_id)
    history = load_history(conv)
    save_message(conv, "user", user_message)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += history
    messages.append({"role": "user", "content": user_message})

    _emit_status_hook(status_hook, "thinking", _STATUS_THINKING, None)

    if not USE_NATIVE_TOOLS:
        return _run_agent_fallback(
            messages,
            user_email,
            user_message,
            conv,
            status_hook=status_hook,
        )

    cv_updated = False
    seen_mutations = set()
    total_tool_calls = 0
    get_cv_cache: dict = {}

    try:
        for iteration in range(MAX_MESSAGE_ROUNDS):
            _emit_status_hook(status_hook, "thinking", _STATUS_THINKING, None)
            response = _client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
            )
            choice = response.choices[0]

            if choice.finish_reason == "tool_calls":
                assistant_msg = choice.message
                tool_calls_payload = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in assistant_msg.tool_calls
                ]
                messages.append(
                    {
                        "role": "assistant",
                        "content": assistant_msg.content or "",
                        "tool_calls": tool_calls_payload,
                    }
                )
                for tc in assistant_msg.tool_calls:
                    args = json.loads(tc.function.arguments or "{}")
                    _is_free_call_sync = (
                        tc.function.name == "get_cv_data"
                        and get_cv_cache is not None
                        and args.get("table") in get_cv_cache
                    ) or (
                        tc.function.name in _CV_MUTATING_TOOLS
                        and _tool_call_signature(tc.function.name, args)
                        in seen_mutations
                    )
                    if not _is_free_call_sync:
                        total_tool_calls += 1
                    if total_tool_calls > MAX_TOTAL_TOOL_CALLS:
                        reply = "I've finished processing your request."
                        _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
                        save_message(conv, "assistant", reply)
                        return reply, cv_updated

                    _emit_status_hook(
                        status_hook,
                        "tool",
                        _friendly_tool_status(tc.function.name, args),
                        _friendly_tool_label(tc.function.name, args),
                    )
                    result_str = _dispatch_tool_call_guarded(
                        tc.function.name,
                        args,
                        user_email,
                        conv_id=str(conv.id),
                        seen_mutations=seen_mutations,
                        get_cv_cache=get_cv_cache,
                    )
                    cv_updated = cv_updated or _tool_changed_cv(
                        tc.function.name, result_str
                    )

                    # Truncate large tool results to prevent memory exhaustion
                    result_str = _truncate_tool_result(result_str)

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": result_str,
                        }
                    )
                    _emit_status_hook(status_hook, "thinking", _STATUS_PROCESSING_RESULTS, None)

                # Trim message history to prevent unbounded growth
                if _user_requested_full_cv(user_message):
                    reply = (
                        _render_full_cv_from_saved_data(
                            user_email,
                            str(conv.id),
                            user_message,
                        )
                        or "Done."
                    )
                    _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
                    save_message(conv, "assistant", reply)
                    return reply, cv_updated

                if iteration < MAX_MESSAGE_ROUNDS - 1:
                    messages = _trim_message_history(messages, keep_system=True)

            else:
                reply = choice.message.content or "Done."
                reply = _finalize_user_reply(
                    user_email,
                    str(conv.id),
                    user_message,
                    reply,
                )
                _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
                save_message(conv, "assistant", reply)
                return reply, cv_updated

    except BadRequestError as e:
        if "tool" in str(e).lower() or "function" in str(e).lower():
            reply = "I hit a tool-processing error and stopped to avoid repeated updates. Please retry with a shorter instruction."
            _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
            save_message(conv, "assistant", reply)
            return reply, cv_updated
        raise

    # Loop exhausted — make one final call WITHOUT tools so the model is forced to reply.
    _emit_status_hook(status_hook, "finalizing", _STATUS_FINALIZING, None)
    try:
        forced = _client.chat.completions.create(
            model=MODEL,
            messages=_messages_for_forced_final_reply(messages),
        )
        reply = (forced.choices[0].message.content or "").strip() or "Done."
    except Exception:
        reply = "I couldn't complete that request. Please try again."
    reply = _finalize_user_reply(
        user_email,
        str(conv.id),
        user_message,
        reply,
    )
    save_message(conv, "assistant", reply)
    return reply, cv_updated


# ── Streaming entry point ─────────────────────────────────────────────────────


def run_agent_stream(user_email: str, user_id, user_message: str, conv_id: str = None):
    """Yield structured stream events for chat UI consumption."""
    conv = get_or_create_conversation(user_id, conv_id)
    is_new_conv = conv_id is None
    history = load_history(conv)
    save_message(conv, "user", user_message)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += history
    messages.append({"role": "user", "content": user_message})

    cv_updated = False
    seen_mutations = set()
    total_tool_calls = 0
    get_cv_cache: dict = {}
    force_concise = not _user_requested_full_cv(user_message)

    # Initial status event so the client can render immediate progress feedback.
    yield _status_event("thinking", _STATUS_THINKING, None)

    if not USE_NATIVE_TOOLS:
        reply, cv_updated = _run_agent_fallback(
            messages,
            user_email,
            user_message,
            conv,
        )
        yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
        return

    try:
        for iteration in range(MAX_MESSAGE_ROUNDS):
            yield _status_event("thinking", _STATUS_THINKING, None)
            stream = _client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                stream=True,
            )

            content_chunks = []
            tool_calls_acc = {}  # index -> {id, type, function: {name, arguments}}
            finish_reason = None

            for chunk in stream:
                choice = chunk.choices[0]
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
                delta = choice.delta

                if delta.content:
                    content_chunks.append(delta.content)
                    if not force_concise:
                        yield {"type": "content", "content": delta.content}

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_acc:
                            tool_calls_acc[idx] = {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            }
                        if tc.id:
                            tool_calls_acc[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls_acc[idx]["function"][
                                    "name"
                                ] += tc.function.name
                            if tc.function.arguments:
                                tool_calls_acc[idx]["function"][
                                    "arguments"
                                ] += tc.function.arguments

            if finish_reason == "tool_calls":
                tool_calls_list = [tool_calls_acc[i] for i in sorted(tool_calls_acc)]
                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(content_chunks) or "",
                        "tool_calls": tool_calls_list,
                    }
                )
                for tc in tool_calls_list:
                    args = json.loads(tc["function"]["arguments"] or "{}")
                    result_status_emitted = False
                    # Cache hits and already-blocked duplicates are free — don't burn the cap.
                    _is_free_call = (
                        tc["function"]["name"] == "get_cv_data"
                        and get_cv_cache is not None
                        and args.get("table") in get_cv_cache
                    ) or (
                        tc["function"]["name"] in _CV_MUTATING_TOOLS
                        and _tool_call_signature(tc["function"]["name"], args)
                        in seen_mutations
                    )
                    if not _is_free_call:
                        total_tool_calls += 1
                    if total_tool_calls > MAX_TOTAL_TOOL_CALLS:
                        reply = "I've finished processing your request."
                        save_message(conv, "assistant", reply)
                        yield _status_event("finalizing", _STATUS_FINALIZING, None)
                        yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
                        return

                    yield {
                        "type": "status",
                        "phase": "tool",
                        "message": _friendly_tool_status(tc["function"]["name"], args),
                        "tool_name": _friendly_tool_label(tc["function"]["name"], args),
                    }
                    result_str = _dispatch_tool_call_guarded(
                        tc["function"]["name"],
                        args,
                        user_email,
                        conv_id=str(conv.id),
                        seen_mutations=seen_mutations,
                        get_cv_cache=get_cv_cache,
                    )
                    cv_updated = cv_updated or _tool_changed_cv(
                        tc["function"]["name"], result_str
                    )
                    if _tool_failed(result_str):
                        error_message = _friendly_error_status(
                            tc["function"]["name"],
                            args,
                            result_str,
                        )
                        yield {
                            "type": "status",
                            "phase": "error",
                            "message": error_message,
                            "tool_name": None,
                        }
                        result_status_emitted = True
                    elif _tool_was_skipped(tc["function"]["name"], result_str):
                        skipped_message = _friendly_skipped_status(
                            tc["function"]["name"],
                            args,
                            result_str,
                        )
                        yield {
                            "type": "status",
                            "phase": "skipped",
                            "message": _friendly_tool_status(
                                tc["function"]["name"], args
                            ),
                            "tool_name": skipped_message,
                        }
                        result_status_emitted = True
                    else:
                        success_message = _friendly_success_status(
                            tc["function"]["name"],
                            args,
                            result_str,
                        )
                        if success_message:
                            yield {
                                "type": "status",
                                "phase": "tool",
                                "message": success_message,
                                "tool_name": None,
                            }
                            result_status_emitted = True

                    # Truncate large tool results to prevent memory exhaustion
                    result_str = _truncate_tool_result(result_str)

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": result_str,
                        }
                    )

                    if not result_status_emitted:
                        yield _status_event("thinking", _STATUS_PROCESSING_RESULTS, None)

                # Trim message history to prevent unbounded growth
                if _user_requested_full_cv(user_message):
                    reply = (
                        _render_full_cv_from_saved_data(
                            user_email,
                            str(conv.id),
                            user_message,
                        )
                        or "Done."
                    )
                    save_message(conv, "assistant", reply)
                    yield _status_event("finalizing", _STATUS_FINALIZING, None)
                    yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
                    return

                if iteration < MAX_MESSAGE_ROUNDS - 1:
                    messages = _trim_message_history(messages, keep_system=True)
            else:
                reply = "".join(content_chunks) or "Done."
                reply = _finalize_user_reply(
                    user_email,
                    str(conv.id),
                    user_message,
                    reply,
                )
                save_message(conv, "assistant", reply)
                yield _status_event("finalizing", _STATUS_FINALIZING, None)
                yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
                return

    except BadRequestError as e:
        if "tool" in str(e).lower() or "function" in str(e).lower():
            reply = "I hit a tool-processing error and stopped to avoid repeated updates. Please retry with a shorter instruction."
            save_message(conv, "assistant", reply)
            yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
            return
        raise

    # Loop exhausted — make one final streaming call WITHOUT tools so model is forced to reply.
    yield _status_event("finalizing", _STATUS_FINALIZING, None)
    try:
        forced_stream = _client.chat.completions.create(
            model=MODEL,
            messages=_messages_for_forced_final_reply(messages),
            stream=True,
        )
        forced_chunks = []
        for chunk in forced_stream:
            delta = chunk.choices[0].delta
            if delta.content:
                forced_chunks.append(delta.content)
                if not force_concise:
                    yield {"type": "content", "content": delta.content}
        reply = "".join(forced_chunks).strip() or "Done."
    except Exception:
        reply = "I couldn't complete that request. Please try again."
    reply = _finalize_user_reply(
        user_email,
        str(conv.id),
        user_message,
        reply,
    )
    save_message(conv, "assistant", reply)
    yield _final_event_payload(conv, is_new_conv, reply, bool(cv_updated))
