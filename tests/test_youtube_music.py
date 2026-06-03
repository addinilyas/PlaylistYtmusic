import json
import sys
from http.cookiejar import Cookie
from types import ModuleType

import pytest

from playlist_curator.models import Track
from playlist_curator.youtube_music import YouTubeMusicService


class FakeClient:
    def __init__(self):
        self.created = []
        self.added = []
        self.deleted = []

    def get_library_playlists(self, limit=None):
        return [{"playlistId": "existing-id", "title": "Santai", "count": 2}]

    def get_playlist(self, playlist_id, limit=None):
        return {"tracks": [{"videoId": "already-there"}, {"videoId": "dQw4w9WgXcQ"}]}

    def create_playlist(self, title, description, privacy_status):
        self.created.append((title, privacy_status))
        return "new-id"

    def add_playlist_items(self, playlist_id, video_ids, duplicates=False):
        self.added.append((playlist_id, video_ids, duplicates))

    def delete_playlist(self, playlist_id):
        self.deleted.append(playlist_id)
        return "STATUS_SUCCEEDED"


def test_publish_reuses_playlist_skips_duplicate_and_pauses_actions(tmp_path):
    client = FakeClient()
    pauses = []
    service = YouTubeMusicService(tmp_path, action_delay_seconds=1.5, sleeper=pauses.append)
    service._client = lambda: client

    result = service.publish(
        {
            "Santai": [
                Track("already-there", "Existing", "Artist"),
                Track("fresh", "Fresh", "Artist"),
            ],
            "Ngebut": [Track("rock", "Rock", "Artist")],
        }
    )

    assert client.created == [("Ngebut", "PRIVATE")]
    assert client.added == [
        ("existing-id", ["fresh"], False),
        ("new-id", ["rock"], False),
    ]
    assert pauses == [1.5, 1.5, 1.5]
    assert result[0]["created"] is False
    assert result[0]["added"] == 1


def test_playlist_manager_creates_adds_and_deletes_playlists(tmp_path):
    client = FakeClient()
    service = YouTubeMusicService(tmp_path, action_delay_seconds=0)
    service._client = lambda: client

    playlists = service.manage_playlists()
    assert playlists[0].playlist_id == "existing-id"
    assert playlists[0].title == "Santai"
    assert playlists[0].count == 2

    created_id = service.create_manual_playlist("  Fokus Malam  ", "", "private")
    assert created_id == "new-id"
    assert client.created == [("Fokus Malam", "PRIVATE")]

    result = service.add_songs_to_playlist(
        "existing-id",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ\nhttps://youtu.be/M7FIvfx5J10",
    )
    assert client.added == [("existing-id", ["M7FIvfx5J10"], False)]
    assert result == {"playlist": "Santai", "selected": 2, "added": 1, "skipped": 1}

    deleted_title = service.delete_manual_playlist("existing-id")
    assert deleted_title == "Santai"
    assert client.deleted == ["existing-id"]


def test_playlist_manager_rejects_invalid_song_reference(tmp_path):
    client = FakeClient()
    service = YouTubeMusicService(tmp_path, action_delay_seconds=0)
    service._client = lambda: client

    with pytest.raises(ValueError, match="tidak valid"):
        service.add_songs_to_playlist("existing-id", "https://example.com/not-youtube")


def test_cookie_only_login_builds_required_browser_headers(tmp_path):
    service = YouTubeMusicService(tmp_path)
    captured = []
    service.setup_browser = (
        lambda headers, name, authuser: captured.append((headers, name, authuser)) or "saved-id"
    )

    result = service.setup_cookie(
        "Cookie: YSC=one; __Secure-3PAPISID=private-value; PREF=two", "Akun Kedua", "1"
    )

    assert len(captured) == 1
    assert "cookie: YSC=one; __Secure-3PAPISID=private-value; PREF=two" in captured[0][0]
    assert "x-goog-authuser: 1" in captured[0][0]
    assert "authorization: SAPISIDHASH local_setup" in captured[0][0]
    assert captured[0][1] == "Akun Kedua"
    assert captured[0][2] == "1"
    assert result == "saved-id"


def test_cookie_only_login_requires_authenticated_cookie(tmp_path):
    service = YouTubeMusicService(tmp_path)

    with pytest.raises(ValueError, match="__Secure-3PAPISID"):
        service.setup_cookie("YSC=visitor-only", "Tidak Sah")


def make_cookie(name, value, domain=".youtube.com"):
    return Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=True,
        domain_initial_dot=domain.startswith("."),
        path="/",
        path_specified=True,
        secure=True,
        expires=None,
        discard=False,
        comment=None,
        comment_url=None,
        rest={},
        rfc2109=False,
    )


def test_local_browser_cookie_loader_builds_youtube_cookie_header(tmp_path, monkeypatch):
    fake_browser_cookie3 = ModuleType("browser_cookie3")

    def fake_chrome(domain_name=""):
        return [
            make_cookie("__Secure-3PAPISID", "token"),
            make_cookie("SID", "sid"),
            make_cookie("OTHER", "ignored", ".example.com"),
        ]

    fake_browser_cookie3.chrome = fake_chrome
    monkeypatch.setitem(sys.modules, "browser_cookie3", fake_browser_cookie3)

    service = YouTubeMusicService(tmp_path)
    cookie_raw = service._cookie_from_local_browser("chrome")

    assert "__Secure-3PAPISID=token" in cookie_raw
    assert "SID=sid" in cookie_raw
    assert "OTHER=ignored" not in cookie_raw


def test_auto_local_browser_cookie_loader_scans_available_browsers(tmp_path, monkeypatch):
    fake_browser_cookie3 = ModuleType("browser_cookie3")

    def fake_chrome(domain_name=""):
        return [
            make_cookie("__Secure-3PAPISID", "token"),
            make_cookie("SID", "sid"),
        ]

    def fake_edge(domain_name=""):
        return []

    fake_browser_cookie3.chrome = fake_chrome
    fake_browser_cookie3.edge = fake_edge
    monkeypatch.setitem(sys.modules, "browser_cookie3", fake_browser_cookie3)

    service = YouTubeMusicService(tmp_path)
    cookie_raw = service._cookie_from_local_browser("auto")

    assert "__Secure-3PAPISID=token" in cookie_raw
    assert "SID=sid" in cookie_raw


def test_local_browser_cookie_loader_rejects_unknown_browser(tmp_path):
    service = YouTubeMusicService(tmp_path)

    with pytest.raises(ValueError, match="Browser tidak didukung"):
        service._cookie_from_local_browser("unknown")


def test_cookie_discovery_returns_youtube_identities_for_each_google_profile(tmp_path, monkeypatch):
    identities = {
        "0": {"accountName": "Channel Lama", "channelHandle": "@lama"},
        "1": {"accountName": "Ngah Ngoh Team", "channelHandle": "@ngahngohteam"},
    }

    class DiscoverableClient:
        def __init__(self, auth):
            self.auth = auth

        def get_account_info(self):
            if self.auth not in identities:
                raise ValueError("profil tidak tersedia")
            return identities[self.auth]

    monkeypatch.setattr("playlist_curator.youtube_music.YTMusic", DiscoverableClient)
    service = YouTubeMusicService(tmp_path)
    service._browser_auth_json = lambda cookie, authuser: authuser

    candidates = service.discover_cookie_accounts("__Secure-3PAPISID=sensitive-session")

    assert candidates == [
        {"authuser": "0", "youtube_name": "Channel Lama", "youtube_handle": "@lama"},
        {"authuser": "1", "youtube_name": "Ngah Ngoh Team", "youtube_handle": "@ngahngohteam"},
    ]


def test_pending_cookie_is_deleted_after_selected_profile_is_saved(tmp_path):
    service = YouTubeMusicService(tmp_path)
    service.discover_cookie_accounts = lambda cookie: [
        {"authuser": "1", "youtube_name": "Ngah Ngoh Team", "youtube_handle": "@ngahngohteam"}
    ]
    selected = []
    service.setup_cookie = (
        lambda cookie, account_name, authuser: selected.append((account_name, authuser))
        or "saved-id"
    )

    pending_id, _ = service.start_cookie_connection("__Secure-3PAPISID=sensitive-session", "")

    assert service._pending_file(pending_id).exists()
    assert service.finish_cookie_connection(pending_id, "1") == "saved-id"
    assert selected == [("Ngah Ngoh Team", "1")]
    assert not service._pending_file(pending_id).exists()


def test_stored_accounts_can_be_activated_renamed_and_deleted(tmp_path, monkeypatch):
    def fake_setup(filepath, headers_raw):
        headers = {
            key: value
            for key, value in (line.split(": ", 1) for line in headers_raw.splitlines())
        }
        with open(filepath, "w", encoding="utf-8") as auth_file:
            json.dump(headers, auth_file)

    class ConnectedClient:
        def __init__(self, auth):
            self.auth = auth

        def get_account_info(self):
            headers = json.loads(open(self.auth, encoding="utf-8").read())
            authuser = headers.get("x-goog-authuser", "0")
            return {"accountName": f"Channel {authuser}", "channelHandle": f"@channel{authuser}"}

        def get_library_playlists(self, limit=None):
            return []

    monkeypatch.setattr("playlist_curator.youtube_music.ytmusicapi.setup", fake_setup)
    monkeypatch.setattr("playlist_curator.youtube_music.YTMusic", ConnectedClient)
    service = YouTubeMusicService(tmp_path)

    first_id = service.setup_cookie(
        "__Secure-3PAPISID=first-private-cookie-value; YSC=one; PREF=" + "a" * 60,
        "Pribadi",
        "0",
    )
    second_id = service.setup_cookie(
        "__Secure-3PAPISID=second-private-cookie-value; YSC=two; PREF=" + "b" * 60,
        "Kantor",
        "1",
    )

    assert [account["name"] for account in service.list_accounts()] == ["Pribadi", "Kantor"]
    assert service.active_account()["id"] == second_id
    assert service.active_account()["youtube_name"] == "Channel 1"

    service.activate_account(first_id)
    service.rename_account(first_id, "Pribadi Utama")
    assert service.active_account()["name"] == "Pribadi Utama"

    updated = service.update_authuser(first_id, "2")
    assert updated["authuser"] == "2"
    assert updated["youtube_name"] == "Channel 2"
    profile_headers = json.loads((tmp_path / "profiles" / f"{first_id}.json").read_text())
    assert profile_headers["x-goog-authuser"] == "2"

    service.delete_account(first_id)
    assert service.active_account() is None
    assert [account["name"] for account in service.list_accounts()] == ["Kantor"]


def test_legacy_browser_file_is_migrated_as_active_account(tmp_path):
    (tmp_path / "browser.json").write_text("{}", encoding="utf-8")
    service = YouTubeMusicService(tmp_path)

    accounts = service.list_accounts()

    assert accounts[0]["name"] == "Akun tersimpan sebelumnya"
    assert accounts[0]["active"] is True
    assert not (tmp_path / "browser.json").exists()
    assert (tmp_path / "profiles" / f"{accounts[0]['id']}.json").exists()


def test_account_slot_must_be_a_valid_google_position(tmp_path):
    service = YouTubeMusicService(tmp_path)

    with pytest.raises(ValueError, match="antara 1 sampai 10"):
        service.setup_cookie("__Secure-3PAPISID=private-value", "Akun", "not-number")
