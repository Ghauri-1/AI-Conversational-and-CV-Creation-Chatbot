import io
import json
import logging
import os

from openai import OpenAI

logger = logging.getLogger(__name__)

_client = OpenAI(api_key=os.environ.get("NVIDIA_API_KEY"))
MODEL = "gpt-4o-mini"

_SYSTEM_PROMPT = """\
You are an expert ATS (Applicant Tracking System) analyst and career coach.

Analyse the provided CV against the job description and return ONLY a valid JSON object
with this exact structure (no markdown, no extra text):
{
  "score": <integer 0-100>,
  "matched_keywords": [<keywords/skills/phrases found in both CV and JD>],
  "missing_keywords": [<important keywords from JD that are absent in the CV>],
  "suggestions": [<3-5 specific, actionable improvement recommendations>]
}

Scoring guide:
- 85-100: Excellent match
- 70-84: Good match, minor improvements needed
- 50-69: Moderate match, several gaps
- 0-49: Poor match, significant gaps
"""


def extract_text_from_file(file_storage) -> str:
    """Extract plain text from an uploaded PDF, DOCX, or TXT file."""
    filename = file_storage.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    data = file_storage.read()

    if ext == "pdf":
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
        return "\n".join(pages)

    if ext == "docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs)

    # Plain text fallback
    return data.decode("utf-8", errors="replace")


def analyze_cv(cv_text: str, job_description: str) -> dict:
    """Send CV + JD to the LLM and return structured analysis."""
    user_message = f"CV:\n{cv_text}\n\n---\n\nJob Description:\n{job_description}"

    response = _client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        temperature=0.2,
        max_tokens=1200,
    )

    raw = response.choices[0].message.content.strip()

    # Strip markdown code fences if present
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    result = json.loads(raw)

    # Normalise fields
    result["score"] = max(0, min(100, int(result.get("score", 0))))
    result["matched_keywords"] = list(result.get("matched_keywords") or [])
    result["missing_keywords"] = list(result.get("missing_keywords") or [])
    result["suggestions"] = list(result.get("suggestions") or [])

    return result
