
"""Unit tests for password-reset OTP verification; no real database access."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import app as portal
from csrf_test_utils import add_csrf_token


class FakeCursor:
    def __init__(self, row=None, expiry_result=True):
        self.row = row
        self.expiry_result = expiry_result
        self.calls = []
        self.current_query = ""
        self.closed = False

    def execute(self, query, params=None):
        self.current_query = query
        self.calls.append((query, params))

    def fetchone(self):
        query = self.current_query.lower()
        if "select id, code_hash, expires_at" in query:
            return self.row
        if "select (" in query and "current_timestamp" in query:
            return (self.expiry_result,)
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


class PasswordResetVerifyTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(
            TESTING=True,
            SECRET_KEY="test-only-secret",
        )
        self.client = portal.app.test_client()
        self.mobile = "1234567890"
        self.code = "123456"
        self.expires_at = datetime.now() + timedelta(minutes=5)

    def post_code(self, row, expiry_result=True, code=None):
        cursor = FakeCursor(row=row, expiry_result=expiry_result)
        connection = FakeConnection(cursor)

        form_url = f"/status/reset/verify?mobile={self.mobile}"

        with patch.object(portal, "get_db", return_value=connection):
            response = self.client.post(
                "/status/reset/verify",
                data=add_csrf_token(
                    self.client,
                    form_url,
                    {
                        "mobile": self.mobile,
                        "otp": code or self.code,
                    },
                ),
                follow_redirects=False,
            )

        return response, cursor, connection

    def test_malformed_code_is_rejected_before_database_access(self):
        form_url = f"/status/reset/verify?mobile={self.mobile}"

        with patch.object(portal, "get_db") as get_db:
            response = self.client.post(
                "/status/reset/verify",
                data=add_csrf_token(
                    self.client,
                    form_url,
                    {"mobile": self.mobile, "otp": "12"},
                ),
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 200)
        get_db.assert_not_called()

    def test_missing_otp_record_is_rejected(self):
        response, _, connection = self.post_code(None)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.rollbacks, 1)
        with self.client.session_transaction() as session:
            self.assertNotIn("password_reset_id", session)

    def test_expired_otp_is_rejected(self):
        row = (
            7,
            portal._reset_code_hash(self.code),
            self.expires_at,
            0,
            None,
        )
        response, _, connection = self.post_code(
            row,
            expiry_result=False,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.rollbacks, 1)

    def test_five_existing_failures_are_rejected_without_increment(self):
        row = (
            7,
            portal._reset_code_hash(self.code),
            self.expires_at,
            5,
            None,
        )
        response, cursor, connection = self.post_code(row)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.rollbacks, 1)
        self.assertFalse(any(
            "failed_attempts = failed_attempts + 1" in query
            for query, _ in cursor.calls
        ))

    def test_wrong_code_increments_failed_attempts(self):
        row = (
            7,
            portal._reset_code_hash("654321"),
            self.expires_at,
            0,
            None,
        )
        response, cursor, connection = self.post_code(row)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.commits, 1)
        self.assertTrue(any(
            "failed_attempts = failed_attempts + 1" in query
            for query, _ in cursor.calls
        ))

    def test_correct_code_sets_verified_session_and_redirects(self):
        row = (
            7,
            portal._reset_code_hash(self.code),
            self.expires_at,
            0,
            None,
        )
        response, _, connection = self.post_code(row)

        self.assertEqual(response.status_code, 302)
        self.assertIn(
            "/status/reset/password",
            response.headers["Location"],
        )
        self.assertEqual(connection.commits, 1)
        with self.client.session_transaction() as session:
            self.assertEqual(session["password_reset_id"], 7)
            self.assertEqual(
                session["password_reset_mobile"],
                self.mobile,
            )
            self.assertIn("password_reset_verified_at", session)


if __name__ == "__main__":
    unittest.main()
