import shutil
import socket
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from urllib.error import URLError
from urllib.request import urlopen


class ManagedLoginError(RuntimeError):
    pass


@dataclass
class ManagedLoginSession:
    login_id: str
    account_name: str
    profile_dir: Path
    port: int
    process: subprocess.Popen
    browser_name: str
    created_at: datetime


_sessions: dict[str, ManagedLoginSession] = {}
_session_lock = Lock()


def start_login(account_dir: Path, account_name: str = "", preferred_browser: str = "") -> dict:
    login_id = uuid.uuid4().hex
    profile_dir = account_dir / "managed-login" / login_id
    profile_dir.mkdir(parents=True, exist_ok=True)

    browser = _find_browser(preferred_browser)
    if browser is None:
        shutil.rmtree(profile_dir, ignore_errors=True)
        raise ManagedLoginError(
            "Chrome, Edge, Brave, atau Opera tidak ditemukan. Instal salah satunya dahulu, lalu coba lagi."
        )

    port = _free_port()
    command = [
        str(browser["path"]),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "--new-window",
        "--start-maximized",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-popup-blocking",
        "https://music.youtube.com/",
    ]

    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception as exc:
        shutil.rmtree(profile_dir, ignore_errors=True)
        raise ManagedLoginError(f"Tidak bisa membuka {browser['name']}: {exc}") from exc

    try:
        _wait_for_cdp(port)
        _open_login_page(port)
    except Exception as exc:
        _terminate_process(process)
        shutil.rmtree(profile_dir, ignore_errors=True)
        raise ManagedLoginError(f"{browser['name']} terbuka, tetapi koneksi login belum siap: {exc}") from exc

    with _session_lock:
        _sessions[login_id] = ManagedLoginSession(
            login_id=login_id,
            account_name=account_name.strip(),
            profile_dir=profile_dir,
            port=port,
            process=process,
            browser_name=browser["name"],
            created_at=datetime.now(UTC),
        )
    return {"login_id": login_id, "channel": browser["name"]}


def open_login_window(login_id: str) -> None:
    with _session_lock:
        session = _sessions.get(login_id)
    if session is None:
        raise ManagedLoginError("Sesi login otomatis tidak ditemukan. Mulai login ulang.")
    if session.process.poll() is not None:
        cancel_login(login_id)
        raise ManagedLoginError("Jendela login sudah tertutup. Mulai login ulang.")
    _open_login_page(session.port)


def poll_cookie(login_id: str) -> tuple[str, str] | None:
    with _session_lock:
        session = _sessions.get(login_id)
    if session is None:
        raise ManagedLoginError("Sesi login otomatis tidak ditemukan. Mulai login ulang.")

    if datetime.now(UTC) - session.created_at > timedelta(minutes=20):
        cancel_login(login_id)
        raise ManagedLoginError("Sesi login otomatis kedaluwarsa. Mulai login ulang.")

    if session.process.poll() is not None:
        cancel_login(login_id)
        raise ManagedLoginError("Jendela login sudah tertutup. Mulai login ulang.")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ManagedLoginError(
            "Fitur login otomatis belum siap. Jalankan pip install -r requirements.txt "
            "lalu restart aplikasi."
        ) from exc

    playwright = sync_playwright().start()
    try:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{session.port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        cookies = context.cookies(
            [
                "https://music.youtube.com/",
                "https://youtube.com/",
                "https://www.youtube.com/",
                "https://accounts.youtube.com/",
            ]
        )
    except Exception as exc:
        raise ManagedLoginError(f"Cookie dari jendela login belum bisa dibaca: {exc}") from exc
    finally:
        try:
            playwright.stop()
        except Exception:
            pass

    youtube_cookies = {
        item["name"]: item["value"]
        for item in cookies
        if _is_youtube_domain(item.get("domain", ""))
    }
    cookie_raw = "; ".join(f"{name}={value}" for name, value in youtube_cookies.items())
    if "__Secure-3PAPISID=" not in cookie_raw:
        return None
    return cookie_raw, session.account_name


def cancel_login(login_id: str | None) -> None:
    if not login_id:
        return
    with _session_lock:
        session = _sessions.pop(login_id, None)
    if session is None:
        return
    _terminate_process(session.process)
    shutil.rmtree(session.profile_dir, ignore_errors=True)


def _find_browser(preferred_browser: str = "") -> dict | None:
    candidates = [
        ("chrome", "Google Chrome", Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")),
        ("chrome", "Google Chrome", Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")),
        ("chrome", "Google Chrome", Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe"),
        ("edge", "Microsoft Edge", Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")),
        ("edge", "Microsoft Edge", Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")),
        ("brave", "Brave", Path(r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe")),
        ("brave", "Brave", Path(r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe")),
        ("brave", "Brave", Path.home() / r"AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ("opera", "Opera", Path.home() / r"AppData\Local\Programs\Opera\opera.exe"),
    ]
    preferred_browser = preferred_browser.strip().lower()
    ordered = candidates
    if preferred_browser:
        ordered = [
            item for item in candidates if item[0] == preferred_browser
        ] + [
            item for item in candidates if item[0] != preferred_browser
        ]
    for browser_id, name, path in ordered:
        if path.exists():
            return {"id": browser_id, "name": name, "path": path}
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_cdp(port: int, timeout_seconds: float = 20) -> None:
    deadline = time.monotonic() + timeout_seconds
    url = f"http://127.0.0.1:{port}/json/version"
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError) as exc:
            last_error = exc
        time.sleep(0.35)
    raise ManagedLoginError(f"remote debugging belum merespons ({last_error})")


def _open_login_page(port: int) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ManagedLoginError(
            "Fitur login otomatis belum siap. Jalankan pip install -r requirements.txt "
            "lalu restart aplikasi."
        ) from exc

    playwright = sync_playwright().start()
    try:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        page.goto("https://music.youtube.com/", wait_until="domcontentloaded", timeout=45000)
        page.bring_to_front()
    finally:
        try:
            playwright.stop()
        except Exception:
            pass


def _terminate_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=5)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def _is_youtube_domain(domain: str) -> bool:
    normalized = domain.lstrip(".").lower()
    return normalized == "youtube.com" or normalized.endswith(".youtube.com")
