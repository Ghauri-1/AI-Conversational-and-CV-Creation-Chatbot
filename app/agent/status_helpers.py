from typing import Any, Callable

StatusHook = Callable[[str, str, str | None], None]

STATUS_PROCESSING = "Processing your request"
STATUS_THINKING = "Thinking..."
STATUS_PROCESSING_RESULTS = "Processing tool results"
STATUS_FINALIZING = "Finalizing response"

TABLE_STATUS_LABELS = {
    "Experience": "Experience",
    "Education": "Education",
    "Projects": "Projects",
    "Activites_and_Interests": "Activities and Interests",
    "References": "References",
    "Certifications": "Certifications",
    "Achievements": "Achievements",
    "Languages": "Languages",
}

ACTIVITY_CATEGORY_LABELS = {
    "transferable_skills": "Transferable Skills",
    "interests": "Interests",
    "positions_of_responsibility": "Positions of Responsibility",
}


def friendly_tool_status(tool_name: str, args: dict | None = None) -> str:
    return STATUS_PROCESSING


def friendly_tool_label(tool_name: str, args: dict | None = None) -> str:
    args = args or {}
    table = args.get("table")
    section = TABLE_STATUS_LABELS.get(table)

    if tool_name == "delete_activities_by_category":
        category = str(args.get("category", "")).strip()
        if category:
            return f"clearing {category.replace('_', ' ')} details"
        return "clearing activity details"

    if tool_name == "patch_cv_field":
        if section:
            return f"updating {section.lower()} details"
        return "updating details"

    if section and tool_name in {
        "get_cv_data",
        "add_cv_data",
        "update_cv_data",
        "delete_cv_data",
    }:
        verb = {
            "get_cv_data": "reading",
            "add_cv_data": "adding",
            "update_cv_data": "updating",
            "delete_cv_data": "removing",
        }[tool_name]
        return f"{verb} {section.lower()} details"

    if tool_name == "upsert_personal_info":
        return "updating personal information"
    if tool_name == "get_personal_info":
        return "reading personal information"

    return "processing request"


def emit_status_hook(
    status_hook: StatusHook | None,
    phase: str,
    message: str,
    tool_name: str | None = None,
) -> None:
    if status_hook:
        status_hook(phase, message, tool_name)


def status_event(phase: str, message: str, tool_name: str | None = None) -> dict:
    return {
        "type": "status",
        "phase": phase,
        "message": message,
        "tool_name": tool_name,
    }


def final_event_payload(
    conv: Any,
    is_new_conv: bool,
    reply: str,
    cv_updated: bool,
) -> dict:
    return {
        "type": "final",
        "reply": reply,
        "conv_id": str(conv.id),
        "is_new_conv": is_new_conv,
        "title": conv.title,
        "title_pending": False,
        "cv_updated": bool(cv_updated),
    }
