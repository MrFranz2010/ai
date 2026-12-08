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

    def test_the_store_skips_a_bad_identifier(self):
        self.assertEqual(self.local.validate_chats([chat(chat_id="nope")]), [])

    def test_pin_and_attachment_labels_survive_a_reload(self):
        record = chat()
        record["pinned"] = True
        record["messages"] = [{
            "role": "user",
            "content": "guarda",
            "attachments": [{
                "name": "foto.png", "kind": "image",
                "mime_type": "image/png", "data": "aGVsbG8=",
            }],
        }]
        saved = self.local.save_chats([record])
        self.assertTrue(saved[0]["pinned"])
        attachment = saved[0]["messages"][0]["attachments"][0]
        self.assertEqual(attachment["name"], "foto.png")
        self.assertNotIn("data", attachment)

    def test_saving_keeps_a_backup_of_the_previous_file(self):
        self.local.save_chats([chat(title="prima")])
        self.local.save_chats([chat(title="dopo")])
        backup = self.local.CHAT_FILE.with_name("chats.json.bak")
        self.assertIn("prima", backup.read_text(encoding="utf-8"))

    def test_the_store_skips_an_unknown_role(self):
        broken = chat()
        broken["messages"] = [{"role": "system", "content": "x"}]
        cleaned = self.local.validate_chats([broken])
        self.assertEqual(cleaned[0]["messages"], [])

    def test_an_old_chat_with_a_dashed_id_still_loads(self):
        old = chat(chat_id="01234567-89ab-cdef-0123-456789abcdef")
        saved = self.local.save_chats([old])
        self.assertEqual(saved[0]["id"], old["id"])
        self.assertEqual(self.local.load_chats()[0]["id"], old["id"])

    def test_a_long_answer_is_trimmed_instead_of_failing_the_save(self):
        long_chat = chat()
        long_chat["messages"] = [
            {"role": "user", "content": "x" * 20000},
            {"role": "assistant", "content": "y" * 20000},
        ]
        saved = self.local.save_chats([long_chat])
        self.assertEqual(len(saved[0]["messages"][0]["content"]), 12000)

    def test_a_very_long_chat_keeps_the_latest_messages(self):
        long_chat = chat()
        long_chat["messages"] = [
            {"role": "user", "content": f"messaggio {index}"}
            for index in range(600)
        ]
        saved = self.local.save_chats([long_chat])
        messages = saved[0]["messages"]
        self.assertEqual(len(messages), 500)
        self.assertEqual(messages[-1]["content"], "messaggio 599")

    def test_exported_files_survive_a_reload(self):
        exported = chat()
        exported["messages"][0]["artifacts"] = [
            {"filename": "report.md", "url": "/api/download/report.md"}
        ]
        self.local.save_chats([exported])
        self.assertEqual(
            self.local.load_chats()[0]["messages"][0]["artifacts"],
            [{"filename": "report.md", "url": "/api/download/report.md"}],
        )

    def test_a_corrupt_file_is_set_aside_instead_of_breaking_the_history(self):
        self.local.CHAT_FILE.write_text("{non json", encoding="utf-8")
        self.assertEqual(self.local.load_chats(), [])
        backups = list(self.local.CHAT_FILE.parent.glob("chats.json.corrupt-*"))
        self.assertEqual(len(backups), 1)

    def _handler(self, username, path="/api/chats", payload=None):
        local = self.local

        class FakeHandler(local.LocalAppHandler):
            def __init__(self):
                self.path = path
                self.payload = payload
                self.sent = []

            def _require_web_auth(self):
                return True

            def _current_user(self):
                if not username:
                    return {"username": "nokk", "role": "admin"}
                return {"username": username, "role": "member"}

            def _read_json(self):
                return self.payload

            def _send_json(self, status, payload):
                self.sent.append((status, payload))

        return FakeHandler()

    def test_each_user_sees_only_their_own_chats(self):
        anna = self._handler("anna", payload={"action": "save", "chat": chat(title="di anna")})
        anna.do_POST()
        self.assertEqual(anna.sent[-1][0], 200)

        bruno = self._handler("bruno")
        bruno.do_GET()
        self.assertEqual(bruno.sent[-1][0], 200)
        self.assertEqual(bruno.sent[-1][1]["chats"], [])

        admin = self._handler("")
        admin.do_GET()
        self.assertEqual(admin.sent[-1][1]["chats"], [])

        anna_read = self._handler("anna")
        anna_read.do_GET()
        titles = [item["title"] for item in anna_read.sent[-1][1]["chats"]]
        self.assertEqual(titles, ["di anna"])


if __name__ == "__main__":
    unittest.main()
