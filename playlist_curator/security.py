from flask import current_app, render_template, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import RequestEntityTooLarge, TooManyRequests
from werkzeug.middleware.proxy_fix import ProxyFix


def _client_ip() -> str:
    if current_app.config.get("TRUST_PROXY_HEADERS"):
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        if forwarded_for:
            return forwarded_for.split(",", 1)[0].strip()
        real_ip = request.headers.get("X-Real-IP", "").strip()
        if real_ip:
            return real_ip
    return get_remote_address() or "unknown"


def rate_limit_key() -> str:
    user_id = session.get("user_id")
    if user_id:
        return f"user:{user_id}"
    return f"ip:{_client_ip()}"


def auth_rate_limit_key() -> str:
    identifier = request.form.get("username", "").strip().lower()[:64]
    if not identifier:
        identifier = "anonymous"
    return f"{rate_limit_key()}:auth:{identifier}"


limiter = Limiter(
    key_func=rate_limit_key,
    headers_enabled=True,
    strategy="fixed-window",
)


def init_security(app) -> None:
    rate_limit_enabled = app.config.get("RATE_LIMIT_ENABLED")
    if rate_limit_enabled is None:
        rate_limit_enabled = not app.config.get("TESTING", False)

    app.config.update(
        RATELIMIT_ENABLED=rate_limit_enabled,
        RATELIMIT_STORAGE_URI=app.config["RATE_LIMIT_STORAGE_URI"],
        RATELIMIT_DEFAULT=app.config["RATE_LIMIT_DEFAULTS"],
        RATELIMIT_HEADERS_ENABLED=True,
        RATELIMIT_STRATEGY="fixed-window",
        RATELIMIT_IN_MEMORY_FALLBACK_ENABLED=True,
    )

    if app.config.get("TRUST_PROXY_HEADERS"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    limiter.init_app(app)

    @app.after_request
    def add_security_headers(response):
        if not app.config.get("SECURITY_HEADERS_ENABLED", True):
            return response

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "form-action 'self'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'",
        )

        if app.config.get("SECURITY_HSTS_ENABLED"):
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains; preload",
            )

        if request.endpoint != "static" and session.get("user_id"):
            response.headers.setdefault("Cache-Control", "no-store, private")
            response.headers.setdefault("Pragma", "no-cache")

        return response

    @app.errorhandler(TooManyRequests)
    def rate_limited(error):
        return (
            render_template(
                "error.html",
                eyebrow="Terlalu Banyak Request",
                title="Pelan sedikit.",
                message=(
                    "Aplikasi sedang membatasi request dari sesi ini. "
                    "Tunggu sebentar, lalu coba lagi."
                ),
            ),
            429,
        )

    @app.errorhandler(RequestEntityTooLarge)
    def request_too_large(error):
        return (
            render_template(
                "error.html",
                eyebrow="Request Terlalu Besar",
                title="Data yang dikirim kebesaran.",
                message="Kurangi isi form atau jumlah link lagu, lalu coba lagi.",
            ),
            413,
        )
