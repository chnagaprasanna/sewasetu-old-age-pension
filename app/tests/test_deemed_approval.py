
import importlib.util
import os
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "scripts", "deemed_approval.py"
)
spec = importlib.util.spec_from_file_location("deemed_approval_test", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DeemedApprovalCutoffTests(unittest.TestCase):
    def test_cutoff_is_exactly_sla_days_before_now(self):
        now = datetime(2026, 10, 16, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))

        self.assertEqual(
            module.get_sla_cutoff(now),
            datetime(2026, 10, 1, 12, 0),
        )

    def test_naive_input_is_treated_as_ist(self):
        now = datetime(2026, 10, 16, 12, 0)

        self.assertEqual(
            module.get_sla_cutoff(now),
            datetime(2026, 10, 1, 12, 0),
        )

    def test_cutoff_uses_configured_sla_days(self):
        original_sla_days = module.SLA_DAYS
        try:
            module.SLA_DAYS = 10
            now = datetime(
                2026, 10, 16, 12, 0,
                tzinfo=ZoneInfo("Asia/Kolkata"),
            )

            self.assertEqual(
                module.get_sla_cutoff(now),
                datetime(2026, 10, 6, 12, 0),
            )
        finally:
            module.SLA_DAYS = original_sla_days

    def test_eligibility_boundary(self):
        now = datetime(2026, 10, 16, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        cutoff = module.get_sla_cutoff(now)

        submissions = {
            "one_second_too_old": cutoff - timedelta(seconds=1),
            "exactly_at_cutoff": cutoff,
            "one_second_too_recent": cutoff + timedelta(seconds=1),
        }

        # Mirrors the SQL condition: submitted_at <= cutoff.
        eligible = {
            name
            for name, submitted_at in submissions.items()
            if submitted_at <= cutoff
        }

        self.assertEqual(
            eligible,
            {"one_second_too_old", "exactly_at_cutoff"},
        )


if __name__ == "__main__":
    unittest.main()
