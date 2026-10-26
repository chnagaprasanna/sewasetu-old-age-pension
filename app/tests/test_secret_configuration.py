"""Regression tests: deployment credentials must come from the environment."""
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

try:
    import app.app as portal
except ModuleNotFoundError:
    import app as portal


class SecretConfigurationTests(unittest.TestCase):
    def test_database_connection_uses_deployment_password(self):
        with patch.dict(os.environ, {"SEWA_DB_PASSWORD": "test-only-db-secret"}):
            with patch.object(portal.psycopg2, "connect", return_value="connection") as connect:
                result = portal.get_db()
        self.assertEqual(result, "connection")
        self.assertEqual(connect.call_args.kwargs["password"], "test-only-db-secret")

    def test_shipped_config_does_not_contain_the_old_database_password(self):
        config_path = os.path.join(os.path.dirname(portal.__file__), "config", "app.ini")
        with open(config_path, encoding="utf-8") as config_file:
            config = config_file.read()
        self.assertNotIn("sewasetu" + "123", config)
        self.assertNotIn("ssp-prod-key-" + "2023-donotshare", config)
        self.assertNotIn("secret_key =", config.lower())

    def test_application_refuses_to_start_without_secret_key(self):
        env = os.environ.copy()
        env.pop("SEWA_SECRET_KEY", None)

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import app.app",
            ],
            cwd=os.getcwd(),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "SEWA_SECRET_KEY must be configured",
            result.stderr,
        )


if __name__ == "__main__":
    unittest.main()
