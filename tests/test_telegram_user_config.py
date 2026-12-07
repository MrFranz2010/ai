import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app
import personal_data


class TelegramUserConfigTests(unittest.TestCase):
    """Il bot Telegram di Anna risponde con la configurazione di Anna."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.original = {
            "CONFIG_FILE": app.CONFIG_FILE,
            "config": dict(app.config),
            "telegram": dict(app.telegram_config),
        }
        app.CONFIG_FILE = Path(self.temp.name) / "config.json"
        app.config.update({
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key": "server-key",
            "system_prompt": "Prompt del server.",
            "workspace": self.temp.name,
        })
        app.telegram_config.clear()
        app.telegram_config.update({
            "token": "123456789:AAFakeTokenForTests123",
            "bot_username": "nokk_bot",
            "authorized_chats": ["123"],
            "offset": 0,
        })
        personal_data.reset_cache()
        personal_data.set_current_user("")

    def tearDown(self):
        app.CONFIG_FILE = self.original["CONFIG_FILE"]
        app.config.clear()
        app.config.update(self.original["config"])
        app.telegram_config.clear()
        app.telegram_config.update(self.original["telegram"])
        personal_data.set_current_user("")
        personal_data.reset_cache()

    def test_each_owner_gets_their_own_provider_and_prompt(self):
        personal_data.save_personal("anna", {
            "provider": "anthropic",
            "model": "claude-3-5-haiku-latest",
            "api_key": "anna-key",
            "system_prompt": "Sei il bot di Anna.",
        })
        personal_data.save_personal("bruno", {
            "provider": "openai",
            "model": "gpt-4o",
            "api_key": "bruno-key",
            "system_prompt": "Sei il bot di Bruno.",
        })
        seen = []
        update = {
            "update_id": 1,
            "message": {
                "chat": {"id": 123, "type": "private"},
                "from": {"id": 123},
                "text": "Ciao",
            },
        }
        for username in ("anna", "bruno"):
            personal_data.set_current_user(username)

            def capture(job_id, messages, active_config, mode=None):
                seen.append(active_config)

            with mock.patch.object(
                app, "run_chat_job", side_effect=capture
            ), mock.patch.object(app, "_send_telegram_message"):
                app._handle_telegram_update(update)

        self.assertEqual(seen[0]["provider"], "anthropic")
        self.assertEqual(seen[0]["api_key"], "anna-key")
        self.assertTrue(seen[0]["system_prompt"].startswith("Sei il bot di Anna."))
        self.assertEqual(seen[1]["provider"], "openai")
        self.assertEqual(seen[1]["api_key"], "bruno-key")
        self.assertTrue(seen[1]["system_prompt"].startswith("Sei il bot di Bruno."))


if __name__ == "__main__":
    unittest.main()
