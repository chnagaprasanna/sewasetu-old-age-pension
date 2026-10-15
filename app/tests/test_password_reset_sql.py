"""Regression test: reset-password input must never be interpolated into SQL."""
import unittest
from unittest.mock import patch

try:
    import app.app as portal  # repository root
except ModuleNotFoundError:
    import app as portal      # application container (app.py at /app/app.py)


class RecordingCursor:
    def __init__(self):
        self.calls = []

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        return None

    def close(self):
        pass


class RecordingConnection:
    def __init__(self):
        self.cur = RecordingCursor()
        self.closed = False

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True


class PasswordResetSQLTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(TESTING=True, SECRET_KEY="test-only-secret")
        self.client = portal.app.test_client()

    def test_mobile_is_passed_as_a_query_parameter(self):
        mobile = "1234567890' OR '1'='1"
        conn = RecordingConnection()
        with patch.object(portal, "get_db", return_value=conn):
            response = self.client.post("/status/reset", data={"mobile": mobile})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/status")

        query, params = conn.cur.calls[0]
        self.assertNotIn(mobile, query)
        self.assertEqual(params, (mobile,))

if __name__ == "__main__":
    unittest.main()
