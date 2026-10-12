"""Regression test: nightly deemed-approval job must load shipped config."""
import importlib.util
import os
import unittest


class SchedulerConfigTests(unittest.TestCase):
    def test_scheduler_loads_the_existing_app_config(self):
        script = os.path.join(os.path.dirname(__file__), "..", "app", "scripts",
                              "deemed_approval.py")
        spec = importlib.util.spec_from_file_location("deemed_approval_under_test", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(module.CONFIG_PATH.endswith(os.path.join("config", "app.ini")))
        self.assertTrue(os.path.isfile(module.CONFIG_PATH))


if __name__ == "__main__":
    unittest.main()
