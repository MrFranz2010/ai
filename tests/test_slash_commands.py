"""Comandi slash dei plugin nella web UI e modalità di approvazione totale."""

import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
import web_auth


class ApprovalModeTests(unittest.TestCase):
    def test_all_commands_mode_is_accepted(self):
        result = app.validate_config(
            "openai", "gpt-4o-mini", "chiave", True, "auto", str(Path.cwd())
        )
        self.assertEqual(result["approval_mode"], "auto")

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            app.validate_config(
                "openai", "gpt-4o-mini", "chiave", True, "ogni", str(Path.cwd())
            )


class PluginCommandRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.plugin = cls.root / "demo"
        (cls.plugin / ".claude-plugin").mkdir(parents=True)
        (cls.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo"}), encoding="utf-8"
        )
        (cls.plugin / "commands").mkdir()
        (cls.plugin / "commands" / "review.md").write_text(
            "---\ndescription: Rivedi il codice\n---\n\n"
            "Controlla $ARGOMENTI e riporta i problemi trovati.\n",
            encoding="utf-8",
        )
        (cls.plugin / "skills" / "pdf").mkdir(parents=True)
        (cls.plugin / "skills" / "pdf" / "SKILL.md").write_text(
            "# PDF\n\nLeggi i PDF.\n", encoding="utf-8"
        )
        cls.old_config_file = app.CONFIG_FILE
        cls.old_config = dict(app.config)
        cls.old_auth = app.AUTH
        app.CONFIG_FILE = cls.root / "config.json"
        with app.config_lock:
            app.config["claude_plugins"] = [str(cls.plugin)]
        app.AUTH = web_auth.AuthGate(state_file=None, username="nokk")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        with app.config_lock:
            app.config.clear()
            app.config.update(cls.old_config)
        app.CONFIG_FILE = cls.old_config_file
        app.AUTH = cls.old_auth
        cls.directory.cleanup()

    def request(self, path):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=30
        )
        connection.request("GET", path)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response, raw

    def test_the_command_list_only_contains_commands(self):
        response, raw = self.request("/api/plugin-commands")
        self.assertEqual(response.status, 200, raw)
        commands = json.loads(raw)["commands"]
        self.assertEqual(
            [(item["name"], item["plugin"]) for item in commands],
            [("review", "demo")],
        )
        self.assertEqual(commands[0]["description"], "Rivedi il codice")

    def test_a_command_returns_its_instructions(self):
        response, raw = self.request("/api/plugin-commands?name=command:review")
        self.assertEqual(response.status, 200, raw)
        command = json.loads(raw)["command"]
        self.assertIn("Controlla $ARGOMENTI", command["content"])

    def test_a_skill_or_unknown_name_is_rejected(self):
        response, _ = self.request("/api/plugin-commands?name=skill:pdf")
        self.assertEqual(response.status, 400)
        response, _ = self.request("/api/plugin-commands?name=command:manca")
        self.assertEqual(response.status, 400)


if __name__ == "__main__":
    unittest.main()
