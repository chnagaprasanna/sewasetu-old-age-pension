"""Regression tests for accessible validation and upload checks."""
import io
import unittest
from unittest.mock import patch

try:
    import app.app as portal
except ModuleNotFoundError:
    import app as portal


class CitizenValidationTests(unittest.TestCase):
    def setUp(self):
        portal.app.config.update(TESTING=True, SECRET_KEY="test-only-secret")
        self.client = portal.app.test_client()

    def test_wrong_captcha_does_not_send_an_otp(self):
        with self.client.session_transaction() as session:
            session["captcha_answer"] = 3
        with patch.object(portal, "get_db") as get_db:
            response = self.client.post("/apply", data={
                "mobile": "9876543210", "captcha": "999"
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"security check", response.data.lower())
        get_db.assert_not_called()

    def test_fake_pdf_content_is_rejected_with_a_clear_message(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
        response = self.client.post("/upload", data={
            "document": (io.BytesIO(b"this is not a PDF"), "proof.pdf")
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid PDF", response.data)


if __name__ == "__main__":
    unittest.main()
