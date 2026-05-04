import re


def normalize_profile_summary(
    value: str | None,
    max_chars: int = 360,
    max_sentences: int = 4,
) -> str:
    """Normalize CV profile summary to keep it concise and readable.

    Rules:
    - Collapse repeated whitespace.
    - Keep at most `max_sentences` sentence-like segments.
    - Clamp to `max_chars` with word-boundary trimming.
    """
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if not text:
        return ""

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(sentences) > max_sentences:
        text = " ".join(sentences[:max_sentences]).strip()

    if len(text) <= max_chars:
        return text

    truncated = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:")
    if not truncated:
        truncated = text[:max_chars].rstrip()
    return truncated + "..."
