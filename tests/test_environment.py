import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import env_service


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "env.json"
        self.values = patch.dict(app.environment_values, {}, clear=True)
        self.values.start()
        self.file = patch.object(app, "ENVIRONMENT_FILE", self.path)
        self.file.start()
        os.environ.pop("NOKK_TEST_VARIABLE", None)

    def tearDown(self):
        os.environ.pop("NOKK_TEST_VARIABLE", None)
        self.file.stop()
        self.values.stop()
        self.directory.cleanup()

    def test_value_is_saved_applied_and_never_returned(self):
        snapshot = app.save_environment({
            "name": "NOKK_TEST_VARIABLE", "value": "segreto",
        })
        self.assertEqual(snapshot["count"], 1)
        self.assertEqual(os.environ["NOKK_TEST_VARIABLE"], "segreto")
        self.assertEqual(
            env_service.load_env_file(self.path), {"NOKK_TEST_VARIABLE": "segreto"}
        )
        self.assertNotIn("segreto", str(app.public_environment()))

    def test_empty_value_removes_the_variable(self):
        app.save_environment({"name": "NOKK_TEST_VARIABLE", "value": "segreto"})
        snapshot = app.save_environment({"name": "NOKK_TEST_VARIABLE", "value": ""})
        self.assertEqual(snapshot["variables"], [])
        self.assertNotIn("NOKK_TEST_VARIABLE", os.environ)
        self.assertEqual(env_service.load_env_file(self.path), {})

    def test_reserved_and_invalid_names_are_refused(self):
        for name in ("PATH", "SUPABASE_URL", "minuscola", "con-spazio"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    app.save_environment({"name": name, "value": "x"})

    def test_file_is_private(self):
        app.save_environment({"name": "NOKK_TEST_VARIABLE", "value": "x"})
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
