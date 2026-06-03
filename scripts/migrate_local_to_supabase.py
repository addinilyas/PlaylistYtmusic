import json
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playlist_curator import create_app


def normalize_uuid(value: str) -> str:
    return str(uuid.UUID(hex=value)) if len(value) == 32 and "-" not in value else str(uuid.UUID(value))


def migrate_users(app) -> int:
    users_path = app.config["AUTH_DIR"] / "users.json"
    if not users_path.exists():
        return 0

    payload = json.loads(users_path.read_text(encoding="utf-8-sig"))
    users = payload.get("users", [])
    database = app.extensions["database"]
    migrated = 0

    with database.connect() as conn:
        for user in users:
            user_id = normalize_uuid(user["id"])
            username = (user.get("username") or "").strip().lower()
            if not username:
                continue
            conn.execute(
                """
                insert into public.app_users (
                  id, username, email, password_hash, created_at, last_login_at
                )
                values (%s, %s, nullif(%s, ''), %s, %s, %s)
                on conflict (id) do update
                set username = excluded.username,
                    email = excluded.email,
                    password_hash = excluded.password_hash,
                    last_login_at = excluded.last_login_at,
                    updated_at = now()
                """,
                (
                    user_id,
                    username,
                    user.get("email", ""),
                    user.get("password_hash", ""),
                    user.get("created_at"),
                    user.get("last_login_at"),
                ),
            )
            migrated += 1
        conn.commit()
    return migrated


def main():
    load_dotenv(".env")
    app = create_app()
    if not app.extensions.get("database"):
        raise SystemExit("DATABASE_URL belum aktif. Isi .env dahulu.")
    migrated_users = migrate_users(app)
    print(f"User lokal dimigrasikan: {migrated_users}")


if __name__ == "__main__":
    main()
