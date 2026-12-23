import calendar
import csv
import hashlib
import io
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import db
import i18n

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES_PER_TICKET = 10
ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "pdf", "txt", "log", "csv", "docx", "xlsx"}
INLINE_EXT = {"png", "jpg", "jpeg", "gif", "pdf"}
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 10
MAIL_MAX_ATTEMPTS = 5
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
AVATAR_EXT = {"png", "jpg", "jpeg", "webp"}
AVATAR_MAX_BYTES = 2 * 1024 * 1024
PHONE_RE = re.compile(r"\+?[0-9 ()\-]{7,20}")
RESET_MINUTES = 30
COMMON_PASSWORDS = {"123456", "1234567", "12345678", "111111", "123123", "000000",
                    "password", "qwerty", "qwerty123", "abc123", "iloveyou"}


def password_error(pw):
    """Құпиясөз талабы: кемінде 6 таңба, әріп пен сан, жиі кездесетін оңай мәндерсіз."""
    if len(pw) < 6:
        return "Құпиясөз кемінде 6 таңба болуы тиіс"
    if not re.search(r"[^\W\d_]", pw) or not re.search(r"\d", pw):
        return "Құпиясөзде кемінде бір әріп және бір сан болуы тиіс"
    if pw.lower() in COMMON_PASSWORDS:
        return "Бұл құпиясөз тым оңай, басқасын таңдаңыз"
    return None

app = Flask(__name__)


def _asset_version():
    """CSS/JS файлдарының өзгеру уақыты: браузер жаңа файлды кэштен емес, жүктеп алады."""
    try:
        return int(max(os.path.getmtime(os.path.join(app.static_folder, p))
                       for p in ("css/style.css", "js/main.js")))
    except OSError:
        return 0
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "0") == "1"  # HTTPS-те 1
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config["MAX_CONTENT_LENGTH"] = (MAX_FILE_BYTES + 1024 * 1024)
app.config["UPLOAD_DIR"] = os.environ.get("UPLOAD_DIR", "/data/uploads")
app.jinja_env.globals["asset_v"] = _asset_version()
app.config["APP_URL"] = os.environ.get("APP_URL", "http://localhost:8080").rstrip("/")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [app] %(levelname)s %(message)s")
log = logging.getLogger("helpdesk")
LOG_FILE = os.environ.get("LOG_FILE", "/data/app.log")
LOG_LEVELS = ("INFO", "WARNING", "ERROR")
LOG_LINE_RE = re.compile(r"^(\S+ \S+) \[app\] (\w+) (.*)$")
try:
    _file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    _file_handler.setFormatter(logging.Formatter("%(asctime)s [app] %(levelname)s %(message)s"))
    logging.getLogger().addHandler(_file_handler)
except OSError:
    pass

TZ_OFFSET = int(os.environ.get("TZ_OFFSET_HOURS", "5"))

STATUS = {"new": "Жаңа", "in_progress": "Орындалуда", "resolved": "Шешілді", "closed": "Жабылды"}
PRIORITY = {"low": "Төмен", "medium": "Орташа", "high": "Жоғары", "critical": "Шұғыл"}
CATEGORY = {"network": "Желі", "hardware": "Жабдық", "software": "Бағдарлама",
            "access": "Қол жеткізу", "other": "Басқа"}
ROLE = {"employee": "Қызметкер", "tech": "Маман", "admin": "Әкімші"}
OPEN_STATUSES = ("new", "in_progress")
STAFF_ROLES = ("tech", "admin")
PAGE_SIZE = 20
TICKET_TRANSITIONS = {("new", "in_progress"), ("in_progress", "resolved")}
ADMIN_TRANSITIONS = {("in_progress", "new")}
PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
SIGNATURES = {"pdf": (b"%PDF",), "png": (b"\x89PNG\r\n\x1a\n",),
              "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",),
              "gif": (b"GIF87a", b"GIF89a"), "docx": (b"PK\x03\x04",), "xlsx": (b"PK\x03\x04",)}


def get_db():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def is_staff():
    return g.user is not None and g.user["role"] in STAFF_ROLES


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def staff_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        if not is_staff():
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapper


@app.before_request
def load_user():
    g.lang = i18n.get_lang(request.cookies)
    g.user = None
    uid = session.get("user_id")
    if uid:
        g.user = get_db().execute(
            "SELECT id, username, full_name, department, role, email, notify, is_active, phone, avatar "
            "FROM users WHERE id = ?",
            (uid,)).fetchone()
        if g.user is None or not g.user["is_active"]:
            g.user = None
            session.clear()
    if request.method == "POST":
        token = session.get("csrf_token")
        if not token or not secrets.compare_digest(token, request.form.get("csrf_token", "")):
            abort(400)


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


@app.context_processor
def inject_globals():
    lang = g.get("lang", i18n.DEFAULT_LANG)
    return {"user": g.get("user"), "csrf_token": csrf_token, "STATUS": STATUS,
            "PRIORITY": PRIORITY, "CATEGORY": CATEGORY, "ROLE": ROLE, "staff": is_staff(),
            "tr": lambda key, **kw: i18n.translate(key, lang, **kw),
            "lang": lang, "LANGS": i18n.LANGS}


@app.template_filter("dt")
def dt_filter(value):
    if not value:
        return "—"
    return (db.parse(value) + timedelta(hours=TZ_OFFSET)).strftime("%d.%m.%Y %H:%M")


@app.template_filter("hours")
def hours_filter(value):
    if value is None:
        return "—"
    if value < 1:
        return f"{round(value * 60)} мин"
    return f"{value:.1f} сағ"


@app.template_filter("sla_left")
def sla_left_filter(value):
    if not value:
        return "—"
    seconds = (db.parse(value) - db.now_utc()).total_seconds()
    if seconds <= 0:
        return "Мерзімі өтті"
    h, m = divmod(int(seconds // 60), 60)
    return f"{h} сағ {m} мин қалды" if h else f"{m} мин қалды"


@app.template_filter("filesize")
def filesize_filter(value):
    if value < 1024:
        return f"{value} Б"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} КБ"
    return f"{value / 1024 / 1024:.1f} МБ"


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(429)
def error_page(err):
    messages = {400: "Сұрау қате немесе сессия мерзімі өтті",
                403: "Бұл бетке қол жеткізуге рұқсатыңыз жоқ",
                404: "Бет табылмады",
                413: "Жүктелген файл тым үлкен (бір файл ең көбі 5 МБ)",
                429: "Тым көп әрекет. Біраздан соң қайталаңыз"}
    return render_template("error.html", code=err.code, message=messages[err.code]), err.code

def add_event(conn, ticket_id, message, user_id=None, event_type="info", old=None, new=None):
    conn.execute("INSERT INTO events (ticket_id, message, created_at, user_id, event_type, old_value, new_value) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (ticket_id, message, db.fmt(db.now_utc()), user_id, event_type, old, new))


def signature_ok(ext, data):
    """Файл мазмұны кеңейтіміне сәйкес пе? (мысалы, PDF `%PDF`-пен басталады)"""
    if ext in SIGNATURES:
        return data.startswith(SIGNATURES[ext])
    return b"\x00" not in data  # txt, log, csv — мәтін, екілік байт болмауы керек


def count_active_admins(conn, exclude_id):
    return conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1 AND id != ?",
                        (exclude_id,)).fetchone()[0]


def staff_recipients(conn):
    return conn.execute(
        "SELECT id, email, notify FROM users WHERE role IN ('tech','admin')").fetchall()


def user_recipient(conn, user_id):
    if user_id is None:
        return []
    return conn.execute("SELECT id, email, notify FROM users WHERE id = ?", (user_id,)).fetchall()


def queue_mail(conn, recipients, ticket, text, exclude_id=None):
    subject = f"[HelpDesk #{ticket['id']}] {ticket['title']}"
    body = f"{text}\n\nӨтінім #{ticket['id']}: {ticket['title']}\n{app.config['APP_URL']}/tickets/{ticket['id']}\n"
    seen = set()
    for user in recipients:
        email = user["email"]
        if not email or not user["notify"] or user["id"] == exclude_id or email in seen:
            continue
        seen.add(email)
        conn.execute("INSERT INTO notifications (to_email, subject, body, created_at) VALUES (?, ?, ?, ?)",
                     (email, subject, body, db.fmt(db.now_utc())))


def fetch_ticket(ticket_id):
    row = get_db().execute(
        "SELECT t.*, u.full_name AS author, u.department AS author_dept, a.full_name AS assignee "
        "FROM tickets t JOIN users u ON u.id = t.created_by "
        "LEFT JOIN users a ON a.id = t.assigned_to WHERE t.id = ?", (ticket_id,)
    ).fetchone()
    if row is None:
        abort(404)
    if not is_staff() and row["created_by"] != g.user["id"]:
        abort(404)
    return row


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("dashboard")


def clean_filename(name):
    name = name.replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    return name[:120] or "file"


def login_key(username):
    return f"{username}|{request.remote_addr}"


def is_locked(conn, key):
    since = db.fmt(db.now_utc() - timedelta(minutes=LOCK_MINUTES))
    count = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE key = ? AND created_at >= ?",
                         (key, since)).fetchone()[0]
    return count >= MAX_FAILED_LOGINS

@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        conn = get_db()
        username = request.form.get("username", "").strip().lower()[:64]
        password = request.form.get("password", "")
        key = login_key(username)
        if is_locked(conn, key):
            log.warning("login blocked: %s", key)
            flash(f"Тым көп сәтсіз әрекет. {LOCK_MINUTES} минуттан соң қайталаңыз", "error")
            return render_template("login.html"), 429
        row = conn.execute("SELECT * FROM users WHERE username = ? OR email = ?",
                           (username, username)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            if not row["is_active"]:
                flash("Бұл аккаунт бұғатталған. Әкімшіге хабарласыңыз", "error")
                return render_template("login.html"), 403
            conn.execute("DELETE FROM login_attempts WHERE key = ?", (key,))
            conn.commit()
            session.clear()
            session.permanent = True
            session["user_id"] = row["id"]
            log.info("login ok: %s", username)
            return redirect(safe_next(request.args.get("next")))
        conn.execute("INSERT INTO login_attempts (key, created_at) VALUES (?, ?)",
                     (key, db.fmt(db.now_utc())))
        conn.commit()
        log.warning("login failed: %s", key)
        flash("Логин немесе құпиясөз қате", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        full_name = request.form.get("full_name", "").strip()
        department = request.form.get("department", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        error = None
        if not re.fullmatch(r"[a-z0-9_]{3,32}", username):
            error = "Логин: 3–32 таңба, тек латын әріптері, сандар және _"
        elif not 3 <= len(full_name) <= 80:
            error = "Аты-жөніңізді толық енгізіңіз"
        elif len(department) > 80:
            error = "Бөлім атауы тым ұзын"
        elif not EMAIL_RE.fullmatch(email) or len(email) > 120:
            error = "Email мекенжайын дұрыс енгізіңіз"
        elif (pw_error := password_error(password)):
            error = pw_error
        elif password != confirm:
            error = "Құпиясөздер сәйкес келмейді"
        conn = get_db()
        if not error and conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            error = "Бұл логин бос емес"
        if error:
            flash(error, "error")
        else:
            conn.execute(
                "INSERT INTO users (username, password_hash, full_name, department, role, created_at, email) "
                "VALUES (?, ?, ?, ?, 'employee', ?, ?)",
                (username, generate_password_hash(password), full_name, department,
                 db.fmt(db.now_utc()), email))
            conn.commit()
            log.info("registered: %s", username)
            flash("Тіркеу сәтті аяқталды. Жүйеге кіріңіз", "success")
            return redirect(url_for("login"))
    return render_template("register.html", form=request.form)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/lang/<code>")
def set_lang(code):
    if code not in {c for c, _ in i18n.LANGS}:
        abort(404)
    resp = redirect(safe_next(request.args.get("next")))
    resp.set_cookie("lang", code, max_age=60 * 60 * 24 * 365, samesite="Lax",
                    secure=app.config["SESSION_COOKIE_SECURE"])
    return resp


def avatar_ok(ext, data):
    """Аватар файлы шынайы сурет пе? (PNG, JPEG немесе WEBP сигнатурасы)"""
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def avatar_dir():
    return os.path.join(app.config["UPLOAD_DIR"], "avatars")


def remove_avatar_file(conn, user_id):
    row = conn.execute("SELECT avatar FROM users WHERE id = ?", (user_id,)).fetchone()
    if row and row["avatar"]:
        try:
            os.remove(os.path.join(avatar_dir(), row["avatar"]))
        except OSError:
            pass
        conn.execute("UPDATE users SET avatar = NULL WHERE id = ?", (user_id,))


@app.route("/avatars/<int:user_id>")
@login_required
def avatar(user_id):
    row = get_db().execute("SELECT avatar FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row or not row["avatar"]:
        abort(404)
    path = os.path.join(avatar_dir(), row["avatar"])
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, max_age=3600)


def profile_avatar_action(conn):
    if request.form.get("action") == "avatar_remove":
        remove_avatar_file(conn, g.user["id"])
        conn.commit()
        flash("Аватар жойылды", "success")
        return
    file = request.files.get("avatar")
    if not file or not file.filename:
        flash("Файлды таңдаңыз", "error")
        return
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    data = file.read(AVATAR_MAX_BYTES + 1)
    if ext not in AVATAR_EXT:
        flash("Аватар тек PNG, JPG немесе WEBP болуы мүмкін", "error")
    elif len(data) > AVATAR_MAX_BYTES:
        flash("Аватар 2 МБ-тан аспауы тиіс", "error")
    elif not avatar_ok(ext, data):
        flash("Файл сурет емес немесе бүлінген", "error")
    else:
        os.makedirs(avatar_dir(), exist_ok=True)
        remove_avatar_file(conn, g.user["id"])
        stored = f"{g.user['id']}_{uuid.uuid4().hex}.{ext}"
        with open(os.path.join(avatar_dir(), stored), "wb") as fh:
            fh.write(data)
        conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (stored, g.user["id"]))
        conn.commit()
        flash("Аватар жаңартылды", "success")


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        conn = get_db()
        row = conn.execute("SELECT id, username, email FROM users WHERE email = ? AND is_active = 1",
                           (email,)).fetchone() if EMAIL_RE.fullmatch(email) else None
        if row:
            token = secrets.token_urlsafe(32)
            now = db.now_utc()
            conn.execute("INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
                         (row["id"], hashlib.sha256(token.encode()).hexdigest(),
                          db.fmt(now + timedelta(minutes=RESET_MINUTES))))
            link = f"{app.config['APP_URL']}/reset/{token}"
            conn.execute("INSERT INTO notifications (to_email, subject, body, created_at) VALUES (?, ?, ?, ?)",
                         (row["email"], "HelpDesk: құпиясөзді қалпына келтіру",
                          f"Сәлем, {row['username']}!\n\nҚұпиясөзді қалпына келтіру сілтемесі "
                          f"({RESET_MINUTES} минут жарамды):\n{link}\n\nЕгер бұл сіз болмасаңыз, хатты елемеңіз.\n",
                          db.fmt(now)))
            conn.commit()
            log.info("password reset requested: %s", row["username"])
        flash(i18n.translate("forgot.sent", g.lang), "success")
        return redirect(url_for("login"))
    return render_template("forgot.html")


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    if g.user:
        return redirect(url_for("dashboard"))
    conn = get_db()
    row = conn.execute(
        "SELECT pr.id, pr.user_id FROM password_resets pr WHERE pr.token_hash = ? "
        "AND pr.used_at IS NULL AND pr.expires_at > ?",
        (hashlib.sha256(token.encode()).hexdigest(), db.fmt(db.now_utc()))).fetchone()
    if request.method == "POST" and row:
        new = request.form.get("new", "")
        confirm = request.form.get("confirm", "")
        if (err := password_error(new)):
            flash(err, "error")
        elif new != confirm:
            flash("Құпиясөздер сәйкес келмейді", "error")
        else:
            now = db.fmt(db.now_utc())
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                         (generate_password_hash(new), row["user_id"]))
            conn.execute("UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL",
                         (now, row["user_id"]))
            conn.commit()
            log.info("password reset done: user_id=%s", row["user_id"])
            flash(i18n.translate("reset.done", g.lang), "success")
            return redirect(url_for("login"))
    return render_template("reset.html", valid=bool(row), token=token)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    conn = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action in ("avatar", "avatar_remove"):
            profile_avatar_action(conn)
        elif action == "info":
            full_name = request.form.get("full_name", "").strip()
            department = request.form.get("department", "").strip()
            email = request.form.get("email", "").strip().lower()
            phone = request.form.get("phone", "").strip()
            notify = 1 if request.form.get("notify") else 0
            if not 3 <= len(full_name) <= 80:
                flash("Аты-жөніңізді толық енгізіңіз", "error")
            elif len(department) > 80:
                flash("Бөлім атауы тым ұзын", "error")
            elif email and (not EMAIL_RE.fullmatch(email) or len(email) > 120):
                flash("Email мекенжайын дұрыс енгізіңіз", "error")
            elif phone and not PHONE_RE.fullmatch(phone):
                flash("Телефон нөмірін дұрыс енгізіңіз (мысалы, +7 777 123 45 67)", "error")
            else:
                conn.execute("UPDATE users SET full_name = ?, department = ?, email = ?, notify = ?, phone = ? "
                             "WHERE id = ?",
                             (full_name, department, email, notify, phone, g.user["id"]))
                conn.commit()
                flash("Профиль сақталды", "success")
        elif action == "password":
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],)).fetchone()
            current = request.form.get("current", "")
            new = request.form.get("new", "")
            confirm = request.form.get("confirm", "")
            if not check_password_hash(row["password_hash"], current):
                flash("Ағымдағы құпиясөз қате", "error")
            elif password_error(new):
                flash(password_error(new), "error")
            elif new != confirm:
                flash("Құпиясөздер сәйкес келмейді", "error")
            else:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                             (generate_password_hash(new), g.user["id"]))
                conn.commit()
                log.info("password changed: %s", g.user["username"])
                flash("Құпиясөз өзгертілді", "success")
        else:
            abort(400)
        return redirect(url_for("profile"))
    return render_template("profile.html")

@app.route("/")
@login_required
def dashboard():
    conn = get_db()
    where, params = ("", ())
    if not is_staff():
        where, params = ("WHERE t.created_by = ?", (g.user["id"],))
    counts = conn.execute(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(t.status = 'new'), 0) AS new, "
        "COALESCE(SUM(t.status = 'in_progress'), 0) AS in_progress, "
        "COALESCE(SUM(t.status = 'resolved'), 0) AS resolved, "
        "COALESCE(SUM(t.status = 'closed'), 0) AS closed, "
        "COALESCE(SUM(t.is_overdue = 1), 0) AS overdue "
        f"FROM tickets t {where}", params).fetchone()
    recent = conn.execute(
        "SELECT t.*, u.full_name AS author, a.full_name AS assignee FROM tickets t "
        "JOIN users u ON u.id = t.created_by LEFT JOIN users a ON a.id = t.assigned_to "
        f"{where} ORDER BY t.created_at DESC LIMIT 6", params).fetchall()
    mine = None
    worker = None
    pending_mail = 0
    if is_staff():
        mine = conn.execute(
            "SELECT COUNT(*) FROM tickets WHERE assigned_to = ? AND status IN ('new','in_progress')",
            (g.user["id"],)).fetchone()[0]
        worker = conn.execute("SELECT * FROM worker_status WHERE id = 1").fetchone()
        pending_mail = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE sent_at IS NULL AND attempts < ?",
            (MAIL_MAX_ATTEMPTS,)).fetchone()[0]
    # 14 күндік график: күн бойынша құрылған өтінімдер (бос күндер 0)
    today = db.now_utc().date()
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    since = db.fmt(datetime.combine(days[0], datetime.min.time()))
    cond = "t.created_at >= ?"
    day_where = f"{where} AND {cond}" if where else f"WHERE {cond}"
    rows = conn.execute(
        f"SELECT substr(t.created_at, 1, 10) AS day, COUNT(*) AS n FROM tickets t {day_where} "
        "GROUP BY day", params + (since,)).fetchall()
    by_day = {r["day"]: r["n"] for r in rows}
    series = [{"label": d.strftime("%d.%m"), "n": by_day.get(d.isoformat(), 0)} for d in days]
    peak = max((x["n"] for x in series), default=0) or 1
    for x in series:
        x["pct"] = round(x["n"] * 100 / peak)
    total = counts["total"] or 0
    status_bars = [
        {"key": k, "label": STATUS[k], "n": counts[k], "pct": round(counts[k] * 100 / total) if total else 0}
        for k in ("new", "in_progress", "resolved", "closed")
    ]
    return render_template("dashboard.html", counts=counts, recent=recent, mine=mine,
                           worker=worker, pending_mail=pending_mail,
                           series=series, status_bars=status_bars)

def filter_values():
    return {"status": request.args.get("status", ""), "priority": request.args.get("priority", ""),
            "category": request.args.get("category", ""), "scope": request.args.get("scope", ""),
            "q": request.args.get("q", "").strip()[:100]}


def query_tickets(limit, offset=0):
    f = filter_values()
    sql = ("SELECT t.*, u.full_name AS author, u.department AS author_dept, a.full_name AS assignee "
           "FROM tickets t JOIN users u ON u.id = t.created_by "
           "LEFT JOIN users a ON a.id = t.assigned_to WHERE 1=1")
    params = []
    if not is_staff():
        sql += " AND t.created_by = ?"
        params.append(g.user["id"])
    elif f["scope"] == "mine":
        sql += " AND t.assigned_to = ?"
        params.append(g.user["id"])
    elif f["scope"] == "unassigned":
        sql += " AND t.assigned_to IS NULL AND t.status IN ('new','in_progress')"
    elif f["scope"] == "overdue":
        sql += " AND t.is_overdue = 1"
    if f["status"] in STATUS:
        sql += " AND t.status = ?"
        params.append(f["status"])
    if f["priority"] in PRIORITY:
        sql += " AND t.priority = ?"
        params.append(f["priority"])
    if f["category"] in CATEGORY:
        sql += " AND t.category = ?"
        params.append(f["category"])
    if f["q"]:
        sql += " AND (t.title LIKE ? OR t.description LIKE ?)"
        params += [f"%{f['q']}%", f"%{f['q']}%"]
    sql += (" ORDER BY CASE t.status WHEN 'new' THEN 0 WHEN 'in_progress' THEN 1 "
            "WHEN 'resolved' THEN 2 ELSE 3 END, "
            "CASE t.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, "
            "t.created_at DESC LIMIT ? OFFSET ?")
    params += [limit, offset]
    return get_db().execute(sql, params).fetchall(), f


@app.route("/tickets")
@login_required
def tickets():
    page = max(request.args.get("page", 1, type=int) or 1, 1)
    rows, f = query_tickets(PAGE_SIZE + 1, (page - 1) * PAGE_SIZE)
    has_next = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]

    def page_url(p):
        args = request.args.to_dict()
        args["page"] = p
        return url_for("tickets", **args)

    return render_template("tickets.html", rows=rows, f=f, page=page,
                           prev_url=page_url(page - 1) if page > 1 else None,
                           next_url=page_url(page + 1) if has_next else None)


def csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text and text[0] in "=+-@\t\r" else text


@app.route("/tickets/export.csv")
@staff_required
def tickets_export():
    rows, _ = query_tickets(5000)
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(["ID", "Тақырып", "Санат", "Басымдылық", "Статус", "Автор", "Бөлім", "Орындаушы",
                     "Орналасқан жері", "Құрылды", "SLA мерзімі", "Шешілді", "Орындау уақыты (сағ)",
                     "Мерзімі өткен", "Шешім"])
    offset = timedelta(hours=TZ_OFFSET)

    def local(value):
        return (db.parse(value) + offset).strftime("%Y-%m-%d %H:%M") if value else ""

    for r in rows:
        spent = ""
        if r["resolved_at"]:
            spent = round((db.parse(r["resolved_at"]) - db.parse(r["created_at"])).total_seconds() / 3600, 2)
        writer.writerow([csv_safe(v) for v in [
            r["id"], r["title"], CATEGORY[r["category"]], PRIORITY[r["priority"]], STATUS[r["status"]],
            r["author"], r["author_dept"], r["assignee"] or "", r["location"], local(r["created_at"]),
            local(r["due_at"]), local(r["resolved_at"]), spent, "иә" if r["is_overdue"] else "жоқ",
            r["resolution"]]])
    filename = f"tickets-{(db.now_utc() + offset).strftime('%Y%m%d-%H%M')}.csv"
    return Response("﻿" + buffer.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@app.route("/tickets/new", methods=["GET", "POST"])
@login_required
def ticket_new():
    form = {"title": "", "description": "", "category": "network", "priority": "medium", "location": ""}
    if request.method == "POST":
        for key in form:
            form[key] = request.form.get(key, "").strip()
        error = None
        if not 5 <= len(form["title"]) <= 120:
            error = "Тақырып 5–120 таңба аралығында болуы тиіс"
        elif not 10 <= len(form["description"]) <= 4000:
            error = "Сипаттама 10–4000 таңба аралығында болуы тиіс"
        elif form["category"] not in CATEGORY:
            error = "Санатты таңдаңыз"
        elif form["priority"] not in PRIORITY:
            error = "Басымдылықты таңдаңыз"
        elif len(form["location"]) > 100:
            error = "Орналасқан жер тым ұзын"
        if error:
            flash(error, "error")
        else:
            conn = get_db()
            now = db.now_utc()
            due = now + timedelta(hours=db.SLA_HOURS[form["priority"]])
            cur = conn.execute(
                "INSERT INTO tickets (title, description, category, priority, status, location, created_by, "
                "created_at, updated_at, due_at) VALUES (?, ?, ?, ?, 'new', ?, ?, ?, ?, ?)",
                (form["title"], form["description"], form["category"], form["priority"], form["location"],
                 g.user["id"], db.fmt(now), db.fmt(now), db.fmt(due)))
            ticket = {"id": cur.lastrowid, "title": form["title"]}
            add_event(conn, cur.lastrowid, "Өтінім құрылды")
            queue_mail(conn, staff_recipients(conn), ticket,
                       f"Жаңа өтінім түсті ({CATEGORY[form['category']]}, {PRIORITY[form['priority']]}). "
                       f"Автор: {g.user['full_name']}", exclude_id=g.user["id"])
            queue_mail(conn, [g.user], ticket, "Өтініміңіз қабылданды. Мамандар жақын арада қарайды.")
            conn.commit()
            log.info("ticket created: #%s by %s", cur.lastrowid, g.user["username"])
            flash("Өтінім қабылданды", "success")
            return redirect(url_for("ticket_detail", ticket_id=cur.lastrowid))
    return render_template("ticket_new.html", form=form, sla=db.SLA_HOURS)


@app.route("/tickets/<int:ticket_id>")
@login_required
def ticket_detail(ticket_id):
    conn = get_db()
    ticket = fetch_ticket(ticket_id)
    comments = conn.execute(
        "SELECT c.*, u.full_name, u.role FROM comments c JOIN users u ON u.id = c.user_id "
        "WHERE c.ticket_id = ? ORDER BY c.created_at, c.id", (ticket_id,)).fetchall()
    events = conn.execute(
        "SELECT * FROM events WHERE ticket_id = ? ORDER BY created_at, id", (ticket_id,)).fetchall()
    attachments = conn.execute(
        "SELECT a.*, u.full_name FROM attachments a JOIN users u ON u.id = a.user_id "
        "WHERE a.ticket_id = ? ORDER BY a.id", (ticket_id,)).fetchall()
    staff_users = conn.execute(
        "SELECT id, full_name FROM users WHERE role IN ('tech','admin') ORDER BY full_name").fetchall()
    spent = None
    if ticket["resolved_at"]:
        spent = (db.parse(ticket["resolved_at"]) - db.parse(ticket["created_at"])).total_seconds() / 3600
    return render_template("ticket_detail.html", t=ticket, comments=comments, events=events,
                           attachments=attachments, staff_users=staff_users, spent=spent,
                           is_owner=ticket["created_by"] == g.user["id"],
                           inline_ext=INLINE_EXT, max_files=MAX_FILES_PER_TICKET)


@app.route("/tickets/<int:ticket_id>/comment", methods=["POST"])
@login_required
def ticket_comment(ticket_id):
    t = fetch_ticket(ticket_id)
    body = request.form.get("body", "").strip()
    if not 1 <= len(body) <= 2000:
        flash("Пікір 1–2000 таңба аралығында болуы тиіс", "error")
    else:
        conn = get_db()
        now = db.fmt(db.now_utc())
        conn.execute("INSERT INTO comments (ticket_id, user_id, body, created_at) VALUES (?, ?, ?, ?)",
                     (ticket_id, g.user["id"], body, now))
        conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now, ticket_id))
        text = f"Жаңа пікір ({g.user['full_name']}):\n{body}"
        if t["created_by"] == g.user["id"]:
            recipients = user_recipient(conn, t["assigned_to"]) or staff_recipients(conn)
        else:
            recipients = user_recipient(conn, t["created_by"])
        queue_mail(conn, recipients, t, text, exclude_id=g.user["id"])
        conn.commit()
    return redirect(url_for("ticket_detail", ticket_id=ticket_id) + "#comments")


@app.route("/tickets/<int:ticket_id>/update", methods=["POST"])
@staff_required
def ticket_update(ticket_id):
    t = fetch_ticket(ticket_id)
    is_admin = g.user["role"] == "admin"
    if not is_admin and t["assigned_to"] != g.user["id"]:
        abort(403)  
    conn = get_db()
    status = request.form.get("status", t["status"])
    priority = request.form.get("priority", t["priority"])
    resolution = request.form.get("resolution", "").strip()[:4000]
    assigned_raw = request.form.get("assigned_to", "")
    if status not in STATUS or priority not in PRIORITY:
        abort(400)
    if status != t["status"]:
        pair = (t["status"], status)
        if pair in ADMIN_TRANSITIONS and not is_admin:
            abort(403)
        if pair not in TICKET_TRANSITIONS and pair not in ADMIN_TRANSITIONS:
            flash(f"«{STATUS[t['status']]}» → «{STATUS[status]}» ауысуына рұқсат жоқ", "error")
            return redirect(url_for("ticket_detail", ticket_id=ticket_id))
    if PRIORITY_RANK[priority] < PRIORITY_RANK[t["priority"]] and not is_admin:
        flash("Басымдылықты төмендетуге тек әкімші құқылы", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))
    if status == "resolved" and not resolution:
        flash("Шешілген өтінімге шешім сипаттамасы міндетті", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))

    assigned = None
    if assigned_raw.isdigit():
        found = conn.execute("SELECT id FROM users WHERE id = ? AND role IN ('tech','admin') AND is_active = 1",
                             (int(assigned_raw),)).fetchone()
        assigned = found["id"] if found else None
    if assigned is None and status == "in_progress":
        assigned = g.user["id"]
    if status == "new":
        assigned = None
    if assigned != t["assigned_to"] and not is_admin:
        abort(403)  

    now_dt = db.now_utc()
    now = db.fmt(now_dt)
    resolved_at, closed_at = t["resolved_at"], t["closed_at"]
    if status == "resolved":
        resolved_at, closed_at = resolved_at or now, None
    else:
        resolved_at, closed_at = None, None
    due_at = t["due_at"]
    if priority != t["priority"]:
        due_at = db.fmt(db.parse(t["created_at"]) + timedelta(hours=db.SLA_HOURS[priority]))
    overdue = int(status in OPEN_STATUSES and due_at < now)

    changes = []
    uid = g.user["id"]
    if status != t["status"]:
        message = f"Статус: {STATUS[t['status']]} → {STATUS[status]}"
        add_event(conn, ticket_id, message, user_id=uid, event_type="status", old=t["status"], new=status)
        changes.append(message)
    if priority != t["priority"]:
        message = f"Басымдылық: {PRIORITY[t['priority']]} → {PRIORITY[priority]}"
        add_event(conn, ticket_id, message, user_id=uid, event_type="priority", old=t["priority"], new=priority)
        changes.append(message)
    if assigned != t["assigned_to"]:
        name = conn.execute("SELECT full_name FROM users WHERE id = ?", (assigned,)).fetchone()
        add_event(conn, ticket_id, f"Орындаушы: {name['full_name'] if name else 'тағайындалмаған'}",
                  user_id=uid, event_type="assign", old=str(t["assigned_to"] or ""), new=str(assigned or ""))
        if assigned:
            queue_mail(conn, user_recipient(conn, assigned), t,
                       "Сізге өтінім тағайындалды.", exclude_id=uid)
    if changes:
        text = "Өтінім жаңартылды:\n" + "\n".join(changes)
        if status == "resolved" and resolution:
            text += f"\n\nШешім:\n{resolution}"
        queue_mail(conn, user_recipient(conn, t["created_by"]), t, text, exclude_id=uid)
    conn.execute(
        "UPDATE tickets SET status = ?, priority = ?, assigned_to = ?, resolution = ?, resolved_at = ?, "
        "closed_at = ?, due_at = ?, is_overdue = ?, updated_at = ? WHERE id = ?",
        (status, priority, assigned, resolution, resolved_at, closed_at, due_at, overdue, now, ticket_id))
    conn.commit()
    log.info("ticket updated: #%s by %s %s", ticket_id, g.user["username"], changes)
    flash("Өтінім жаңартылды", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


@app.route("/tickets/<int:ticket_id>/assign", methods=["POST"])
@staff_required
def ticket_assign(ticket_id):
    t = fetch_ticket(ticket_id)
    conn = get_db()
    now = db.fmt(db.now_utc())
    cur = conn.execute(
        "UPDATE tickets SET assigned_to = ?, status = 'in_progress', updated_at = ? "
        "WHERE id = ? AND assigned_to IS NULL AND status = 'new'",
        (g.user["id"], now, ticket_id))
    if cur.rowcount == 0:
        resp = redirect(url_for("ticket_detail", ticket_id=ticket_id))
        flash("Тикетті басқа маман алды немесе ол қазір өзгерді", "error")
        resp.status_code = 409
        return resp
    add_event(conn, ticket_id, f"Орындаушы: {g.user['full_name']}", user_id=g.user["id"],
              event_type="assign", new=str(g.user["id"]))
    add_event(conn, ticket_id, f"Статус: {STATUS['new']} → {STATUS['in_progress']}", user_id=g.user["id"],
              event_type="status", old="new", new="in_progress")
    queue_mail(conn, user_recipient(conn, t["created_by"]), t,
               "Өтінішіңіз маманға алынды, жұмыс басталды.", exclude_id=g.user["id"])
    conn.commit()
    flash("Өтінім сізге тағайындалды", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


@app.route("/tickets/<int:ticket_id>/confirm", methods=["POST"])
@login_required
def ticket_confirm(ticket_id):
    t = fetch_ticket(ticket_id)
    if t["created_by"] != g.user["id"] or t["status"] != "resolved":
        abort(403)
    conn = get_db()
    now = db.fmt(db.now_utc())
    conn.execute("UPDATE tickets SET status = 'closed', closed_at = ?, updated_at = ? WHERE id = ?",
                 (now, now, ticket_id))
    add_event(conn, ticket_id, "Қызметкер шешімді растады, өтінім жабылды", user_id=g.user["id"],
              event_type="status", old="resolved", new="closed")
    queue_mail(conn, user_recipient(conn, t["assigned_to"]), t, "Қызметкер шешімді растады, өтінім жабылды.")
    conn.commit()
    flash("Өтінім жабылды", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))


@app.route("/tickets/<int:ticket_id>/reopen", methods=["POST"])
@login_required
def ticket_reopen(ticket_id):
    t = fetch_ticket(ticket_id)
    if t["created_by"] != g.user["id"] or t["status"] not in ("resolved", "closed"):
        abort(403)
    if t["status"] == "closed" and db.parse(t["closed_at"]) < db.now_utc() - timedelta(days=7):
        flash("Жабылғаннан кейін 7 күн өтті, өтінімді қайта ашу мүмкін емес", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))
    conn = get_db()
    now = db.fmt(db.now_utc())
    new_status = "in_progress" if t["assigned_to"] else "new"
    overdue = int(t["due_at"] < now)
    conn.execute("UPDATE tickets SET status = ?, resolved_at = NULL, closed_at = NULL, is_overdue = ?, "
                 "updated_at = ? WHERE id = ?", (new_status, overdue, now, ticket_id))
    add_event(conn, ticket_id, "Өтінім қайта ашылды", user_id=g.user["id"], event_type="status",
              old=t["status"], new=new_status)
    queue_mail(conn, user_recipient(conn, t["assigned_to"]) or staff_recipients(conn), t,
               "Қызметкер өтінімді қайта ашты: мәселе шешілмеген.")
    conn.commit()
    flash("Өтінім қайта ашылды", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id))

@app.route("/tickets/<int:ticket_id>/attachments", methods=["POST"])
@login_required
def attachment_upload(ticket_id):
    fetch_ticket(ticket_id)
    conn = get_db()
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        flash("Файл таңдаңыз", "error")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id) + "#attachments")
    count = conn.execute("SELECT COUNT(*) FROM attachments WHERE ticket_id = ?", (ticket_id,)).fetchone()[0]
    saved = 0
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    for item in files:
        name = clean_filename(item.filename)
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if count >= MAX_FILES_PER_TICKET:
            flash(f"Бір өтінімге ең көбі {MAX_FILES_PER_TICKET} файл тіркеуге болады", "error")
            break
        if ext not in ALLOWED_EXT:
            flash(f"«{name}»: бұл файл түріне рұқсат жоқ", "error")
            continue
        data = item.read(MAX_FILE_BYTES + 1)
        if not data:
            flash(f"«{name}»: файл бос", "error")
            continue
        if len(data) > MAX_FILE_BYTES:
            flash(f"«{name}»: файл 5 МБ-тан үлкен", "error")
            continue
        if not signature_ok(ext, data):
            flash(f"«{name}»: файл мазмұны оның түріне сәйкес келмейді", "error")
            continue
        stored = f"{uuid.uuid4().hex}.{ext}"
        with open(os.path.join(app.config["UPLOAD_DIR"], stored), "wb") as handle:
            handle.write(data)
        conn.execute("INSERT INTO attachments (ticket_id, user_id, original_name, stored_name, size, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (ticket_id, g.user["id"], name, stored, len(data), db.fmt(db.now_utc())))
        add_event(conn, ticket_id, f"Файл тіркелді: {name}", user_id=g.user["id"], event_type="attach", new=name)
        count += 1
        saved += 1
    conn.commit()
    if saved:
        log.info("attachments saved: ticket #%s count=%d by %s", ticket_id, saved, g.user["username"])
        flash(f"Тіркелген файлдар: {saved}", "success")
    return redirect(url_for("ticket_detail", ticket_id=ticket_id) + "#attachments")


def fetch_attachment(attachment_id):
    row = get_db().execute("SELECT * FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
    if row is None:
        abort(404)
    fetch_ticket(row["ticket_id"])
    return row


@app.route("/attachments/<int:attachment_id>")
@login_required
def attachment_download(attachment_id):
    row = fetch_attachment(attachment_id)
    path = os.path.join(app.config["UPLOAD_DIR"], row["stored_name"])
    if not os.path.isfile(path):
        abort(404)
    ext = row["stored_name"].rsplit(".", 1)[-1]
    inline = request.args.get("inline") == "1" and ext in INLINE_EXT
    return send_file(path, as_attachment=not inline, download_name=row["original_name"])


@app.route("/attachments/<int:attachment_id>/delete", methods=["POST"])
@login_required
def attachment_delete(attachment_id):
    row = fetch_attachment(attachment_id)
    if not is_staff() and row["user_id"] != g.user["id"]:
        abort(403)
    conn = get_db()
    conn.execute("DELETE FROM attachments WHERE id = ?", (attachment_id,))
    add_event(conn, row["ticket_id"], f"Файл өшірілді: {row['original_name']}")
    conn.commit()
    try:
        os.remove(os.path.join(app.config["UPLOAD_DIR"], row["stored_name"]))
    except FileNotFoundError:
        pass
    flash("Файл өшірілді", "success")
    return redirect(url_for("ticket_detail", ticket_id=row["ticket_id"]) + "#attachments")

@app.route("/kb")
@login_required
def kb():
    q = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "")
    sql = ("SELECT id, title, description, category, priority, resolution, resolved_at, created_at "
           "FROM tickets WHERE status IN ('resolved','closed') AND resolution <> ''")
    params = []
    if category in CATEGORY:
        sql += " AND category = ?"
        params.append(category)
    if q:
        sql += " AND (title LIKE ? OR description LIKE ? OR resolution LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY resolved_at DESC LIMIT 100"
    rows = get_db().execute(sql, params).fetchall()
    return render_template("kb.html", rows=rows, q=q, category=category)

def build_stats(conn):
    def grouped(column, labels):
        found = {r[0]: r[1] for r in conn.execute(f"SELECT {column}, COUNT(*) FROM tickets GROUP BY {column}")}
        return [{"key": k, "label": v, "count": found.get(k, 0)} for k, v in labels.items()]

    def avg_by(column, labels):
        found = {r[0]: r[1] for r in conn.execute(
            f"SELECT {column}, AVG((julianday(resolved_at) - julianday(created_at)) * 24) "
            f"FROM tickets WHERE resolved_at IS NOT NULL GROUP BY {column}")}
        return [{"key": k, "label": v, "hours": found.get(k)} for k, v in labels.items()]

    total = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    open_count = conn.execute("SELECT COUNT(*) FROM tickets WHERE status IN ('new','in_progress')").fetchone()[0]
    overdue = conn.execute("SELECT COUNT(*) FROM tickets WHERE is_overdue = 1").fetchone()[0]
    avg_hours = conn.execute(
        "SELECT AVG((julianday(resolved_at) - julianday(created_at)) * 24) FROM tickets "
        "WHERE resolved_at IS NOT NULL").fetchone()[0]
    sla_total, sla_ok = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(resolved_at <= due_at), 0) FROM tickets "
        "WHERE resolved_at IS NOT NULL").fetchone()

    modifier = f"{TZ_OFFSET:+d} hours"
    today = (db.now_utc() + timedelta(hours=TZ_OFFSET)).date()
    days = [today - timedelta(days=n) for n in range(13, -1, -1)]
    created = {r[0]: r[1] for r in conn.execute(
        "SELECT date(created_at, ?), COUNT(*) FROM tickets GROUP BY 1", (modifier,))}
    resolved = {r[0]: r[1] for r in conn.execute(
        "SELECT date(resolved_at, ?), COUNT(*) FROM tickets WHERE resolved_at IS NOT NULL GROUP BY 1",
        (modifier,))}
    daily = [{"date": d.strftime("%d.%m"), "created": created.get(d.isoformat(), 0),
              "resolved": resolved.get(d.isoformat(), 0)} for d in days]

    staff = [dict(r) for r in conn.execute(
        "SELECT u.full_name AS name, COUNT(t.id) AS assigned, "
        "COALESCE(SUM(t.resolved_at IS NOT NULL), 0) AS resolved, "
        "AVG(CASE WHEN t.resolved_at IS NOT NULL "
        "THEN (julianday(t.resolved_at) - julianday(t.created_at)) * 24 END) AS avg_hours "
        "FROM users u LEFT JOIN tickets t ON t.assigned_to = u.id "
        "WHERE u.role IN ('tech','admin') GROUP BY u.id ORDER BY resolved DESC, u.full_name")]

    return {
        "total": total, "open": open_count, "overdue": overdue,
        "resolved": sla_total, "avg_hours": avg_hours,
        "sla_percent": round(sla_ok * 100 / sla_total) if sla_total else None,
        "by_status": grouped("status", STATUS),
        "by_priority": grouped("priority", PRIORITY),
        "by_category": grouped("category", CATEGORY),
        "avg_by_category": avg_by("category", CATEGORY),
        "avg_by_priority": avg_by("priority", PRIORITY),
        "daily": daily, "staff": staff,
    }


@app.route("/stats")
@staff_required
def stats():
    return render_template("stats.html")


@app.route("/api/stats")
@staff_required
def api_stats():
    return jsonify(build_stats(get_db()))

def render_metrics(conn):
    lines = []

    def metric(name, help_text, kind, samples):
        if not samples:
            return
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            label_text = ""
            if labels:
                label_text = "{" + ",".join(f'{k}="{v}"' for k, v in labels.items()) + "}"
            lines.append(f"{name}{label_text} {value}")

    def grouped(column, keys):
        found = {r[0]: r[1] for r in conn.execute(f"SELECT {column}, COUNT(*) FROM tickets GROUP BY {column}")}
        return [({column: key}, found.get(key, 0)) for key in keys]

    s = build_stats(conn)
    metric("helpdesk_tickets", "Tickets by status", "gauge", grouped("status", STATUS))
    metric("helpdesk_tickets_by_priority", "Tickets by priority", "gauge", grouped("priority", PRIORITY))
    metric("helpdesk_tickets_by_category", "Tickets by category", "gauge", grouped("category", CATEGORY))
    metric("helpdesk_tickets_open", "Open tickets", "gauge", [({}, s["open"])])
    metric("helpdesk_tickets_overdue", "Open tickets past SLA", "gauge", [({}, s["overdue"])])
    if s["avg_hours"] is not None:
        metric("helpdesk_avg_resolution_hours", "Average resolution time in hours", "gauge",
               [({}, round(s["avg_hours"], 3))])
    if s["sla_percent"] is not None:
        sla_total, sla_ok = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(resolved_at <= due_at), 0) FROM tickets "
            "WHERE resolved_at IS NOT NULL").fetchone()
        metric("helpdesk_sla_compliance_ratio", "Share of tickets resolved within SLA", "gauge",
               [({}, round(sla_ok / sla_total, 4))])
    roles = {r[0]: r[1] for r in conn.execute("SELECT role, COUNT(*) FROM users GROUP BY role")}
    metric("helpdesk_users", "Users by role", "gauge", [({"role": k}, roles.get(k, 0)) for k in ROLE])
    metric("helpdesk_attachments", "Stored attachments", "gauge",
           [({}, conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0])])
    pending = conn.execute("SELECT COUNT(*) FROM notifications WHERE sent_at IS NULL AND attempts < ?",
                           (MAIL_MAX_ATTEMPTS,)).fetchone()[0]
    failed = conn.execute("SELECT COUNT(*) FROM notifications WHERE sent_at IS NULL AND attempts >= ?",
                          (MAIL_MAX_ATTEMPTS,)).fetchone()[0]
    metric("helpdesk_notifications_pending", "Emails waiting to be sent", "gauge", [({}, pending)])
    metric("helpdesk_notifications_failed", "Emails that exhausted retries", "gauge", [({}, failed)])
    worker = conn.execute("SELECT * FROM worker_status WHERE id = 1").fetchone()
    if worker:
        if worker["last_run"]:
            ts = calendar.timegm(db.parse(worker["last_run"]).timetuple())
            metric("helpdesk_worker_last_run_timestamp_seconds", "Last worker cycle (unix time)", "gauge",
                   [({}, ts)])
        metric("helpdesk_worker_cycles_total", "Worker cycles", "counter", [({}, worker["cycles"])])
        metric("helpdesk_worker_mail_sent_total", "Emails sent by worker", "counter", [({}, worker["mail_sent"])])
        metric("helpdesk_worker_overdue_marked_total", "Tickets marked overdue", "counter",
               [({}, worker["overdue_marked"])])
        metric("helpdesk_worker_auto_closed_total", "Tickets auto-closed", "counter",
               [({}, worker["auto_closed"])])
    return "\n".join(lines) + "\n"


@app.route("/metrics")
def metrics():
    return Response(render_metrics(get_db()), mimetype="text/plain; version=0.0.4")

@app.route("/admin/users", methods=["GET", "POST"])
@admin_required
def admin_users():
    conn = get_db()
    if request.method == "POST":
        user_id = request.form.get("user_id", "")
        action = request.form.get("action", "role")
        if not user_id.isdigit():
            abort(400)
        uid = int(user_id)
        target = conn.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (uid,)).fetchone()
        if target is None:
            abort(404)
        if uid == g.user["id"]:
            flash("Өзіңізге қатысты бұл әрекетке рұқсат жоқ", "error")
        elif action == "role":
            role = request.form.get("role", "")
            if role not in ROLE:
                abort(400)
            if target["role"] == "admin" and role != "admin" and count_active_admins(conn, uid) == 0:
                flash("Соңғы белсенді әкімшінің рөлін өзгертуге болмайды", "error")
            else:
                conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, uid))
                conn.commit()
                log.info("role changed: user=%s role=%s by %s", uid, role, g.user["username"])
                flash("Рөл жаңартылды", "success")
        elif action in ("block", "unblock"):
            block = action == "block"
            if block and target["role"] == "admin" and count_active_admins(conn, uid) == 0:
                flash("Соңғы белсенді әкімшіні бұғаттауға болмайды", "error")
            else:
                conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (0 if block else 1, uid))
                conn.commit()
                log.info("%s: user=%s by %s", action, uid, g.user["username"])
                flash("Пайдаланушы бұғатталды" if block else "Пайдаланушы қайта белсендірілді", "success")
        elif action == "reset":
            temp = secrets.token_urlsafe(8)
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(temp), uid))
            conn.commit()
            log.info("password reset: user=%s by %s", uid, g.user["username"])
            flash(f"Уақытша құпиясөз: {temp} — пайдаланушыға бір рет жеткізіңіз", "success")
        else:
            abort(400)
        return redirect(url_for("admin_users"))
    rows = conn.execute("SELECT id, username, full_name, department, email, role, is_active, created_at "
                        "FROM users ORDER BY role, full_name").fetchall()
    return render_template("users.html", rows=rows)


@app.route("/admin/logs")
@admin_required
def admin_logs():
    level = request.args.get("level", "")
    q = request.args.get("q", "").strip()[:100]
    try:
        with open(LOG_FILE, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-1000:]
    except OSError:
        lines = []
    entries = []
    for line in reversed(lines):
        m = LOG_LINE_RE.match(line.rstrip("\n"))
        if not m:
            continue
        ts, lvl, msg = m.groups()
        if level in LOG_LEVELS and lvl != level:
            continue
        if q and q.lower() not in msg.lower():
            continue
        entries.append({"time": ts, "level": lvl, "message": msg})
        if len(entries) >= 200:
            break
    return render_template("logs.html", entries=entries, level=level, q=q,
                           levels=LOG_LEVELS, file_exists=os.path.exists(LOG_FILE))


@app.route("/health")
def health():
    get_db().execute("SELECT 1").fetchone()
    return jsonify(status="ok")
