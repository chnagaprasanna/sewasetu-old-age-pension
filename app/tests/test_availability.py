"""Regression tests for request-scoped DB cleanup and bounded PDF rendering."""
import unittest
from datetime import datetime, date
from unittest.mock import patch

try:
    import app.app as portal  # repository root
except ModuleNotFoundError:
    import app as portal      # application container (app.py at /app/app.py)


class FakeConnection:
    def __init__(self):
        self.closed = False
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class FakeCursor:
    def execute(self, query, params=None):
        pass

    def fetchone(self):
        return ("SSP26123456", "Citizen One", "1111111111", date(1940, 1, 1),
                "Village", "Sonari", "123456789012", "ABCD0123456",
                datetime(2026, 1, 1), "PENDING")


class CountingPDF:
    last_instance = None

    def __init__(self):
        self.line_calls = 0
        CountingPDF.last_instance = self

    def add_page(self): pass
    def set_font(self, *args, **kwargs): pass
    def cell(self, *args, **kwargs): pass
    def ln(self, *args, **kwargs): pass
    def line(self, *args, **kwargs): self.line_calls += 1
    def multi_cell(self, *args, **kwargs): pass
    def output(self): return b"pdf"


class AvailabilityTests(unittest.TestCase):
    def test_open_db_connection_is_closed_at_request_teardown(self):
        conn = FakeConnection()
        with portal.app.test_request_context("/"):
            with patch.object(portal.psycopg2, "connect", return_value=conn):
                portal.get_db()
            portal.close_request_db_connections(RuntimeError("simulated route error"))
        self.assertTrue(conn.closed)
        self.assertTrue(conn.rolled_back)

    def test_acknowledgment_generation_uses_bounded_drawing_operations(self):
        with patch.object(portal, "FPDF", CountingPDF):
            portal.generate_acknowledgment(FakeCursor(), 1)
        self.assertLessEqual(CountingPDF.last_instance.line_calls, 10)


if __name__ == "__main__":
    unittest.main()
