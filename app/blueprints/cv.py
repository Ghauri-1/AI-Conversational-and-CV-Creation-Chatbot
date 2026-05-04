import io
import hashlib
import html
import re
import threading
import time

from flask import Blueprint, Response, request, send_file
from flask_login import current_user, login_required
from weasyprint import HTML

from app.services.cv_builder import TEMPLATE_PATH, _fill_template


cv_bp = Blueprint("cv", __name__)


_PDF_CACHE_TTL_SECONDS = 300
_PDF_CACHE_MAX_ENTRIES = 24
_pdf_cache: dict[str, tuple[float, bytes]] = {}
_pdf_cache_lock = threading.Lock()


def _render_pdf_cached(filled_html: str) -> bytes:
    """Cache PDF bytes for identical rendered HTML to speed repeated downloads."""
    cache_key = hashlib.sha256(filled_html.encode("utf-8")).hexdigest()
    now = time.time()

    with _pdf_cache_lock:
        cached = _pdf_cache.get(cache_key)
        if cached and (now - cached[0]) < _PDF_CACHE_TTL_SECONDS:
            return cached[1]

    pdf_bytes = HTML(
        string=filled_html,
        base_url=str(TEMPLATE_PATH.parent),
    ).write_pdf()

    with _pdf_cache_lock:
        # Prune expired entries first
        expired_keys = [
            key
            for key, (ts, _) in _pdf_cache.items()
            if (now - ts) >= _PDF_CACHE_TTL_SECONDS
        ]
        for key in expired_keys:
            _pdf_cache.pop(key, None)

        _pdf_cache[cache_key] = (now, pdf_bytes)

        # Keep cache bounded by dropping oldest entries
        if len(_pdf_cache) > _PDF_CACHE_MAX_ENTRIES:
            oldest_keys = sorted(_pdf_cache, key=lambda k: _pdf_cache[k][0])[
                : len(_pdf_cache) - _PDF_CACHE_MAX_ENTRIES
            ]
            for key in oldest_keys:
                _pdf_cache.pop(key, None)

    return pdf_bytes


def _build_download_filename(filled_html: str) -> str:
    title_match = re.search(
        r"<title>\s*(.*?)\s*[\u2013-]\s*CV\s*</title>",
        filled_html,
        re.IGNORECASE | re.DOTALL,
    )
    heading_match = re.search(
        r"<h1>\s*(.*?)\s*</h1>", filled_html, re.IGNORECASE | re.DOTALL
    )
    raw_name = (
        title_match.group(1)
        if title_match
        else (heading_match.group(1) if heading_match else "")
    )
    full_name = html.unescape(re.sub(r"<[^>]+>", "", raw_name)).strip()
    safe_name = re.sub(r"[^A-Za-z0-9._ -]+", "", full_name)
    safe_name = re.sub(r"\s+", " ", safe_name).strip().replace(" ", "_")
    base_name = safe_name or (current_user.username or "cv")
    return f"{base_name}_CV.pdf"


@cv_bp.route("/cv/preview")
@login_required
def cv_preview():
    conv_id = request.args.get("conv_id") or None
    perf_mode = (request.args.get("perf") or "").strip().lower()
    filled_html = _fill_template(current_user.id, conv_id=conv_id, perf_mode=perf_mode)
    fmt = (request.args.get("format") or "").strip().lower()
    if fmt == "pdf":
        pdf_bytes = _render_pdf_cached(filled_html)
        response = Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": "inline; filename=cv-preview.pdf"},
        )
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response
    response = Response(filled_html, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@cv_bp.route("/cv/download")
@login_required
def cv_download():
    conv_id = request.args.get("conv_id") or None
    perf_mode = (request.args.get("perf") or "").strip().lower()
    filled_html = _fill_template(current_user.id, conv_id=conv_id, perf_mode=perf_mode)
    pdf_bytes = _render_pdf_cached(filled_html)
    pdf_buffer = io.BytesIO(pdf_bytes)
    pdf_buffer.seek(0)
    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=_build_download_filename(filled_html),
    )
