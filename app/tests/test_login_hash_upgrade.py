import hashlib
import unittest
from unittest.mock import patch

try:
    import app.app as portal
except ModuleNotFoundError:
    import app as portal

try:
    from app.tests.csrf_test_utils import add_csrf_token
except ModuleNotFoundError:
    from tests.csrf_test_utils import add_csrf_token


PASSWORD = "LegacyPassword123!"
MOBILE = "1111111111"


class FakeCursor:
    def __init__(self, stored_hash, application_exists=True):
        self.stored_hash = stored_hash
        self.application_exists = application_exists
        self.query = ""
        self.params = None
        self.rowcount = -1
        self.updates = []
        self.closed = False

    def execute(self, query, params=None):
        self.query = query
        self.params = params

        if "UPDATE portal_users" in query:
            self.updates.append(params)
            self.rowcount = 1

    def fetchone(self):
        if "SELECT password_hash" in self.query:
            return (self.stored_hash,)
        if "SELECT id" in self.query and "applications" in self.query:
            return (123,) if self.application_exists else None
        return None

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class LoginHashUpgradeTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(
            TESTING=True,
            SECRET_KEY="test-only-secret",
            WTF_CSRF_ENABLED=False,
        )
        self.client = portal.app.test_client()

    def login(self, stored_hash, password):
        cursor = FakeCursor(stored_hash)
        first_connection = FakeConnection(cursor)
        second_connection = FakeConnection(FakeCursor(stored_hash))

        with patch.object(
            portal, "get_db",
            side_effect=[first_connection, second_connection],
        ):
            response = self.client.post(
                "/status",
                data=add_csrf_token(
                    self.client,
                    "/status",
                    {"mobile": MOBILE, "password": password},
                ),
                follow_redirects=False,
            )

        return response, cursor, first_connection

    def test_successful_legacy_login_upgrades_hash(self):
        old_hash = hashlib.sha256(PASSWORD.encode("utf-8")).hexdigest()

        response, cursor, connection = self.login(old_hash, PASSWORD)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(cursor.updates), 1)
        new_hash, mobile, expected_old_hash = cursor.updates[0]
        self.assertEqual(mobile, MOBILE)
        self.assertEqual(expected_old_hash, old_hash)
        self.assertNotEqual(new_hash, old_hash)
        self.assertTrue(portal.verify_password(new_hash, PASSWORD)[0])
        self.assertTrue(connection.committed)
        self.assertFalse(connection.rolled_back)

    def test_wrong_password_does_not_upgrade_legacy_hash(self):
        old_hash = hashlib.sha256(PASSWORD.encode("utf-8")).hexdigest()

        response, cursor, connection = self.login(
            old_hash, "WrongPassword123!"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(cursor.updates, [])
        self.assertFalse(connection.committed)
        self.assertFalse(connection.rolled_back)

    def test_modern_hash_does_not_trigger_upgrade(self):
        modern_hash = portal.hash_password(PASSWORD)

        response, cursor, connection = self.login(modern_hash, PASSWORD)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(cursor.updates, [])
        self.assertFalse(connection.committed)
        self.assertFalse(connection.rolled_back)


if __name__ == "__main__":
    unittest.main()
