import importlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import app as app_module
from api_access import make_api_key_record, resolve_api_key
import bot_pipelines
import bots
import personal_data
import planner_scope
import updater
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


class TwoUserIsolationTests(unittest.TestCase):
    """Due utenti non si vedono Telegram, calendario, procedure e memorie."""

    NAMES = (
        "CONFIG_FILE", "TELEGRAM_FILE", "GOOGLE_CALENDAR_FILE",
        "WORKFLOWS_FILE", "HUB_FILE", "API_FILE", "USAGE_FILE",
        "PUSH_FILE",
    )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.original = {name: getattr(app_module, name) for name in self.NAMES}
        for name in self.NAMES:
            setattr(app_module, name, root / Path(self.original[name]).name)
        personal_data.runtime = app_module
        personal_data.reset_cache()
        personal_data.set_current_user("")
        user_state.runtime = app_module
        user_state.last_user = ""
        user_state._admin_snapshot = None
        with mock.patch.object(updater, "auto_update"):
            self.local = importlib.import_module("linux_start")
        self.memory_file = self.local.SHARED_MEMORY_FILE
        self.local.SHARED_MEMORY_FILE = root / "shared_memory.json"

    def tearDown(self):
        for name, value in self.original.items():
            setattr(app_module, name, value)
        self.local.SHARED_MEMORY_FILE = self.memory_file
        personal_data.set_current_user("")
        personal_data.reset_cache()
        user_state.last_user = ""
        user_state._admin_snapshot = None

    def _as(self, username):
        personal_data.set_current_user(username)

    def test_two_users_keep_state_apart(self):
        self._as("anna")
        telegram = app_module.load_telegram_file()
        telegram["token"] = "123456789:AAFakeTokenForTests123"
        telegram["bot_username"] = "anna_bot"
        app_module.save_telegram_file(telegram)
        calendar = app_module.default_google_calendar()
        calendar["client_id"] = "anna-client"
        app_module.save_google_calendar_file(calendar)
        workflows_path = app_module.user_state.path(
            "workflows.json", app_module.WORKFLOWS_FILE
        )
        app_module.save_json_file(workflows_path, [])
        self.local.save_memories(["Anna studia medicina"])

        self._as("bruno")
        self.assertIsNone(app_module.load_telegram_file()["token"])
        self.assertIsNone(app_module.load_google_calendar_file()["client_id"])
        self.assertEqual(app_module.load_workflows_file(), [])
        self.assertEqual(self.local.load_memories(), [])
        self.assertNotEqual(
            workflows_path,
            app_module.user_state.path(
                "workflows.json", app_module.WORKFLOWS_FILE
            ),
        )

        self._as("anna")
        self.assertEqual(
            app_module.load_telegram_file()["token"],
            "123456789:AAFakeTokenForTests123",
        )
        self.assertEqual(
            app_module.load_google_calendar_file()["client_id"], "anna-client"
        )
        self.assertEqual(self.local.load_memories(), ["Anna studia medicina"])

    def test_memories_from_a_file_stay_with_their_user(self):
        from shared_memory import merge_memory_file
        self._as("anna")
        self.local.save_memories(
            merge_memory_file([], "storia.txt", "Esame il 20 novembre")
        )
        self._as("bruno")
        self.assertEqual(self.local.load_memories(), [])
        self._as("anna")
        self.assertIn(
            "[storia.txt] Esame il 20 novembre", self.local.load_memories()
        )

    def test_api_keys_resolve_to_their_owner(self):
        root = Path(self.temp.name)
        record, secret = make_api_key_record("Anna")
        folder = root / "users" / "anna"
        folder.mkdir(parents=True)
        (folder / "api.json").write_text(
            json.dumps({"enabled": True, "keys": [record]}), encoding="utf-8"
        )
        server_record, server_secret = make_api_key_record("Server")
        server = {"enabled": True, "keys": [server_record]}
        self.assertEqual(resolve_api_key(server, secret, root)[0], "anna")
        self.assertEqual(resolve_api_key(server, server_secret, root)[0], "")
        self.assertIsNone(resolve_api_key(server, "nokk_" + "x" * 32, root)[1])
        hosted = resolve_api_key(
            {"enabled": False, "keys": []},
            "nokk_" + "x" * 32, root, lambda key: ("anna", {"id": "hosted"}),
        )
        self.assertEqual(hosted[0], "anna")
        self.assertEqual(hosted[1]["id"], "hosted")

    def test_a_background_thread_gets_the_user_of_the_job(self):
        seen = {}

        def worker():
            personal_data.set_job_user({"__user": "anna"})
            seen["user"] = personal_data.current_user()

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        self.assertEqual(seen["user"], "anna")
        self.assertEqual(personal_data.current_user(), "")


class PersonalWorkspaceTests(unittest.TestCase):
    """Cartella di lavoro e terminale di un utente non toccano gli altri."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime = FakeRuntime(self.temp.name)
        self.original = personal_data.runtime
        personal_data.runtime = self.runtime
        personal_data.reset_cache()
        self.addCleanup(setattr, personal_data, "runtime", self.original)
        self.addCleanup(personal_data.reset_cache)
        personal_data.set_current_user("")
        self.addCleanup(personal_data.set_current_user, "")
        self.base = dict(
            self.runtime.config,
            terminal_enabled=False,
            approval_mode="manual",
        )

    def test_two_users_get_their_own_folder_and_terminal(self):
        anna = personal_data.effective_config("anna", self.base)
        bruno = personal_data.effective_config("bruno", self.base)
        self.assertNotEqual(anna["workspace"], bruno["workspace"])
        self.assertIn("anna", anna["workspace"])
        self.assertIn("bruno", bruno["workspace"])
        self.assertTrue(Path(anna["workspace"]).is_dir())
        self.assertTrue(Path(bruno["workspace"]).is_dir())

        personal_data.save_personal(
            "anna", {"terminal_enabled": True, "approval_mode": "auto"}
        )
        anna = personal_data.effective_config("anna", self.base)
        bruno = personal_data.effective_config("bruno", self.base)
        self.assertTrue(anna["terminal_enabled"])
        self.assertFalse(bruno["terminal_enabled"])
        self.assertEqual(anna["approval_mode"], "auto")
        self.assertEqual(bruno["approval_mode"], "manual")

    def test_a_command_runs_only_in_the_own_folder(self):
        anna = personal_data.effective_config("anna", self.base)
        bruno = personal_data.effective_config("bruno", self.base)
        result = app_module.execute_terminal_command(
            "printf ciao > nota.txt", anna["workspace"]
        )
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue((Path(anna["workspace"]) / "nota.txt").is_file())
        self.assertFalse((Path(bruno["workspace"]) / "nota.txt").exists())
        self.assertFalse((Path(self.temp.name) / "nota.txt").exists())


if __name__ == "__main__":
    unittest.main()
