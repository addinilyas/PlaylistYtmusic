from datetime import UTC, datetime

from werkzeug.security import check_password_hash, generate_password_hash

from .auth import AuthError, AuthStore, MailSettings
from .database import Database


class PostgresAuthStore(AuthStore):
    def __init__(self, database: Database, mail_settings: MailSettings | None = None):
        super().__init__(auth_dir=None, mail_settings=mail_settings)
        self.database = database

    def user_by_email(self, email: str) -> dict | None:
        email = self.normalize_email(email)
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, username, email, password_hash, created_at, last_login_at
                from public.app_users
                where email = %s
                """,
                (email,),
            ).fetchone()
        return self._row_to_user(row)

    def user_by_username(self, username: str) -> dict | None:
        username = self.normalize_username(username)
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, username, email, password_hash, created_at, last_login_at
                from public.app_users
                where username = %s
                """,
                (username,),
            ).fetchone()
        return self._row_to_user(row)

    def user_by_id(self, user_id: str) -> dict | None:
        if not user_id:
            return None
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, username, email, password_hash, created_at, last_login_at
                from public.app_users
                where id = %s
                """,
                (user_id,),
            ).fetchone()
        return self._row_to_user(row)

    def create_user(
        self,
        username: str,
        password: str,
        password_confirm: str,
        email: str | None = None,
    ) -> dict:
        username = self.normalize_username(username)
        password = self.validate_password(password)
        if password != password_confirm:
            raise AuthError("Konfirmasi password tidak sama.")
        email_value = self.normalize_email(email) if email else None

        with self.database.connect() as conn:
            existing = conn.execute(
                "select id from public.app_users where username = %s",
                (username,),
            ).fetchone()
            if existing:
                raise AuthError("Username sudah dipakai.")
            if email_value:
                existing_email = conn.execute(
                    "select id from public.app_users where email = %s",
                    (email_value,),
                ).fetchone()
                if existing_email:
                    raise AuthError("Email sudah terdaftar. Silakan login.")

            row = conn.execute(
                """
                insert into public.app_users (username, email, password_hash, last_login_at)
                values (%s, %s, %s, now())
                returning id, username, email, password_hash, created_at, last_login_at
                """,
                (username, email_value, generate_password_hash(password)),
            ).fetchone()
            conn.commit()
        return self._row_to_user(row)

    def mark_login(self, user_id: str) -> None:
        with self.database.connect() as conn:
            conn.execute(
                "update public.app_users set last_login_at = now(), updated_at = now() where id = %s",
                (user_id,),
            )
            conn.commit()

    def authenticate(self, identifier: str, password: str) -> dict:
        identifier = identifier.strip().lower()
        with self.database.connect() as conn:
            if "@" in identifier:
                row = conn.execute(
                    """
                    select id, username, email, password_hash, created_at, last_login_at
                    from public.app_users
                    where email = %s
                    """,
                    (identifier,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    select id, username, email, password_hash, created_at, last_login_at
                    from public.app_users
                    where username = %s
                    """,
                    (identifier,),
                ).fetchone()
        user = self._row_to_user(row)
        if not user or not user.get("password_hash"):
            raise AuthError("Username atau password salah.")
        if not check_password_hash(user["password_hash"], password):
            raise AuthError("Username atau password salah.")
        return user

    @staticmethod
    def _row_to_user(row) -> dict | None:
        if not row:
            return None
        created_at = row.get("created_at")
        last_login_at = row.get("last_login_at") or datetime.now(UTC)
        return {
            "id": str(row["id"]),
            "username": row.get("username") or "",
            "email": row.get("email") or "",
            "password_hash": row.get("password_hash") or "",
            "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at),
            "last_login_at": (
                last_login_at.isoformat()
                if hasattr(last_login_at, "isoformat")
                else str(last_login_at)
            ),
        }
