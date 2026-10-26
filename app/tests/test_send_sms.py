
import unittest
from unittest.mock import Mock, patch

import app as portal


class SendSmsTests(unittest.TestCase):
    @patch.object(portal.requests, "post")
    def test_successful_queue_returns_true(self, mock_post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"status": "queued", "id": 1}
        mock_post.return_value = response

        result = portal.send_sms("1234567890", "Test message")

        self.assertTrue(result)
        mock_post.assert_called_once_with(
            portal.SMS_GATEWAY_URL + "/api/send",
            json={"to": "1234567890", "text": "Test message"},
            timeout=5,
        )

    @patch.object(portal.requests, "post")
    def test_http_error_returns_false(self, mock_post):
        import requests

        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError(
            "HTTP 500"
        )
        mock_post.return_value = response

        self.assertFalse(portal.send_sms("1234567890", "Test message"))

    @patch.object(portal.requests, "post")
    def test_connection_error_returns_false(self, mock_post):
        import requests

        mock_post.side_effect = requests.ConnectionError("unavailable")

        self.assertFalse(portal.send_sms("1234567890", "Test message"))

    @patch.object(portal.requests, "post")
    def test_invalid_json_returns_false(self, mock_post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.side_effect = ValueError("invalid JSON")
        mock_post.return_value = response

        self.assertFalse(portal.send_sms("1234567890", "Test message"))

    @patch.object(portal.requests, "post")
    def test_unexpected_response_returns_false(self, mock_post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"status": "error"}
        mock_post.return_value = response

        self.assertFalse(portal.send_sms("1234567890", "Test message"))


if __name__ == "__main__":
    unittest.main()
