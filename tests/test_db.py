"""
db модулінің unittest тестері — миграция және схема тексеру.
"""
import os
import sqlite3
import sys
import tempfile
import unittest

APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app")
sys.path.insert(0, APP_DIR)

import db as _db


class TestInitDb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "test.db")
        _db.DB_PATH = self.db_path

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_creates_tables(self):
        _db.init_db()
        conn = sqlite3.connect(self.db_path)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        conn.close()
        expected = {"users", "tickets", "comments", "events", "attachments",
                    "notifications", "login_attempts", "worker_status"}
        for t in expected:
            self.assertIn(t, tables, f"Кесте жоқ: {t}")

    def test_init_creates_worker_status_row(self):
        _db.init_db()
        conn = sqlite3.connect(self.db_path)
        row = conn.execute("SELECT id FROM worker_status WHERE id=1").fetchone()
        conn.close()
        self.assertIsNotNone(row)

    def test_seed_creates_users(self):
        _db.init_db()
        conn = sqlite3.connect(self.db_path)
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn.close()
        self.assertGreaterEqual(count, 3)

    def test_init_idempotent(self):
        _db.init_db()
        _db.init_db()  # екінші рет шақыру қатесіз болуы тиіс
        conn = sqlite3.connect(self.db_path)
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn.close()
        self.assertGreaterEqual(count, 3)

    def test_migration_adds_missing_columns(self):
        """Ескі схемада email/notify бағандары жоқ — миграция қосуы керек."""
        # Алдымен ескі схема — тек негізгі бағандар
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                department TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL DEFAULT 'employee',
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE worker_status (
                id INTEGER PRIMARY KEY,
                last_run TEXT,
                cycles INTEGER NOT NULL DEFAULT 0,
                overdue_marked INTEGER NOT NULL DEFAULT 0,
                auto_closed INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO worker_status (id) VALUES (1);
        """)
        conn.close()

        # Миграция іске қосу
        conn2 = sqlite3.connect(self.db_path)
        conn2.row_factory = sqlite3.Row
        _db.migrate(conn2)
        conn2.close()

        # email және notify бағандары бар ма?
        conn3 = sqlite3.connect(self.db_path)
        cols = {r[1] for r in conn3.execute("PRAGMA table_info(users)").fetchall()}
        conn3.close()
        self.assertIn("email", cols)
        self.assertIn("notify", cols)

    def test_password_hashing(self):
        from werkzeug.security import check_password_hash
        _db.init_db()
        conn = sqlite3.connect(self.db_path)
        row = conn.execute(
            "SELECT password_hash FROM users WHERE username='admin'").fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertTrue(check_password_hash(row[0], "admin123"))

    def test_connect_returns_row_factory(self):
        _db.init_db()
        conn = _db.connect()
        row = conn.execute("SELECT id FROM worker_status WHERE id=1").fetchone()
        # sqlite3.Row — атрибут арқылы қатынасу
        self.assertEqual(row["id"], 1)
        conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
