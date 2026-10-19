
import importlib.util
import os
import unittest
from datetime import datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo


SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "scripts", "deemed_approval.py"
)
spec = importlib.util.spec_from_file_location(
    "deemed_approval_cleanup_test", SCRIPT
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DeemedApprovalCleanupTests(unittest.TestCase):
    def test_connection_closes_when_sql_execution_fails(self):
        connection = Mock()
        cursor = Mock()
        connection.cursor.return_value = cursor
        cursor.execute.side_effect = RuntimeError("simulated SQL failure")

        fixed_now = datetime(
            2026, 10, 19, 12, 0,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        )

        with self.assertRaisesRegex(RuntimeError, "simulated SQL failure"):
            module.main(
                now=fixed_now,
                connection_factory=lambda **kwargs: connection,
            )

        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()
        connection.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
