import hashlib
import unittest

try:
    import app.app as portal
except ModuleNotFoundError:
    import app as portal


class PasswordHashTests(unittest.TestCase):
    def test_new_hash_verifies_correct_password(self):
        stored_hash = portal.hash_password("TestPassword123!")

        valid, is_legacy = portal.verify_password(
            stored_hash, "TestPassword123!"
        )

        self.assertTrue(valid)
        self.assertFalse(is_legacy)

    def test_new_hash_rejects_wrong_password(self):
        stored_hash = portal.hash_password("TestPassword123!")

        valid, is_legacy = portal.verify_password(
            stored_hash, "WrongPassword123!"
        )

        self.assertFalse(valid)
        self.assertFalse(is_legacy)

    def test_legacy_sha256_hash_verifies_correct_password(self):
        password = "LegacyPassword123!"
        stored_hash = hashlib.sha256(
            password.encode("utf-8")
        ).hexdigest()

        valid, is_legacy = portal.verify_password(
            stored_hash, password
        )

        self.assertTrue(valid)
        self.assertTrue(is_legacy)

    def test_legacy_sha256_hash_rejects_wrong_password(self):
        password = "LegacyPassword123!"
        stored_hash = hashlib.sha256(
            password.encode("utf-8")
        ).hexdigest()

        valid, is_legacy = portal.verify_password(
            stored_hash, "WrongPassword123!"
        )

        self.assertFalse(valid)
        self.assertTrue(is_legacy)

    def test_malformed_hash_is_rejected(self):
        valid, is_legacy = portal.verify_password(
            "not-a-valid-hash", "AnyPassword123!"
        )

        self.assertFalse(valid)
        self.assertFalse(is_legacy)


if __name__ == "__main__":
    unittest.main()
