"""Regression test: common citizen and SLA queries need supporting indexes."""
import os
import unittest


class SchemaIndexTests(unittest.TestCase):
    def test_indexes_cover_application_lookup_and_sla_queries(self):
        schema_path = os.path.join(os.path.dirname(__file__), "..", "schema.sql")
        with open(schema_path, encoding="utf-8") as schema_file:
            schema = schema_file.read().lower()
        self.assertIn("idx_applications_mobile_submitted", schema)
        self.assertIn("idx_applications_status_submitted", schema)
        self.assertIn("idx_otps_mobile_latest", schema)


if __name__ == "__main__":
    unittest.main()
