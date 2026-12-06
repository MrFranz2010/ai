import os
import unittest

os.environ.setdefault("APP_USERNAME", "tester")
os.environ.setdefault("APP_PASSWORD", "test-password-long-enough")

import render_start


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


if __name__ == "__main__":
    unittest.main()
