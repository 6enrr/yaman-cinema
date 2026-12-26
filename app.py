from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, timezone
import psycopg2
from psycopg2.extras import RealDictCursor
import requests
import secrets
import string
import os

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "yaman_cinema_fallback_secret_2026")
API_KEY = os.environ.get("TMDB_API_KEY", "0eacef06dfde019f78049894361ee9fb")
DATABASE_URL = os.environ.get("DATABASE_URL")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "yaman2026admin")

def get_db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def init_db():
    if not DATABASE_URL:
        return
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            client_name VARCHAR(120),
            username VARCHAR(80) UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            plain_password VARCHAR(120),
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            max_devices INTEGER NOT NULL DEFAULT 1,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_devices (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            device_token VARCHAR(120) NOT NULL,
            device_info VARCHAR(255),
            last_seen TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
            UNIQUE(user_id, device_token)
        );
    """)
    conn.commit()
    cur.close()
    conn.close()

try:
    init_db()
except Exception as e:
    print("DB Init Warning:", e)

def check_subscription_access():
    user_id = session.get("user_id")
    device_token = session.get("device_token")
    if not user_id or not device_token or not DATABASE_URL:
        return False, "يرجى تسجيل الدخول بحساب اشتراك فعّال لمشاهدة المحتوى."

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
    user = cur.fetchone()

    if not user:
        cur.close()
        conn.close()
        session.clear()
        return False, "الحساب غير موجود."

    if not user["is_active"]:
        cur.close()
        conn.close()
        session.clear()
        return False, "تم إيقاف هذا الحساب من قبل الإدارة."

    now = datetime.now(timezone.utc)
    if user["expires_at"] < now:
        cur.close()
        conn.close()
        session.clear()
        return False, "انتهت مدة اشتراكك. تواصل معنا لتجديد الاشتراك."

    cur.execute(
        "SELECT id FROM user_devices WHERE user_id = %s AND device_token = %s",
        (user_id, device_token)
    )
    device = cur.fetchone()
    if not device:
        cur.close()
        conn.close()
        session.clear()
        return False, "تم تسجيل الخروج من هذا الجهاز من لوحة التحكم أو لتجاوز حد الأجهزة."

    cur.execute(
        "UPDATE user_devices SET last_seen = NOW() WHERE id = %s",
        (device["id"],)
    )
    conn.commit()
    cur.close()
    conn.close()
    return True, user

def get_tv_seasons(tv_id, selected_season):
    seasons = []
    episodes_count = 1
    try:
        url = f"https://api.themoviedb.org/3/tv/{tv_id}?api_key={API_KEY}&language=ar"
        data = requests.get(url, timeout=5).json()
        seasons = [s for s in data.get("seasons", []) if s.get("season_number", 0) > 0]
        if seasons:
            current = next((s for s in seasons if s["season_number"] == selected_season), seasons[0])
            episodes_count = max(1, current.get("episode_count", 1))
    except Exception:
        pass
    return seasons, episodes_count


BLOCKED_TITLE_KEYWORDS = ["recep", "ivedik", "İvedik"]

def filter_movies(items):
    return [
        m for m in items
        if not any(
            k.lower() in (m.get("title", "") + " " + m.get("original_title", "")).lower()
            for k in BLOCKED_TITLE_KEYWORDS
        )
    ]

def pick_featured(items):
    return next((i for i in items if i.get("backdrop_path") and i.get("overview")), items[0] if items else None)

# === PERSISTENT DEVICE HELPERS ===
import hashlib as _dev_hashlib
import hmac as _dev_hmac
import re as _dev_re
from flask import make_response as _dev_make_response

DEVICE_COOKIE_NAME = "yc_device_token"
DEVICE_COOKIE_MAX_AGE = 365 * 24 * 60 * 60  # سنة كاملة

def _dev_sign_token(token):
    key = str(app.secret_key or "yaman-cinema-device-key").encode("utf-8")
    sig = _dev_hmac.new(key, token.encode("utf-8"), _dev_hashlib.sha256).hexdigest()
    return f"{token}.{sig}"

def _dev_read_cookie():
    raw = request.cookies.get(DEVICE_COOKIE_NAME, "")
    if "." not in raw:
        return None
    token, sig = raw.split(".", 1)
    if not _dev_re.fullmatch(r"[0-9a-f]{48}", token):
        return None
    expected = _dev_sign_token(token).split(".", 1)[1]
    if _dev_hmac.compare_digest(sig, expected):
        return token
    return None

def _dev_set_cookie(resp, token):
    xf_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    is_https = request.is_secure or xf_proto == "https"
    resp.set_cookie(
        DEVICE_COOKIE_NAME,
        _dev_sign_token(token),
        max_age=DEVICE_COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=is_https,
        path="/",
    )
    return resp

def _dev_format_info(ua):
    u = (ua or "").lower()
    if "iphone" in u:
        os_name = "iPhone"
    elif "ipad" in u:
        os_name = "iPad"
    elif "android" in u:
        os_name = "Android"
    elif "windows" in u:
        os_name = "Windows"
    elif "mac os x" in u or "macintosh" in u:
        os_name = "macOS"
    elif "linux" in u:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"

    if "edg/" in u or "edge/" in u:
        browser = "Edge"
    elif "brave" in u:
        browser = "Brave"
    elif "opr/" in u or "opera" in u:
        browser = "Opera"
    elif "chrome/" in u and "safari/" in u:
        browser = "Chrome"
    elif "firefox/" in u:
        browser = "Firefox"
    elif "safari/" in u:
        browser = "Safari"
    else:
        browser = "Browser"

    return f"{os_name} • {browser}"[:250]

@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = request.args.get("next") or request.form.get("next") or "/"
    error = None

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if not DATABASE_URL:
            error = "قاعدة البيانات غير مربوطة بعد."
        else:
            conn = None
            cur = None
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(%s)", (username,))
                user = cur.fetchone()

                if not user or not check_password_hash(user["password_hash"], password):
                    error = "اسم المستخدم أو كلمة المرور غير صحيحة."
                elif not user["is_active"]:
                    error = "تم تجميد هذا الاشتراك. تواصل مع الدعم."
                elif user["expires_at"] < datetime.now(timezone.utc):
                    error = "انتهت صلاحية اشتراكك. يرجى تجديد الاشتراك."
                else:
                    cur.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))
                    cur.execute(
                        "SELECT id, device_token FROM user_devices WHERE user_id = %s ORDER BY last_seen ASC",
                        (user["id"],),
                    )
                    devices = cur.fetchall()

                    cookie_token = _dev_read_cookie()
                    legacy_token = session.get("device_token") if session.get("user_id") == user["id"] else None
                    candidate_token = cookie_token or legacy_token
                    existing = next((d for d in devices if d["device_token"] == candidate_token), None) if candidate_token else None

                    ua_label = _dev_format_info(request.headers.get("User-Agent", ""))

                    if existing:
                        token = existing["device_token"]
                        cur.execute(
                            "UPDATE user_devices SET last_seen = NOW(), device_info = %s WHERE id = %s",
                            (ua_label, existing["id"]),
                        )
                        conn.commit()
                    elif len(devices) >= user["max_devices"]:
                        error = f"وصل هذا الحساب للحد الأقصى ({user['max_devices']} جهاز). تواصل مع الإدارة لتصفير الأجهزة."
                        token = None
                    else:
                        token = cookie_token or secrets.token_hex(24)
                        cur.execute(
                            """
                            INSERT INTO user_devices (user_id, device_token, device_info, last_seen)
                            VALUES (%s, %s, %s, NOW())
                            ON CONFLICT (user_id, device_token)
                            DO UPDATE SET last_seen = NOW(), device_info = EXCLUDED.device_info
                            """,
                            (user["id"], token, ua_label),
                        )
                        conn.commit()

                    if not error and token:
                        session["user_id"] = user["id"]
                        session["username"] = user["username"]
                        session["device_token"] = token
                        resp = _dev_make_response(redirect(next_url))
                        return _dev_set_cookie(resp, token)
            finally:
                try:
                    if cur:
                        cur.close()
                except Exception:
                    pass
                try:
                    if conn:
                        conn.close()
                except Exception:
                    pass

    return render_template("login.html", error=error, next_url=next_url)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/admin", methods=["GET", "POST"])
def admin_panel():
    if not session.get("is_admin"):
        error = None
        if request.method == "POST":
            pwd = request.form.get("admin_password", "")
            if secrets.compare_digest(pwd, ADMIN_PASSWORD):
                session["is_admin"] = True
                return redirect("/admin")
            else:
                error = "كلمة مرور الأدمن غير صحيحة."
        return render_template("admin.html", authenticated=False, error=error)

    msg = None
    if request.method == "POST":
        action = request.form.get("action")
        conn = get_db()
        cur = conn.cursor()

        if action == "create":
            client_name = request.form.get("client_name", "").strip() or "مشترك VIP"
            username = request.form.get("username", "").strip()
            if not username:
                username = "vip_" + "".join(secrets.choice(string.digits) for _ in range(5))
            raw_pwd = request.form.get("password", "").strip()
            if not raw_pwd:
                raw_pwd = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
            days = int(request.form.get("days", 30))
            max_devices = int(request.form.get("max_devices", 1))
            expires_at = datetime.now(timezone.utc) + timedelta(days=days)

            try:
                cur.execute("""
                    INSERT INTO users (client_name, username, password_hash, plain_password, expires_at, max_devices)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (client_name, username, generate_password_hash(raw_pwd), raw_pwd, expires_at, max_devices))
                conn.commit()
                msg = f"تم إنشاء الحساب بنجاح! اليوزر: {username} | الباسوورد: {raw_pwd}"
            except Exception as e:
                conn.rollback()
                msg = f"خطأ (ربما اسم المستخدم مستخدم مسبقاً): {e}"

        elif action == "extend":
            uid = int(request.form.get("user_id"))
            add_days = int(request.form.get("days", 30))
            cur.execute("SELECT expires_at FROM users WHERE id = %s", (uid,))
            row = cur.fetchone()
            if row:
                base = max(row["expires_at"], datetime.now(timezone.utc))
                new_exp = base + timedelta(days=add_days)
                cur.execute("UPDATE users SET expires_at = %s, is_active = TRUE WHERE id = %s", (new_exp, uid))
                conn.commit()
                msg = f"تم تمديد الاشتراك +{add_days} يوم."

        elif action == "toggle":
            uid = int(request.form.get("user_id"))
            cur.execute("UPDATE users SET is_active = NOT is_active WHERE id = %s", (uid,))
            conn.commit()
            msg = "تم تحديث حالة الحساب."

        elif action == "reset_devices":
            uid = int(request.form.get("user_id"))
            cur.execute("DELETE FROM user_devices WHERE user_id = %s", (uid,))
            conn.commit()
            msg = "تم تصفير الأجهزة المربوطة بهذا الحساب."

        elif action == "update_devices":
            uid = int(request.form.get("user_id"))
            new_max = max(1, int(request.form.get("max_devices", 1)))
            cur.execute("UPDATE users SET max_devices = %s WHERE id = %s", (new_max, uid))
            conn.commit()
            msg = f"تم تعديل الحد الأقصى للأجهزة إلى {new_max}."

        elif action == "delete":
            uid = int(request.form.get("user_id"))
            cur.execute("DELETE FROM users WHERE id = %s", (uid,))
            conn.commit()
            msg = "تم حذف الحساب نهائياً."

        cur.close()
        conn.close()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.*,
               (SELECT COUNT(*) FROM user_devices d WHERE d.user_id = u.id) AS active_devices
        FROM users u
        ORDER BY u.created_at DESC
    """)
    users = cur.fetchall()
    cur.close()
    conn.close()

    now = datetime.now(timezone.utc)
    for u in users:
        delta = u["expires_at"] - now
        u["days_left"] = max(0, delta.days) if delta.total_seconds() > 0 else -1

    ensure_live_table()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, title, match_time, embed_url FROM live_matches ORDER BY id DESC")
    matches = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("admin.html", matches=matches, authenticated=True, users=users, msg=msg)

@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect("/")

@app.route("/", methods=["GET"])
def movies_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")

    if watch_id:
        ok, info = check_subscription_access()
        if not ok:
            return redirect(url_for("login", next=request.full_path))

    movies = []
    if query:
        url = f"https://api.themoviedb.org/3/search/movie?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأفلام: {query}"
        movies = filter_movies(requests.get(url).json().get("results", []))
    else:
        title_header = "أحدث وأشهر الأفلام"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/movie/popular?api_key={API_KEY}&language=ar&page={page}"
            movies.extend(requests.get(url).json().get("results", []))
    movies = filter_movies(movies)

    return render_template(
        "index.html",
        items=movies,
        featured=pick_featured(movies),
        title_header=title_header,
        watch_id=watch_id,
        media_type="movie",
        current_user=session.get("username")
    )

@app.route("/tv", methods=["GET"])
def tv_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    season = request.args.get("s", default=1, type=int)
    episode = request.args.get("e", default=1, type=int)

    if watch_id:
        ok, info = check_subscription_access()
        if not ok:
            return redirect(url_for("login", next=request.full_path))

    shows = []
    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن المسلسلات: {query}"
        shows = requests.get(url).json().get("results", [])
    else:
        title_header = "أحدث وأشهر المسلسلات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/tv/popular?api_key={API_KEY}&language=ar&page={page}"
            shows.extend(requests.get(url).json().get("results", []))

    seasons, episodes_count = get_tv_seasons(watch_id, season) if watch_id else ([], 1)
    return render_template(
        "index.html",
        items=shows,
        featured=pick_featured(shows),
        title_header=title_header,
        watch_id=watch_id,
        media_type="tv",
        seasons=seasons,
        selected_season=season,
        selected_episode=episode,
        episodes_count=episodes_count,
        current_user=session.get("username")
    )

@app.route("/anime", methods=["GET"])
def anime_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    season = request.args.get("s", default=1, type=int)
    episode = request.args.get("e", default=1, type=int)

    if watch_id:
        ok, info = check_subscription_access()
        if not ok:
            return redirect(url_for("login", next=request.full_path))

    animes = []
    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأنمي: {query}"
        results = requests.get(url).json().get("results", [])
        animes = [item for item in results if 16 in item.get("genre_ids", []) and item.get("original_language") == "ja"]
    else:
        title_header = "أحدث وأشهر الأنميات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/discover/tv?api_key={API_KEY}&language=ar&with_genres=16&with_original_language=ja&sort_by=popularity.desc&page={page}"
            animes.extend(requests.get(url).json().get("results", []))

    seasons, episodes_count = get_tv_seasons(watch_id, season) if watch_id else ([], 1)
    return render_template(
        "index.html",
        items=animes,
        featured=pick_featured(animes),
        title_header=title_header,
        watch_id=watch_id,
        media_type="anime",
        seasons=seasons,
        selected_season=season,
        selected_episode=episode,
        episodes_count=episodes_count,
        current_user=session.get("username")
    )


def ensure_live_table():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS live_matches (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            match_time TEXT,
            embed_url TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

@app.route("/admin/add_match", methods=["POST"])
def admin_add_match():
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    ensure_live_table()
    title = request.form.get("title", "").strip()
    match_time = request.form.get("match_time", "").strip()
    embed_url = request.form.get("embed_url", "").strip()
    if title and embed_url:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT INTO live_matches (title, match_time, embed_url) VALUES (%s, %s, %s)", (title, match_time, embed_url))
        conn.commit()
        cur.close()
        conn.close()
    return redirect(url_for("admin_panel"))

@app.route("/admin/delete_match/<int:match_id>", methods=["POST"])
def admin_delete_match(match_id):
    if not session.get("is_admin"):
        return redirect(url_for("login"))
    ensure_live_table()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM live_matches WHERE id = %s", (match_id,))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("admin_panel"))



# === YAMAN SPORT ROUTES ===
import sports_service as _sports_service

def _yaman_live_allowed():
    return any(session.get(k) for k in ['account', 'client_id', 'device_token', 'is_admin', 'logged_in', 'uid', 'user', 'user_id', 'username', 'vip_user'])

def _yaman_load_db_streams():
    rows = []
    conn = None
    cur = None
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS live_matches (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                match_time TEXT,
                embed_url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        cur.execute("SELECT id, title, match_time, embed_url FROM live_matches ORDER BY id DESC")
        for r in (cur.fetchall() or []):
            if isinstance(r, dict):
                rows.append({
                    "id": r.get("id"),
                    "title": r.get("title") or "",
                    "match_time": r.get("match_time") or "",
                    "embed_url": r.get("embed_url") or "",
                })
            else:
                rows.append({
                    "id": r[0],
                    "title": r[1] or "",
                    "match_time": r[2] or "",
                    "embed_url": r[3] or "",
                })
    except Exception as e:
        print("Yaman Sport DB load error:", e)
    finally:
        try:
            if cur: cur.close()
        except Exception:
            pass
        try:
            if conn: conn.close()
        except Exception:
            pass
    return rows

@app.route("/live")
def live_page():
    if not _yaman_live_allowed():
        return redirect("/login")
    return render_template("live.html", is_admin=bool(session.get("is_admin")))

@app.route("/api/sports")
def api_sports():
    from flask import jsonify
    if not _yaman_live_allowed():
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    day = request.args.get("day", "today")
    try:
        db_rows = _yaman_load_db_streams()
        payload = _sports_service.get_sports_payload(day, db_rows)
        return jsonify(payload)
    except Exception as e:
        print("Yaman Sport API error:", e)
        return jsonify({"ok": False, "matches": [], "channels": [], "error": str(e)}), 200



# === LIVE FEATURE TOGGLE ===
import os as _live_os
LIVE_ENABLED = _live_os.environ.get("LIVE_ENABLED", "0") == "1"

@app.context_processor
def _inject_live_enabled():
    return {"live_enabled": LIVE_ENABLED}

@app.before_request
def _guard_live_routes():
    if not LIVE_ENABLED:
        if request.path in ("/live", "/live/"):
            return redirect("/")
        if request.path == "/api/sports":
            from flask import jsonify
            return jsonify({"ok": False, "disabled": True, "matches": [], "channels": []}), 404


# === RELICT DISCOVERY API START ===
import json as _rx_json
import os as _rx_os
import time as _rx_time
import urllib.parse as _rx_urlparse
import urllib.request as _rx_urlreq
from flask import jsonify as _rx_jsonify, request as _rx_request

_RX_AUTH_MODE = "key"
def _rx_get_cred():
    return str(globals().get('API_KEY', "") or "")

_rx_cache = {}
_RX_CACHE_TTL = 21600

_RX_TV_GENRE_MAP = {
    "28": "10759",   # Action -> Action & Adventure
    "12": "10759",   # Adventure -> Action & Adventure
    "878": "10765",  # Sci-Fi -> Sci-Fi & Fantasy
    "14": "10765",   # Fantasy -> Sci-Fi & Fantasy
    "10752": "10768" # War -> War & Politics
}

_RX_FEATURED_ACTORS = [
    {"ar": "جينا أورتيغا", "en": "Jenna Ortega"},
    {"ar": "براد بيت", "en": "Brad Pitt"},
    {"ar": "أنجلينا جولي", "en": "Angelina Jolie"},
    {"ar": "ليوناردو دي كابريو", "en": "Leonardo DiCaprio"},
    {"ar": "توم كروز", "en": "Tom Cruise"},
    {"ar": "جوني ديب", "en": "Johnny Depp"},
    {"ar": "سكارليت جوهانسون", "en": "Scarlett Johansson"},
    {"ar": "كيليان مورفي", "en": "Cillian Murphy"},
    {"ar": "زيندايا", "en": "Zendaya"},
    {"ar": "روبرت داوني جونيور", "en": "Robert Downey Jr."},
    {"ar": "ريان غوسلينغ", "en": "Ryan Gosling"},
    {"ar": "كيانو ريفز", "en": "Keanu Reeves"},
    {"ar": "مارغو روبي", "en": "Margot Robbie"},
    {"ar": "توم هولاند", "en": "Tom Holland"},
    {"ar": "إيما ستون", "en": "Emma Stone"},
    {"ar": "دواين جونسون", "en": "Dwayne Johnson"},
    {"ar": "جيسون ستاثام", "en": "Jason Statham"},
    {"ar": "ويل سميث", "en": "Will Smith"},
    {"ar": "آنا دي أرماس", "en": "Ana de Armas"},
    {"ar": "تيموثي شالاميه", "en": "Timothée Chalamet"},
    {"ar": "سيدني سويني", "en": "Sydney Sweeney"},
    {"ar": "مات ديمون", "en": "Matt Damon"},
    {"ar": "دينزل واشنطن", "en": "Denzel Washington"},
    {"ar": "بيدرو باسكال", "en": "Pedro Pascal"},
]

def _rx_tmdb_get(path, params=None):
    params = dict(params or {})
    cred = _rx_get_cred().strip()
    if not cred:
        return None
    mode = _RX_AUTH_MODE
    if mode == "auto":
        mode = "bearer" if cred.startswith("eyJ") else "key"
    headers = {"Accept": "application/json", "User-Agent": "RelictTV/1.0"}
    if mode == "bearer":
        headers["Authorization"] = f"Bearer {cred}"
    else:
        params["api_key"] = cred
    qs = _rx_urlparse.urlencode({k: v for k, v in params.items() if v is not None and v != ""})
    url = f"https://api.themoviedb.org/3{path}?{qs}"
    cache_key = f"{path}?{_rx_urlparse.urlencode(sorted((k, str(v)) for k, v in params.items() if k != 'api_key'))}"
    hit = _rx_cache.get(cache_key)
    now = _rx_time.time()
    if hit and (now - hit[0]) < _RX_CACHE_TTL:
        return hit[1]
    try:
        req = _rx_urlreq.Request(url, headers=headers)
        with _rx_urlreq.urlopen(req, timeout=9) as resp:
            data = _rx_json.loads(resp.read().decode("utf-8"))
        _rx_cache[cache_key] = (now, data)
        return data
    except Exception:
        return None

def _rx_norm_item(raw, default_type="movie"):
    if not raw:
        return None
    mt = raw.get("media_type") or default_type
    if mt not in ("movie", "tv"):
        return None
    poster = raw.get("poster_path") or ""
    if not poster:
        return None
    title = (raw.get("title") if mt == "movie" else raw.get("name")) or raw.get("original_title") or raw.get("original_name") or ""
    date_str = (raw.get("release_date") if mt == "movie" else raw.get("first_air_date")) or ""
    return {
        "id": raw.get("id"),
        "media_type": mt,
        "title": title,
        "year": date_str[:4] if date_str else "",
        "rating": round(float(raw.get("vote_average") or 0), 1),
        "popularity": float(raw.get("popularity") or 0),
        "vote_count": int(raw.get("vote_count") or 0),
        "poster": f"https://image.tmdb.org/t/p/w500{poster}",
        "genre_ids": raw.get("genre_ids") or [],
    }

@app.route("/api/relict/discover")
def _rx_api_discover():
    kind = (_rx_request.args.get("type") or "movie").strip().lower()
    genre = (_rx_request.args.get("genre") or "").strip()
    year = (_rx_request.args.get("year") or "").strip()
    decade = (_rx_request.args.get("decade") or "").strip()
    sort = (_rx_request.args.get("sort") or "popularity.desc").strip()
    if sort not in ("popularity.desc", "vote_average.desc", "release_date.desc"):
        sort = "popularity.desc"
    try:
        page = max(1, min(25, int(_rx_request.args.get("page") or 1)))
    except Exception:
        page = 1

    is_tv = kind in ("tv", "series", "anime")
    endpoint = "/discover/tv" if is_tv else "/discover/movie"
    params = {"language": "ar-SA", "page": page, "include_adult": "false"}

    if sort == "release_date.desc":
        params["sort_by"] = "first_air_date.desc" if is_tv else "primary_release_date.desc"
        params["vote_count.gte"] = "15"
    elif sort == "vote_average.desc":
        params["sort_by"] = "vote_average.desc"
        params["vote_count.gte"] = "120"
    else:
        params["sort_by"] = "popularity.desc"

    g_list = []
    if kind == "anime":
        g_list.append("16")
        params["with_original_language"] = "ja"
    if genre:
        mapped = _RX_TV_GENRE_MAP.get(genre, genre) if is_tv else genre
        if mapped not in g_list:
            g_list.append(mapped)
    if g_list:
        params["with_genres"] = ",".join(g_list)

    if year and year.isdigit() and len(year) == 4:
        if is_tv:
            params["first_air_date_year"] = year
        else:
            params["primary_release_year"] = year
    elif decade and decade.isdigit() and len(decade) == 4:
        y0 = int(decade)
        y1 = y0 + 9
        if is_tv:
            params["first_air_date.gte"] = f"{y0}-01-01"
            params["first_air_date.lte"] = f"{y1}-12-31"
        else:
            params["primary_release_date.gte"] = f"{y0}-01-01"
            params["primary_release_date.lte"] = f"{y1}-12-31"

    data = _rx_tmdb_get(endpoint, params)
    if not data:
        return _rx_jsonify({"ok": False, "items": [], "page": page, "total_pages": 1, "error": "tmdb_unavailable"}), 200

    items = []
    for r in (data.get("results") or []):
        n = _rx_norm_item(r, "tv" if is_tv else "movie")
        if n:
            if kind == "anime":
                n["is_anime"] = True
            items.append(n)

    return _rx_jsonify({
        "ok": True,
        "items": items,
        "page": data.get("page", page),
        "total_pages": min(int(data.get("total_pages", 1) or 1), 25),
    })

@app.route("/api/relict/actors")
def _rx_api_actors():
    q = (_rx_request.args.get("q") or "").strip()
    if q:
        data = _rx_tmdb_get("/search/person", {"query": q, "language": "ar-SA", "include_adult": "false", "page": 1})
        results = []
        for p in ((data or {}).get("results") or [])[:16]:
            prof = p.get("profile_path")
            results.append({
                "id": p.get("id"),
                "name": p.get("name") or "",
                "profile": f"https://image.tmdb.org/t/p/w185{prof}" if prof else "",
                "dept": p.get("known_for_department") or "Acting",
            })
        return _rx_jsonify({"ok": True, "actors": results})

    ck = "__rx_featured_actors_v1__"
    hit = _rx_cache.get(ck)
    now = _rx_time.time()
    if hit and (now - hit[0]) < 86400:
        return _rx_jsonify({"ok": True, "actors": hit[1]})

    out = []
    for a in _RX_FEATURED_ACTORS:
        d = _rx_tmdb_get("/search/person", {"query": a["en"], "language": "en-US", "include_adult": "false", "page": 1})
        rows = (d or {}).get("results") or []
        best = rows[0] if rows else None
        if best:
            prof = best.get("profile_path")
            out.append({
                "id": best.get("id"),
                "name": a["ar"],
                "en": a["en"],
                "profile": f"https://image.tmdb.org/t/p/w185{prof}" if prof else "",
            })
    if out:
        _rx_cache[ck] = (now, out)
    return _rx_jsonify({"ok": True, "actors": out})

@app.route("/api/relict/actor")
def _rx_api_actor():
    pid = (_rx_request.args.get("id") or "").strip()
    name_label = (_rx_request.args.get("name") or "").strip()
    if not pid.isdigit():
        return _rx_jsonify({"ok": False, "error": "invalid_id"}), 400

    info = _rx_tmdb_get(f"/person/{pid}", {"language": "ar-SA"}) or {}
    creds = _rx_tmdb_get(f"/person/{pid}/combined_credits", {"language": "ar-SA"}) or {}
    cast = creds.get("cast") or []
    seen = set()
    movies = []
    tv = []
    for raw in cast:
        mt = raw.get("media_type")
        cid = raw.get("id")
        if mt not in ("movie", "tv") or not cid:
            continue
        key = (mt, cid)
        if key in seen:
            continue
        gids = set(raw.get("genre_ids") or [])
        if mt == "tv" and gids.intersection({10767, 10763, 10764}):
            continue
        norm = _rx_norm_item(raw, mt)
        if not norm:
            continue
        seen.add(key)
        if mt == "movie":
            movies.append(norm)
        else:
            tv.append(norm)

    movies.sort(key=lambda x: (x["popularity"] * 0.7 + x["vote_count"] * 0.02), reverse=True)
    tv.sort(key=lambda x: (x["popularity"] * 0.7 + x["vote_count"] * 0.02), reverse=True)

    prof = info.get("profile_path")
    return _rx_jsonify({
        "ok": True,
        "actor": {
            "id": int(pid),
            "name": name_label or info.get("name") or "",
            "profile": f"https://image.tmdb.org/t/p/w185{prof}" if prof else "",
        },
        "movies": movies[:40],
        "tv": tv[:40],
    })
# === RELICT DISCOVERY API END ===

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
