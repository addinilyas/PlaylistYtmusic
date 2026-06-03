from datetime import UTC, datetime, timedelta

from playlist_curator import create_app
from playlist_curator.models import PlaylistSource, Track


class FakeMusicService:
    def __init__(self):
        self.published = None
        self.created_manual = []
        self.added_songs = []
        self.deleted_manual = []

    def credential_type(self):
        return "browser.json"

    def oauth_configured(self):
        return True

    def supported_local_browsers(self):
        return [
            {"id": "auto", "name": "Cari otomatis semua browser", "recommended": True},
            {"id": "chrome", "name": "Google Chrome"},
        ]

    def list_accounts(self):
        return []

    def active_account(self):
        return {"id": "active", "name": "Akun Tes", "active": True}

    def list_sources(self):
        return [PlaylistSource("__liked__", "Liked Songs / Liked Videos", 2)]

    def manage_playlists(self):
        return [
            PlaylistSource("managed-one", "Santai", 12),
            PlaylistSource("managed-two", "Kerja Malam", None),
        ]

    def read_tracks(self, source_id):
        return (
            "Liked Songs / Liked Videos",
            [
                Track("one", "Judul Satu", "Artis Satu"),
                Track("two", "Judul Dua", "Artis Dua"),
            ],
        )

    def publish(self, named_groups):
        self.published = named_groups
        return [
            {
                "name": name,
                "created": True,
                "selected": len(tracks),
                "added": len(tracks),
            }
            for name, tracks in named_groups.items()
        ]

    def create_manual_playlist(self, title, description="", privacy_status="PRIVATE"):
        self.created_manual.append((title, description, privacy_status))
        return "created-playlist-id"

    def add_songs_to_playlist(self, playlist_id, song_refs):
        self.added_songs.append((playlist_id, song_refs))
        return {"playlist": "Santai", "selected": 2, "added": 2, "skipped": 0}

    def delete_manual_playlist(self, playlist_id):
        self.deleted_manual.append(playlist_id)
        return "Santai"


class FakeOAuthService(FakeMusicService):
    def __init__(self):
        super().__init__()
        self.completed_code = None

    def credential_type(self):
        return None

    def begin_oauth(self):
        return {
            "device_code": "device-code",
            "user_code": "TEST-CODE",
            "authorization_url": "https://google.example/device?user_code=TEST-CODE",
        }

    def finish_oauth(self, device_code):
        self.completed_code = device_code


class FakeCookieService(FakeMusicService):
    def __init__(self):
        super().__init__()
        self.finished_slot = None
        self.discarded = []
        self.auto_browser = None
        self.cancelled_login = None
        self.finished_cookie = None

    def credential_type(self):
        return None

    def discard_pending_cookie(self, pending_id):
        self.discarded.append(pending_id)

    def start_cookie_connection(self, cookie_raw, account_name):
        return "pending-id", [
            {"authuser": "0", "youtube_name": "Channel Lama", "youtube_handle": "@lama"},
            {"authuser": "1", "youtube_name": "Ngah Ngoh Team", "youtube_handle": "@ngahngohteam"},
        ]

    def start_local_browser_cookie_connection(self, browser_name, account_name):
        self.auto_browser = browser_name
        return self.start_cookie_connection("__Secure-3PAPISID=from-browser", account_name)

    def finish_cookie_connection(self, pending_id, authuser):
        assert pending_id == "pending-id"
        self.finished_slot = authuser
        self.finished_cookie = (pending_id, authuser)

    def cancel_managed_browser_login(self, login_id):
        self.cancelled_login = login_id


class FakeManagedLoginService(FakeCookieService):
    def __init__(self):
        super().__init__()
        self.started_account_name = None
        self.started_browser = None
        self.opened_login = None

    def start_managed_browser_login(self, account_name, preferred_browser=""):
        self.started_account_name = account_name
        self.started_browser = preferred_browser
        return {"login_id": "managed-id", "channel": "chrome"}

    def open_managed_browser_login(self, login_id):
        self.opened_login = login_id

    def poll_managed_browser_login(self, login_id):
        assert login_id == "managed-id"
        return self.start_cookie_connection("__Secure-3PAPISID=from-managed", "")


class FakeSingleManagedLoginService(FakeManagedLoginService):
    def start_cookie_connection(self, cookie_raw, account_name):
        return "pending-id", [
            {"authuser": "0", "youtube_name": "Channel Tunggal", "youtube_handle": "@tunggal"},
        ]


class FakeManagedNoOAuthService(FakeManagedLoginService):
    def oauth_configured(self):
        return False


def make_app(tmp_path, service=None, **overrides):
    config = {
        "TESTING": True,
        "CSRF_ENABLED": False,
        "ACCOUNT_DIR": tmp_path / "account",
        "DRAFT_DIR": tmp_path / "drafts",
        "AUTH_DIR": tmp_path / "auth",
        "GEMINI_API_KEY": "",
        "AUTH_REQUIRED": False,
        "DATABASE_URL": "",
        "APP_ENCRYPTION_KEY": "",
    }
    if service:
        config["MUSIC_SERVICE"] = service
    config.update(overrides)
    return create_app(config)


def test_auth_requires_login_registers_with_username_password(tmp_path):
    app = make_app(tmp_path, AUTH_REQUIRED=True)
    client = app.test_client()

    home = client.get("/")
    assert home.status_code == 200
    assert b"Coba Demo" in home.data
    assert b"Register" in home.data
    assert b"Login" in home.data

    demo_sources = client.get("/sources?demo=1")
    assert demo_sources.status_code == 200
    assert b"Pilih playlist yang ingin dirapikan" in demo_sources.data

    protected = client.get("/connect")
    assert protected.status_code == 302
    assert "/login" in protected.headers["Location"]
    login_page = client.get(protected.headers["Location"])
    assert b"Silakan login dulu" in login_page.data

    rejected = client.post(
        "/register",
        data={
            "username": "or",
            "password": "password123",
            "password_confirm": "password123",
        },
        follow_redirects=True,
    )
    assert b"Username harus 3-32 karakter" in rejected.data

    requested = client.post(
        "/register",
        data={
            "username": "orang",
            "password": "password123",
            "password_confirm": "password123",
        },
        follow_redirects=True,
    )
    assert requested.status_code == 200
    with client.session_transaction() as sess:
        assert sess["username"] == "orang"

    client.post("/logout")
    logged_in = client.post(
        "/login",
        data={"username": "orang", "password": "password123"},
        follow_redirects=True,
    )
    assert logged_in.status_code == 200
    assert b"Login berhasil" in logged_in.data

    connect = client.get("/connect")
    assert connect.status_code == 200
    assert b"Hubungkan YouTube Music" in connect.data


def test_auth_session_expires_after_idle_timeout(tmp_path):
    app = make_app(tmp_path, AUTH_REQUIRED=True, SESSION_IDLE_TIMEOUT_SECONDS=7200)
    client = app.test_client()
    user = app.extensions["auth_store"]().create_user("tidur", "password123", "password123")

    with client.session_transaction() as sess:
        sess["user_id"] = user["id"]
        sess["username"] = user["username"]
        sess["last_seen_at"] = (datetime.now(UTC) - timedelta(hours=3)).isoformat()

    expired = client.get("/connect", follow_redirects=True)
    assert expired.status_code == 200
    assert b"tidak aktif lebih dari 2 jam" in expired.data
    assert b"Masuk ke akun" in expired.data


def test_demo_uses_recommended_names_when_custom_names_are_blank(tmp_path):
    client = make_app(tmp_path).test_client()

    analyzed = client.post(
        "/analyze", data={"source_id": "__demo_random__", "demo": "1"}, follow_redirects=True
    )
    assert analyzed.status_code == 200
    assert b"Konfirmasi playlist tujuan" in analyzed.data
    assert b"Nama playlist (opsional untuk diubah)" in analyzed.data
    assert b"Nama rekomendasi sudah dipilih" in analyzed.data
    assert b'value="Indie Pop"' in analyzed.data
    assert b'required' not in analyzed.data.split(b'name="playlist_name_', 1)[1].split(b">", 1)[0]
    assert b"Mode demo" in analyzed.data

    draft_path = next((tmp_path / "drafts").glob("*.json"))
    draft_id = draft_path.stem
    published = client.post(
        f"/publish/{draft_id}",
        data={
            "demo": "1",
            "confirmed": "yes",
            "playlist_name_Indie Pop": "",
        },
    )

    assert published.status_code == 200
    assert b"Simulasi berhasil" in published.data
    assert b"Indie Pop" in published.data
    assert b"Electronic" in published.data


def test_real_flow_does_not_publish_before_confirmation(tmp_path):
    service = FakeMusicService()
    client = make_app(tmp_path, service).test_client()

    analyzed = client.post(
        "/analyze", data={"source_id": "__liked__", "demo": "0"}, follow_redirects=True
    )
    assert b"Perlu Ditinjau" in analyzed.data
    draft_id = next((tmp_path / "drafts").glob("*.json")).stem

    rejected = client.post(
        f"/publish/{draft_id}",
        data={"demo": "0", "playlist_name_Perlu Ditinjau": "Favoritku"},
        follow_redirects=True,
    )
    assert b"Centang persetujuan" in rejected.data
    assert service.published is None

    accepted = client.post(
        f"/publish/{draft_id}",
        data={
            "demo": "0",
            "confirmed": "yes",
            "playlist_name_Perlu Ditinjau": "Favoritku",
        },
    )
    assert accepted.status_code == 200
    assert b"Favoritku" in accepted.data
    assert list(service.published) == ["Favoritku"]


def test_manage_playlists_page_creates_adds_and_deletes(tmp_path):
    service = FakeMusicService()
    client = make_app(tmp_path, service).test_client()

    page = client.get("/playlists/manage")
    assert page.status_code == 200
    assert b"Kelola playlist" in page.data
    assert b"Santai" in page.data
    assert b"Kerja Malam" in page.data

    created = client.post(
        "/playlists/create",
        data={
            "title": "Fokus Malam",
            "description": "Untuk kerja",
            "privacy_status": "PRIVATE",
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    assert service.created_manual == [("Fokus Malam", "Untuk kerja", "PRIVATE")]
    assert b"Playlist baru berhasil dibuat" in created.data

    added = client.post(
        "/playlists/add-songs",
        data={
            "playlist_id": "managed-one",
            "song_refs": "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
        },
        follow_redirects=True,
    )
    assert added.status_code == 200
    assert service.added_songs == [
        ("managed-one", "https://music.youtube.com/watch?v=dQw4w9WgXcQ")
    ]
    assert b"Berhasil menambahkan 2 lagu" in added.data

    rejected = client.post("/playlists/managed-one/delete", follow_redirects=True)
    assert rejected.status_code == 200
    assert service.deleted_manual == []
    assert b"Centang konfirmasi" in rejected.data

    deleted = client.post(
        "/playlists/managed-one/delete", data={"confirmed": "yes"}, follow_redirects=True
    )
    assert deleted.status_code == 200
    assert service.deleted_manual == ["managed-one"]
    assert b"Playlist Santai berhasil dihapus" in deleted.data


def test_post_is_rejected_without_csrf_token(tmp_path):
    client = make_app(tmp_path, CSRF_ENABLED=True).test_client()
    response = client.post("/analyze", data={"source_id": "__demo_liked__", "demo": "1"})
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_csrf_token_does_not_require_existing_session_cookie(tmp_path):
    app = make_app(tmp_path, CSRF_ENABLED=True, AUTH_REQUIRED=True)
    client = app.test_client()

    page = client.get("/register")
    token = page.text.split('name="_csrf_token" value="', 1)[1].split('"', 1)[0]
    client.delete_cookie("session")

    response = client.post(
        "/register",
        data={
            "_csrf_token": token,
            "username": "stateless",
            "password": "password123",
            "password_confirm": "password123",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Form sudah kedaluwarsa" not in response.data


def test_deployed_register_requires_online_database(tmp_path):
    app = make_app(
        tmp_path,
        CSRF_ENABLED=False,
        AUTH_REQUIRED=True,
        DEPLOYED=True,
        DATABASE_URL="",
    )
    client = app.test_client()

    response = client.post(
        "/register",
        data={
            "username": "onlineuser",
            "password": "password123",
            "password_confirm": "password123",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Database online belum dikonfigurasi" in response.data
    assert b"Read-only file system" not in response.data


def test_security_headers_are_sent(tmp_path):
    client = make_app(tmp_path).test_client()

    response = client.get("/")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_login_rate_limit_blocks_repeated_attempts(tmp_path):
    app = make_app(
        tmp_path,
        AUTH_REQUIRED=True,
        RATE_LIMIT_ENABLED=True,
        RATE_LIMIT_STORAGE_URI="memory://",
    )
    client = app.test_client()

    for _ in range(5):
        response = client.post(
            "/login",
            data={"username": "target", "password": "wrong-password"},
        )
        assert response.status_code == 200

    limited = client.post(
        "/login",
        data={"username": "target", "password": "wrong-password"},
    )

    assert limited.status_code == 429


def test_google_login_flow_is_started_from_website(tmp_path):
    service = FakeOAuthService()
    client = make_app(tmp_path, service).test_client()

    connect = client.get("/connect")
    assert b"Hubungkan akun" in connect.data
    assert b"Login dengan Google" in connect.data
    assert b"Manual dengan cookie" in connect.data
    assert b"Cookie YouTube Music" in connect.data
    assert b"Buka Login YouTube Music" not in connect.data
    assert b"Deteksi otomatis sesi browser" not in connect.data
    assert b"Lanjutkan dengan Google" not in connect.data

    approve = client.post("/connect/oauth/start", follow_redirects=True)
    assert approve.status_code == 200
    assert b"Buka Halaman Login Google" in approve.data
    assert b"TEST-CODE" in approve.data

    complete = client.post("/connect/oauth/finish", follow_redirects=True)
    assert complete.status_code == 200
    assert service.completed_code == "device-code"
    assert b"Pilih playlist yang ingin dirapikan" in complete.data


def test_google_login_falls_back_to_managed_browser_when_oauth_is_empty(tmp_path):
    service = FakeManagedNoOAuthService()
    client = make_app(tmp_path, service).test_client()

    connect = client.get("/connect")
    assert b"Login dengan Google" in connect.data
    assert b"Login dengan Google belum aktif" not in connect.data
    assert b"/connect/managed/start" in connect.data

    waiting = client.post("/connect/managed/start", follow_redirects=True)
    assert waiting.status_code == 200
    assert service.started_browser == "auto"
    assert b"Selesaikan login di jendela baru" in waiting.data


def test_managed_google_login_uses_detected_brave_browser(tmp_path):
    service = FakeManagedNoOAuthService()
    client = make_app(tmp_path, service).test_client()

    waiting = client.post(
        "/connect/managed/start",
        data={"detected_browser": "brave"},
        follow_redirects=True,
    )
    assert waiting.status_code == 200
    assert service.started_browser == "brave"


def test_managed_google_login_detects_brave_from_client_hints(tmp_path):
    service = FakeManagedNoOAuthService()
    client = make_app(tmp_path, service).test_client()

    waiting = client.post(
        "/connect/managed/start",
        headers={"Sec-CH-UA": '"Chromium";v="126", "Brave";v="126"'},
        follow_redirects=True,
    )
    assert waiting.status_code == 200
    assert service.started_browser == "brave"


def test_managed_google_login_is_disabled_on_non_local_host(tmp_path):
    service = FakeManagedNoOAuthService()
    client = make_app(tmp_path, service).test_client()

    connect = client.get("/connect", base_url="https://playlist.example")
    assert b"Login dengan Google belum dikonfigurasi" in connect.data
    assert b"/connect/managed/start" not in connect.data

    blocked = client.post(
        "/connect/managed/start",
        base_url="https://playlist.example",
        follow_redirects=True,
    )
    assert blocked.status_code == 200
    assert service.started_browser is None
    assert b"aktifkan OAuth Google resmi" in blocked.data


def test_managed_login_flow_polls_until_channel_picker_is_ready(tmp_path):
    service = FakeManagedLoginService()
    client = make_app(tmp_path, service).test_client()

    waiting = client.post(
        "/connect/managed/start",
        data={"account_name": "", "detected_browser": "chrome"},
        follow_redirects=True,
    )

    assert waiting.status_code == 200
    assert service.started_account_name == ""
    assert service.started_browser == "chrome"
    assert b"Selesaikan login di jendela baru" in waiting.data
    assert b"Buka Ulang Jendela Login" in waiting.data

    reopened = client.post("/connect/managed/open", follow_redirects=True)
    assert reopened.status_code == 200
    assert service.opened_login == "managed-id"

    status = client.get("/connect/managed/status")
    assert status.status_code == 200
    payload = status.get_json()
    assert payload["ready"] is True
    assert payload["url"] == "/connect/cookie/choose"

    choose = client.get(payload["url"])
    assert choose.status_code == 200
    assert b"Pilih channel yang benar" in choose.data
    assert b"Ngah Ngoh Team" in choose.data


def test_managed_login_with_single_channel_redirects_to_sources(tmp_path):
    service = FakeSingleManagedLoginService()
    client = make_app(tmp_path, service).test_client()

    client.post(
        "/connect/managed/start",
        data={"account_name": "", "detected_browser": "chrome"},
        follow_redirects=True,
    )

    status = client.get("/connect/managed/status")
    assert status.status_code == 200
    payload = status.get_json()
    assert payload["ready"] is True
    assert payload["url"] == "/sources"
    assert service.finished_cookie == ("pending-id", "0")


def test_cookie_flow_requires_selecting_detected_youtube_channel(tmp_path):
    service = FakeCookieService()
    client = make_app(tmp_path, service).test_client()

    detected = client.post(
        "/connect",
        data={"account_name": "Akun Baru", "cookie_raw": "__Secure-3PAPISID=sensitive"},
    )
    assert detected.status_code == 200
    assert b"Pilih channel yang benar" in detected.data
    assert b"Nama di atas hanya label lokal" in detected.data
    assert b"Ngah Ngoh Team" in detected.data

    chosen = client.post(
        "/connect/cookie/finish", data={"authuser": "1"}, follow_redirects=True
    )
    assert chosen.status_code == 200
    assert service.finished_slot == "1"
    assert b"Pilih playlist yang ingin dirapikan" in chosen.data


def test_local_browser_cookie_flow_uses_detected_channel_picker(tmp_path):
    service = FakeCookieService()
    client = make_app(tmp_path, service).test_client()

    detected = client.post(
        "/connect/browser-cookie",
        data={"account_name": "", "browser_name": "auto"},
    )

    assert detected.status_code == 200
    assert service.auto_browser == "auto"
    assert b"Pilih channel yang benar" in detected.data
    assert b"Ngah Ngoh Team" in detected.data
