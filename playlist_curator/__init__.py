from datetime import UTC, datetime, timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, request, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from ytmusicapi import setup_oauth


def create_app(test_config=None):
    root_dir = Path(__file__).resolve().parent.parent
    load_dotenv(root_dir / ".env")

    app = Flask(__name__, instance_relative_config=False)
    app.config.from_mapping(
        SECRET_KEY="dev-local-playlist-curator",
        ROOT_DIR=root_dir,
        ACCOUNT_DIR=root_dir / "account",
        DRAFT_DIR=root_dir / "data" / "drafts",
        AUTH_DIR=root_dir / "data" / "auth",
        CSRF_ENABLED=True,
    )

    from .config import configure_app

    configure_app(app)
    if test_config:
        app.config.update(test_config)

    from .security import init_security

    init_security(app)

    app.config["ACCOUNT_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["DRAFT_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["AUTH_DIR"].mkdir(parents=True, exist_ok=True)

    if app.config["DATABASE_URL"]:
        from .database import CryptoBox, Database

        database = Database(app.config["DATABASE_URL"])
        database.ensure_schema()
        app.extensions["database"] = database
        app.extensions["crypto"] = CryptoBox(app.config["APP_ENCRYPTION_KEY"])

    from .routes import bp
    from .auth import AuthStore, MailSettings, UnavailableAuthStore

    def auth_store():
        database = app.extensions.get("database")
        if database:
            from .online_auth import PostgresAuthStore

            return PostgresAuthStore(
                database,
                MailSettings(
                    host=app.config["SMTP_HOST"],
                    port=app.config["SMTP_PORT"],
                    username=app.config["SMTP_USERNAME"],
                    password=app.config["SMTP_PASSWORD"],
                    from_email=app.config["SMTP_FROM_EMAIL"],
                    use_tls=app.config["SMTP_USE_TLS"],
                ),
            )
        if app.config.get("DEPLOYED"):
            return UnavailableAuthStore()
        return AuthStore(
            app.config["AUTH_DIR"],
            MailSettings(
                host=app.config["SMTP_HOST"],
                port=app.config["SMTP_PORT"],
                username=app.config["SMTP_USERNAME"],
                password=app.config["SMTP_PASSWORD"],
                from_email=app.config["SMTP_FROM_EMAIL"],
                use_tls=app.config["SMTP_USE_TLS"],
            ),
        )

    app.extensions["auth_store"] = auth_store

    csrf_signer = URLSafeTimedSerializer(
        app.config["SECRET_KEY"],
        salt="playlist-curator-csrf",
    )

    def csrf_token():
        return csrf_signer.dumps({"form": request.endpoint or "global"})

    def valid_csrf_token(token: str) -> bool:
        try:
            csrf_signer.loads(token, max_age=app.config["CSRF_TOKEN_MAX_AGE_SECONDS"])
            return True
        except (BadSignature, SignatureExpired):
            return False

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.context_processor
    def inject_current_user():
        user = None
        user_id = session.get("user_id")
        if user_id:
            user = auth_store().user_by_id(user_id)
        return {"current_user": user}

    @app.before_request
    def validate_csrf():
        csrf_exempt_endpoints = {"main.verify_otp"}
        if request.endpoint in csrf_exempt_endpoints:
            return None
        if request.method == "POST" and app.config["CSRF_ENABLED"]:
            form_token = request.form.get("_csrf_token", "")
            if not form_token or not valid_csrf_token(form_token):
                flash("Form sudah kedaluwarsa. Muat ulang halaman dan coba lagi.", "error")
                endpoint = request.endpoint or ""
                if endpoint in {"main.login", "main.register"}:
                    return redirect(request.path)
                return redirect(url_for("main.login"))

    @app.before_request
    def require_authentication():
        if not app.config["AUTH_REQUIRED"]:
            return None
        public_endpoints = {
            "static",
            "main.index",
            "main.login",
            "main.register",
            "main.verify_otp",
            "main.logout",
            "main.healthz",
        }
        if request.endpoint in public_endpoints:
            return None
        if request.endpoint in {"main.sources", "main.analyze", "main.review", "main.publish"}:
            is_demo = request.values.get("demo") == "1"
            if is_demo:
                return None

        user_id = session.get("user_id")
        if not user_id or not auth_store().user_by_id(user_id):
            session.clear()
            flash("Silakan login dulu untuk menghubungkan akun YouTube Music.", "error")
            return redirect(url_for("main.login", next=request.full_path.rstrip("?")))

        now = datetime.now(UTC)
        last_seen_raw = session.get("last_seen_at")
        if last_seen_raw:
            last_seen = datetime.fromisoformat(last_seen_raw)
            timeout = timedelta(seconds=app.config["SESSION_IDLE_TIMEOUT_SECONDS"])
            if now - last_seen > timeout:
                session.clear()
                flash("Sesi Anda otomatis logout karena tidak aktif lebih dari 2 jam.", "error")
                return redirect(url_for("main.login"))
        session["last_seen_at"] = now.isoformat()
        return None

    @app.cli.command("connect-oauth")
    def connect_oauth():
        """Authorize YouTube Music and store the OAuth token locally."""
        client_id = app.config["YTMUSIC_OAUTH_CLIENT_ID"]
        client_secret = app.config["YTMUSIC_OAUTH_CLIENT_SECRET"]
        if not client_id or not client_secret:
            raise click.ClickException(
                "Isi YTMUSIC_OAUTH_CLIENT_ID dan YTMUSIC_OAUTH_CLIENT_SECRET di .env dahulu."
            )
        token_path = app.config["ACCOUNT_DIR"] / "oauth.json"
        click.echo("Membuka proses izin Google untuk YouTube Music...")
        setup_oauth(client_id, client_secret, filepath=str(token_path), open_browser=True)
        click.echo(f"Token tersimpan di {token_path}. Jalankan atau muat ulang aplikasi.")

    app.register_blueprint(bp)
    return app
