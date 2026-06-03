import os


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() not in {"0", "false", "no", "off"}


def _env_optional_bool(name: str) -> bool | None:
    value = os.getenv(name)
    if value is None:
        return None
    return value.lower() not in {"0", "false", "no", "off"}


def configure_app(app):
    deployed = bool(os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("RAILWAY_ENVIRONMENT"))
    app.config.update(
        DEPLOYED=deployed,
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY", app.config["SECRET_KEY"]),
        GEMINI_API_KEY=os.getenv("GEMINI_API_KEY", ""),
        GEMINI_MODEL=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        GEMINI_FALLBACK_MODELS=[
            item.strip()
            for item in os.getenv(
                "GEMINI_FALLBACK_MODELS", "gemini-2.5-flash-lite,gemini-2.5-flash"
            ).split(",")
            if item.strip()
        ],
        GEMINI_BATCH_SIZE=max(1, int(os.getenv("GEMINI_BATCH_SIZE", "100"))),
        YTMUSIC_OAUTH_CLIENT_ID=os.getenv("YTMUSIC_OAUTH_CLIENT_ID", ""),
        YTMUSIC_OAUTH_CLIENT_SECRET=os.getenv("YTMUSIC_OAUTH_CLIENT_SECRET", ""),
        ACTION_DELAY_SECONDS=float(os.getenv("YTMUSIC_ACTION_DELAY_SECONDS", "1.5")),
        DATABASE_URL=os.getenv("DATABASE_URL", ""),
        APP_ENCRYPTION_KEY=os.getenv("APP_ENCRYPTION_KEY", ""),
        AUTH_REQUIRED=os.getenv("AUTH_REQUIRED", "1").lower() not in {"0", "false", "no"},
        SESSION_IDLE_TIMEOUT_SECONDS=int(os.getenv("SESSION_IDLE_TIMEOUT_SECONDS", "7200")),
        CSRF_TOKEN_MAX_AGE_SECONDS=int(os.getenv("CSRF_TOKEN_MAX_AGE_SECONDS", "7200")),
        SMTP_HOST=os.getenv("SMTP_HOST", ""),
        SMTP_PORT=int(os.getenv("SMTP_PORT", "587")),
        SMTP_USERNAME=os.getenv("SMTP_USERNAME", ""),
        SMTP_PASSWORD=os.getenv("SMTP_PASSWORD", ""),
        SMTP_FROM_EMAIL=os.getenv("SMTP_FROM_EMAIL", ""),
        SMTP_USE_TLS=os.getenv("SMTP_USE_TLS", "1").lower() not in {"0", "false", "no"},
        RATE_LIMIT_ENABLED=_env_optional_bool("RATE_LIMIT_ENABLED"),
        RATE_LIMIT_STORAGE_URI=os.getenv("RATE_LIMIT_STORAGE_URI", "memory://"),
        RATE_LIMIT_DEFAULTS=os.getenv("RATE_LIMIT_DEFAULTS", "180 per minute,1800 per hour"),
        SECURITY_HEADERS_ENABLED=_env_bool("SECURITY_HEADERS_ENABLED", True),
        TRUST_PROXY_HEADERS=_env_bool("TRUST_PROXY_HEADERS", deployed),
        SESSION_COOKIE_SECURE=_env_bool("SESSION_COOKIE_SECURE", deployed),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE=os.getenv("SESSION_COOKIE_SAMESITE", "Lax"),
        MAX_CONTENT_LENGTH=int(os.getenv("MAX_CONTENT_LENGTH", str(256 * 1024))),
        SECURITY_HSTS_ENABLED=_env_bool("SECURITY_HSTS_ENABLED", deployed),
    )
