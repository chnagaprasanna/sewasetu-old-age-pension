
"""Regression tests: reset-password input must never be interpolated into SQL."""
import unittest
from unittest.mock import patch

import app as portal
from csrf_test_utils import add_csrf_token


class RecordingCursor:
    def __init__(self):
        self.calls = []
        self.current_query = ""

    def execute(self, query, params=None):
        self.calls.append((query, params))
        self.current_query = " ".join(query.lower().split())

    def fetchone(self):
        if self.current_query.startswith(
            "select mobile from portal_users"
        ):
            return ("1234567890",)
        return None

    def close(self):
        pass


class RecordingConnection:
    def __init__(self):
        self.cur = RecordingCursor()
        self.closed = False

    def cursor(self):
        return self.cur

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class PasswordResetSQLTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(
            TESTING=True,
            SECRET_KEY="test-only-secret",
        )
        self.client = portal.app.test_client()

    def test_mobile_is_passed_as_a_query_parameter(self):
        mobile = "1234567890"
        conn = RecordingConnection()

        with patch.object(portal, "get_db", return_value=conn), \
             patch.object(portal, "send_sms"):
            response = self.client.post(
                "/status/reset",
                data=add_csrf_token(
                    self.client,
                    "/status/reset",
                    {"mobile": mobile},
                ),
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(conn.cur.calls)

        lookup = next(
            (query, params)
            for query, params in conn.cur.calls
            if "select mobile from portal_users" in query.lower()
        )
        query, params = lookup

        self.assertNotIn(mobile, query)
        self.assertEqual(params, (mobile,))

    def test_invalid_mobile_is_rejected_before_database_access(self):
        mobile = "1234567890' OR '1'='1"

        with patch.object(portal, "get_db") as get_db:
            response = self.client.post(
                "/status/reset",
                data=add_csrf_token(
                    self.client,
                    "/status/reset",
                    {"mobile": mobile},
                ),
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        get_db.assert_not_called()


if __name__ == "__main__":
    unittest.main()
