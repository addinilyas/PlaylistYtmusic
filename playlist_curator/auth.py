import json
import re
import secrets
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash


class AuthError(ValueError):
    pass


@dataclass
class MailSettings:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    from_email: str = ""
    use_tls: bool = True

    @property
    def configured(self) -> bool:
        return bool(self.host and self.from_email)


class AuthStore:
    OTP_TTL_MINUTES = 10
    EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,32}$")

    def __init__(self, auth_dir: Path, mail_settings: MailSettings | None = None):
        self.auth_dir = auth_dir
        self.mail_settings = mail_settings or MailSettings()

    @property
    def users_file(self) -> Path:
        return self.auth_dir / "users.json"

    @property
    def otp_file(self) -> Path:
        return self.auth_dir / "otps.json"

    def normalize_email(self, email: str) -> str:
        candidate = email.strip().lower()
        if not self.EMAIL_RE.match(candidate):
            raise AuthError("Format email tidak valid.")
        if candidate.rsplit("@", 1)[1] != "gmail.com":
            raise AuthError("Pendaftaran hanya mengizinkan email berdomain gmail.com.")
        return candidate

    def normalize_username(self, username: str) -> str:
        candidate = username.strip().lower()
        if not self.USERNAME_RE.match(candidate):
            raise AuthError(
                "Username harus 3-32 karakter dan hanya boleh berisi huruf, angka, atau underscore."
            )
        return candidate

    def validate_password(self, password: str) -> str:
        if len(password) < 8:
            raise AuthError("Password minimal 8 karakter.")
        return password

    def user_by_email(self, email: str) -> dict | None:
        email = self.normalize_email(email)
        users = self._read_users()
        return next((user for user in users["users"] if user["email"] == email), None)

    def user_by_username(self, username: str) -> dict | None:
        username = self.normalize_username(username)
        users = self._read_users()
        return next((user for user in users["users"] if user.get("username") == username), None)

    def user_by_id(self, user_id: str) -> dict | None:
        if not user_id or not user_id.isalnum():
            return None
        users = self._read_users()
        return next((user for user in users["users"] if user["id"] == user_id), None)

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
        users = self._read_users()
        if any(user.get("username") == username for user in users["users"]):
            raise AuthError("Username sudah dipakai.")
        now = datetime.now(UTC).isoformat()
        user = {
            "id": secrets.token_hex(16),
            "username": username,
            "email": self.normalize_email(email) if email else "",
            "password_hash": generate_password_hash(password),
            "created_at": now,
            "last_login_at": now,
        }
        users["users"].append(user)
        self._write_users(users)
        return user

    def mark_login(self, user_id: str) -> None:
        users = self._read_users()
        for user in users["users"]:
            if user["id"] == user_id:
                user["last_login_at"] = datetime.now(UTC).isoformat()
                self._write_users(users)
                return

    def start_registration(self, username: str, email: str, password: str, password_confirm: str) -> str:
        username = self.normalize_username(username)
        email = self.normalize_email(email)
        password = self.validate_password(password)
        if password != password_confirm:
            raise AuthError("Konfirmasi password tidak sama.")
        users = self._read_users()
        existing_email = next((user for user in users["users"] if user["email"] == email), None)
        if existing_email and existing_email.get("password_hash"):
            raise AuthError("Email sudah terdaftar. Silakan login.")
        if any(
            user.get("username") == username
            and (not existing_email or user["id"] != existing_email["id"])
            for user in users["users"]
        ):
            raise AuthError("Username sudah dipakai.")

        code = f"{secrets.randbelow(1_000_000):06d}"
        otps = self._read_otps()
        otps[email] = {
            "hash": generate_password_hash(code),
            "purpose": "register",
            "username": username,
            "password_hash": generate_password_hash(password),
            "expires_at": (datetime.now(UTC) + timedelta(minutes=self.OTP_TTL_MINUTES)).isoformat(),
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._write_otps(otps)
        self._send_otp(email, code, "register")
        return code

    def complete_registration(self, email: str, code: str) -> dict:
        email = self.normalize_email(email)
        code = code.strip()
        otps = self._read_otps()
        item = otps.get(email)
        if not item:
            raise AuthError("OTP tidak ditemukan. Minta kode baru.")
        if item.get("purpose") != "register":
            raise AuthError("OTP tidak cocok dengan proses register ini.")
        expires_at = datetime.fromisoformat(item["expires_at"])
        if expires_at < datetime.now(UTC):
            otps.pop(email, None)
            self._write_otps(otps)
            raise AuthError("OTP sudah kedaluwarsa. Minta kode baru.")
        if not check_password_hash(item["hash"], code):
            raise AuthError("OTP salah.")
        raise AuthError("Verifikasi OTP register sedang dinonaktifkan. Gunakan register username/password.")

    def authenticate(self, identifier: str, password: str) -> dict:
        identifier = identifier.strip().lower()
        users = self._read_users()
        if "@" in identifier:
            user = next((item for item in users["users"] if item["email"] == identifier), None)
        else:
            user = next((item for item in users["users"] if item.get("username") == identifier), None)
        if not user or not user.get("password_hash"):
            raise AuthError("Username atau password salah.")
        if not check_password_hash(user["password_hash"], password):
            raise AuthError("Username atau password salah.")
        return user

    def _send_otp(self, email: str, code: str, purpose: str) -> None:
        subject = "Kode OTP Playlist Curator"
        action = "register" if purpose == "register" else "login"
        body = (
            f"Kode OTP Playlist Curator untuk {action}: {code}\n\n"
            f"Kode ini berlaku {self.OTP_TTL_MINUTES} menit. Abaikan email ini jika bukan Anda."
        )
        if not self.mail_settings.configured:
            print(f"[DEV OTP] {email}: {code}")
            return

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.mail_settings.from_email
        message["To"] = email
        message.set_content(body)

        with smtplib.SMTP(self.mail_settings.host, self.mail_settings.port, timeout=20) as smtp:
            if self.mail_settings.use_tls:
                smtp.starttls()
            if self.mail_settings.username:
                smtp.login(self.mail_settings.username, self.mail_settings.password)
            smtp.send_message(message)

    def _read_users(self) -> dict:
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        if not self.users_file.exists():
            return {"users": []}
        return json.loads(self.users_file.read_text(encoding="utf-8-sig"))

    def _write_users(self, users: dict) -> None:
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        self.users_file.write_text(
            json.dumps(users, ensure_ascii=True, indent=2), encoding="utf-8"
        )

    def _read_otps(self) -> dict:
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        if not self.otp_file.exists():
            return {}
        return json.loads(self.otp_file.read_text(encoding="utf-8-sig"))

    def _write_otps(self, otps: dict) -> None:
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        self.otp_file.write_text(json.dumps(otps, ensure_ascii=True, indent=2), encoding="utf-8")


class UnavailableAuthStore:
    MESSAGE = (
        "Database online belum dikonfigurasi. Isi DATABASE_URL dan APP_ENCRYPTION_KEY "
        "di Vercel Environment Variables, lalu redeploy aplikasi."
    )

    def user_by_id(self, user_id: str) -> dict | None:
        return None

    def user_by_username(self, username: str) -> dict | None:
        return None

    def user_by_email(self, email: str) -> dict | None:
        return None

    def create_user(
        self,
        username: str,
        password: str,
        password_confirm: str,
        email: str | None = None,
    ) -> dict:
        raise AuthError(self.MESSAGE)

    def authenticate(self, identifier: str, password: str) -> dict:
        raise AuthError(self.MESSAGE)

    def mark_login(self, user_id: str) -> None:
        return None
