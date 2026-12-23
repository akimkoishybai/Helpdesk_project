"""Архитектурадағы бизнес-ережелердің тесттері (docs/architecture.md, 4-бөлім)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import timedelta

from test_app import make_app, login, get_csrf


def post(client, path, data=None, follow=False):
    data = dict(data or {})
    data["csrf_token"] = get_csrf(client)
    return client.post(path, data=data, follow_redirects=follow)


def user_id(db_path, username):
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return row[0]


def ticket_row(db_path, ticket_id):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    conn.close()
    return row


def new_ticket(client, title="Принтер жұмыс істемейді"):
    login(client, "user1", "user123")
    resp = post(client, "/tickets/new", {
        "title": title, "description": "Принтер басып шығармайды, қате шығады.",
        "category": "hardware", "priority": "medium", "location": "2-қабат",
    })
    ticket_id = int(resp.headers["Location"].rstrip("/").split("/")[-1])
    post(client, "/logout")
    return ticket_id


class TestAssignment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)
        self.tid = new_ticket(self.client)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_second_tech_gets_conflict(self):
        login(self.client, "tech1", "tech123")
        resp = post(self.client, f"/tickets/{self.tid}/assign")
        self.assertEqual(resp.status_code, 302)
        post(self.client, "/logout")
        login(self.client, "tech2", "tech123")
        resp = post(self.client, f"/tickets/{self.tid}/assign")
        self.assertEqual(resp.status_code, 409)
        row = ticket_row(self.db_path, self.tid)
        self.assertEqual(row["assigned_to"], user_id(self.db_path, "tech1"))
        self.assertEqual(row["status"], "in_progress")

    def test_only_assignee_can_update(self):
        login(self.client, "tech1", "tech123")
        post(self.client, f"/tickets/{self.tid}/assign")
        post(self.client, "/logout")
        login(self.client, "tech2", "tech123")
        resp = post(self.client, f"/tickets/{self.tid}/update",
                    {"status": "in_progress", "priority": "high", "assigned_to": ""})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(ticket_row(self.db_path, self.tid)["priority"], "medium")

    def test_only_admin_can_reassign(self):
        login(self.client, "tech1", "tech123")
        post(self.client, f"/tickets/{self.tid}/assign")
        resp = post(self.client, f"/tickets/{self.tid}/update", {
            "status": "in_progress", "priority": "medium",
            "assigned_to": str(user_id(self.db_path, "tech2"))})
        self.assertEqual(resp.status_code, 403)
        post(self.client, "/logout")
        login(self.client, "admin", "admin123")
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "in_progress", "priority": "medium",
            "assigned_to": str(user_id(self.db_path, "tech2"))})
        self.assertEqual(ticket_row(self.db_path, self.tid)["assigned_to"], user_id(self.db_path, "tech2"))

    def test_status_transition_table_enforced(self):
        login(self.client, "tech1", "tech123")
        post(self.client, f"/tickets/{self.tid}/assign")
        # in_progress → closed: маман тікелей жаба алмайды
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "closed", "priority": "medium", "assigned_to": str(user_id(self.db_path, "tech1"))})
        self.assertEqual(ticket_row(self.db_path, self.tid)["status"], "in_progress")
        # in_progress → resolved (шешіммен) рұқсат етіледі
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "resolved", "priority": "medium", "resolution": "Драйвер қайта орнатылды",
            "assigned_to": str(user_id(self.db_path, "tech1"))})
        self.assertEqual(ticket_row(self.db_path, self.tid)["status"], "resolved")
        # resolved → in_progress маман арқылы рұқсат етілмейді (тек иесі қайта ашады)
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "in_progress", "priority": "medium", "assigned_to": str(user_id(self.db_path, "tech1"))})
        self.assertEqual(ticket_row(self.db_path, self.tid)["status"], "resolved")

    def test_priority_downgrade_admin_only(self):
        login(self.client, "tech1", "tech123")
        post(self.client, f"/tickets/{self.tid}/assign")
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "in_progress", "priority": "low", "assigned_to": str(user_id(self.db_path, "tech1"))})
        self.assertEqual(ticket_row(self.db_path, self.tid)["priority"], "medium")


class TestAccess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client, self.db_path = make_app(self.tmp)
        self.tid = new_ticket(self.client)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_other_employee_gets_404_not_403(self):
        login(self.client, "user2", "user123")
        self.assertEqual(self.client.get(f"/tickets/{self.tid}").status_code, 404)

    def test_blocked_user_cannot_login(self):
        login(self.client, "admin", "admin123")
        post(self.client, "/admin/users", {"user_id": str(user_id(self.db_path, "user2")), "action": "block"})
        post(self.client, "/logout")
        resp = login(self.client, "user2", "user123")
        self.assertIn("бұғатталған".encode("utf-8"), resp.data)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_blocked_session_is_dropped(self):
        from test_app import _app_module
        user_client = self.client
        login(user_client, "user2", "user123")          # пайдаланушының сессиясы ашық
        admin_client = _app_module.app.test_client()    # әкімші бөлek браузерде
        login(admin_client, "admin", "admin123")
        post(admin_client, "/admin/users", {"user_id": str(user_id(self.db_path, "user2")), "action": "block"})
        resp = user_client.get("/tickets")              # ашық сессия бұғаттан кейін жабылуы керек
        self.assertEqual(resp.status_code, 302)

    def test_admin_cannot_block_self(self):
        login(self.client, "admin", "admin123")
        post(self.client, "/admin/users", {"user_id": str(user_id(self.db_path, "admin")), "action": "block"})
        self.assertEqual(self.client.get("/tickets").status_code, 200)

    def test_reset_password_returns_temp_password(self):
        login(self.client, "admin", "admin123")
        resp = post(self.client, "/admin/users", {"user_id": str(user_id(self.db_path, "user1")),
                                                  "action": "reset"}, follow=True)
        self.assertIn("Уақытша құпиясөз".encode("utf-8"), resp.data)
        post(self.client, "/logout")
        self.assertEqual(login(self.client, "user1", "user123").status_code, 200)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_upload_rejects_wrong_signature(self):
        import io
        login(self.client, "user1", "user123")
        resp = post(self.client, f"/tickets/{self.tid}/attachments", {
            "files": (io.BytesIO(b"not really a pdf"), "fake.pdf")})
        self.assertEqual(resp.status_code, 302)
        conn = sqlite3.connect(self.db_path)
        count = conn.execute("SELECT COUNT(*) FROM attachments WHERE ticket_id = ?", (self.tid,)).fetchone()[0]
        conn.close()
        self.assertEqual(count, 0)

    def test_reopen_closed_after_seven_days_denied(self):
        login(self.client, "tech1", "tech123")
        post(self.client, f"/tickets/{self.tid}/assign")
        post(self.client, f"/tickets/{self.tid}/update", {
            "status": "resolved", "priority": "medium", "resolution": "Шешілді",
            "assigned_to": str(user_id(self.db_path, "tech1"))})
        post(self.client, "/logout")
        login(self.client, "user1", "user123")
        post(self.client, f"/tickets/{self.tid}/confirm")
        conn = sqlite3.connect(self.db_path)
        from datetime import datetime, timezone
        old = (datetime.now(timezone.utc) - timedelta(days=10)).replace(tzinfo=None)
        conn.execute("UPDATE tickets SET closed_at = ? WHERE id = ?", (old.strftime("%Y-%m-%d %H:%M:%S"), self.tid))
        conn.commit(); conn.close()
        post(self.client, f"/tickets/{self.tid}/reopen")
        self.assertEqual(ticket_row(self.db_path, self.tid)["status"], "closed")


if __name__ == "__main__":
    unittest.main()
