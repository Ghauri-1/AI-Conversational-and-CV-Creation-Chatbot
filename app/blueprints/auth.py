import os

from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import bcrypt, oauth
from app.models.abstract import db
from app.models.models import Conversations, Users
from app.services.cv_profile_rules import normalize_profile_summary


google = oauth.register(
    name="AI Career Assistant",
    client_id=os.environ.get("GOOGLE_CLIENT_ID"),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
    access_token_url="https://oauth2.googleapis.com/token",
    authorize_url="https://accounts.google.com/o/oauth2/auth",
    api_base_url="https://www.googleapis.com/oauth2/v2/",
    jwks_uri="https://www.googleapis.com/oauth2/v3/certs",
    client_kwargs={"scope": "openid email profile"},
)

auth_bp = Blueprint("auth", __name__)


def _format_relative_time(value):
    from datetime import datetime, timezone

    if not value:
        return "Updated recently"
    current_time = datetime.now(timezone.utc)
    timestamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    delta = current_time - timestamp
    seconds = max(int(delta.total_seconds()), 0)
    if seconds < 60:
        return "Updated just now"
    if seconds < 3600:
        minutes = seconds // 60
        return f"Updated {minutes} min ago"
    if seconds < 86400:
        hours = seconds // 3600
        return f"Updated {hours}h ago"
    days = seconds // 86400
    if days < 7:
        return f"Updated {days}d ago"
    return "Updated " + timestamp.strftime("%b %d")


def _build_ats_saved_cv_payload(user_id):
    from app.services.cv_builder import build_cv_preview

    conversations = (
        Conversations.query.filter_by(user_id=user_id)
        .order_by(Conversations.updated_at.desc(), Conversations.created_at.desc())
        .all()
    )

    items = []
    preview_map = {}
    for conv in conversations:
        preview = build_cv_preview(user_id, conv_id=str(conv.id))
        if not preview.get("has_content"):
            continue

        conv_id = str(conv.id)
        updated_label = _format_relative_time(conv.updated_at or conv.created_at)
        items.append(
            {
                "id": conv_id,
                "title": conv.title or "Untitled chat",
                "updated_label": updated_label,
            }
        )
        preview_map[conv_id] = {
            "title": conv.title or "Untitled chat",
            "summary": preview.get("summary")
            or "Saved CV content available for ATS analysis.",
            "sections": preview.get("sections") or [],
            "full_name": preview.get("full_name") or "",
            "updated_label": updated_label,
        }

    default_conv_id = items[0]["id"] if items else None
    return {
        "has_saved_cvs": bool(items),
        "default_conv_id": default_conv_id,
        "items": items,
        "preview_map": preview_map,
    }


@auth_bp.route("/privacy-policy")
def privacy_policy():
    return render_template("privacy_policy.html")


@auth_bp.route("/terms-and-conditions")
def terms_conditions():
    return render_template("terms_conditions.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def reg():
    if request.method == "POST":
        if (
            Users.query.filter_by(email=request.form["em"]).first()
            or Users.query.filter_by(username=request.form["username"]).first()
        ):
            return render_template(
                "register.html",
                error="Email or username already exists, please choose another one",
            )

        password = bcrypt.generate_password_hash(request.form["pw"], 12).decode("utf-8")

        user = Users(
            name=request.form.get("name", ""),
            username=request.form["username"],
            email=request.form["em"],
            phone=request.form.get("phone", ""),
            password=password,
        )
        db.session.add(user)
        db.session.commit()
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        cur_user = Users.query.filter_by(email=request.form["em"]).first()
        if (
            cur_user
            and cur_user.password
            and bcrypt.check_password_hash(cur_user.password, request.form["pw"])
        ):
            login_user(cur_user)
            return redirect(url_for("auth.dashboard"))
        return render_template("login.html", error="Invalid email or password")

    return render_template("login.html")


@auth_bp.route("/dashboard")
@login_required
def dashboard():
    conversations = (
        Conversations.query.filter_by(user_id=current_user.id)
        .order_by(Conversations.created_at.desc())
        .all()
    )
    latest_conv_id = str(conversations[0].id) if conversations else None
    return render_template(
        "dashboard.html",
        conversations=conversations,
        latest_conv_id=latest_conv_id,
        active_page="dashboard",
    )


@auth_bp.route("/dashboard/ats")
@login_required
def ats_analyzer():
    conversations = (
        Conversations.query.filter_by(user_id=current_user.id)
        .order_by(Conversations.created_at.desc())
        .all()
    )
    latest_conv_id = str(conversations[0].id) if conversations else None
    return render_template(
        "ats_analyzer.html",
        conversations=conversations,
        latest_conv_id=latest_conv_id,
        active_page="ats",
    )


@auth_bp.route("/dashboard/ats/saved-cvs")
@login_required
def ats_saved_cvs():
    return jsonify(_build_ats_saved_cv_payload(current_user.id))


@auth_bp.route("/dashboard/ats/analyze", methods=["POST"])
@login_required
def ats_analyze():
    import logging
    from app.services.ats_service import analyze_cv, extract_text_from_file
    from app.services.cv_builder import build_cv_text

    logger = logging.getLogger(__name__)

    cv_text = ""
    cv_file = request.files.get("cv_file")
    cv_source_conv_id = (request.form.get("cv_source_conv_id") or "").strip()

    if cv_source_conv_id:
        conv = Conversations.query.filter_by(
            id=cv_source_conv_id, user_id=current_user.id
        ).first()
        if not conv:
            return jsonify({"error": "Selected chat CV could not be found."}), 404
        cv_text = build_cv_text(current_user.id, conv_id=str(conv.id)).strip()
        if not cv_text:
            return (
                jsonify({"error": "The selected chat does not have CV content yet."}),
                400,
            )
    elif cv_file and cv_file.filename:
        ext = (
            cv_file.filename.rsplit(".", 1)[-1].lower()
            if "." in cv_file.filename
            else ""
        )
        if ext not in {"pdf", "docx", "txt"}:
            return (
                jsonify({"error": "Only PDF, DOCX, or TXT files are supported."}),
                400,
            )
        try:
            cv_text = extract_text_from_file(cv_file)
        except Exception as exc:
            logger.error("ATS file extraction error: %s", exc)
            return (
                jsonify(
                    {
                        "error": "Could not read the file. Try a different format or paste your CV text."
                    }
                ),
                400,
            )
    else:
        cv_text = (request.form.get("cv_text") or "").strip()

    job_description = (request.form.get("job_description") or "").strip()

    if not cv_text:
        return (
            jsonify(
                {
                    "error": "Please upload a CV file, paste your CV text, or select an existing chat CV."
                }
            ),
            400,
        )
    if not job_description:
        return jsonify({"error": "Please provide a job description."}), 400

    try:
        result = analyze_cv(cv_text, job_description)
        return jsonify(result)
    except Exception as exc:
        logger.error("ATS analysis error: %s", exc)
        return jsonify({"error": "Analysis failed. Please try again."}), 500


@auth_bp.route("/login/google")
def login_google():
    redirect_uri = url_for("auth.google_callback", _external=True)
    return google.authorize_redirect(redirect_uri, nonce=os.urandom(16).hex())


@auth_bp.route("/auth/callbacks")
def google_callback():
    token = google.authorize_access_token()
    user_info = google.get("userinfo", token=token).json()

    google_id = user_info["id"]
    email = user_info["email"]
    name = user_info["name"]

    user = Users.query.filter_by(provider_id=google_id).first()
    if not user:
        user = Users.query.filter_by(email=email).first()

    if not user:
        user = Users(provider_id=google_id, name=name, email=email, username=name)
        db.session.add(user)
        db.session.commit()
    elif not user.provider_id:
        user.provider_id = google_id
        db.session.commit()

    login_user(user)
    return redirect(url_for("auth.dashboard"))


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))


@auth_bp.route("/profile/update", methods=["POST"])
@login_required
def profile_update():
    data = request.get_json(silent=True) or {}

    username = data.get("username", "").strip()
    email = data.get("email", "").strip()

    if not username:
        return jsonify({"error": "Username cannot be empty."}), 400
    if not email:
        return jsonify({"error": "Email cannot be empty."}), 400

    if (
        username != current_user.username
        and Users.query.filter_by(username=username).first()
    ):
        return jsonify({"error": "Username already taken."}), 400
    if email != current_user.email and Users.query.filter_by(email=email).first():
        return jsonify({"error": "Email already in use."}), 400

    current_user.name = data.get("name", "").strip()
    current_user.username = username
    current_user.email = email
    current_user.phone = data.get("phone", "").strip()
    current_user.address = data.get("address", "").strip()
    current_user.linkedin = data.get("linkedin", "").strip()
    current_user.summary = normalize_profile_summary(data.get("summary", ""))
    db.session.commit()

    return jsonify({"success": True})
