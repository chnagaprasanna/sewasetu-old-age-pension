"""Regression test: Indian-language names must survive input normalization."""
import unittest
try:
    import app.app as portal  # repository root
except ModuleNotFoundError:
    import app as portal      # application container (app.py at /app/app.py)


class UnicodeNameTests(unittest.TestCase):
    def test_indian_language_name_is_not_truncated_by_utf8_byte_count(self):
        name = "प्रसन्न चितामणि"
        self.assertEqual(portal.sanitize(name), name)

    def test_name_limit_counts_characters_not_utf8_bytes(self):
        name = "தமிழ்" * 10
        self.assertEqual(portal.sanitize(name), name)


if __name__ == "__main__":
    unittest.main()
