"""
Worker модулінің unittest тестері.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

WORKER_DIR = os.path.join(os.path.dirname(__file__), "..", "worker")
APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app")
sys.path.insert(0, WORKER_DIR)
sys.path.insert(0, APP_DIR)

import db as _db
import worker as _worker


def make_db(tmp):
    db_path = os.path.join(tmp, "test.db")
    _db.DB_PATH = db_path
    _db.SEED_DEMO = False  # модуль глобалын тікелей өшіру
    _db.init_db()
    _worker.DB_PATH = db_path
    return db_path


def connect(db_path):
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def now_str():
    return datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")


def past(days=0, hours=0):
    dt = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days, hours=hours)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


class TestMarkOverdue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = make_db(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_marks_overdue_tickets(self):
        conn = connect(self.db_path)
        # author_id = 1 (seed admin)
        conn.execute(
            "INSERT INTO tickets (title, description, category, priority, status, "
            "created_by, due_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("Ескірген", "desc", "network", "high", "new", 1,
             past(hours=5), past(hours=6), past(hours=6)))
        conn.commit()
        tid = conn.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]

        n = _worker.mark_overdue(conn, now_str())
        self.assertGreaterEqual(n, 1)
        row = conn.execute("SELECT is_overdue FROM tickets WHERE id=?", (tid,)).fetchone()
        self.assertEqual(row[0], 1)
        conn.close()

    def test_does_not_double_mark(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO tickets (title, description, category, priority, status, "
            "created_by, due_at, is_overdue, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("Ескі белгіленген", "d", "other", "low", "new", 1,
             past(hours=5), 1, past(hours=6), past(hours=6)))
        conn.commit()
        n = _worker.mark_overdue(conn, now_str())
        self.assertEqual(n, 0)
        conn.close()


class TestAutoClose(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = make_db(self.tmp)
        _worker.AUTO_CLOSE_DAYS = 3

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_auto_closes_old_resolved(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO tickets (title, description, category, priority, status, "
            "created_by, due_at, resolved_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("Шешілген", "d", "network", "medium", "resolved", 1,
             past(days=4), past(days=5), past(days=6), past(days=5)))
        conn.commit()
        tid = conn.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]

        n = _worker.auto_close(conn, now_str())
        self.assertGreaterEqual(n, 1)
        row = conn.execute("SELECT status FROM tickets WHERE id=?", (tid,)).fetchone()
        self.assertEqual(row[0], "closed")
        conn.close()

    def test_does_not_close_recent_resolved(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO tickets (title, description, category, priority, status, "
            "created_by, due_at, resolved_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("Жаңа шешілген", "d", "network", "medium", "resolved", 1,
             past(hours=3), past(hours=1), past(hours=2), past(hours=1)))
        conn.commit()

        n = _worker.auto_close(conn, now_str())
        self.assertEqual(n, 0)
        conn.close()


class TestEmailSend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = make_db(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_process_notifications_calls_send_email(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO notifications (to_email, subject, body, created_at) VALUES (?,?,?,?)",
            ("test@example.com", "Тест", "Хат мазмұны", now_str()))
        conn.commit()

        sent_calls = []

        def fake_send(to_email, subject, body):
            sent_calls.append((to_email, subject))

        with patch.object(_worker, "send_email", fake_send):
            _worker.SMTP_HOST = "fake"
            n = _worker.process_notifications(conn, now_str())

        self.assertEqual(n, 1)
        self.assertEqual(sent_calls[0][0], "test@example.com")
        conn.close()

    def test_process_notifications_records_error(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO notifications (to_email, subject, body, created_at) VALUES (?,?,?,?)",
            ("fail@example.com", "Тест", "мазмұн", now_str()))
        conn.commit()

        def fail_send(to_email, subject, body):
            raise RuntimeError("SMTP connection refused")

        with patch.object(_worker, "send_email", fail_send):
            _worker.SMTP_HOST = "fake"
            n = _worker.process_notifications(conn, now_str())

        self.assertEqual(n, 0)
        row = conn.execute("SELECT attempts, last_error FROM notifications").fetchone()
        self.assertEqual(row[0], 1)
        self.assertIn("SMTP", row[1])
        conn.close()

    def test_max_attempts_respected(self):
        conn = connect(self.db_path)
        conn.execute(
            "INSERT INTO notifications (to_email, subject, body, created_at, attempts) VALUES (?,?,?,?,?)",
            ("skip@example.com", "S", "B", now_str(), 5))
        conn.commit()

        calls = []

        def fake_send(*a):
            calls.append(a)

        with patch.object(_worker, "send_email", fake_send):
            _worker.SMTP_HOST = "fake"
            n = _worker.process_notifications(conn, now_str())

        self.assertEqual(n, 0)
        self.assertEqual(calls, [])
        conn.close()


class TestCleanLoginAttempts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = make_db(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_deletes_old_attempts(self):
        conn = connect(self.db_path)
        old = past(days=2)
        conn.execute("INSERT INTO login_attempts (key, created_at) VALUES (?,?)", ("admin", old))
        conn.commit()

        _worker.clean_old_login_attempts(conn, now_str())
        count = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE key='admin'").fetchone()[0]
        self.assertEqual(count, 0)
        conn.close()

    def test_keeps_recent_attempts(self):
        conn = connect(self.db_path)
        conn.execute("INSERT INTO login_attempts (key, created_at) VALUES (?,?)",
                     ("admin", now_str()))
        conn.commit()

        _worker.clean_old_login_attempts(conn, now_str())
        count = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE key='admin'").fetchone()[0]
        self.assertEqual(count, 1)
        conn.close()


class TestRunCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = make_db(self.tmp)
        _worker.SMTP_HOST = ""

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_run_cycle_updates_worker_status(self):
        before = connect(self.db_path).execute(
            "SELECT cycles FROM worker_status WHERE id=1").fetchone()[0]
        _worker.run_cycle()
        after = connect(self.db_path).execute(
            "SELECT cycles FROM worker_status WHERE id=1").fetchone()[0]
        self.assertEqual(after, before + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
