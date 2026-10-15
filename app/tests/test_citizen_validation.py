"""Regression tests for accessible validation and upload checks."""
import io
import unittest
from unittest.mock import patch

try:
    import app.app as portal
except ModuleNotFoundError:
    import app as portal



class DuplicateCheckCursor:
    def __init__(self, application_exists):
        self.application_exists = application_exists
        self.calls = []

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        return (1,) if self.application_exists else None

    def close(self):
        pass
class DuplicateCheckConnection:
    def __init__(self, application_exists):
        self.cur = DuplicateCheckCursor(application_exists)
        self.closed = False

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True

    def commit(self):
        pass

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

    def test_step1_requires_name_and_valid_date_of_birth(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"

        response = self.client.post("/form/1", data={
            "applicant_name": "",
            "dob": "not-a-date",
            "gender": "Male",
            "marital_status": "Unmarried"
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter the applicant&#39;s full name", response.data)
        self.assertIn(b"Enter a valid date of birth", response.data)


    def test_step1_rejects_us_date_format(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"

        response = self.client.post("/form/1", data={
            "applicant_name": "Test Applicant",
            "dob": "12/31/2000",
            "gender": "Male",
            "marital_status": "Unmarried"
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"valid date of birth in DD/MM/YYYY format",
            response.data
        )


    def test_step1_rejects_applicant_below_minimum_age(self):
        from datetime import date, timedelta

        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"

        underage_dob = (date.today() - timedelta(days=365 * 40)).strftime("%d/%m/%Y")
        response = self.client.post("/form/1", data={
            "applicant_name": "Test Applicant",
            "dob": underage_dob,
            "gender": "Male",
            "marital_status": "Unmarried"
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"at least 60 years old", response.data)
    def test_step2_requires_village_and_block(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
            session["form_data"] = {
                "applicant_name": "Test Applicant",
                "dob": "01/01/1960"
            }

        response = self.client.post("/form/2", data={
            "village": "",
            "block": ""
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter your village or town.", response.data)
        self.assertIn(b"Select your block.", response.data)

    def test_step3_requires_bank_account(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
            session["form_data"] = {
                "applicant_name": "Test Applicant",
                "dob": "01/01/1960",
                "village": "Test Village",
                "block": "Test Block"
            }

        response = self.client.post("/form/3", data={
            "bank_account": "",
            "ifsc": ""
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter the bank account number.", response.data)

    def test_step3_requires_ifsc(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
            session["form_data"] = {
                "applicant_name": "Test Applicant",
                "dob": "01/01/1960",
                "village": "Test Village",
                "block": "Test Block"
            }

        response = self.client.post("/form/3", data={
            "bank_account": "123456789012",
            "ifsc": ""
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter the bank IFSC code.", response.data)

    def test_step3_rejects_invalid_ifsc_format(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
            session["form_data"] = {
                "applicant_name": "Test Applicant",
                "dob": "01/01/1960",
                "village": "Test Village",
                "block": "Test Block"
            }

        response = self.client.post("/form/3", data={
            "bank_account": "123456789012",
            "ifsc": "INVALID"
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid 11-character", response.data)

    def test_step3_accepts_valid_ifsc_format(self):
        with self.client.session_transaction() as session:
            session["verified_mobile"] = "9876543210"
            session["form_data"] = {
                "applicant_name": "Test Applicant",
                "dob": "01/01/1960",
                "village": "Test Village",
                "block": "Test Block"
            }

        response = self.client.post("/form/3", data={
            "bank_account": "123456789012",
            "ifsc": "HDFC0001234"
        })

        self.assertIn(response.status_code, (302, 303))
        with self.client.session_transaction() as session:
            self.assertEqual(
                session["form_data"]["ifsc"], "HDFC0001234"
            )

    def test_existing_application_shows_duplicate_page_without_otp(self):
        conn = DuplicateCheckConnection(application_exists=True)

        with self.client.session_transaction() as session:
            session["captcha_answer"] = 10

        with patch.object(portal, "deadline_remaining", return_value=3600), \
             patch.object(portal, "get_db", return_value=conn) as get_db, \
             patch.object(portal, "send_sms") as send_sms, \
             patch.object(portal.random, "randint") as randint:

            response = self.client.post("/apply", data={
                "mobile": "9876543210",
                "captcha": "10"
            })

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Application Already Exists", response.data)
        self.assertIn(b"Track Your Application", response.data)
        self.assertEqual(len(conn.cur.calls), 1)
        self.assertIn("SELECT 1 FROM applications", conn.cur.calls[0][0])
        get_db.assert_called_once()
        send_sms.assert_not_called()
        randint.assert_not_called()
        self.assertTrue(conn.closed)

    def test_new_mobile_continues_to_otp_flow(self):
        conn = DuplicateCheckConnection(application_exists=False)

        with self.client.session_transaction() as session:
            session["captcha_answer"] = 10

        with patch.object(portal, "deadline_remaining", return_value=3600), \
             patch.object(portal, "get_db", return_value=conn), \
             patch.object(portal, "send_sms") as send_sms, \
             patch.object(portal.random, "randint", return_value=123456):

            response = self.client.post("/apply", data={
                "mobile": "9876543210",
                "captcha": "10"
            })

        self.assertIn(response.status_code, (302, 303))
        self.assertEqual(response.headers["Location"].endswith("/verify"), True)
        self.assertEqual(len(conn.cur.calls), 2)
        self.assertIn("SELECT 1 FROM applications", conn.cur.calls[0][0])
        self.assertIn("INSERT INTO otps", conn.cur.calls[1][0])
        send_sms.assert_called_once()
        self.assertIn("123456", send_sms.call_args.args[1])
        self.assertTrue(conn.closed)

    def test_duplicate_check_uses_parameterized_mobile_query(self):
        conn = DuplicateCheckConnection(application_exists=True)

        with self.client.session_transaction() as session:
            session["captcha_answer"] = 10

        with patch.object(portal, "deadline_remaining", return_value=3600), \
             patch.object(portal, "get_db", return_value=conn):

            self.client.post("/apply", data={
                "mobile": "9876543210",
                "captcha": "10"
            })

        query, params = conn.cur.calls[0]
        self.assertNotIn("9876543210", query)
        self.assertEqual(params, ("9876543210",))


if __name__ == "__main__":
    unittest.main()
