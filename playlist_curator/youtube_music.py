import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.parse import urlencode

import ytmusicapi
from ytmusicapi import OAuthCredentials, YTMusic
from ytmusicapi.auth.oauth import RefreshingToken

from . import managed_login
from .models import PlaylistSource, Track


class AccountNotConnectedError(RuntimeError):
    pass


class OAuthPendingError(RuntimeError):
    pass


class YouTubeMusicService:
    LIKED_SOURCE_ID = "__liked__"
    AUTO_BROWSER_ID = "auto"
    VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
    LOCAL_BROWSER_LOADERS = {
        "chrome": "Google Chrome",
        "edge": "Microsoft Edge",
        "brave": "Brave",
        "firefox": "Mozilla Firefox",
        "opera": "Opera",
    }

    def __init__(
        self,
        account_dir: Path,
        oauth_client_id: str = "",
        oauth_client_secret: str = "",
        action_delay_seconds: float = 1.5,
        sleeper=time.sleep,
    ):
        self.account_dir = account_dir
        self.oauth_client_id = oauth_client_id
        self.oauth_client_secret = oauth_client_secret
        self.action_delay_seconds = action_delay_seconds
        self.sleeper = sleeper

    @property
    def browser_file(self) -> Path:
        return self.account_dir / "browser.json"

    @property
    def oauth_file(self) -> Path:
        return self.account_dir / "oauth.json"

    @property
    def profiles_dir(self) -> Path:
        return self.account_dir / "profiles"

    @property
    def registry_file(self) -> Path:
        return self.account_dir / "accounts.json"

    @property
    def pending_dir(self) -> Path:
        return self.account_dir / "pending"

    def credential_type(self) -> str | None:
        active = self.active_account()
        if active:
            return active["name"]
        if self.oauth_file.exists():
            return "oauth.json"
        return None

    def list_accounts(self) -> list[dict]:
        registry = self._read_registry()
        active_id = registry.get("active_id")
        return [
            {**account, "active": account["id"] == active_id}
            for account in registry.get("accounts", [])
        ]

    def active_account(self) -> dict | None:
        return next((account for account in self.list_accounts() if account["active"]), None)

    def oauth_configured(self) -> bool:
        return bool(self.oauth_client_id and self.oauth_client_secret)

    def supported_local_browsers(self) -> list[dict]:
        browsers = [
            {"id": browser_id, "name": browser_name}
            for browser_id, browser_name in self.LOCAL_BROWSER_LOADERS.items()
        ]
        return [
            {
                "id": self.AUTO_BROWSER_ID,
                "name": "Cari otomatis semua browser",
                "recommended": True,
            },
            *browsers,
        ]

    def begin_oauth(self) -> dict:
        credentials = self._oauth_credentials()
        code = credentials.get_code()
        verification_url = code["verification_url"]
        authorization_url = f"{verification_url}?{urlencode({'user_code': code['user_code']})}"
        return {
            "device_code": code["device_code"],
            "user_code": code["user_code"],
            "authorization_url": authorization_url,
            "interval": code.get("interval", 5),
        }

    def finish_oauth(self, device_code: str) -> None:
        credentials = self._oauth_credentials()
        raw_token = credentials.token_from_code(device_code)
        error = raw_token.get("error")
        if error in {"authorization_pending", "slow_down"}:
            raise OAuthPendingError("Izin Google belum selesai. Selesaikan login lalu coba lagi.")
        if error == "access_denied":
            raise ValueError("Akses ditolak. Mulai ulang login jika ingin menghubungkan akun.")
        if error:
            raise ValueError(f"Login OAuth gagal: {error}.")

        pending_file = self.account_dir / "oauth.pending.json"
        try:
            token = RefreshingToken(credentials=credentials, **raw_token)
            token.update(token.as_dict())
            token.store_token(str(pending_file))
            YTMusic(str(pending_file), oauth_credentials=credentials).get_library_playlists(limit=1)
            pending_file.replace(self.oauth_file)
        finally:
            if pending_file.exists():
                pending_file.unlink()

    def discover_cookie_accounts(self, cookie_raw: str) -> list[dict]:
        cookie_raw = self._normalize_cookie(cookie_raw)
        candidates = []
        misses_after_match = 0
        seen = set()
        for slot in range(10):
            try:
                client = YTMusic(self._browser_auth_json(cookie_raw, str(slot)))
                info = self._account_info(client)
                key = (info["youtube_name"], info["youtube_handle"])
                if key not in seen:
                    candidates.append({"authuser": str(slot), **info})
                    seen.add(key)
                misses_after_match = 0
            except Exception:
                if candidates:
                    misses_after_match += 1
                    if misses_after_match >= 2:
                        break
        if not candidates:
            raise ValueError(
                "Tidak ada profil YouTube Music yang bisa dibaca dari cookie ini. "
                "Pastikan cookie berasal dari sesi yang sudah login."
            )
        return candidates

    def start_cookie_connection(self, cookie_raw: str, account_name: str) -> tuple[str, list[dict]]:
        account_name = account_name.strip()
        cookie_raw = self._normalize_cookie(cookie_raw)
        candidates = self.discover_cookie_accounts(cookie_raw)
        if not account_name:
            account_name = self._suggest_account_name(candidates)
        pending_id = uuid.uuid4().hex
        self.pending_dir.mkdir(parents=True, exist_ok=True)
        self._pending_file(pending_id).write_text(
            json.dumps({"cookie": cookie_raw, "account_name": account_name}, ensure_ascii=True),
            encoding="utf-8",
        )
        return pending_id, candidates

    def start_local_browser_cookie_connection(
        self, browser_name: str, account_name: str
    ) -> tuple[str, list[dict]]:
        cookie_raw = self._cookie_from_local_browser(browser_name)
        return self.start_cookie_connection(cookie_raw, account_name)

    def start_managed_browser_login(
        self, account_name: str = "", preferred_browser: str = ""
    ) -> dict:
        return managed_login.start_login(self.account_dir, account_name, preferred_browser)

    def poll_managed_browser_login(self, login_id: str) -> tuple[str, list[dict]] | None:
        result = managed_login.poll_cookie(login_id)
        if result is None:
            return None
        cookie_raw, account_name = result
        pending_id, candidates = self.start_cookie_connection(cookie_raw, account_name)
        managed_login.cancel_login(login_id)
        return pending_id, candidates

    def open_managed_browser_login(self, login_id: str) -> None:
        managed_login.open_login_window(login_id)

    def cancel_managed_browser_login(self, login_id: str | None) -> None:
        managed_login.cancel_login(login_id)

    def discard_pending_cookie(self, pending_id: str | None) -> None:
        if not pending_id:
            return
        pending_file = self._pending_file(pending_id)
        if pending_file.exists():
            pending_file.unlink()

    def finish_cookie_connection(self, pending_id: str, authuser: str) -> str:
        pending_file = self._pending_file(pending_id)
        if not pending_file.exists():
            raise ValueError("Sesi pemilihan akun sudah tidak tersedia. Tempel cookie kembali.")
        payload = json.loads(pending_file.read_text(encoding="utf-8"))
        try:
            return self.setup_cookie(payload["cookie"], payload["account_name"], authuser)
        finally:
            if pending_file.exists():
                pending_file.unlink()

    def setup_cookie(self, cookie_raw: str, account_name: str, authuser: str = "0") -> str:
        account_name = account_name.strip()
        if not account_name:
            account_name = "Akun YouTube Music"
        authuser = self._validate_authuser(authuser)
        cookie_raw = self._normalize_cookie(cookie_raw)
        return self.setup_browser(self._headers_raw(cookie_raw, authuser), account_name, authuser)

    def setup_browser(
        self, headers_raw: str, account_name: str = "Akun YouTube Music", authuser: str = "0"
    ) -> str:
        if "cookie" not in headers_raw.lower() or len(headers_raw.strip()) < 80:
            raise ValueError("Cookie tampak belum lengkap. Tempel cookie sesi YouTube Music kembali.")

        pending_file = self.account_dir / "browser.pending.json"
        try:
            ytmusicapi.setup(filepath=str(pending_file), headers_raw=headers_raw)
            test_client = YTMusic(str(pending_file))
            account_info = self._account_info(test_client)
            test_client.get_library_playlists(limit=1)
            account_id = uuid.uuid4().hex
            self.profiles_dir.mkdir(parents=True, exist_ok=True)
            pending_file.replace(self._profile_file(account_id))
            registry = self._read_registry()
            registry["accounts"].append(
                {
                    "id": account_id,
                    "name": account_name.strip() or "Akun YouTube Music",
                    "kind": "browser",
                    "authuser": authuser,
                    **account_info,
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )
            registry["active_id"] = account_id
            self._write_registry(registry)
            return account_id
        finally:
            if pending_file.exists():
                pending_file.unlink()

    def activate_account(self, account_id: str) -> None:
        registry = self._read_registry()
        self._require_account(registry, account_id)
        registry["active_id"] = account_id
        self._write_registry(registry)

    def rename_account(self, account_id: str, account_name: str) -> None:
        account_name = account_name.strip()
        if not account_name:
            raise ValueError("Nama akun tidak boleh kosong.")
        registry = self._read_registry()
        account = self._require_account(registry, account_id)
        account["name"] = account_name
        self._write_registry(registry)

    def update_authuser(self, account_id: str, authuser: str) -> dict:
        authuser = self._validate_authuser(authuser)
        registry = self._read_registry()
        account = self._require_account(registry, account_id)
        source_file = self._profile_file(account_id)
        if not source_file.exists():
            raise ValueError("File sesi akun tidak ditemukan.")
        headers = json.loads(source_file.read_text(encoding="utf-8"))
        headers["x-goog-authuser"] = authuser
        pending_file = self.account_dir / "browser.pending.json"
        try:
            pending_file.write_text(
                json.dumps(headers, ensure_ascii=True, indent=2), encoding="utf-8"
            )
            test_client = YTMusic(str(pending_file))
            account_info = self._account_info(test_client)
            test_client.get_library_playlists(limit=1)
            pending_file.replace(source_file)
            account["authuser"] = authuser
            account.update(account_info)
            registry["active_id"] = account_id
            self._write_registry(registry)
            return account
        finally:
            if pending_file.exists():
                pending_file.unlink()

    def discover_saved_account_profiles(self, account_id: str) -> list[dict]:
        registry = self._read_registry()
        self._require_account(registry, account_id)
        profile_file = self._profile_file(account_id)
        if not profile_file.exists():
            raise ValueError("File sesi akun tidak ditemukan.")
        headers = json.loads(profile_file.read_text(encoding="utf-8"))
        cookie_raw = headers.get("cookie", "")
        return self.discover_cookie_accounts(cookie_raw)

    def delete_account(self, account_id: str) -> None:
        registry = self._read_registry()
        self._require_account(registry, account_id)
        profile_file = self._profile_file(account_id)
        if profile_file.exists():
            profile_file.unlink()
        registry["accounts"] = [
            account for account in registry["accounts"] if account["id"] != account_id
        ]
        if registry.get("active_id") == account_id:
            registry["active_id"] = None
        self._write_registry(registry)

    def disconnect(self) -> None:
        active = self.active_account()
        if active:
            self.delete_account(active["id"])
        elif self.oauth_file.exists():
            self.oauth_file.unlink()

    def verify_connection(self) -> str:
        client = self._client()
        client.get_library_playlists(limit=1)
        return self.credential_type() or ""

    def list_sources(self) -> list[PlaylistSource]:
        playlists = self._client().get_library_playlists(limit=None)
        sources = [PlaylistSource(self.LIKED_SOURCE_ID, "Liked Songs / Liked Videos")]
        sources.extend(
            PlaylistSource(item["playlistId"], item.get("title", "Tanpa judul"), item.get("count"))
            for item in playlists
            if item.get("playlistId")
        )
        return sources

    def manage_playlists(self) -> list[PlaylistSource]:
        playlists = self._client().get_library_playlists(limit=None)
        return [
            PlaylistSource(
                item["playlistId"],
                item.get("title", "Tanpa judul"),
                self._coerce_count(item.get("count")),
            )
            for item in playlists
            if item.get("playlistId")
        ]

    def create_manual_playlist(
        self, title: str, description: str = "", privacy_status: str = "PRIVATE"
    ) -> str:
        title = title.strip()
        description = description.strip()
        privacy_status = privacy_status.strip().upper() or "PRIVATE"
        if not title:
            raise ValueError("Nama playlist wajib diisi.")
        if len(title) > 150:
            raise ValueError("Nama playlist maksimal 150 karakter.")
        if privacy_status not in {"PRIVATE", "PUBLIC", "UNLISTED"}:
            raise ValueError("Privasi playlist tidak valid.")

        playlist_id = self._client().create_playlist(title, description, privacy_status)
        self._pause()
        return str(playlist_id)

    def delete_manual_playlist(self, playlist_id: str) -> str:
        playlist = self._find_manage_playlist(playlist_id)
        self._client().delete_playlist(playlist.playlist_id)
        self._pause()
        return playlist.title

    def add_songs_to_playlist(self, playlist_id: str, song_refs: str) -> dict:
        playlist = self._find_manage_playlist(playlist_id)
        video_ids = self._extract_video_ids(song_refs)
        if not video_ids:
            raise ValueError("Tempel minimal satu link lagu atau video ID YouTube.")

        client = self._client()
        existing_ids = self._existing_video_ids(client, playlist.playlist_id)
        fresh_ids = [video_id for video_id in video_ids if video_id not in existing_ids]
        added = 0
        for batch in self._chunks(fresh_ids, 50):
            client.add_playlist_items(playlist.playlist_id, batch, duplicates=False)
            added += len(batch)
            self._pause()

        return {
            "playlist": playlist.title,
            "selected": len(video_ids),
            "added": added,
            "skipped": len(video_ids) - len(fresh_ids),
        }

    def read_tracks(self, source_id: str) -> tuple[str, list[Track]]:
        client = self._client()
        if source_id == self.LIKED_SOURCE_ID:
            playlist = client.get_liked_songs(limit=None)
            source_title = "Liked Songs / Liked Videos"
        else:
            playlist = client.get_playlist(source_id, limit=None)
            source_title = playlist.get("title", "Playlist YouTube Music")

        tracks = [self._parse_track(raw) for raw in playlist.get("tracks", [])]
        return source_title, [track for track in tracks if track is not None]

    def publish(self, named_groups: dict[str, list[Track]]) -> list[dict]:
        client = self._client()
        existing = {
            playlist.get("title", "").strip().casefold(): playlist["playlistId"]
            for playlist in client.get_library_playlists(limit=None)
            if playlist.get("title") and playlist.get("playlistId")
        }
        results = []

        for playlist_name, tracks in named_groups.items():
            key = playlist_name.strip().casefold()
            playlist_id = existing.get(key)
            created = playlist_id is None
            if created:
                playlist_id = client.create_playlist(
                    playlist_name,
                    "Disusun dengan Playlist Curator berdasarkan hasil review pengguna.",
                    privacy_status="PRIVATE",
                )
                existing[key] = playlist_id
                self._pause()

            existing_ids = self._existing_video_ids(client, playlist_id) if not created else set()
            video_ids = [
                track.video_id
                for track in tracks
                if track.video_id and track.video_id not in existing_ids
            ]
            added = 0
            for batch in self._chunks(video_ids, 50):
                client.add_playlist_items(playlist_id, batch, duplicates=False)
                added += len(batch)
                self._pause()

            results.append(
                {
                    "name": playlist_name,
                    "playlist_id": playlist_id,
                    "created": created,
                    "selected": len(tracks),
                    "added": added,
                }
            )
        return results

    def _client(self) -> YTMusic:
        active = self.active_account()
        if active:
            return YTMusic(str(self._profile_file(active["id"])))
        if self.oauth_file.exists():
            if not self.oauth_client_id or not self.oauth_client_secret:
                raise AccountNotConnectedError(
                    "oauth.json ditemukan, tetapi YTMUSIC_OAUTH_CLIENT_ID dan "
                    "YTMUSIC_OAUTH_CLIENT_SECRET belum diatur."
                )
            credentials = OAuthCredentials(
                client_id=self.oauth_client_id, client_secret=self.oauth_client_secret
            )
            return YTMusic(str(self.oauth_file), oauth_credentials=credentials)
        raise AccountNotConnectedError("Hubungkan akun YouTube Music terlebih dahulu.")

    def _oauth_credentials(self) -> OAuthCredentials:
        if not self.oauth_configured():
            raise AccountNotConnectedError(
                "Login Google belum dikonfigurasi oleh pemilik aplikasi. "
                "Isi OAuth Client ID dan Client Secret terlebih dahulu."
            )
        return OAuthCredentials(
            client_id=self.oauth_client_id, client_secret=self.oauth_client_secret
        )

    def _read_registry(self) -> dict:
        if self.registry_file.exists():
            registry = json.loads(self.registry_file.read_text(encoding="utf-8"))
        else:
            registry = {"active_id": None, "accounts": []}
        if self.browser_file.exists():
            self.profiles_dir.mkdir(parents=True, exist_ok=True)
            legacy_id = uuid.uuid4().hex
            self.browser_file.replace(self._profile_file(legacy_id))
            registry["accounts"].append(
                {
                    "id": legacy_id,
                    "name": "Akun tersimpan sebelumnya",
                    "kind": "browser",
                    "authuser": "0",
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )
            registry["active_id"] = legacy_id
            self._write_registry(registry)
        return registry

    def _write_registry(self, registry: dict) -> None:
        self.registry_file.write_text(
            json.dumps(registry, ensure_ascii=True, indent=2), encoding="utf-8"
        )

    def _profile_file(self, account_id: str) -> Path:
        if not account_id.isalnum():
            raise ValueError("ID akun tidak valid.")
        return self.profiles_dir / f"{account_id}.json"

    def _pending_file(self, pending_id: str) -> Path:
        if not pending_id.isalnum():
            raise ValueError("ID koneksi tidak valid.")
        return self.pending_dir / f"{pending_id}.json"

    def _cookie_from_local_browser(self, browser_name: str) -> str:
        browser_name = browser_name.strip().lower() or self.AUTO_BROWSER_ID
        if browser_name in {self.AUTO_BROWSER_ID, "all", "semua"}:
            return self._cookie_from_all_local_browsers()
        if browser_name not in self.LOCAL_BROWSER_LOADERS:
            raise ValueError("Browser tidak didukung untuk ambil cookie otomatis.")

        try:
            import browser_cookie3
        except ImportError as exc:
            raise ValueError(
                "Fitur ambil cookie otomatis belum siap. Jalankan pip install -r "
                "requirements.txt lalu coba lagi."
            ) from exc

        loader = getattr(browser_cookie3, browser_name)
        cookie_raw, load_errors = self._read_youtube_cookie_header(loader)
        if "__Secure-3PAPISID=" not in cookie_raw:
            browser_label = self.LOCAL_BROWSER_LOADERS[browser_name]
            message = (
                f"Tidak menemukan cookie login YouTube Music dari {browser_label}. "
                "Pastikan YouTube Music sudah login di browser itu, lalu coba lagi."
            )
            if load_errors:
                message += (
                    " Kalau browser sedang terbuka dan cookie terkunci, tutup browser "
                    "sebentar lalu ulangi."
                )
            raise ValueError(message)
        return cookie_raw

    def _cookie_from_all_local_browsers(self) -> str:
        try:
            import browser_cookie3
        except ImportError as exc:
            raise ValueError(
                "Fitur ambil cookie otomatis belum siap. Jalankan pip install -r "
                "requirements.txt lalu coba lagi."
            ) from exc

        attempted = []
        for browser_name, browser_label in self.LOCAL_BROWSER_LOADERS.items():
            loader = getattr(browser_cookie3, browser_name, None)
            if loader is None:
                continue
            try:
                cookie_raw, load_errors = self._read_youtube_cookie_header(loader)
                if "__Secure-3PAPISID=" in cookie_raw:
                    return cookie_raw
                attempted.append(f"{browser_label}: belum ada sesi YouTube Music")
                if load_errors:
                    attempted[-1] += " atau cookie terkunci"
            except Exception as exc:
                attempted.append(f"{browser_label}: {exc}")

        detail = "; ".join(attempted[:4]) if attempted else "tidak ada browser yang terbaca"
        raise ValueError(
            "Tidak menemukan cookie login YouTube Music dari browser lokal mana pun. "
            "Buka music.youtube.com, login seperti biasa, lalu klik deteksi lagi. "
            f"Ringkasan cek: {detail}."
        )

    def _read_youtube_cookie_header(self, loader) -> tuple[str, list[str]]:
        cookies = {}
        load_errors = []
        for domain in ("music.youtube.com", "youtube.com"):
            try:
                for cookie in loader(domain_name=domain):
                    if self._is_youtube_cookie(cookie):
                        cookies[cookie.name] = cookie.value
            except Exception as exc:
                load_errors.append(str(exc))

        cookie_raw = "; ".join(f"{name}={value}" for name, value in cookies.items())
        return cookie_raw, load_errors

    @staticmethod
    def _suggest_account_name(candidates: list[dict]) -> str:
        first = candidates[0] if candidates else {}
        return (
            first.get("youtube_name")
            or first.get("youtube_handle")
            or "Akun YouTube Music"
        )

    @staticmethod
    def _require_account(registry: dict, account_id: str) -> dict:
        account = next(
            (item for item in registry.get("accounts", []) if item["id"] == account_id),
            None,
        )
        if account is None:
            raise ValueError("Akun tersimpan tidak ditemukan.")
        return account

    @staticmethod
    def _is_youtube_cookie(cookie) -> bool:
        domain = (getattr(cookie, "domain", "") or "").lstrip(".").lower()
        return domain == "youtube.com" or domain.endswith(".youtube.com")

    @staticmethod
    def _validate_authuser(authuser: str) -> str:
        candidate = str(authuser).strip()
        if not candidate.isdigit() or not 0 <= int(candidate) <= 9:
            raise ValueError("Posisi akun Google harus antara 1 sampai 10.")
        return candidate

    @staticmethod
    def _normalize_cookie(cookie_raw: str) -> str:
        cookie_raw = cookie_raw.strip()
        if cookie_raw.lower().startswith("cookie:"):
            cookie_raw = cookie_raw.split(":", 1)[1].strip()
        if "__Secure-3PAPISID=" not in cookie_raw:
            raise ValueError(
                "Cookie belum lengkap. Pastikan cookie YouTube Music memuat __Secure-3PAPISID."
            )
        return cookie_raw

    @staticmethod
    def _headers_raw(cookie_raw: str, authuser: str) -> str:
        return "\n".join(
            [
                "authorization: SAPISIDHASH local_setup",
                f"cookie: {cookie_raw}",
                f"x-goog-authuser: {authuser}",
                "origin: https://music.youtube.com",
                "x-origin: https://music.youtube.com",
            ]
        )

    @classmethod
    def _browser_auth_json(cls, cookie_raw: str, authuser: str) -> str:
        return ytmusicapi.setup(headers_raw=cls._headers_raw(cookie_raw, authuser))

    @staticmethod
    def _account_info(client: YTMusic) -> dict:
        info = client.get_account_info()
        return {
            "youtube_name": info.get("accountName", ""),
            "youtube_handle": info.get("channelHandle", ""),
        }

    @staticmethod
    def _parse_track(raw: dict) -> Track | None:
        video_id = raw.get("videoId")
        if not video_id:
            return None
        artists = raw.get("artists") or []
        artist = ", ".join(item.get("name", "") for item in artists if item.get("name"))
        album_data = raw.get("album") or {}
        album = album_data.get("name", "") if isinstance(album_data, dict) else ""
        return Track(video_id, raw.get("title", "Tanpa judul"), artist or "Artis tidak diketahui", album)

    @staticmethod
    def _existing_video_ids(client: YTMusic, playlist_id: str) -> set[str]:
        playlist = client.get_playlist(playlist_id, limit=None)
        return {
            item["videoId"]
            for item in playlist.get("tracks", [])
            if item.get("videoId")
        }

    def _find_manage_playlist(self, playlist_id: str) -> PlaylistSource:
        playlist_id = playlist_id.strip()
        playlist = next(
            (item for item in self.manage_playlists() if item.playlist_id == playlist_id),
            None,
        )
        if playlist is None:
            raise ValueError("Playlist tidak ditemukan di akun aktif.")
        return playlist

    @classmethod
    def _extract_video_ids(cls, raw: str) -> list[str]:
        found = []
        seen = set()
        for token in re.split(r"[\s,]+", raw.strip()):
            if not token:
                continue
            video_id = cls._video_id_from_ref(token)
            if not video_id:
                raise ValueError(f"Link atau video ID tidak valid: {token}")
            if video_id not in seen:
                found.append(video_id)
                seen.add(video_id)
        return found

    @classmethod
    def _video_id_from_ref(cls, ref: str) -> str | None:
        ref = ref.strip()
        if cls.VIDEO_ID_RE.fullmatch(ref):
            return ref

        parsed = urlparse(ref)
        if not parsed.netloc:
            return None

        query_id = parse_qs(parsed.query).get("v", [""])[0]
        if cls.VIDEO_ID_RE.fullmatch(query_id):
            return query_id

        host = parsed.netloc.lower().removeprefix("www.")
        path_parts = [part for part in parsed.path.split("/") if part]
        if host == "youtu.be" and path_parts and cls.VIDEO_ID_RE.fullmatch(path_parts[0]):
            return path_parts[0]
        if path_parts and path_parts[0] in {"shorts", "embed"}:
            candidate = path_parts[1] if len(path_parts) > 1 else ""
            if cls.VIDEO_ID_RE.fullmatch(candidate):
                return candidate
        return None

    @staticmethod
    def _coerce_count(value) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _chunks(items: list[str], size: int):
        for start in range(0, len(items), size):
            yield items[start : start + size]

    def _pause(self) -> None:
        if self.action_delay_seconds > 0:
            self.sleeper(self.action_delay_seconds)
