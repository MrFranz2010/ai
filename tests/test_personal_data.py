import json
import tempfile
import threading
import unittest
from pathlib import Path

import bot_pipelines
import bots
import personal_data
import planner_scope
import user_state


class FakeRuntime:
    def __init__(self, root):
        self.CONFIG_FILE = Path(root) / "config.json"
        self.PLANNER_FILE = Path(root) / "planner.json"
        self.config_lock = threading.Lock()
        self.config = {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key": "server-key",
        }
        self.planner = {"events": [], "tasks": []}
        self.personal_data = personal_data

    def save_json_file(self, path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    def default_planner(self):
        return {"events": [], "tasks": []}

    def validate_planner(self, data):
        return data


class PersonalDataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime = FakeRuntime(self.temp.name)
        self.original = (
            personal_data.runtime, bots.runtime, planner_scope.runtime
        )
        personal_data.runtime = self.runtime
        personal_data.reset_cache()
        bots.runtime = self.runtime
        planner_scope.runtime = self.runtime
        planner_scope.PLANNER_PER_USER = True
        personal_data.set_current_user("")

    def tearDown(self):
        personal_data.set_current_user("")
        personal_data.reset_cache()
        (
            personal_data.runtime,
            bots.runtime,
            planner_scope.runtime,
        ) = self.original

    def test_config_overlay_is_per_user_with_server_fallback(self):
        personal_data.save_personal("anna", {"system_prompt": "Parla come Anna."})
        effective = personal_data.effective_config(
            "anna", self.runtime.config
        )
        self.assertEqual(effective["system_prompt"], "Parla come Anna.")
        self.assertEqual(effective["api_key"], "server-key")
        self.assertNotIn(
            "system_prompt",
            personal_data.effective_config("bruno", self.runtime.config),
        )

    def test_planner_is_saved_per_user_and_loaded_by_scope(self):
        plan = {"events": [{"id": "a" * 32, "title": "Dentista"}], "tasks": []}
        personal_data.set_current_user("anna")
        personal_data.save_planner("anna", plan)
        self.assertIsNone(personal_data.planner("bruno"))
        planner_scope.scope("anna")
        self.assertEqual(self.runtime.planner["events"][0]["title"], "Dentista")

    def test_bots_and_pipelines_hide_other_users_items(self):
        personal_data.set_current_user("anna")
        self.assertTrue(bots._visible({"owner": "anna"}))
        self.assertFalse(bots._visible({"owner": "bruno"}))
        self.assertTrue(bots._owned({"owner": "anna"}))
        self.assertFalse(bots._owned({"owner": ""}))
        self.assertFalse(bots._owned({"owner": "bruno"}))
        self.assertTrue(bots._visible({"owner": ""}))
        self.assertTrue(bot_pipelines._visible({"owner": "anna"}))
        self.assertFalse(bot_pipelines._visible({"owner": "bruno"}))
        self.assertTrue(bot_pipelines._visible({"owner": ""}))
        personal_data.set_current_user("")
        self.assertTrue(bots._visible({"owner": "bruno"}))
        self.assertTrue(bot_pipelines._visible({"owner": "bruno"}))

    def test_state_files_live_in_the_user_folder(self):
        server = Path(self.temp.name) / "telegram.json"
        personal_data.set_current_user("anna")
        anna = user_state.path("telegram.json", server)
        personal_data.set_current_user("bruno")
        bruno = user_state.path("telegram.json", server)
        personal_data.set_current_user("")
        self.assertEqual(user_state.path("telegram.json", server), server)
        self.assertNotEqual(anna, bruno)
        self.assertIn("anna", str(anna))


if __name__ == "__main__":
    unittest.main()
