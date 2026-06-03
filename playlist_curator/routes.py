from collections import defaultdict
from datetime import UTC, datetime
import re

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .classifier import GenreClassifier
from .demo import DEMO_SOURCES, get_demo_tracks
from .models import Track
from .store import DraftStore
from .auth import AuthError
from .security import auth_rate_limit_key, limiter
from .youtube_music import AccountNotConnectedError, OAuthPendingError, YouTubeMusicService


bp = Blueprint("main", __name__)


def auth_store():
    return current_app.extensions["auth_store"]()


def current_user_id() -> str | None:
    user_id = session.get("user_id")
    if user_id and re.fullmatch(r"[a-zA-Z0-9-]{16,40}", str(user_id)):
        return str(user_id)
    return None


def scoped_dir(base_dir, section: str):
    user_id = current_user_id()
    if not user_id:
        return base_dir
    path = base_dir / "users" / user_id / section
    path.mkdir(parents=True, exist_ok=True)
    return path


def detected_browser_from_request() -> dict:
    user_agent = request.headers.get("User-Agent", "")
    client_hints = request.headers.get("Sec-CH-UA", "")
    if "Brave" in client_hints:
        return {"id": "brave", "name": "Brave"}
    if "Microsoft Edge" in client_hints:
        return {"id": "edge", "name": "Microsoft Edge"}
    if "Opera" in client_hints:
        return {"id": "opera", "name": "Opera"}
    if "Edg/" in user_agent:
        return {"id": "edge", "name": "Microsoft Edge"}
    if "OPR/" in user_agent or "Opera" in user_agent:
        return {"id": "opera", "name": "Opera"}
    if "Firefox/" in user_agent:
        return {"id": "firefox", "name": "Firefox"}
    if "Chrome/" in user_agent or "CriOS" in user_agent:
        return {"id": "chrome", "name": "Google Chrome"}
    return {"id": "auto", "name": "browser utama"}


def is_local_request() -> bool:
    host = request.host.split(":", 1)[0].lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def music_service() -> YouTubeMusicService:
    injected = current_app.config.get("MUSIC_SERVICE")
    if injected:
        return injected
    database = current_app.extensions.get("database")
    if database:
        from .online_youtube_music import PostgresYouTubeMusicService

        return PostgresYouTubeMusicService(
            database,
            current_app.extensions["crypto"],
            current_user_id(),
            current_app.config["ACCOUNT_DIR"],
            current_app.config["YTMUSIC_OAUTH_CLIENT_ID"],
            current_app.config["YTMUSIC_OAUTH_CLIENT_SECRET"],
            current_app.config["ACTION_DELAY_SECONDS"],
        )
    return YouTubeMusicService(
        scoped_dir(current_app.config["ACCOUNT_DIR"], "youtube"),
        current_app.config["YTMUSIC_OAUTH_CLIENT_ID"],
        current_app.config["YTMUSIC_OAUTH_CLIENT_SECRET"],
        current_app.config["ACTION_DELAY_SECONDS"],
    )


def store() -> DraftStore:
    database = current_app.extensions.get("database")
    user_id = current_user_id()
    if database and user_id:
        from .online_store import PostgresDraftStore

        return PostgresDraftStore(database, user_id)
    return DraftStore(scoped_dir(current_app.config["DRAFT_DIR"], "drafts"))


def login_user(user: dict) -> None:
    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user.get("username", "")
    session["last_seen_at"] = datetime.now(UTC).isoformat()
    auth_store().mark_login(user["id"])


def safe_next(default: str = "main.index") -> str:
    target = request.args.get("next") or request.form.get("next") or ""
    if target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(default)


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("4 per minute", methods=["POST"], key_func=auth_rate_limit_key)
@limiter.limit("20 per hour", methods=["POST"], key_func=auth_rate_limit_key)
def register():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")
        try:
            store_auth = auth_store()
            user = store_auth.create_user(username, password, password_confirm)
            login_user(user)
            flash("Register berhasil. Anda sudah login.", "success")
            return redirect(url_for("main.index"))
        except AuthError as exc:
            flash(str(exc), "error")
        except Exception as exc:
            flash(f"Register gagal: {exc}", "error")
    return render_template("auth_register.html")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"], key_func=auth_rate_limit_key)
@limiter.limit("25 per hour", methods=["POST"], key_func=auth_rate_limit_key)
def login():
    if request.method == "POST":
        identifier = request.form.get("username", "")
        password = request.form.get("password", "")
        try:
            store_auth = auth_store()
            user = store_auth.authenticate(identifier, password)
            next_url = safe_next()
            login_user(user)
            flash("Login berhasil.", "success")
            return redirect(next_url)
        except AuthError as exc:
            flash(str(exc), "error")
        except Exception as exc:
            flash(f"Login gagal: {exc}", "error")
    return render_template("auth_login.html", next=request.args.get("next", ""))


@bp.route("/verify", methods=["GET", "POST"])
def verify_otp():
    flash("Verifikasi OTP belum dipakai untuk MVP ini. Register cukup username dan password.", "success")
    return redirect(url_for("main.register"))


@bp.post("/logout")
def logout():
    session.clear()
    flash("Anda sudah logout.", "success")
    return redirect(url_for("main.login"))


@bp.get("/")
def index():
    try:
        credential_type = music_service().credential_type()
    except Exception:
        credential_type = None
    return render_template("index.html", credential_type=credential_type)


@bp.get("/healthz")
def healthz():
    return jsonify({"ok": True, "service": "playlist-curator"})


@bp.route("/connect", methods=["GET", "POST"])
@limiter.limit("8 per minute", methods=["POST"])
@limiter.limit("40 per hour", methods=["POST"])
def connect():
    service = music_service()
    if request.method == "POST":
        cookie_raw = request.form.get("cookie_raw", "")
        account_name = request.form.get("account_name", "")
        try:
            service.discard_pending_cookie(session.pop("pending_cookie_id", None))
            pending_id, candidates = service.start_cookie_connection(cookie_raw, account_name)
            session["pending_cookie_id"] = pending_id
            return render_template(
                "choose_account.html",
                candidates=candidates,
                account_name=account_name.strip(),
                saved_account_id=None,
            )
        except Exception as exc:
            flash(f"Koneksi baru gagal. Akun aktif tidak berubah. Detail: {exc}", "error")
    return render_template(
        "connect.html",
        credential_type=service.credential_type(),
        accounts=service.list_accounts(),
        oauth_configured=service.oauth_configured(),
        managed_login_available=is_local_request(),
        detected_browser=detected_browser_from_request(),
    )


@bp.post("/connect/browser-cookie")
@limiter.limit("6 per minute")
@limiter.limit("30 per hour")
def browser_cookie_connect():
    service = music_service()
    try:
        service.discard_pending_cookie(session.pop("pending_cookie_id", None))
        account_name = request.form.get("account_name", "")
        browser_name = request.form.get("browser_name", "")
        pending_id, candidates = service.start_local_browser_cookie_connection(
            browser_name, account_name
        )
        session["pending_cookie_id"] = pending_id
        return render_template(
            "choose_account.html",
            candidates=candidates,
            account_name=account_name.strip(),
            saved_account_id=None,
        )
    except Exception as exc:
        flash(f"Ambil cookie otomatis gagal: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.post("/connect/managed/start")
@limiter.limit("4 per minute")
@limiter.limit("20 per hour")
def managed_login_start():
    service = music_service()
    try:
        if not is_local_request():
            raise RuntimeError(
                "Login browser otomatis hanya tersedia saat aplikasi berjalan lokal. "
                "Untuk deploy online, aktifkan OAuth Google resmi."
            )
        service.discard_pending_cookie(session.pop("pending_cookie_id", None))
        service.cancel_managed_browser_login(session.pop("managed_login_id", None))
        account_name = request.form.get("account_name", "")
        preferred_browser = request.form.get("detected_browser", "").strip().lower()
        if not preferred_browser or preferred_browser == "auto":
            preferred_browser = detected_browser_from_request()["id"]
        pending = service.start_managed_browser_login(account_name, preferred_browser)
        session["managed_login_id"] = pending["login_id"]
        session["managed_login_channel"] = pending["channel"]
        return redirect(url_for("main.managed_login_wait"))
    except Exception as exc:
        flash(f"Tidak dapat membuka login YouTube Music otomatis: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.get("/connect/managed/wait")
def managed_login_wait():
    if not session.get("managed_login_id"):
        flash("Mulai login YouTube Music terlebih dahulu.", "error")
        return redirect(url_for("main.connect"))
    return render_template(
        "managed_login_wait.html",
        channel=session.get("managed_login_channel", "chrome"),
    )


@bp.post("/connect/managed/open")
@limiter.limit("12 per minute")
def managed_login_open():
    login_id = session.get("managed_login_id")
    if not login_id:
        flash("Sesi login otomatis tidak ditemukan. Mulai login ulang.", "error")
        return redirect(url_for("main.connect"))
    try:
        music_service().open_managed_browser_login(login_id)
        flash("Jendela login YouTube Music dibuka ulang.", "success")
    except Exception as exc:
        flash(f"Tidak dapat membuka ulang jendela login: {exc}", "error")
    return redirect(url_for("main.managed_login_wait"))


@bp.get("/connect/managed/status")
@limiter.limit("90 per minute")
def managed_login_status():
    login_id = session.get("managed_login_id")
    if not login_id:
        return jsonify({"ready": False, "error": "Sesi login otomatis tidak ditemukan."}), 404
    try:
        result = music_service().poll_managed_browser_login(login_id)
        if result is None:
            return jsonify({"ready": False})
        pending_id, candidates = result
        session.pop("managed_login_id", None)
        session.pop("managed_login_channel", None)
        session["pending_cookie_id"] = pending_id
        session["pending_cookie_candidates"] = candidates
        session["pending_cookie_account_name"] = ""
        if len(candidates) == 1:
            music_service().finish_cookie_connection(pending_id, candidates[0]["authuser"])
            session.pop("pending_cookie_id", None)
            session.pop("pending_cookie_candidates", None)
            session.pop("pending_cookie_account_name", None)
            return jsonify({"ready": True, "url": url_for("main.sources")})
        return jsonify({"ready": True, "url": url_for("main.choose_pending_cookie")})
    except Exception as exc:
        return jsonify({"ready": False, "error": str(exc)}), 500


@bp.post("/connect/managed/cancel")
@limiter.limit("12 per minute")
def managed_login_cancel():
    music_service().cancel_managed_browser_login(session.pop("managed_login_id", None))
    session.pop("managed_login_channel", None)
    flash("Login otomatis dibatalkan.", "success")
    return redirect(url_for("main.connect"))


@bp.get("/connect/cookie/choose")
def choose_pending_cookie():
    candidates = session.get("pending_cookie_candidates")
    if not candidates:
        flash("Data pilihan channel tidak ditemukan. Mulai login ulang.", "error")
        return redirect(url_for("main.connect"))
    return render_template(
        "choose_account.html",
        candidates=candidates,
        account_name=session.get("pending_cookie_account_name", ""),
        saved_account_id=None,
    )


@bp.post("/connect/cookie/finish")
@limiter.limit("10 per minute")
def finish_cookie_connection():
    pending_id = session.get("pending_cookie_id")
    if not pending_id:
        flash("Tempel cookie dahulu untuk mendeteksi akun.", "error")
        return redirect(url_for("main.connect"))
    try:
        music_service().finish_cookie_connection(pending_id, request.form.get("authuser", ""))
        session.pop("pending_cookie_id", None)
        session.pop("pending_cookie_candidates", None)
        session.pop("pending_cookie_account_name", None)
        flash("Akun pilihan berhasil disimpan dan sedang aktif.", "success")
        return redirect(url_for("main.sources"))
    except Exception as exc:
        flash(f"Tidak dapat menggunakan akun pilihan: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.post("/connect/cookie/cancel")
@limiter.limit("12 per minute")
def cancel_cookie_connection():
    music_service().discard_pending_cookie(session.pop("pending_cookie_id", None))
    session.pop("pending_cookie_candidates", None)
    session.pop("pending_cookie_account_name", None)
    flash("Pemilihan channel dibatalkan. Cookie sementara sudah dihapus.", "success")
    return redirect(url_for("main.connect"))


@bp.post("/connect/oauth/start")
@limiter.limit("4 per minute")
@limiter.limit("20 per hour")
def oauth_start():
    try:
        pending = music_service().begin_oauth()
        session["oauth_device_code"] = pending["device_code"]
        session["oauth_user_code"] = pending["user_code"]
        session["oauth_authorization_url"] = pending["authorization_url"]
        return redirect(url_for("main.oauth_approve"))
    except Exception as exc:
        flash(f"Tidak dapat memulai login Google: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.get("/connect/oauth/approve")
def oauth_approve():
    if not session.get("oauth_device_code"):
        flash("Mulai login Google terlebih dahulu.", "error")
        return redirect(url_for("main.connect"))
    return render_template(
        "oauth_approve.html",
        user_code=session["oauth_user_code"],
        authorization_url=session["oauth_authorization_url"],
    )


@bp.post("/connect/oauth/finish")
@limiter.limit("8 per minute")
@limiter.limit("40 per hour")
def oauth_finish():
    device_code = session.get("oauth_device_code")
    if not device_code:
        flash("Sesi login tidak ditemukan. Mulai kembali dari tombol login Google.", "error")
        return redirect(url_for("main.connect"))
    try:
        music_service().finish_oauth(device_code)
        session.pop("oauth_device_code", None)
        session.pop("oauth_user_code", None)
        session.pop("oauth_authorization_url", None)
        flash("Akun YouTube Music berhasil terhubung.", "success")
        return redirect(url_for("main.sources"))
    except OAuthPendingError as exc:
        flash(str(exc), "error")
        return redirect(url_for("main.oauth_approve"))
    except Exception as exc:
        flash(f"Login Google gagal: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.post("/disconnect")
@limiter.limit("10 per minute")
def disconnect():
    music_service().disconnect()
    flash("Kredensial akun lokal telah dihapus.", "success")
    return redirect(url_for("main.index"))


@bp.post("/accounts/<account_id>/activate")
@limiter.limit("20 per minute")
def activate_account(account_id: str):
    try:
        music_service().activate_account(account_id)
        flash("Akun aktif berhasil diganti.", "success")
        return redirect(url_for("main.sources"))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("main.connect"))


@bp.post("/accounts/<account_id>/rename")
@limiter.limit("20 per minute")
def rename_account(account_id: str):
    try:
        music_service().rename_account(account_id, request.form.get("account_name", ""))
        flash("Nama akun berhasil diperbarui.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("main.connect"))


@bp.post("/accounts/<account_id>/delete")
@limiter.limit("10 per minute")
def delete_account(account_id: str):
    try:
        music_service().delete_account(account_id)
        flash("Sesi akun sudah dihapus dari komputer ini.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("main.connect"))


@bp.post("/accounts/<account_id>/profile")
@limiter.limit("15 per minute")
def change_google_profile(account_id: str):
    try:
        account = music_service().update_authuser(account_id, request.form.get("authuser", "0"))
        detected = account.get("youtube_name") or account["name"]
        flash(f"Profil aktif sekarang terdeteksi sebagai {detected}.", "success")
        return redirect(url_for("main.sources"))
    except ValueError as exc:
        flash(str(exc), "error")
    except Exception as exc:
        flash(f"Tidak dapat membaca profil Google tersebut: {exc}", "error")
    return redirect(url_for("main.connect"))


@bp.post("/accounts/<account_id>/detect")
@limiter.limit("8 per minute")
@limiter.limit("30 per hour")
def detect_google_profiles(account_id: str):
    try:
        candidates = music_service().discover_saved_account_profiles(account_id)
        account = next(
            item for item in music_service().list_accounts() if item["id"] == account_id
        )
        return render_template(
            "choose_account.html",
            candidates=candidates,
            account_name=account["name"],
            saved_account_id=account_id,
        )
    except Exception as exc:
        flash(f"Tidak dapat mendeteksi profil pada sesi ini: {exc}", "error")
        return redirect(url_for("main.connect"))


@bp.get("/sources")
def sources():
    demo = request.args.get("demo") == "1"
    active_account = None
    if demo:
        playlists = DEMO_SOURCES
    else:
        try:
            service = music_service()
            active_account = service.active_account()
            playlists = service.list_sources()
        except Exception as exc:
            flash(f"Tidak dapat membaca playlist: {exc}", "error")
            return redirect(url_for("main.connect"))
    return render_template(
        "sources.html", playlists=playlists, demo=demo, active_account=active_account
    )


@bp.get("/playlists/manage")
@limiter.limit("60 per minute")
def manage_playlists():
    try:
        service = music_service()
        playlists = service.manage_playlists()
        active_account = service.active_account()
    except Exception as exc:
        flash(f"Tidak dapat membaca playlist akun: {exc}", "error")
        return redirect(url_for("main.connect"))
    return render_template(
        "manage_playlists.html", playlists=playlists, active_account=active_account
    )


@bp.post("/playlists/create")
@limiter.limit("6 per minute")
@limiter.limit("40 per hour")
def create_playlist():
    try:
        playlist_id = music_service().create_manual_playlist(
            request.form.get("title", ""),
            request.form.get("description", ""),
            request.form.get("privacy_status", "PRIVATE"),
        )
        flash(f"Playlist baru berhasil dibuat ({playlist_id}).", "success")
    except Exception as exc:
        flash(f"Gagal membuat playlist: {exc}", "error")
    return redirect(url_for("main.manage_playlists"))


@bp.post("/playlists/add-songs")
@limiter.limit("6 per minute")
@limiter.limit("30 per hour")
def add_playlist_songs():
    try:
        result = music_service().add_songs_to_playlist(
            request.form.get("playlist_id", ""), request.form.get("song_refs", "")
        )
        flash(
            "Berhasil menambahkan "
            f"{result['added']} lagu ke {result['playlist']}. "
            f"{result['skipped']} lagu dilewati karena sudah ada.",
            "success",
        )
    except Exception as exc:
        flash(f"Gagal menambahkan lagu: {exc}", "error")
    return redirect(url_for("main.manage_playlists"))


@bp.post("/playlists/<playlist_id>/delete")
@limiter.limit("5 per minute")
@limiter.limit("20 per hour")
def delete_playlist(playlist_id: str):
    if request.form.get("confirmed") != "yes":
        flash("Centang konfirmasi sebelum menghapus playlist.", "error")
        return redirect(url_for("main.manage_playlists"))
    try:
        title = music_service().delete_manual_playlist(playlist_id)
        flash(f"Playlist {title} berhasil dihapus.", "success")
    except Exception as exc:
        flash(f"Gagal menghapus playlist: {exc}", "error")
    return redirect(url_for("main.manage_playlists"))


@bp.post("/analyze")
@limiter.limit("4 per minute")
@limiter.limit("30 per hour")
def analyze():
    source_id = request.form.get("source_id", "")
    demo = request.form.get("demo") == "1"
    if not source_id:
        flash("Pilih playlist sumber dahulu.", "error")
        return redirect(url_for("main.sources", demo="1" if demo else None))

    try:
        if demo:
            selected = next((item for item in DEMO_SOURCES if item.playlist_id == source_id), None)
            source_title = selected.title if selected else "Playlist Demo"
            tracks = get_demo_tracks(source_id)
            note = "Mode demo memakai label contoh dan tidak mengakses akun YouTube Music."
        else:
            source_title, tracks = music_service().read_tracks(source_id)
            tracks, note = GenreClassifier(
                current_app.config["GEMINI_API_KEY"],
                current_app.config["GEMINI_MODEL"],
                current_app.config["GEMINI_FALLBACK_MODELS"],
                current_app.config["GEMINI_BATCH_SIZE"],
            ).classify(tracks)

        if not tracks:
            flash("Playlist tersebut tidak memiliki lagu yang dapat diproses.", "error")
            return redirect(url_for("main.sources", demo="1" if demo else None))
        draft_id = store().create(source_title, [track.to_dict() for track in tracks], note)
        return redirect(url_for("main.review", draft_id=draft_id, demo="1" if demo else None))
    except (AccountNotConnectedError, RuntimeError, ValueError) as exc:
        flash(f"Analisis gagal: {exc}", "error")
        return redirect(url_for("main.sources", demo="1" if demo else None))
    except Exception as exc:
        flash(f"Analisis gagal karena layanan eksternal bermasalah: {exc}", "error")
        return redirect(url_for("main.sources", demo="1" if demo else None))


@bp.get("/review/<draft_id>")
def review(draft_id: str):
    try:
        draft = store().read(draft_id)
    except (FileNotFoundError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("main.index"))
    groups = defaultdict(list)
    for payload in draft["tracks"]:
        track = Track.from_dict(payload)
        groups[track.genre].append(track)
    return render_template(
        "review.html",
        draft=draft,
        groups=dict(sorted(groups.items())),
        demo=request.args.get("demo") == "1",
    )


@bp.post("/publish/<draft_id>")
@limiter.limit("4 per minute")
@limiter.limit("30 per hour")
def publish(draft_id: str):
    demo = request.form.get("demo") == "1"
    if request.form.get("confirmed") != "yes":
        flash("Centang persetujuan sebelum membuat playlist.", "error")
        return redirect(url_for("main.review", draft_id=draft_id, demo="1" if demo else None))

    try:
        draft = store().read(draft_id)
        named_groups: dict[str, list[Track]] = defaultdict(list)
        for payload in draft["tracks"]:
            track = Track.from_dict(payload)
            custom_name = request.form.get(f"playlist_name_{track.genre}", "").strip()
            name = custom_name or track.genre
            named_groups[name].append(track)

        if demo:
            results = [
                {
                    "name": name,
                    "created": True,
                    "selected": len(tracks),
                    "added": len(tracks),
                    "demo": True,
                }
                for name, tracks in named_groups.items()
            ]
        else:
            results = music_service().publish(named_groups)
        return render_template("published.html", results=results, demo=demo)
    except Exception as exc:
        flash(f"Gagal membuat playlist: {exc}", "error")
        return redirect(url_for("main.review", draft_id=draft_id, demo="1" if demo else None))
