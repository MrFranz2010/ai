import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("APP_USERNAME", "tester")
os.environ.setdefault("APP_PASSWORD", "test-password-long-enough")

import render_start


def chat(title="Prova"):
    return {
        "id": "0123456789abcdef0123456789abcdef",
        "title": title,
        "updated_at": 1,
        "messages": [{"role": "user", "content": "ciao"}],
    }


class FakeStore:
    def __init__(self):
        self.data = {}

    def load(self, key):
        return self.data.get(key, render_start.MISSING)

    def save(self, key, value):
        self.data[key] = value


class UserStorageTests(unittest.TestCase):
    def tearDown(self):
        render_start.STORAGE_USER.username = ""

    def test_user_files_are_namespaced(self):
        render_start.STORAGE_USER.username = "anna"
        self.assertEqual(
            render_start.storage_key("chats.json"),
            "user/anna/chats.json",
        )
        self.assertEqual(render_start.storage_key("config.json"), "config.json")

    def test_admin_keeps_global_files(self):
        render_start.STORAGE_USER.username = ""
        self.assertEqual(render_start.storage_key("chats.json"), "chats.json")

    def test_usernames_cannot_escape_the_prefix(self):
        render_start.STORAGE_USER.username = "../male"
        self.assertEqual(
            render_start.storage_key("planner.json"),
            "user/.._male/planner.json",
        )

    def _store(self):
        store = FakeStore()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        chat_file = Path(directory.name) / "chats.json"
        chat_file.write_text(json.dumps([chat("del server")]), encoding="utf-8")
        for patcher in (
            patch.object(render_start, "CHAT_STORAGE", store),
            patch.object(render_start, "CHAT_FILE", chat_file),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        return store

    def test_a_new_user_does_not_inherit_the_server_chats(self):
        store = self._store()
        render_start.STORAGE_USER.username = "anna"
        self.assertEqual(render_start.load_chats(), [])
        self.assertNotIn("user/anna/chats.json", store.data)

    def test_each_user_gets_their_own_saved_chats(self):
        self._store()
        render_start.STORAGE_USER.username = "anna"
        render_start.save_chats([chat("di anna")])
        render_start.STORAGE_USER.username = "bruno"
        self.assertEqual(render_start.load_chats(), [])
        render_start.STORAGE_USER.username = "anna"
        self.assertEqual(
            [item["title"] for item in render_start.load_chats()],
            ["di anna"],
        )

    def test_a_hosted_user_key_is_found_in_supabase(self):
        from api_access import make_api_key_record
        store = self._store()
        record, secret = make_api_key_record("Anna")
        store.data["user/anna/api.json"] = {"enabled": True, "keys": [record]}

        scans = {"count": 0}

        class Gate:
            username = "nokk"

            def list_users(self):
                scans["count"] += 1
                return [{"username": "anna"}, {"username": "bruno"}]

        render_start._API_KEY_CACHE.clear()
        with patch.object(render_start.app, "AUTH", Gate()):
            owner, found = render_start.lookup_hosted_api_key(secret)
            # La seconda ricerca della stessa chiave non rilegge Supabase.
            again_owner, again_found = render_start.lookup_hosted_api_key(secret)
            missing_owner, missing = render_start.lookup_hosted_api_key(
                "nokk_" + "x" * 32
            )
        self.assertEqual(again_owner, "anna")
        self.assertEqual(again_found["hash"], record["hash"])
        self.assertEqual(scans["count"], 2)
        self.assertEqual(owner, "anna")
        self.assertEqual(found["hash"], record["hash"])
        self.assertEqual(missing_owner, "")
        self.assertIsNone(missing)
        self.assertIs(
            render_start.app.API_KEY_LOOKUP, render_start.lookup_hosted_api_key
        )


if __name__ == "__main__":
    unittest.main()
