import importlib
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def chat(chat_id="0123456789abcdef0123456789abcdef", title="Prova", updated_at=1):
    return {
        "id": chat_id,
        "title": title,
        "updated_at": updated_at,
        "messages": [{"role": "user", "content": "ciao"}],
    }


class LocalChatStoreTests(unittest.TestCase):
    """The desktop app hands /api/chats to these helpers in linux_start.py."""

    def setUp(self):
        environment = patch.dict(os.environ, {"NOKK_AUTO_UPDATE": "0"})
        environment.start()
        self.addCleanup(environment.stop)
        self.local = importlib.import_module("linux_start")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        chat_file = patch.object(
            self.local, "CHAT_FILE", Path(directory.name) / "chats.json"
        )
        chat_file.start()
        self.addCleanup(chat_file.stop)

    def test_a_saved_chat_comes_back_from_disk(self):
        self.assertEqual(self.local.load_chats(), [])
        saved = self.local.save_chats([chat()])
        self.assertEqual(saved[0]["title"], "Prova")
        self.assertEqual(self.local.load_chats(), saved)

    def test_the_store_keeps_the_newest_chat_first(self):
        self.local.save_chats([
            chat(chat_id="a" * 32, title="vecchia", updated_at=1),
            chat(chat_id="b" * 32, title="nuova", updated_at=2),
        ])
        titles = [item["title"] for item in self.local.load_chats()]
        self.assertEqual(titles, ["nuova", "vecchia"])

    def test_the_store_rejects_a_bad_identifier(self):
        with self.assertRaises(ValueError):
            self.local.validate_chats([chat(chat_id="nope")])

    def test_the_store_rejects_an_unknown_role(self):
        broken = chat()
        broken["messages"] = [{"role": "system", "content": "x"}]
        with self.assertRaises(ValueError):
            self.local.validate_chats([broken])


if __name__ == "__main__":
    unittest.main()
