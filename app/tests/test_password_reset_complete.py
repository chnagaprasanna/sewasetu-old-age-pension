
"""Unit tests for password-reset completion; no real database access."""
import unittest
from datetime import datetime
from unittest.mock import patch

import app as portal
from csrf_test_utils import add_csrf_token


class FakeCursor:
    def __init__(self, otp_rowcount=1, user_rowcount=1):
        self.otp_rowcount = otp_rowcount
        self.user_rowcount = user_rowcount
        self.rowcount = -1
        self.calls = []
        self.current_query = ""
        self.closed = False

    def execute(self, query, params=None):
        self.current_query = query
        self.calls.append((query, params))
        normalized = " ".join(query.lower().split())

        if normalized.startswith("select id from password_reset_otps"):
            self.rowcount = -1
        elif normalized.startswith("update portal_users"):
            self.rowcount = self.user_rowcount
        elif normalized.startswith("update password_reset_otps"):
            self.rowcount = self.otp_rowcount

    def fetchone(self):
        normalized = " ".join(self.current_query.lower().split())
        if normalized.startswith("select id from password_reset_otps"):
            return (7,)
        return None

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self.cur = cursor
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class PasswordResetCompleteTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(
            TESTING=True,
            SECRET_KEY="test-only-secret",
            WTF_CSRF_ENABLED=True,

        )
        self.client = portal.app.test_client()
        self.mobile = "1234567890"


        with self.client.session_transaction() as session:
            session["password_reset_id"] = 7
            session["password_reset_mobile"] = self.mobile
            session["password_reset_verified_at"] = (
                datetime.now().timestamp()
            )

    def password_form_url(self):
        return "/status/reset/password"

    def password_form_data(self, password, confirm):
        return add_csrf_token(
            self.client,
            self.password_form_url(),
            {
                "password": password,
                "confirm_password": confirm,
            },
        )

    def post_password(
        self,
        cursor,
        password="A-long-test-password-123",
        confirm=None,
    ):
        connection = FakeConnection(cursor)
        if confirm is None:
            confirm = password

        data = self.password_form_data(password, confirm)

        with patch.object(
            portal, "get_db", return_value=connection
        ), patch.object(
            portal, "hash_password", return_value="test-password-hash"
        ):
            response = self.client.post(
                "/status/reset/password",
                data=data,
                follow_redirects=False,
            )

        return response, connection

    def test_password_mismatch_never_connects_to_database(self):
        data = self.password_form_data(
            "A-long-test-password-123",
            "Different-password-456",
        )

        with patch.object(portal, "get_db") as get_db:
            response = self.client.post(
                "/status/reset/password",
                data=data,
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 200)
        get_db.assert_not_called()

    def test_success_updates_password_and_consumes_otp(self):
        cursor = FakeCursor()
        response, connection = self.post_password(cursor)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/status"))
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)

        normalized_queries = [
            " ".join(query.lower().split())
            for query, _ in cursor.calls
        ]

        self.assertTrue(any(
            query.startswith("update portal_users")
            for query in normalized_queries
        ))
        self.assertTrue(any(
            query.startswith("update password_reset_otps")
            and "consumed_at = current_timestamp" in query
            for query in normalized_queries
        ))

        with self.client.session_transaction() as session:
            self.assertNotIn("password_reset_id", session)
            self.assertNotIn("password_reset_mobile", session)
            self.assertNotIn("password_reset_verified_at", session)

    def test_invalid_password_length_never_connects_to_database(self):
        data = self.password_form_data("short", "short")

        with patch.object(portal, "get_db") as get_db:
            response = self.client.post(
                "/status/reset/password",
                data=data,
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 200)
        get_db.assert_not_called()

    def test_missing_otp_record_rolls_back_without_password_update(self):
        cursor = FakeCursor()
        cursor.fetchone = lambda: None

        response, connection = self.post_password(cursor)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(connection.commits, 0)
        self.assertFalse(any(
            "update portal_users" in query.lower()
            for query, _ in cursor.calls
        ))

    def test_failed_password_update_rolls_back(self):
        cursor = FakeCursor(user_rowcount=0)

        response, connection = self.post_password(cursor)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(connection.commits, 0)
        self.assertFalse(any(
            "update password_reset_otps" in query.lower()
            for query, _ in cursor.calls
        ))

    def test_missing_csrf_token_is_rejected(self):
        with patch.object(portal, "get_db") as get_db:
            response = self.client.post(
                "/status/reset/password",
                data={
                    "password": "A-long-test-password-123",
                    "confirm_password": "A-long-test-password-123",
                },
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 400)
        get_db.assert_not_called()


if __name__ == "__main__":
    unittest.main()
