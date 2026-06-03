import json
import uuid
from datetime import UTC, datetime

import ytmusicapi
from ytmusicapi import OAuthCredentials, YTMusic
from ytmusicapi.auth.oauth import RefreshingToken

from .database import CryptoBox, Database
from .youtube_music import AccountNotConnectedError, OAuthPendingError, YouTubeMusicService


class PostgresYouTubeMusicService(YouTubeMusicService):
    def __init__(
        self,
        database: Database,
        crypto: CryptoBox,
        user_id: str | None,
        account_dir=None,
        oauth_client_id: str = "",
        oauth_client_secret: str = "",
        action_delay_seconds: float = 1.5,
        sleeper=None,
    ):
        super().__init__(
            account_dir=account_dir,
            oauth_client_id=oauth_client_id,
            oauth_client_secret=oauth_client_secret,
            action_delay_seconds=action_delay_seconds,
            sleeper=sleeper or __import__("time").sleep,
        )
        self.database = database
        self.crypto = crypto
        self.user_id = user_id

    def credential_type(self) -> str | None:
        active = self.active_account()
        return active["name"] if active else None

    def list_accounts(self) -> list[dict]:
        if not self.user_id:
            return []
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                select id, account_label, auth_type, youtube_name, youtube_handle, authuser,
                       is_active, created_at
                from public.connected_accounts
                where user_id = %s and provider = 'youtube_music'
                order by created_at asc
                """,
                (self.user_id,),
            ).fetchall()
        return [self._row_to_account(row) for row in rows]

    def active_account(self) -> dict | None:
        if not self.user_id:
            return None
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, account_label, auth_type, youtube_name, youtube_handle, authuser,
                       is_active, created_at
                from public.connected_accounts
                where user_id = %s and provider = 'youtube_music' and is_active = true
                order by updated_at desc
                limit 1
                """,
                (self.user_id,),
            ).fetchone()
        return self._row_to_account(row)

    def finish_oauth(self, device_code: str) -> None:
        self._require_user()
        credentials = self._oauth_credentials()
        raw_token = credentials.token_from_code(device_code)
        error = raw_token.get("error")
        if error in {"authorization_pending", "slow_down"}:
            raise OAuthPendingError("Izin Google belum selesai. Selesaikan login lalu coba lagi.")
        if error == "access_denied":
            raise ValueError("Akses ditolak. Mulai ulang login jika ingin menghubungkan akun.")
        if error:
            raise ValueError(f"Login OAuth gagal: {error}.")

        token = RefreshingToken(credentials=credentials, **raw_token)
        token.update(token.as_dict())
        auth_payload = json.dumps(token.as_dict(), ensure_ascii=True)
        client = YTMusic(auth_payload, oauth_credentials=credentials)
        account_info = self._account_info(client)
        client.get_library_playlists(limit=1)
        account_name = self._suggest_account_name(
            [
                {
                    "youtube_name": account_info.get("youtube_name", ""),
                    "youtube_handle": account_info.get("youtube_handle", ""),
                }
            ]
        )
        self._insert_account(
            auth_payload=auth_payload,
            account_name=account_name,
            auth_type="oauth",
            authuser="",
            account_info=account_info,
        )

    def start_cookie_connection(self, cookie_raw: str, account_name: str) -> tuple[str, list[dict]]:
        self._require_user()
        account_name = account_name.strip()
        cookie_raw = self._normalize_cookie(cookie_raw)
        candidates = self.discover_cookie_accounts(cookie_raw)
        if not account_name:
            account_name = self._suggest_account_name(candidates)
        pending_id = str(uuid.uuid4())
        encrypted = self.crypto.encrypt_json({"cookie": cookie_raw, "account_name": account_name})
        with self.database.connect() as conn:
            conn.execute(
                """
                insert into public.pending_connections (id, user_id, payload_encrypted)
                values (%s, %s, %s)
                """,
                (pending_id, self.user_id, encrypted),
            )
            conn.commit()
        return pending_id, candidates

    def discard_pending_cookie(self, pending_id: str | None) -> None:
        if not pending_id or not self.user_id:
            return
        with self.database.connect() as conn:
            conn.execute(
                "delete from public.pending_connections where id = %s and user_id = %s",
                (pending_id, self.user_id),
            )
            conn.commit()

    def finish_cookie_connection(self, pending_id: str, authuser: str) -> str:
        self._require_user()
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select payload_encrypted
                from public.pending_connections
                where id = %s and user_id = %s
                """,
                (pending_id, self.user_id),
            ).fetchone()
        if not row:
            raise ValueError("Sesi pemilihan akun sudah tidak tersedia. Tempel cookie kembali.")
        payload = self.crypto.decrypt_json(row["payload_encrypted"])
        try:
            return self.setup_cookie(payload["cookie"], payload["account_name"], authuser)
        finally:
            self.discard_pending_cookie(pending_id)

    def setup_browser(
        self, headers_raw: str, account_name: str = "Akun YouTube Music", authuser: str = "0"
    ) -> str:
        self._require_user()
        if "cookie" not in headers_raw.lower() or len(headers_raw.strip()) < 80:
            raise ValueError("Cookie tampak belum lengkap. Tempel cookie sesi YouTube Music kembali.")

        auth_payload = ytmusicapi.setup(headers_raw=headers_raw)
        test_client = YTMusic(auth_payload)
        account_info = self._account_info(test_client)
        test_client.get_library_playlists(limit=1)
        return self._insert_account(
            auth_payload=auth_payload,
            account_name=account_name.strip() or "Akun YouTube Music",
            auth_type="cookie",
            authuser=authuser,
            account_info=account_info,
        )

    def activate_account(self, account_id: str) -> None:
        self._require_user()
        with self.database.connect() as conn:
            account = conn.execute(
                """
                select id from public.connected_accounts
                where id = %s and user_id = %s and provider = 'youtube_music'
                """,
                (account_id, self.user_id),
            ).fetchone()
            if not account:
                raise ValueError("Akun tersimpan tidak ditemukan.")
            conn.execute(
                """
                update public.connected_accounts
                set is_active = false, updated_at = now()
                where user_id = %s and provider = 'youtube_music'
                """,
                (self.user_id,),
            )
            conn.execute(
                """
                update public.connected_accounts
                set is_active = true, updated_at = now(), last_used_at = now()
                where id = %s and user_id = %s
                """,
                (account_id, self.user_id),
            )
            conn.commit()

    def rename_account(self, account_id: str, account_name: str) -> None:
        self._require_user()
        account_name = account_name.strip()
        if not account_name:
            raise ValueError("Nama akun tidak boleh kosong.")
        with self.database.connect() as conn:
            result = conn.execute(
                """
                update public.connected_accounts
                set account_label = %s, updated_at = now()
                where id = %s and user_id = %s and provider = 'youtube_music'
                returning id
                """,
                (account_name, account_id, self.user_id),
            ).fetchone()
            if not result:
                raise ValueError("Akun tersimpan tidak ditemukan.")
            conn.commit()

    def update_authuser(self, account_id: str, authuser: str) -> dict:
        self._require_user()
        authuser = self._validate_authuser(authuser)
        row = self._account_payload_row(account_id)
        headers = json.loads(self.crypto.decrypt_text(row["auth_payload_encrypted"]))
        headers["x-goog-authuser"] = authuser
        auth_payload = json.dumps(headers, ensure_ascii=True)
        test_client = YTMusic(auth_payload)
        account_info = self._account_info(test_client)
        test_client.get_library_playlists(limit=1)

        encrypted = self.crypto.encrypt_text(auth_payload)
        with self.database.connect() as conn:
            conn.execute(
                """
                update public.connected_accounts
                set auth_payload_encrypted = %s,
                    authuser = %s,
                    youtube_name = %s,
                    youtube_handle = %s,
                    is_active = true,
                    updated_at = now(),
                    last_used_at = now()
                where id = %s and user_id = %s
                """,
                (
                    encrypted,
                    authuser,
                    account_info.get("youtube_name", ""),
                    account_info.get("youtube_handle", ""),
                    account_id,
                    self.user_id,
                ),
            )
            conn.execute(
                """
                update public.connected_accounts
                set is_active = false, updated_at = now()
                where user_id = %s and provider = 'youtube_music' and id <> %s
                """,
                (self.user_id, account_id),
            )
            conn.commit()
        account = self._row_to_account({**row, **account_info, "authuser": authuser, "is_active": True})
        account.update(account_info)
        return account

    def discover_saved_account_profiles(self, account_id: str) -> list[dict]:
        row = self._account_payload_row(account_id)
        headers = json.loads(self.crypto.decrypt_text(row["auth_payload_encrypted"]))
        cookie_raw = headers.get("cookie", "")
        return self.discover_cookie_accounts(cookie_raw)

    def delete_account(self, account_id: str) -> None:
        self._require_user()
        with self.database.connect() as conn:
            result = conn.execute(
                """
                delete from public.connected_accounts
                where id = %s and user_id = %s and provider = 'youtube_music'
                returning id
                """,
                (account_id, self.user_id),
            ).fetchone()
            if not result:
                raise ValueError("Akun tersimpan tidak ditemukan.")
            conn.commit()

    def disconnect(self) -> None:
        active = self.active_account()
        if active:
            self.delete_account(active["id"])

    def _client(self) -> YTMusic:
        active = self.active_account()
        if not active:
            raise AccountNotConnectedError("Hubungkan akun YouTube Music terlebih dahulu.")
        row = self._account_payload_row(active["id"])
        auth_payload = self.crypto.decrypt_text(row["auth_payload_encrypted"])
        if row.get("auth_type") == "oauth":
            if not self.oauth_client_id or not self.oauth_client_secret:
                raise AccountNotConnectedError(
                    "Akun OAuth ditemukan, tetapi YTMUSIC_OAUTH_CLIENT_ID dan "
                    "YTMUSIC_OAUTH_CLIENT_SECRET belum diatur."
                )
            return YTMusic(auth_payload, oauth_credentials=self._oauth_credentials())
        return YTMusic(auth_payload)

    def _insert_account(
        self,
        auth_payload: str,
        account_name: str,
        auth_type: str,
        authuser: str,
        account_info: dict,
    ) -> str:
        encrypted = self.crypto.encrypt_text(auth_payload)
        account_id = str(uuid.uuid4())
        with self.database.connect() as conn:
            conn.execute(
                """
                update public.connected_accounts
                set is_active = false, updated_at = now()
                where user_id = %s and provider = 'youtube_music'
                """,
                (self.user_id,),
            )
            conn.execute(
                """
                insert into public.connected_accounts (
                  id, user_id, provider, auth_type, account_label, youtube_name,
                  youtube_handle, authuser, auth_payload_encrypted, is_active, last_used_at
                )
                values (%s, %s, 'youtube_music', %s, %s, %s, %s, %s, %s, true, now())
                """,
                (
                    account_id,
                    self.user_id,
                    auth_type,
                    account_name,
                    account_info.get("youtube_name", ""),
                    account_info.get("youtube_handle", ""),
                    authuser,
                    encrypted,
                ),
            )
            conn.commit()
        return account_id

    def _account_payload_row(self, account_id: str):
        self._require_user()
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, account_label, auth_type, youtube_name, youtube_handle,
                       authuser, auth_payload_encrypted, is_active, created_at
                from public.connected_accounts
                where id = %s and user_id = %s and provider = 'youtube_music'
                """,
                (account_id, self.user_id),
            ).fetchone()
        if not row:
            raise ValueError("Akun tersimpan tidak ditemukan.")
        return row

    def _require_user(self) -> None:
        if not self.user_id:
            raise AccountNotConnectedError("Login ke aplikasi terlebih dahulu.")

    @staticmethod
    def _row_to_account(row) -> dict | None:
        if not row:
            return None
        created_at = row.get("created_at")
        return {
            "id": str(row["id"]),
            "name": row.get("account_label") or "Akun YouTube Music",
            "kind": "oauth" if row.get("auth_type") == "oauth" else "browser",
            "authuser": row.get("authuser") or "0",
            "youtube_name": row.get("youtube_name") or "",
            "youtube_handle": row.get("youtube_handle") or "",
            "active": bool(row.get("is_active")),
            "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at),
        }
