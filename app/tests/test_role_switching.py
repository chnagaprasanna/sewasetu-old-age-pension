"""Regression test: switching from admin to citizen login must drop staff authority."""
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


class FakeCursor:
    def __init__(self):
        self.query = ""

    def execute(self, query, params=None):
        self.query = query

    def fetchone(self):
        if "password_hash" in self.query:
            return (portal.hash_password("citizen-password"),)
        if "SELECT id FROM applications" in self.query:
            return (123,)
        return None

    def close(self):
        pass


class FakeConnection:
    closed = False

    def cursor(self):
        return FakeCursor()

    def close(self):
        self.closed = True


class RoleSwitchingTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(TESTING=True, SECRET_KEY="test-only-secret")
        self.client = portal.app.test_client()


    def test_citizen_login_clears_prior_admin_role(self):
        with self.client.session_transaction() as session:
            session["admin"] = True
            session["logged_in"] = True

        with patch.object(
            portal, "get_db",
            side_effect=[FakeConnection(), FakeConnection()]
        ):
            response = self.client.post(
                "/status",
                data=add_csrf_token(
                    self.client,
                    "/status",
                    {
                        "mobile": "1111111111",
                        "password": "citizen-password",
                    },
                ),
            )

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn("admin", session)
            self.assertEqual(session.get("portal_mobile"), "1111111111")



if __name__ == "__main__":
    unittest.main()
