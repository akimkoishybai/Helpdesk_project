import os
import random
import sqlite3
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

DB_PATH = os.environ.get("DB_PATH", "/data/helpdesk.db")
SEED_DEMO = os.environ.get("SEED_DEMO", "1") == "1"

SLA_HOURS = {"critical": 4, "high": 8, "medium": 24, "low": 72}

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    department    TEXT NOT NULL DEFAULT '',
    role          TEXT NOT NULL DEFAULT 'employee'
                  CHECK (role IN ('employee', 'tech', 'admin')),
    created_at    TEXT NOT NULL,
    email         TEXT NOT NULL DEFAULT '',
    notify        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT NOT NULL,
    category    TEXT NOT NULL
                CHECK (category IN ('network', 'hardware', 'software', 'access', 'other')),
    priority    TEXT NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    status      TEXT NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'in_progress', 'resolved', 'closed')),
    location    TEXT NOT NULL DEFAULT '',
    created_by  INTEGER NOT NULL REFERENCES users(id),
    assigned_to INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    due_at      TEXT NOT NULL,
    resolved_at TEXT,
    closed_at   TEXT,
    resolution  TEXT NOT NULL DEFAULT '',
    is_overdue  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_status (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    last_run       TEXT,
    cycles         INTEGER NOT NULL DEFAULT 0,
    overdue_marked INTEGER NOT NULL DEFAULT 0,
    auto_closed    INTEGER NOT NULL DEFAULT 0,
    mail_sent      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attachments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id     INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    original_name TEXT NOT NULL,
    stored_name   TEXT NOT NULL UNIQUE,
    size          INTEGER NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    to_email   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sent_at    TEXT,
    attempts   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    key        TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS password_resets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    token_hash  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    used_at     TEXT
);

CREATE INDEX IF NOT EXISTS idx_tickets_status   ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_tickets_creator  ON tickets(created_by);
CREATE INDEX IF NOT EXISTS idx_tickets_assignee ON tickets(assigned_to);
CREATE INDEX IF NOT EXISTS idx_comments_ticket  ON comments(ticket_id);
CREATE INDEX IF NOT EXISTS idx_events_ticket    ON events(ticket_id);
CREATE INDEX IF NOT EXISTS idx_attach_ticket    ON attachments(ticket_id);
CREATE INDEX IF NOT EXISTS idx_notif_pending    ON notifications(sent_at, attempts);
CREATE INDEX IF NOT EXISTS idx_login_key        ON login_attempts(key, created_at);
"""

MIGRATIONS = [
    ("users", "email", "TEXT NOT NULL DEFAULT ''"),
    ("users", "notify", "INTEGER NOT NULL DEFAULT 1"),
    ("worker_status", "mail_sent", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
    ("events", "user_id", "INTEGER REFERENCES users(id)"),
    ("events", "event_type", "TEXT NOT NULL DEFAULT 'info'"),
    ("events", "old_value", "TEXT"),
    ("events", "new_value", "TEXT"),
    ("users", "phone", "TEXT NOT NULL DEFAULT ''"),
    ("users", "avatar", "TEXT"),
]

POST_MIGRATION_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_tickets_due     ON tickets(due_at);
CREATE INDEX IF NOT EXISTS idx_tickets_overdue ON tickets(is_overdue, status);
CREATE INDEX IF NOT EXISTS idx_events_user     ON events(user_id);
"""

DEMO_TICKETS = [
    ("Wi-Fi байланысы үзіліп тұрады", "3-қабаттағы кеңседе Wi-Fi әр 10 минут сайын ажырайды.", "network",
     "Access point микробағдарламасы жаңартылды, радиоарна 6-ға ауыстырылды."),
    ("VPN арқылы қосылу мүмкін емес", "Үйден VPN клиенті 'timeout' қатесін береді.", "network",
     "Брандмауэрде VPN порты ашылды, клиент сертификаты қайта шығарылды."),
    ("Принтер желіде көрінбейді", "Бухгалтерия принтері басып шығаруға жауап бермейді.", "hardware",
     "Принтерге статикалық IP берілді, драйвер қайта орнатылды."),
    ("Интернет жылдамдығы өте төмен", "Сату бөлімінде жүктеу жылдамдығы 1 Мбит/с-тан аспайды.", "network",
     "Коммутатордағы зақымдалған патч-корд ауыстырылды."),
    ("DNS атаулары шешілмейді", "Ішкі сайттар домен атымен ашылмайды, IP бойынша ашылады.", "network",
     "DNS серверінің зонасы түзетілді, кэш тазартылды."),
    ("Коммутатор порты жұмыс істемейді", "12-кабинеттегі розетка желіге қосылмайды.", "hardware",
     "Коммутатордағы порт қайта қосылды, VLAN параметрі түзетілді."),
    ("Корпоративтік пошта қосылмайды", "Outlook құпиясөзді қайта-қайта сұрайды.", "software",
     "Пошта профилі қайта жасалды, кэштелген кіру деректері тазартылды."),
    ("1С серверіне қол жеткізу жоқ", "1С клиенті серверді таппайды.", "access",
     "Қолданушыға топтық саясат бойынша қол жеткізу берілді."),
    ("Жаңа қызметкерге аккаунт ашу", "Жаңа маманға домен аккаунты мен пошта қажет.", "access",
     "Аккаунт пен пошта жәшігі құрылды, уақытша құпиясөз берілді."),
    ("Серверлік бөлмеде температура жоғары", "Кондиционер дабыл беріп тұр.", "hardware",
     "Кондиционер сүзгісі тазартылды, мониторинг шегі орнатылды."),
    ("Антивирус базалары жаңармайды", "Антивирус базалары 5 күн бойы жаңартылмаған.", "software", ""),
    ("Файл серверіндегі қалтаға кіру мүмкін емес", "'Қол жеткізу рұқсат етілмеген' қатесі шығады.", "access", ""),
    ("Бейнебақылау камерасы желіден түсіп қалды", "Кіреберістегі камера жазбайды.", "network", ""),
    ("Ноутбук зарядталмайды", "Зарядтағыш қосылса да индикатор жанбайды.", "hardware", ""),
    ("Конференц-залда проектор сигналы жоқ", "HDMI кабелі қосулы, бірақ сурет жоқ.", "hardware", ""),
    ("Жаңа бағдарлама орнату сұрауы", "Жобалау бөліміне PDF редакторы қажет.", "software", ""),
]


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def parse(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def connect():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def migrate(conn):
    for table, column, ddl in MIGRATIONS:
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        if not columns:
            continue  # кесте жоқ болса, миграция керек емес
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    conn.commit()


def init_db():
    conn = connect()
    conn.executescript(SCHEMA)
    migrate(conn)
    conn.executescript(POST_MIGRATION_INDEXES)
    conn.execute("INSERT OR IGNORE INTO worker_status (id) VALUES (1)")
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed(conn)
    conn.close()


def seed(conn):
    now = now_utc()
    stamp = fmt(now)
    users = [
        ("admin", "admin123", "Әкімші", "IT бөлімі", "admin"),
        ("tech1", "tech123", "Данияр Сәрсенов", "IT бөлімі", "tech"),
        ("tech2", "tech123", "Мадина Жұмабаева", "IT бөлімі", "tech"),
        ("user1", "user123", "Айгерім Нұрланова", "Бухгалтерия", "employee"),
        ("user2", "user123", "Ерлан Қасымов", "Сату бөлімі", "employee"),
    ]
    ids = {}
    for username, password, full_name, department, role in users:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, full_name, department, role, created_at, email) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), full_name, department, role, stamp,
             f"{username}@helpdesk.local"),
        )
        ids[username] = cur.lastrowid

    if not SEED_DEMO:
        conn.commit()
        return

    rnd = random.Random(42)
    priorities = list(SLA_HOURS)
    for i, (title, desc, category, resolution) in enumerate(DEMO_TICKETS):
        priority = rnd.choice(priorities)
        author = ids["user1"] if i % 2 == 0 else ids["user2"]
        tech = ids["tech1"] if i % 2 == 0 else ids["tech2"]
        sla = SLA_HOURS[priority]
        if i < 10:
            created = now - timedelta(days=20 - i * 1.8, hours=rnd.uniform(0, 5))
        else:
            created = now - timedelta(hours=rnd.uniform(1, 30))
        due = created + timedelta(hours=sla)
        status, assigned, resolved_at, closed_at, text = "new", None, None, None, ""
        if i < 10:
            resolved_at = min(now - timedelta(hours=1), created + timedelta(hours=sla * rnd.uniform(0.4, 1.4)))
            assigned, text = tech, resolution
            status = "resolved"
            if i % 3 == 0:
                status = "closed"
                closed_at = min(now, resolved_at + timedelta(hours=20))
        elif i < 13:
            status, assigned = "in_progress", tech
        overdue = int(status in ("new", "in_progress") and due < now)
        cur = conn.execute(
            "INSERT INTO tickets (title, description, category, priority, status, location, created_by, "
            "assigned_to, created_at, updated_at, due_at, resolved_at, closed_at, resolution, is_overdue) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title, desc, category, priority, status, "Бас кеңсе", author, assigned,
             fmt(created), fmt(resolved_at or created), fmt(due),
             fmt(resolved_at) if resolved_at else None, fmt(closed_at) if closed_at else None,
             text, overdue),
        )
        tid = cur.lastrowid
        conn.execute("INSERT INTO events (ticket_id, message, created_at) VALUES (?, ?, ?)",
                     (tid, "Өтінім құрылды", fmt(created)))
        if resolved_at:
            conn.execute("INSERT INTO events (ticket_id, message, created_at) VALUES (?, ?, ?)",
                         (tid, "Статус: Шешілді", fmt(resolved_at)))
    conn.commit()
