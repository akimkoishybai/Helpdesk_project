import logging
import os
import signal
import smtplib
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

DB_PATH = os.environ.get("DB_PATH", "/data/helpdesk.db")
INTERVAL = int(os.environ.get("WORKER_INTERVAL", "20"))
AUTO_CLOSE_DAYS = int(os.environ.get("AUTO_CLOSE_DAYS", "3"))
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "1025"))
SMTP_FROM = os.environ.get("SMTP_FROM", "helpdesk@localhost")
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
MAIL_MAX_ATTEMPTS = 5

logging.basicConfig(level=logging.INFO, format="%(asctime)s [worker] %(message)s")
log = logging.getLogger("worker")
stop = threading.Event()


def now_str():
    return datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def wait_for_db():
    while not stop.is_set():
        try:
            conn = connect()
            conn.execute("SELECT 1 FROM worker_status WHERE id = 1").fetchone()
            conn.close()
            return True
        except sqlite3.Error as err:
            log.info("DB дайын емес, күтуде: %s", err)
            stop.wait(3)
    return False


def send_email(to_email, subject, body):
    if not SMTP_HOST:
        raise RuntimeError("SMTP_HOST конфигурацияланмаған")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as smtp:
        if SMTP_USER:
            smtp.login(SMTP_USER, SMTP_PASSWORD)
        smtp.sendmail(SMTP_FROM, [to_email], msg.as_bytes())


def process_notifications(conn, now):
    rows = conn.execute(
        "SELECT id, to_email, subject, body FROM notifications "
        "WHERE sent_at IS NULL AND attempts < ?",
        (MAIL_MAX_ATTEMPTS,)).fetchall()
    sent = 0
    for row in rows:
        try:
            send_email(row["to_email"], row["subject"], row["body"])
            conn.execute("UPDATE notifications SET sent_at = ?, last_error = '' WHERE id = ?",
                         (now, row["id"]))
            sent += 1
        except Exception as err:
            conn.execute(
                "UPDATE notifications SET attempts = attempts + 1, last_error = ? WHERE id = ?",
                (str(err)[:200], row["id"]))
            log.warning("mail error id=%s: %s", row["id"], err)
    return sent


def mark_overdue(conn, now):
    rows = conn.execute(
        "SELECT id FROM tickets WHERE status IN ('new', 'in_progress') AND is_overdue = 0 AND due_at < ?",
        (now,)).fetchall()
    for row in rows:
        conn.execute("UPDATE tickets SET is_overdue = 1 WHERE id = ?", (row["id"],))
        conn.execute("INSERT INTO events (ticket_id, message, created_at) VALUES (?, ?, ?)",
                     (row["id"], "SLA мерзімі өтіп кетті (автоматты белгі)", now))
    return len(rows)


def auto_close(conn, now):
    limit = (datetime.strptime(now, "%Y-%m-%d %H:%M:%S") - timedelta(days=AUTO_CLOSE_DAYS)).strftime(
        "%Y-%m-%d %H:%M:%S")
    rows = conn.execute(
        "SELECT id, title, created_by FROM tickets "
        "WHERE status = 'resolved' AND resolved_at IS NOT NULL AND resolved_at < ?",
        (limit,)).fetchall()
    for row in rows:
        conn.execute("UPDATE tickets SET status = 'closed', closed_at = ?, updated_at = ? WHERE id = ?",
                     (now, now, row["id"]))
        conn.execute("INSERT INTO events (ticket_id, message, created_at) VALUES (?, ?, ?)",
                     (row["id"], f"{AUTO_CLOSE_DAYS} күн ішінде жауап болмағандықтан автоматты жабылды", now))
        author = conn.execute(
            "SELECT email, notify FROM users WHERE id = ?", (row["created_by"],)).fetchone()
        if author and author["notify"] and author["email"]:
            conn.execute(
                "INSERT INTO notifications (to_email, subject, body, created_at) VALUES (?, ?, ?, ?)",
                (author["email"],
                 f"[HelpDesk #{row['id']}] Өтінім автоматты жабылды",
                 f"Сіздің #{row['id']} нөмірлі өтініміңіз «{row['title']}» "
                 f"{AUTO_CLOSE_DAYS} күн ішінде шешілді деп белгіленіп, автоматты жабылды.\n",
                 now))
    return len(rows)


def clean_old_login_attempts(conn, now):
    since = (datetime.strptime(now, "%Y-%m-%d %H:%M:%S") - timedelta(days=1)).strftime(
        "%Y-%m-%d %H:%M:%S")
    conn.execute("DELETE FROM login_attempts WHERE created_at < ?", (since,))


def run_cycle():
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = now_str()
        overdue = mark_overdue(conn, now)
        closed = auto_close(conn, now)
        clean_old_login_attempts(conn, now)
        conn.execute(
            "UPDATE worker_status SET last_run = ?, cycles = cycles + 1, "
            "overdue_marked = overdue_marked + ?, auto_closed = auto_closed + ? WHERE id = 1",
            (now, overdue, closed))
        conn.execute("COMMIT")
        sent = 0
        if SMTP_HOST:
            sent = process_notifications(conn, now_str())
            if sent:
                conn.execute("UPDATE worker_status SET mail_sent = mail_sent + ? WHERE id = 1",
                             (sent,))

        log.info("цикл: SLA=%d, жабылды=%d, хат=%d", overdue, closed, sent)
    except sqlite3.Error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def main():
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log.info("іске қосылды: интервал=%ds, автожабу=%d күн, SMTP=%s",
             INTERVAL, AUTO_CLOSE_DAYS, SMTP_HOST or "өшірулі")
    if not wait_for_db():
        return
    while not stop.is_set():
        try:
            run_cycle()
        except sqlite3.Error as err:
            log.error("DB қатесі: %s", err)
        except Exception as err:
            log.error("болжанбаған қате: %s", err)
        stop.wait(INTERVAL)
    log.info("тоқтатылды")


if __name__ == "__main__":
    main()
