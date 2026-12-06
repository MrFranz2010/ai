"""Test dei bot NOKK: modello, persistenza, prompt e programmazione."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import bot_routes
import bots


ROOT = Path(__file__).resolve().parent.parent


class BotTestCase(unittest.TestCase):
    def setUp(self):
        bots.reset_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config_file = Path(self.tmp.name) / "config.json"
        bots.runtime = SimpleNamespace(
            CONFIG_FILE=self.config_file,
            save_json_file=self._save,
        )

    def _save(self, path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    def tearDown(self):
        bots.reset_cache()


class BotValidationTests(BotTestCase):
    def test_defaults_and_required_name(self):
        with self.assertRaises(ValueError):
            bots.validate_bot({"name": "  "})
        bot = bots.validate_bot({"name": "  Casa  "})
        self.assertEqual(bot["name"], "Casa")
        self.assertEqual(bot["emoji"], "🤖")
        self.assertEqual(bot["tools"], {"terminal": False, "app_tools": True})
        self.assertFalse(bot["schedule"]["enabled"])
        self.assertEqual(bot["schedule"]["time"], "08:00")
        self.assertEqual(bot["memory"], [])

    def test_rejects_bad_schedule_and_limits(self):
        with self.assertRaises(ValueError):
            bots.validate_bot({"name": "X", "schedule": {"time": "25:00"}})
        with self.assertRaises(ValueError):
            bots.validate_bot({"name": "X", "schedule": {"days": [9]}})
        with self.assertRaises(ValueError):
            bots.validate_bot({"name": "X", "schedule": {"enabled": True, "prompt": ""}})
        with self.assertRaises(ValueError):
            bots.validate_bot({
                "name": "X",
                "memory": [f"voce {index}" for index in range(51)],
            })

    def test_webhook_must_be_https_without_credentials(self):
        with self.assertRaises(ValueError):
            bots.validate_bot({"name": "X", "notify_webhook": "http://example.com/hook"})
        with self.assertRaises(ValueError):
            bots.validate_bot({
                "name": "X", "notify_webhook": "https://user:pass@example.com/hook",
            })
        bot = bots.validate_bot({
            "name": "X", "notify_webhook": "https://hooks.slack.com/services/abc",
        })
        self.assertEqual(bot["notify_webhook"], "https://hooks.slack.com/services/abc")

    def test_memory_is_cleaned_and_deduplicated(self):
        bot = bots.validate_bot({
            "name": "Studio",
            "memory": ["  Preferisce la mattina  ", "Preferisce la mattina", ""],
        })
        self.assertEqual(bot["memory"], ["Preferisce la mattina"])


class BotStorageTests(BotTestCase):
    def test_save_list_update_and_delete(self):
        saved = bots.save_bot({"name": "Ricercatore", "role": "Cerchi fonti."})
        self.assertEqual(len(saved), 1)
        bot_id = saved[0]["id"]
        self.assertRegex(bot_id, r"^[a-f0-9]{32}$")

        bots.reset_cache()
        loaded = bots.list_bots()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["name"], "Ricercatore")

        updated = bots.save_bot({"id": bot_id, "name": "Ricercatore web"})
        self.assertEqual(updated[0]["name"], "Ricercatore web")
        self.assertEqual(len(updated), 1)

        remaining = bots.delete_bot(bot_id)
        self.assertEqual(remaining, [])

    def test_unknown_bot_is_rejected(self):
        with self.assertRaises(ValueError):
            bots.require_bot("a" * 32)
        self.assertIsNone(bots.require_bot(""))
        with self.assertRaises(ValueError):
            bots.delete_bot("non-valido")

    def test_handle_bots_returns_the_updated_list(self):
        class Handler:
            def __init__(self):
                self.status = None
                self.payload = None

            def _send_json(self, status, payload):
                self.status = status
                self.payload = payload

        handler = Handler()
        bot_routes.handle_bots(handler, {
            "action": "save",
            "bot": {"name": "Casa", "emoji": "🏠"},
        })
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.payload["bots"][0]["name"], "Casa")
        self.assertTrue(handler.payload["templates"])


class BotDelegationTests(BotTestCase):
    class ProviderRuntime:
        config = {
            "provider": "openai", "model": "test", "api_key": "key",
            "base_url": "",
        }
        config_lock = __import__("threading").Lock()
        DEFAULT_SYSTEM_PROMPT = "Sei NOKK."

        @staticmethod
        def build_provider_request(*args, **kwargs):
            return {"request": True, "kwargs": kwargs}

        @staticmethod
        def urlopen(request, timeout=60):
            class Response:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self):
                    return json.dumps({
                        "choices": [{"message": {"content": "Risposta del bot"}}],
                    }).encode("utf-8")
            return Response()

        @staticmethod
        def parse_tool_response(provider, payload):
            return {"role": "assistant", "content": "Risposta del bot"}, []

    def test_delegates_to_a_bot_by_name(self):
        bots.save_bot({"name": "Ricercatore", "role": "Cerchi fonti."})
        result = bots.ask_bot(
            self.ProviderRuntime(),
            {"bot": "ricercatore", "task": "Cerca le novità di oggi."},
        )
        self.assertEqual(result["bot"], "Ricercatore")
        self.assertIn("Risposta", result["reply"])

    def test_rejects_unknown_bot_and_missing_task(self):
        with self.assertRaises(ValueError):
            bots.ask_bot(self.ProviderRuntime(), {"bot": "Nessuno", "task": "Fai."})
        bots.save_bot({"name": "Casa"})
        with self.assertRaises(ValueError):
            bots.ask_bot(self.ProviderRuntime(), {"bot": "Casa", "task": " "})

    def test_bots_cannot_delegate_again(self):
        bots.save_bot({"name": "Casa"})
        bots._delegation.depth = 1
        try:
            with self.assertRaises(ValueError):
                bots.ask_bot(self.ProviderRuntime(), {"bot": "Casa", "task": "Fai."})
        finally:
            bots._delegation.depth = 0


class BotPromptTests(BotTestCase):
    def test_prompt_keeps_role_and_memory(self):
        prompt = bots.bot_prompt({
            "name": "Studio",
            "role": "Spiega passo per passo.",
            "memory": ["Verifica di matematica venerdì"],
        })
        self.assertIn("«Studio»", prompt)
        self.assertIn("Spiega passo per passo.", prompt)
        self.assertIn("Verifica di matematica venerdì", prompt)
        self.assertIn("non inventare", prompt.lower())


class BotScheduleTests(BotTestCase):
    def _bot(self, **schedule):
        base = {"name": "Casa", "schedule": {"enabled": True, "time": "08:00", "prompt": "Controlla oggi."}}
        base["schedule"].update(schedule)
        return bots.validate_bot(base)

    def test_due_at_the_configured_time(self):
        bot = self._bot()
        now = datetime(2026, 12, 7, 8, 5)
        self.assertTrue(bots.bot_is_due(bot, now))
        self.assertFalse(bots.bot_is_due(bot, now.replace(hour=9, minute=0)))
        self.assertFalse(bots.bot_is_due(bot, now.replace(hour=7, minute=59)))

    def test_days_and_last_run(self):
        monday = datetime(2026, 12, 7, 8, 5)
        tuesday = datetime(2026, 12, 8, 8, 5)
        self.assertTrue(bots.bot_is_due(self._bot(days=[0]), monday))
        self.assertFalse(bots.bot_is_due(self._bot(days=[0]), tuesday))
        self.assertFalse(bots.bot_is_due(
            self._bot(last_run=monday.date().isoformat()), monday,
        ))

    def test_disabled_never_runs(self):
        bot = self._bot(enabled=False)
        self.assertFalse(bots.bot_is_due(bot, datetime(2026, 12, 7, 8, 5)))


class BotWiringTests(unittest.TestCase):
    def test_routes_and_ui_are_connected(self):
        post = (ROOT / "http_post.py").read_text(encoding="utf-8")
        get = (ROOT / "http_get.py").read_text(encoding="utf-8")
        self.assertIn('"/api/bots"', post)
        self.assertIn("handle_bots(self, data)", post)
        self.assertIn('"/api/bots"', get)
        self.assertIn("bots_payload()", get)
        runtime = (ROOT / "chat_runtime.py").read_text(encoding="utf-8")
        self.assertIn("bot_prompt", runtime)
        self.assertIn('active_config.get("bot")', runtime)
        tools = (ROOT / "tool_definitions.py").read_text(encoding="utf-8")
        self.assertIn('"ask_bot"', tools)
        registry = (ROOT / "tool_registry.py").read_text(encoding="utf-8")
        self.assertIn('@_tool("ask_bot")', registry)

        page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="/bots.js"', page)
        self.assertIn('href="/bots.css"', page)
        script = (ROOT / "web" / "bots.js").read_text(encoding="utf-8")
        self.assertIn('"/api/bots"', script)
        self.assertIn("NOKKBots", script)
        self.assertIn("notify_webhook", script)
        self.assertIn("nokk-bot-selected", script)
        history = (ROOT / "web" / "chat-history.js").read_text(encoding="utf-8")
        self.assertIn("nokk-bot-selected", history)
        self.assertIn("chatBotId", history)
        app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.NOKKBots", app_js)
        static = (ROOT / "web_static.py").read_text(encoding="utf-8")
        self.assertIn('"/bots.js"', static)
        self.assertIn('"/bots.css"', static)


if __name__ == "__main__":
    unittest.main()
