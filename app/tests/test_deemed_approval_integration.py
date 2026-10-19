
import importlib.util
import os
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import psycopg2


SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "scripts", "deemed_approval.py"
)
spec = importlib.util.spec_from_file_location(
    "deemed_approval_integration", SCRIPT
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_DB = "sewasetu_test"
TEST_APPS = ("TEST-OLD", "TEST-BOUNDARY", "TEST-NEW")
FIXED_NOW = datetime(
    2026, 10, 19, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata")
)


class DeemedApprovalIntegrationTests(unittest.TestCase):
    def test_scheduler_updates_only_overdue_test_records(self):
        original_db_name = module.config.get("database", "name")
        module.config.set("database", "name", TEST_DB)

        def guarded_connect(**kwargs):
            if kwargs.get("dbname") != TEST_DB:
                raise AssertionError(
                    "Safety guard: only sewasetu_test is permitted"
                )
            return psycopg2.connect(**kwargs)

        def connect_test_db():
            return guarded_connect(
                host=module.config.get("database", "host"),
                port=module.config.get("database", "port"),
                dbname=TEST_DB,
                user=module.config.get("database", "user"),
                password=os.environ.get("SEWA_DB_PASSWORD"),
            )

        original_rows = None

        try:
            # Capture original values before making any changes.
            with connect_test_db() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT application_no, status, submitted_at,
                               decided_at, decided_by
                        FROM applications
                        WHERE application_no = ANY(%s)
                        ORDER BY application_no
                        """,
                        (list(TEST_APPS),),
                    )
                    rows = cur.fetchall()

                    if len(rows) != len(TEST_APPS):
                        self.fail(
                            "Expected all three fictional test records; "
                            "no test data was changed."
                        )

                    original_rows = {
                        row[0]: row[1:] for row in rows
                    }

                    # Prepare the exact cutoff boundary for this test.
                    cur.execute(
                        """
                        UPDATE applications
                        SET status = 'PENDING',
                            decided_at = NULL,
                            decided_by = NULL,
                            submitted_at = CASE application_no
                                WHEN 'TEST-OLD'
                                    THEN TIMESTAMP '2026-10-04 11:59:00'
                                WHEN 'TEST-BOUNDARY'
                                    THEN TIMESTAMP '2026-10-04 12:00:00'
                                WHEN 'TEST-NEW'
                                    THEN TIMESTAMP '2026-10-04 12:01:00'
                            END
                        WHERE application_no = ANY(%s)
                        """,
                        (list(TEST_APPS),),
                    )
                    self.assertEqual(cur.rowcount, 3)

            mock_response = Mock()
            mock_response.raise_for_status.return_value = None

            with patch.object(
                module.requests, "post", return_value=mock_response
            ) as mock_post:
                module.main(
                    now=FIXED_NOW,
                    connection_factory=guarded_connect,
                )

                with connect_test_db() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            SELECT application_no, status, decided_by
                            FROM applications
                            WHERE application_no = ANY(%s)
                            """,
                            (list(TEST_APPS),),
                        )
                        first_run_rows = {
                            row[0]: (row[1], row[2])
                            for row in cur.fetchall()
                        }

                self.assertEqual(
                    first_run_rows["TEST-OLD"],
                    ("DEEMED_APPROVED", "RTPS-AUTO"),
                )
                self.assertEqual(
                    first_run_rows["TEST-BOUNDARY"],
                    ("DEEMED_APPROVED", "RTPS-AUTO"),
                )
                self.assertEqual(
                    first_run_rows["TEST-NEW"],
                    ("PENDING", None),
                )
                self.assertEqual(mock_post.call_count, 2)

                # A repeat run must not approve or notify these records again.
                module.main(
                    now=FIXED_NOW,
                    connection_factory=guarded_connect,
                )
                self.assertEqual(mock_post.call_count, 2)

                with connect_test_db() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            SELECT application_no, status, decided_by
                            FROM applications
                            WHERE application_no = ANY(%s)
                            """,
                            (list(TEST_APPS),),
                        )
                        second_run_rows = {
                            row[0]: (row[1], row[2])
                            for row in cur.fetchall()
                        }

                self.assertEqual(second_run_rows, first_run_rows)

        finally:
            try:
                # Restore the captured values, not assumed defaults.
                if original_rows is not None:
                    with connect_test_db() as conn:
                        with conn.cursor() as cur:
                            for app_no, values in original_rows.items():
                                status, submitted_at, decided_at, decided_by = values
                                cur.execute(
                                    """
                                    UPDATE applications
                                    SET status = %s,
                                        submitted_at = %s,
                                        decided_at = %s,
                                        decided_by = %s
                                    WHERE application_no = %s
                                    """,
                                    (
                                        status,
                                        submitted_at,
                                        decided_at,
                                        decided_by,
                                        app_no,
                                    ),
                                )
            finally:
                module.config.set("database", "name", original_db_name)


if __name__ == "__main__":
    unittest.main()
