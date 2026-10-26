
import unittest
from unittest.mock import patch

from csrf_test_utils import add_csrf_token

import app as portal

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = APP_DIR.parent

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from app import app as portal_module

class PasswordResetRequestTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(
            TESTING=True,
            SECRET_KEY="test-only-secret",
        )
        self.client = portal.app.test_client()

    def test_invalid_mobile_does_not_connect_to_database_or_send_sms(self):
        with patch.object(portal, "get_db") as get_db, \
             patch.object(portal, "send_sms") as send_sms:
            response = self.client.post(
                "/status/reset",
                data=add_csrf_token(
                    self.client,
                    "/status/reset",
                    {"mobile": "invalid"},
                ),
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        get_db.assert_not_called()
        send_sms.assert_not_called()

    def test_reset_request_does_not_update_password_directly(self):
        with patch.object(portal, "get_db") as get_db, \
             patch.object(portal, "send_sms") as send_sms:

            class Cursor:
                def __init__(self):
                    self.queries = []

                def execute(self, query, params=None):
                    self.queries.append((query, params))

                def fetchone(self):
                    return None

                def close(self):
                    pass

            class Connection:
                def __init__(self):
                    self.cursor_obj = Cursor()

                def cursor(self):
                    return self.cursor_obj

                def commit(self):
                    pass

                def rollback(self):
                    pass

                def close(self):
                    pass

            connection = Connection()
            get_db.return_value = connection

            response = self.client.post(
                "/status/reset",
                data=add_csrf_token(
                    self.client,
                    "/status/reset",
                    {"mobile": "1234567890"},
                ),
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)

        password_updates = [
            query
            for query, _ in connection.cursor_obj.queries
            if query.lstrip().upper().startswith("UPDATE PORTAL_USERS")
        ]
        self.assertEqual(password_updates, [])
        send_sms.assert_not_called()


if __name__ == "__main__":
    unittest.main()
