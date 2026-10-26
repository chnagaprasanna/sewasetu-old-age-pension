"""Regression tests for citizen/staff authorization boundaries.

Run inside the app image with: python -m unittest discover -s tests -v
"""
import os
import tempfile
import unittest
from datetime import date, datetime
from unittest.mock import patch
from csrf_test_utils import add_csrf_token

try:
    import app.app as portal  # repository root
except ModuleNotFoundError:
    import app as portal      # application container (app.py at /app/app.py)


class FakeCursor:
    def __init__(self):
        self.query = ""
        self.params = None

    def execute(self, query, params=None):
        self.query, self.params = query, params

    def fetchone(self):
        if "SELECT mobile FROM applications" in self.query:
            return ("1111111111",)
        if "SELECT application_no" in self.query:
            return ("SSP26123456", "Citizen One", "1111111111", date(1940, 1, 1),
                    "Village", "Sonari", "123456789012", "ABCD0123456", "PENDING",
                    datetime(2026, 1, 1), None)
        return None

    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self.cur = FakeCursor()
        self.closed = False

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(TESTING=True, SECRET_KEY="test-only-secret")
        self.client = portal.app.test_client()

    def test_citizen_cannot_read_another_citizens_application(self):
        with patch.object(portal, "get_db", return_value=FakeConnection()):
            with self.client.session_transaction() as session:
                session["logged_in"] = True
                session["portal_mobile"] = "9999999999"
            response = self.client.get("/application/123")
        self.assertEqual(response.status_code, 403)

    def test_citizen_cannot_download_another_citizens_acknowledgment(self):
        with tempfile.TemporaryDirectory() as tmp:
            ack_dir = os.path.join(tmp, "ack")
            os.makedirs(ack_dir)
            with open(os.path.join(ack_dir, "123.pdf"), "wb") as f:
                f.write(b"test pdf bytes")
            with patch.object(portal, "UPLOAD_DIR", tmp), \
                 patch.object(portal, "get_db", return_value=FakeConnection()):
                with self.client.session_transaction() as session:
                    session["logged_in"] = True
                    session["portal_mobile"] = "9999999999"
                response = self.client.get("/ack/123.pdf")
        self.assertEqual(response.status_code, 403)

    def test_citizen_login_cannot_approve_an_application(self):
        with patch.object(portal, "get_db", return_value=FakeConnection()):
            with self.client.session_transaction() as session:
                session["logged_in"] = True
                session["portal_mobile"] = "9999999999"
                session.pop("admin", None)
            response = self.client.post(
                    "/admin/approve/123",
                    data=add_csrf_token(self.client, "/apply"),
                )
        self.assertEqual(response.status_code, 403)

    def test_default_admin_password_is_not_shipped(self):
        self.assertNotEqual(portal.ADMIN_PASSWORD, "sewasetu@" + "123")


if __name__ == "__main__":
    unittest.main()
