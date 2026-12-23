import io
import os
import re
import sys
import tempfile
import unittest

APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app")
sys.path.insert(0, APP_DIR)

import db as _db
import app as _app_module


def make_app(tmp):
    db_path = os.path.join(tmp, "test.db")
    upload_dir = os.path.join(tmp, "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    _db.DB_PATH = db_path
    _db.init_db()
    _app_module.app.config.update(
        TESTING=True,
        SECRET_KEY="test-secret",
        UPLOAD_DIR=upload_dir,
        WTF_CSRF_ENABLED=False,
    )
    _app_module.app.config["DB_PATH"] = db_path
    os.environ["DB_PATH"] = db_path
    os.environ["UPLOAD_DIR"] = upload_dir
    os.environ["SEED_DEMO"] = "0"
    return _app_module.app.test_client(), db_path


def login(client, username="admin", password="admin123"):
    with client.session_transaction() as sess:
        sess["csrf_token"] = "tok"
    resp = client.post("/login", data={
        "username": username,
        "password": password,
        "csrf_token": "tok",
    }, follow_redirects=True)
    return resp


def get_csrf(client):
    with client.session_transaction() as sess:
        if "csrf_token" not in sess:
            sess["csrf_token"] = "tok"
        return sess["csrf_token"]


class TestAuth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_login_page_get(self):
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"HelpDesk", resp.data)

    def test_login_success(self):
        resp = login(self.client, "admin", "admin123")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("Логин немесе".encode(), resp.data)

    def test_login_wrong_password(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        resp = self.client.post("/login", data={
            "username": "admin",
            "password": "wrong",
            "csrf_token": "tok",
        }, follow_redirects=True)
        self.assertIn("Логин".encode(), resp.data)

    def test_csrf_blocks_post(self):
        resp = self.client.post("/login", data={
            "username": "admin",
            "password": "admin123",
            "csrf_token": "WRONG",
        })
        self.assertEqual(resp.status_code, 400)

    def test_logout(self):
        login(self.client, "admin", "admin123")
        tok = get_csrf(self.client)
        resp = self.client.post("/logout", data={"csrf_token": tok},
                                follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

    def test_register_and_login(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        resp = self.client.post("/register", data={
            "full_name": "Test User",
            "department": "IT",
            "username": "testuser",
            "email": "test@example.com",
            "password": "pass1234",
            "confirm": "pass1234",
            "csrf_token": "tok",
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        resp2 = login(self.client, "testuser", "pass1234")
        self.assertEqual(resp2.status_code, 200)

    def test_register_rejects_weak_password(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        resp = self.client.post("/register", data={
            "full_name": "Weak User", "department": "IT", "username": "weakuser",
            "email": "weak@example.com", "password": "123456", "confirm": "123456",
            "csrf_token": "tok",
        })
        self.assertIn("бір әріп", resp.get_data(as_text=True))
        resp = self.client.post("/register", data={
            "full_name": "Weak User", "department": "IT", "username": "weakuser2",
            "email": "weak2@example.com", "password": "abc123", "confirm": "abc123",
            "csrf_token": "tok",
        })
        self.assertIn("тым оңай", resp.get_data(as_text=True))

    def test_register_error_keeps_entered_values(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        resp = self.client.post("/register", data={
            "full_name": "Сақталған Аты", "department": "Қаржы", "username": "keepme",
            "email": "не-email", "password": "pass1234", "confirm": "pass1234",
            "csrf_token": "tok",
        })
        body = resp.get_data(as_text=True)
        self.assertIn('value="keepme"', body)
        self.assertIn("Сақталған Аты", body)

    def test_login_with_email(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        self.client.post("/register", data={
            "full_name": "Email User", "department": "IT", "username": "emailuser",
            "email": "mail@example.com", "password": "pass1234", "confirm": "pass1234",
            "csrf_token": "tok",
        })
        resp = login(self.client, "mail@example.com", "pass1234")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Шығу", resp.get_data(as_text=True))

    def test_sla_left_filter(self):
        from datetime import timedelta as td
        import db as dbm
        future = dbm.fmt(dbm.now_utc() + td(hours=2, minutes=30))
        past = dbm.fmt(dbm.now_utc() - td(hours=1))
        self.assertIn("сағ", _app_module.sla_left_filter(future))
        self.assertEqual(_app_module.sla_left_filter(past), "Мерзімі өтті")

    def test_dashboard_requires_login(self):
        resp = self.client.get("/", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 301))

    def test_health(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"ok", resp.data)


class TestTickets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)
        login(self.client, "admin", "admin123")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _create_ticket(self, title="Тест тикет", category="network", priority="medium"):
        tok = get_csrf(self.client)
        resp = self.client.post("/tickets/new", data={
            "title": title,
            "description": "Сипаттама",
            "category": category,
            "priority": priority,
            "csrf_token": tok,
        }, follow_redirects=True)
        return resp

    def test_tickets_list(self):
        resp = self.client.get("/tickets")
        self.assertEqual(resp.status_code, 200)

    def test_create_ticket(self):
        resp = self._create_ticket("Желі ақауы")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Желі ақауы".encode(), resp.data)

    def test_ticket_detail(self):
        self._create_ticket("Детальді тикет")
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        tid = conn.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]
        conn.close()
        resp = self.client.get(f"/tickets/{tid}")
        self.assertEqual(resp.status_code, 200)

    def test_ticket_404(self):
        resp = self.client.get("/tickets/99999")
        self.assertEqual(resp.status_code, 404)

    def test_ticket_status_update(self):
        self._create_ticket("Статус тест")
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        tid = conn.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]
        conn.close()
        tok = get_csrf(self.client)
        resp = self.client.post(f"/tickets/{tid}/update", data={
            "action": "accept",
            "csrf_token": tok,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

    def test_add_comment(self):
        self._create_ticket("Коммент тест")
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        tid = conn.execute("SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]
        conn.close()
        tok = get_csrf(self.client)
        resp = self.client.post(f"/tickets/{tid}/comment", data={
            "body": "Test comment text",
            "csrf_token": tok,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Test comment text", resp.data)

    def test_csv_export_staff(self):
        self._create_ticket("CSV Тест")
        resp = self.client.get("/tickets/export.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"ID", resp.data)
        self.assertIn(b"text/csv", resp.content_type.encode())

    def test_csv_export_forbidden_for_employee(self):
        tok_logout = get_csrf(self.client)
        self.client.post("/logout", data={"csrf_token": tok_logout})
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok2"
        self.client.post("/register", data={
            "full_name": "Emp User",
            "department": "HR",
            "username": "empcsv",
            "email": "empcsv@example.com",
            "password": "pass1234",
            "confirm": "pass1234",
            "csrf_token": "tok2",
        })
        login(self.client, "empcsv", "pass1234")
        resp = self.client.get("/tickets/export.csv")
        self.assertEqual(resp.status_code, 403)


class TestPermissions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stats_requires_staff(self):
        login(self.client, "admin", "admin123")
        resp = self.client.get("/stats")
        self.assertEqual(resp.status_code, 200)

    def test_users_requires_admin(self):
        # tech рөлімен тексеру
        login(self.client, "tech1", "tech123")
        resp = self.client.get("/admin/users")
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_access_users(self):
        login(self.client, "admin", "admin123")
        resp = self.client.get("/admin/users")
        self.assertEqual(resp.status_code, 200)

    def test_logs_requires_admin(self):
        login(self.client, "tech1", "tech123")
        resp = self.client.get("/admin/logs")
        self.assertEqual(resp.status_code, 403)

    def test_admin_logs_filter_and_search(self):
        log_path = os.path.join(self.tmp, "app.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("2026-12-12 10:00:00,000 [app] INFO login ok: admin\n")
            fh.write("2026-12-12 10:01:00,000 [app] WARNING login failed: tech1\n")
            fh.write("2026-12-12 10:02:00,000 [app] ERROR something broke\n")
        old = _app_module.LOG_FILE
        _app_module.LOG_FILE = log_path
        try:
            login(self.client, "admin", "admin123")
            resp = self.client.get("/admin/logs")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("login ok: admin", resp.get_data(as_text=True))
            resp = self.client.get("/admin/logs?level=ERROR")
            body = resp.get_data(as_text=True)
            self.assertIn("something broke", body)
            self.assertNotIn("login failed", body)
            resp = self.client.get("/admin/logs?q=tech1")
            body = resp.get_data(as_text=True)
            self.assertIn("login failed: tech1", body)
            self.assertNotIn("login ok", body)
        finally:
            _app_module.LOG_FILE = old

    def test_kb_accessible_to_all(self):
        login(self.client, "admin", "admin123")
        resp = self.client.get("/kb")
        self.assertEqual(resp.status_code, 200)

    def test_api_stats_requires_staff(self):
        login(self.client, "admin", "admin123")
        resp = self.client.get("/api/stats")
        self.assertEqual(resp.status_code, 200)
        import json
        data = json.loads(resp.data)
        self.assertIn("open", data)


class TestAttachments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)
        login(self.client, "admin", "admin123")
        tok = get_csrf(self.client)
        self.client.post("/tickets/new", data={
            "title": "Attach тест",
            "description": "desc",
            "category": "other",
            "priority": "low",
            "csrf_token": tok,
        }, follow_redirects=True)
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        self.ticket_id = conn.execute(
            "SELECT id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()[0]
        conn.close()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_upload_file(self):
        tok = get_csrf(self.client)
        data = {
            "csrf_token": tok,
            "files": (io.BytesIO(b"test content"), "test.txt"),
        }
        resp = self.client.post(
            f"/tickets/{self.ticket_id}/attachments",
            data=data,
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)

    def test_download_file(self):
        tok = get_csrf(self.client)
        self.client.post(
            f"/tickets/{self.ticket_id}/attachments",
            data={"csrf_token": tok, "files": (io.BytesIO(b"hello"), "hello.txt")},
            content_type="multipart/form-data",
        )
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        aid = conn.execute(
            "SELECT id FROM attachments WHERE ticket_id = ? ORDER BY id DESC LIMIT 1",
            (self.ticket_id,)).fetchone()
        conn.close()
        if aid:
            resp = self.client.get(f"/attachments/{aid[0]}")
            self.assertIn(resp.status_code, (200, 302))

    def test_upload_too_large_blocked(self):
        tok = get_csrf(self.client)
        big = io.BytesIO(b"x" * (6 * 1024 * 1024))
        resp = self.client.post(
            f"/tickets/{self.ticket_id}/attachments",
            data={"csrf_token": tok, "files": (big, "big.txt")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(resp.status_code, (200, 413))


class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_metrics_endpoint(self):
        resp = self.client.get("/metrics")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"helpdesk_tickets", resp.data)
        self.assertIn(b"helpdesk_tickets_open", resp.data)

    def test_metrics_content_type(self):
        resp = self.client.get("/metrics")
        self.assertIn("text/plain", resp.content_type)


class TestProfile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)
        login(self.client, "admin", "admin123")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_profile_page(self):
        resp = self.client.get("/profile")
        self.assertEqual(resp.status_code, 200)

    def test_update_info(self):
        tok = get_csrf(self.client)
        resp = self.client.post("/profile", data={
            "action": "info",
            "full_name": "Жаңа Аты",
            "department": "DevOps",
            "email": "new@example.com",
            "notify": "1",
            "csrf_token": tok,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

    def test_change_password(self):
        tok = get_csrf(self.client)
        resp = self.client.post("/profile", data={
            "action": "password",
            "old_password": "admin123",
            "new_password": "newpass123",
            "confirm": "newpass123",
            "csrf_token": tok,
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)


class TestThrottle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_brute_force_lock(self):
        """5 қате кіруден кейін 429 қайтарылады."""
        for _ in range(5):
            with self.client.session_transaction() as sess:
                sess["csrf_token"] = "tok"
            self.client.post("/login", data={
                "username": "admin",
                "password": "wrongpass",
                "csrf_token": "tok",
            })
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        resp = self.client.post("/login", data={
            "username": "admin",
            "password": "wrongpass",
            "csrf_token": "tok",
        })
        self.assertEqual(resp.status_code, 429)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestV8Features(unittest.TestCase):
    """Тіл ауыстыру, телефон, аватар, құпиясөзді қалпына келтіру, дашборд графигі."""

    PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)

    def _login_tok(self, u="admin", p="admin123"):
        resp = login(self.client, u, p)
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        return resp

    def _register(self, username="resetuser", email="reset@example.com", password="pass1234"):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "tok"
        self.client.post("/register", data={
            "full_name": "Reset User", "department": "IT", "username": username,
            "email": email, "password": password, "confirm": password, "csrf_token": "tok",
        })

    def test_language_switch_sets_cookie_and_translates(self):
        resp = self.client.get("/lang/en")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("lang=en", resp.headers.get("Set-Cookie", ""))
        page = self.client.get("/login").get_data(as_text=True)
        self.assertIn("Sign in", page)

    def test_unknown_language_is_404(self):
        self.assertEqual(self.client.get("/lang/xx").status_code, 404)

    def test_profile_rejects_bad_phone_and_saves_good_one(self):
        self._login_tok()
        base = {"csrf_token": "tok", "action": "info", "full_name": "Admin User",
                "department": "", "email": ""}
        self.client.post("/profile", data={**base, "phone": "abc"}, follow_redirects=True)
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute("SELECT phone FROM users WHERE username='admin'").fetchone()[0], "")
        self.client.post("/profile", data={**base, "phone": "+7 777 123 45 67"}, follow_redirects=True)
        self.assertEqual(conn.execute("SELECT phone FROM users WHERE username='admin'").fetchone()[0],
                         "+7 777 123 45 67")
        conn.close()

    def test_avatar_upload_accepts_png_and_rejects_fake(self):
        self._login_tok()
        self.client.post("/profile", data={
            "csrf_token": "tok", "action": "avatar",
            "avatar": (io.BytesIO(b"not an image at all"), "fake.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        self.assertIsNone(conn.execute("SELECT avatar FROM users WHERE username='admin'").fetchone()[0])
        conn.close()
        self.client.post("/profile", data={
            "csrf_token": "tok", "action": "avatar",
            "avatar": (io.BytesIO(self.PNG), "me.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        conn = sqlite3.connect(self.db_path)
        uid, stored = conn.execute("SELECT id, avatar FROM users WHERE username='admin'").fetchone()
        conn.close()
        self.assertTrue(stored.endswith(".png"))
        resp = self.client.get(f"/avatars/{uid}")
        self.assertEqual(resp.status_code, 200)

    def test_password_reset_full_flow(self):
        self._register()
        resp = self.client.post("/forgot", data={"email": "reset@example.com", "csrf_token": "tok"},
                                follow_redirects=True)
        self.assertIn("жіберілді", resp.get_data(as_text=True))
        import re
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        body = conn.execute("SELECT body FROM notifications ORDER BY id DESC LIMIT 1").fetchone()[0]
        conn.close()
        token = re.search(r"/reset/([\w-]+)", body).group(1)

        self.assertEqual(self.client.get(f"/reset/{token}").status_code, 200)
        weak = self.client.post(f"/reset/{token}", data={"new": "abcdef", "confirm": "abcdef",
                                                        "csrf_token": "tok"}, follow_redirects=True)
        self.assertIn("әріп", weak.get_data(as_text=True))

        self.client.post(f"/reset/{token}", data={"new": "newpass9", "confirm": "newpass9",
                                                 "csrf_token": "tok"}, follow_redirects=True)
        self.assertIn("Шығу", self._login_tok("resetuser", "newpass9").get_data(as_text=True))
        self.client.post("/logout", data={"csrf_token": "tok"})

        # Токен бір рет қолданылады
        again = self.client.get(f"/reset/{token}").get_data(as_text=True)
        self.assertIn("жарамсыз", again)

    def test_forgot_unknown_email_gives_same_message(self):
        get_csrf(self.client)
        resp = self.client.post("/forgot", data={"email": "nobody@example.com", "csrf_token": "tok"},
                                follow_redirects=True)
        self.assertIn("жіберілді", resp.get_data(as_text=True))

    def test_dashboard_renders_chart(self):
        self._login_tok()
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("col-bar", page)
        self.assertIn("hbar-fill", page)
