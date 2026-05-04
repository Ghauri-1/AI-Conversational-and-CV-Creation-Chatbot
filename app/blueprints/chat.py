import os
import uuid
import threading
import time
import json
import tempfile
from pathlib import Path
from datetime import timedelta

from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    render_template,
    request,
    stream_with_context,
)
from flask_login import current_user, login_required

from app.agent import run_agent, run_agent_stream, suggest_chat_title
from app.extensions import db
from app.models.models import (
    Conversations,
    Education,
    Experience,
    Messages,
)


def _parse_uuid(value):
    """Return a uuid.UUID if value is a valid UUID string, else None."""
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


_DEFAULT_CHAT_TITLES = {"", "new chat", "cv chat"}
_LLM_STATUS_TTL_SECONDS = 300
_LLM_STATUS_STORE = {}
_LLM_STATUS_LOCK = threading.Lock()
_LLM_STATUS_DIR_CACHE = None


def _llm_status_dir() -> Path | None:
    """Return shared on-disk status directory with robust writable fallbacks."""
    global _LLM_STATUS_DIR_CACHE
    if _LLM_STATUS_DIR_CACHE is not None:
        return _LLM_STATUS_DIR_CACHE

    candidates = []

    env_dir = (os.environ.get("LLM_STATUS_DIR") or "").strip()
    if env_dir:
        candidates.append(Path(env_dir))

    try:
        instance_path = current_app.instance_path
    except RuntimeError:
        instance_path = None

    if instance_path:
        candidates.append(Path(instance_path) / "llm_status")

    candidates.append(Path(tempfile.gettempdir()) / "cv_builder_llm_status")

    for status_dir in candidates:
        try:
            status_dir.mkdir(parents=True, exist_ok=True)
            probe = status_dir / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            _LLM_STATUS_DIR_CACHE = status_dir
            return _LLM_STATUS_DIR_CACHE
        except OSError:
            continue

    return None


def _llm_status_file(request_id: str) -> Path | None:
    status_dir = _llm_status_dir()
    if not status_dir:
        return None
    return status_dir / f"{request_id}.json"


def _write_llm_status_file(request_id: str, payload: dict) -> None:
    status_file = _llm_status_file(request_id)
    if not status_file:
        return
    tmp_file = status_file.with_suffix(".json.tmp")
    try:
        tmp_file.write_text(
            json.dumps(payload, separators=(",", ":")), encoding="utf-8"
        )
        tmp_file.replace(status_file)
    except OSError:
        try:
            tmp_file.unlink(missing_ok=True)
        except OSError:
            pass


def _read_llm_status_file(request_id: str) -> dict | None:
    status_file = _llm_status_file(request_id)
    if not status_file or not status_file.exists():
        return None
    try:
        raw = status_file.read_text(encoding="utf-8")
        payload = json.loads(raw)
        if isinstance(payload, dict):
            return payload
    except (OSError, json.JSONDecodeError):
        return None
    return None


def _remove_llm_status_file(request_id: str) -> None:
    status_file = _llm_status_file(request_id)
    if not status_file:
        return
    try:
        status_file.unlink(missing_ok=True)
    except OSError:
        pass


def _cleanup_llm_status(now_ts: float | None = None):
    if now_ts is None:
        now_ts = time.time()
    expired = [
        req_id
        for req_id, payload in _LLM_STATUS_STORE.items()
        if now_ts - payload.get("updated_at", now_ts) > _LLM_STATUS_TTL_SECONDS
    ]
    for req_id in expired:
        _LLM_STATUS_STORE.pop(req_id, None)
        _remove_llm_status_file(req_id)


def _set_llm_status(
    request_id: str,
    user_id,
    phase: str,
    message: str,
    tool_name: str | None = None,
    done: bool = False,
):
    now_ts = time.time()
    payload = {
        "user_id": str(user_id),
        "phase": phase,
        "message": message,
        "tool_name": tool_name,
        "done": bool(done),
        "updated_at": now_ts,
    }

    with _LLM_STATUS_LOCK:
        _cleanup_llm_status(now_ts)
        _LLM_STATUS_STORE[request_id] = payload

    # Persist to disk for multi-worker visibility on the same host.
    _write_llm_status_file(request_id, payload)


def _get_llm_status(request_id: str, user_id):
    now_ts = time.time()
    with _LLM_STATUS_LOCK:
        _cleanup_llm_status(now_ts)
        payload = _LLM_STATUS_STORE.get(request_id)

    # Fallback to shared file so another worker's updates are visible.
    if not payload:
        payload = _read_llm_status_file(request_id)
        if payload:
            updated_at = float(payload.get("updated_at", 0) or 0)
            if not updated_at or (now_ts - updated_at) > _LLM_STATUS_TTL_SECONDS:
                _remove_llm_status_file(request_id)
                payload = None

    if not payload:
        return None
    if payload.get("user_id") != str(user_id):
        return None
    return {
        "request_id": request_id,
        "phase": payload.get("phase"),
        "message": payload.get("message"),
        "tool_name": payload.get("tool_name"),
        "done": bool(payload.get("done")),
        "updated_at": payload.get("updated_at"),
    }


def _is_default_untouched_title(conv: Conversations) -> bool:
    title = (conv.title or "").strip().lower()
    if title not in _DEFAULT_CHAT_TITLES:
        return False

    # Safeguard: allow tiny insert-time drift between default timestamps.
    if conv.created_at is None or conv.updated_at is None:
        return True

    delta = abs(conv.updated_at - conv.created_at)
    return delta <= timedelta(seconds=2)


def _spawn_background_title_suggestion(
    app_obj, user_id, conv_id: str, user_message: str, assistant_reply: str
):
    app_obj.logger.info("[title-bg] queued conv_id=%s user_id=%s", conv_id, user_id)

    def _worker():
        try:
            with app_obj.app_context():
                app_obj.logger.info("[title-bg] worker-start conv_id=%s", conv_id)
                conv_uuid = _parse_uuid(conv_id)
                if not conv_uuid:
                    app_obj.logger.warning(
                        "[title-bg] invalid-conv-id conv_id=%s", conv_id
                    )
                    return

                conv = Conversations.query.filter_by(
                    id=conv_uuid, user_id=user_id
                ).first()
                if not conv:
                    app_obj.logger.warning(
                        "[title-bg] convo-not-found conv_id=%s", conv_id
                    )
                    return

                if not _is_default_untouched_title(conv):
                    app_obj.logger.info(
                        "[title-bg] skip-not-default-or-touched conv_id=%s title=%r created_at=%s updated_at=%s",
                        conv_id,
                        conv.title,
                        conv.created_at,
                        conv.updated_at,
                    )
                    return

                suggested = suggest_chat_title(user_message, assistant_reply)
                if not suggested:
                    app_obj.logger.warning(
                        "[title-bg] no-suggestion conv_id=%s", conv_id
                    )
                    return

                app_obj.logger.info(
                    "[title-bg] suggestion conv_id=%s suggested=%r",
                    conv_id,
                    suggested,
                )

                # Re-check immediately before write so user rename wins races.
                conv = Conversations.query.filter_by(
                    id=conv_uuid, user_id=user_id
                ).first()
                if not conv:
                    app_obj.logger.warning(
                        "[title-bg] convo-missing-before-apply conv_id=%s", conv_id
                    )
                    return

                if not _is_default_untouched_title(conv):
                    app_obj.logger.info(
                        "[title-bg] skip-race-title-changed conv_id=%s current_title=%r",
                        conv_id,
                        conv.title,
                    )
                    return

                conv.title = suggested
                db.session.commit()
                app_obj.logger.info(
                    "[title-bg] applied conv_id=%s final_title=%r", conv_id, conv.title
                )
        except Exception as e:
            db.session.rollback()
            app_obj.logger.exception(
                "[title-bg] failed conv_id=%s user_id=%s error=%s",
                conv_id,
                user_id,
                e,
            )

    threading.Thread(target=_worker, daemon=True).start()


chat_bp = Blueprint("chat", __name__)


@chat_bp.route("/dashboard/chat")
@chat_bp.route("/dashboard/chat/<conv_id>")
@login_required
def chat(conv_id=None):
    conversations = (
        Conversations.query.filter_by(user_id=current_user.id)
        .order_by(Conversations.created_at.desc())
        .all()
    )

    # Resolve which conversation is active
    active_conv_id = None
    if conv_id:
        conv_uuid = _parse_uuid(conv_id)
        conv = (
            Conversations.query.filter_by(id=conv_uuid, user_id=current_user.id).first()
            if conv_uuid
            else None
        )
        if conv:
            active_conv_id = str(conv.id)
    elif conversations:
        active_conv_id = str(conversations[0].id)

    return render_template(
        "chat.html",
        active_conv_id=active_conv_id,
        conversations=conversations,
        active_page="chat",
    )


@chat_bp.route("/dashboard/chat/new", methods=["POST"])
@login_required
def new_chat():
    conv = Conversations(user_id=current_user.id, title="New Chat")
    db.session.add(conv)
    db.session.commit()
    return jsonify({"conv_id": str(conv.id)})


@chat_bp.route("/dashboard/chat/send", methods=["POST"])
@login_required
def chat_send():
    data = request.get_json()
    if not data:
        return jsonify({"error": "No data provided"}), 400
    msg = data.get("message", "").strip()
    if not msg:
        return jsonify({"error": "Empty message"}), 400
    if len(msg) > 5000:
        return jsonify({"error": "Message too long"}), 400

    request_id = (data.get("request_id") or "").strip()
    if not request_id:
        request_id = str(uuid.uuid4())

    conv_id = data.get("conv_id")
    is_new_conv = False
    if conv_id:
        conv_uuid = _parse_uuid(conv_id)
        if not conv_uuid:
            return jsonify({"error": "Invalid conversation ID"}), 400
        conv = Conversations.query.filter_by(
            id=conv_uuid, user_id=current_user.id
        ).first()
        if not conv:
            return jsonify({"error": "Conversation not found"}), 404
        conv_id = str(conv_uuid)
    else:
        # Auto-create a new conversation so the client can track it
        conv = Conversations(user_id=current_user.id, title="New Chat")
        db.session.add(conv)
        db.session.commit()
        conv_id = str(conv.id)
        is_new_conv = True

    try:
        _set_llm_status(
            request_id=request_id,
            user_id=current_user.id,
            phase="queued",
            message="Request queued...",
            done=False,
        )

        def _status_hook(phase: str, message: str, tool_name: str | None = None):
            _set_llm_status(
                request_id=request_id,
                user_id=current_user.id,
                phase=phase,
                message=message,
                tool_name=tool_name,
                done=False,
            )

        reply, cv_updated = run_agent(
            current_user.email,
            current_user.id,
            msg,
            conv_id=conv_id,
            status_hook=_status_hook,
        )

        _set_llm_status(
            request_id=request_id,
            user_id=current_user.id,
            phase="finalizing",
            message="Finalizing response",
            done=False,
        )
        resp = {
            "reply": reply,
            "conv_id": conv_id,
            "title": conv.title,
            "cv_updated": bool(cv_updated),
        }
        if is_new_conv:
            resp["is_new_conv"] = True

        if _is_default_untouched_title(conv):
            app_obj = current_app._get_current_object()
            _spawn_background_title_suggestion(
                app_obj=app_obj,
                user_id=current_user.id,
                conv_id=conv_id,
                user_message=msg,
                assistant_reply=reply,
            )
            resp["title_pending"] = True
            current_app.logger.info(
                "[title-bg] pending-set conv_id=%s user_id=%s",
                conv_id,
                current_user.id,
            )
        else:
            current_app.logger.info(
                "[title-bg] not-queued conv_id=%s title=%r created_at=%s updated_at=%s",
                conv_id,
                conv.title,
                conv.created_at,
                conv.updated_at,
            )

        return jsonify(resp)
    except Exception as e:
        _set_llm_status(
            request_id=request_id,
            user_id=current_user.id,
            phase="error",
            message="Something went wrong while generating the response.",
            done=True,
        )
        current_app.logger.error("Agent error for user %s: %s", current_user.id, e)
        return jsonify({"error": "Something went wrong. Please try again."}), 500


@chat_bp.route("/dashboard/chat/send_stream", methods=["POST"])
@login_required
def chat_send_stream():
    data = request.get_json(silent=True) or {}
    msg = data.get("message", "").strip()
    if not msg:
        return jsonify({"error": "Empty message"}), 400
    if len(msg) > 5000:
        return jsonify({"error": "Message too long"}), 400

    conv_id = (data.get("conv_id") or "").strip() or None

    if conv_id:
        conv_uuid = _parse_uuid(conv_id)
        if not conv_uuid:
            return jsonify({"error": "Invalid conversation ID"}), 400
        conv = Conversations.query.filter_by(
            id=conv_uuid, user_id=current_user.id
        ).first()
        if not conv:
            return jsonify({"error": "Conversation not found"}), 404

    def _sse(payload: dict) -> str:
        return f"data: {json.dumps(payload)}\n\n"

    @stream_with_context
    def generate():
        try:
            for event in run_agent_stream(
                current_user.email,
                current_user.id,
                msg,
                conv_id=conv_id,
            ):
                if event.get("type") == "final":
                    final_conv_id = event.get("conv_id")
                    final_reply = event.get("reply") or ""

                    conv_uuid = _parse_uuid(final_conv_id)
                    conv = (
                        Conversations.query.filter_by(
                            id=conv_uuid, user_id=current_user.id
                        ).first()
                        if conv_uuid
                        else None
                    )

                    if conv and _is_default_untouched_title(conv):
                        app_obj = current_app._get_current_object()
                        _spawn_background_title_suggestion(
                            app_obj=app_obj,
                            user_id=current_user.id,
                            conv_id=str(conv.id),
                            user_message=msg,
                            assistant_reply=final_reply,
                        )
                        event["title_pending"] = True
                    else:
                        event["title_pending"] = False

                yield _sse(event)

            yield _sse({"type": "done"})
        except Exception as e:
            current_app.logger.exception(
                "Stream agent error for user %s: %s", current_user.id, e
            )
            yield _sse(
                {
                    "type": "error",
                    "message": "Something went wrong while generating the response.",
                }
            )
            yield _sse({"type": "done"})

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return Response(generate(), mimetype="text/event-stream", headers=headers)


@chat_bp.route("/dashboard/chat/status/<request_id>", methods=["GET"])
@login_required
def chat_status(request_id):
    status = _get_llm_status(request_id, current_user.id)
    if not status:
        return jsonify({"error": "Status not found"}), 404
    return jsonify(status)


@chat_bp.route("/dashboard/chat/history", methods=["GET"])
@login_required
def chat_history():
    conv_id = request.args.get("conv_id")
    if conv_id:
        conv_uuid = _parse_uuid(conv_id)
        conv = (
            Conversations.query.filter_by(id=conv_uuid, user_id=current_user.id).first()
            if conv_uuid
            else None
        )
    else:
        conv = (
            Conversations.query.filter_by(user_id=current_user.id)
            .order_by(Conversations.created_at.desc())
            .first()
        )

    if not conv:
        return jsonify([])

    msgs = (
        Messages.query.filter_by(conv_id=conv.id)
        .order_by(Messages.timestamp.asc())
        .all()
    )
    return jsonify([{"role": m.role, "content": m.detail} for m in msgs])


@chat_bp.route("/dashboard/chat/<conv_id>/meta", methods=["GET"])
@login_required
def chat_meta(conv_id):
    conv_uuid = _parse_uuid(conv_id)
    if not conv_uuid:
        return jsonify({"error": "Invalid conversation ID"}), 400
    conv = Conversations.query.filter_by(id=conv_uuid, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    return jsonify({"conv_id": str(conv.id), "title": conv.title or "New Chat"})


@chat_bp.route("/dashboard/chat/<conv_id>/rename", methods=["PATCH"])
@login_required
def rename_chat(conv_id):
    data = request.get_json(silent=True) or {}
    title = data.get("title", "").strip()[:100]
    if not title:
        return jsonify({"error": "Title cannot be empty"}), 400
    conv_uuid = _parse_uuid(conv_id)
    if not conv_uuid:
        return jsonify({"error": "Invalid conversation ID"}), 400
    conv = Conversations.query.filter_by(id=conv_uuid, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Not found"}), 404
    conv.title = title
    db.session.commit()
    return jsonify({"success": True, "title": conv.title})


@chat_bp.route("/dashboard/chat/<conv_id>/delete", methods=["DELETE"])
@login_required
def delete_chat(conv_id):
    conv_uuid = _parse_uuid(conv_id)
    if not conv_uuid:
        return jsonify({"error": "Invalid conversation ID"}), 400
    conv = Conversations.query.filter_by(id=conv_uuid, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Not found"}), 404
    try:
        db.session.delete(conv)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(
            "Failed to delete conversation %s for user %s: %s",
            conv.id,
            current_user.id,
            e,
        )
        return jsonify({"error": "Failed to delete conversation"}), 500
    return jsonify({"success": True})


@chat_bp.route("/dashboard/chat/has_cv")
@login_required
def has_cv():
    has_exp = Experience.query.filter_by(user_id=current_user.id).first() is not None
    has_edu = Education.query.filter_by(user_id=current_user.id).first() is not None
    has_info = bool(current_user.name or current_user.summary)
    return jsonify({"has_cv": has_exp or has_edu or has_info})
