import os
import uuid

from flask import Flask, app, jsonify, redirect, render_template, request, url_for
from flask_swagger_ui import get_swaggerui_blueprint

from .config import config
from .extensions import db, bcrypt, login_manager, oauth, migrate

from dotenv import load_dotenv

load_dotenv()


def create_app(config_name: str = "default") -> Flask:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "..", "templates"),
        static_folder=os.path.join(base_dir, "..", "static"),
    )
    app.config.from_object(config[config_name])
    _validate_config(app)

    print("DB URI:", os.getenv("SQLALCHEMY_DATABASE_URI"))
    
    db.init_app(app)
    bcrypt.init_app(app)
    oauth.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."

    # Import models so db.create_all() can discover all tables
    from .models.models import Users  # noqa: F401

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(Users, uuid.UUID(user_id))

    @login_manager.request_loader
    def load_user_from_request(req):
        auth = req.authorization
        if not auth or auth.type.lower() != "basic":
            return None

        email = (auth.username or "").strip()
        password = auth.password or ""
        if not email or not password:
            return None

        user = Users.query.filter_by(email=email).first()
        if (
            user
            and user.password
            and bcrypt.check_password_hash(user.password, password)
        ):
            return user
        return None

    @login_manager.unauthorized_handler
    def unauthorized():
        is_xhr = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        is_spa = request.headers.get("X-SPA") == "1"
        accepts_json = (
            request.accept_mimetypes["application/json"]
            >= request.accept_mimetypes["text/html"]
        )
        wants_json = request.is_json or is_xhr or is_spa or accepts_json
        if wants_json:
            return jsonify({"error": "Login required"}), 401

        return redirect(url_for("auth.login"))

    from .blueprints.auth import auth_bp
    from .blueprints.chat import chat_bp
    from .blueprints.cv import cv_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(cv_bp)

    swagger_ui_blueprint = get_swaggerui_blueprint(
        app.config["SWAGGER_URL"],
        app.config["API_URL"],
        config={"app_name": "CV Builder API Docs"},
        blueprint_name="swagger_ui_api",
    )
    app.register_blueprint(swagger_ui_blueprint, url_prefix=app.config["SWAGGER_URL"])

    @app.route("/")
    def home():
        return render_template("index.html")

    return app


def _validate_config(app: Flask) -> None:
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise ValueError(
            "SQLALCHEMY_DATABASE_URI is not set. "
            "Check your .env file or environment variables."
        )
