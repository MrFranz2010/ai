"""Test dello scambio di cose tra utenti NOKK su Telegram."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import personal_data
import telegram_transfer


class FakeRuntime:
    def __init__(self, folder):
        self.CONFIG_FILE = Path(folder) / "config.json"
        self.AUTH = type("Auth", (), {
            "username": "nokk",
            "list_users": lambda self: [
                {"username": "anna"}, {"username": "bruno"},
                {"username": "carla"},
            ],
        })()
        self.api_calls = []
        self.messages = []
        self.api_error = None
        self._send_error = None

    def save_json_file(self, path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    def telegram_api_call(self, token, method, parameters):
        if self.api_error:
            raise RuntimeError(self.api_error)
        self.api_calls.append((token, method, parameters))

    def _send_telegram_message(self, token, chat_id, text):
        if self._send_error:
            raise RuntimeError(self._send_error)
        self.messages.append((token, chat_id, text))


def write_telegram(folder, chats, user=None):
    base = Path(folder)
    if user:
        path = base / "users" / user / "telegram.json"
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        path = base / "telegram.json"
    path.write_text(
        json.dumps({"token": "123456:fake-token", "authorized_chats": chats}),
        encoding="utf-8",
    )


class TransferTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.runtime = FakeRuntime(self.folder.name)
        telegram_transfer.runtime = self.runtime
        telegram_transfer.reset_limits()
        write_telegram(self.folder.name, ["999"])
        write_telegram(self.folder.name, ["111"], user="anna")
        write_telegram(self.folder.name, ["222"], user="bruno")
        personal_data.set_current_user("anna")
        self.addCleanup(personal_data.set_current_user, "")
        self.addCleanup(telegram_transfer.reset_limits)
        self.addCleanup(setattr, telegram_transfer, "runtime", None)

    def send(self, text, **extra):
        message = {"text": text}
        message.update(extra)
        return telegram_transfer.telegram_reply(message, "123456:fake-token")


class NameTests(unittest.TestCase):
    def test_name_is_normalised(self):
        self.assertEqual(telegram_transfer.normalize_name("  Anna.Rossi "), "anna.rossi")
        self.assertEqual(telegram_transfer.normalize_name("@Bruno"), "bruno")
        self.assertEqual(telegram_transfer.normalize_name("José"), "jose")
        self.assertEqual(telegram_transfer.normalize_name("Anna Rossi"), "annarossi")
        self.assertEqual(telegram_transfer.normalize_name("!!!"), "")

    def test_code_is_short_stable_and_different(self):
        code = telegram_transfer.user_code("anna")
        self.assertEqual(len(code), 6)
        self.assertEqual(code, telegram_transfer.user_code("Anna"))
        self.assertNotEqual(code, telegram_transfer.user_code("bruno"))


class DirectoryTests(TransferTestCase):
    def test_only_paired_users_are_listed(self):
        names = [entry["name"] for entry in telegram_transfer.directory()]
        self.assertIn("nokk", names)
        self.assertIn("anna", names)
        self.assertIn("bruno", names)
        self.assertNotIn("carla", names)

    def test_chat_owner_finds_the_profile(self):
        self.assertEqual(telegram_transfer.chat_owner(222)["name"], "bruno")
        self.assertTrue(telegram_transfer.chat_owner(999)["server"])
        self.assertIsNone(telegram_transfer.chat_owner(555))

    def test_target_by_name_code_and_accent(self):
        self.assertEqual(
            telegram_transfer.resolve_target("BRUNO")["chats"], ["222"]
        )
        code = telegram_transfer.user_code("bruno")
        self.assertEqual(
            telegram_transfer.resolve_target(code)["name"], "bruno"
        )
        self.assertEqual(
            telegram_transfer.resolve_target("@anna")["name"], "anna"
        )

    def test_unknown_user_is_a_clear_error(self):
        with self.assertRaises(ValueError) as caught:
            telegram_transfer.resolve_target("carla")
        self.assertIn("non trovato", str(caught.exception))
        with self.assertRaises(ValueError):
            telegram_transfer.resolve_target("nessuno")

    def test_ambiguous_name_asks_for_the_code(self):
        duplicate = {"name": "anna", "norm": "anna", "code": "AAA111"}
        with patch.object(
            telegram_transfer, "directory", return_value=[duplicate, duplicate],
        ), self.assertRaises(ValueError) as caught:
            telegram_transfer.resolve_target("anna")
        self.assertIn("ambiguo", str(caught.exception))


class SendTests(TransferTestCase):
    def test_note_reaches_the_recipient_and_is_saved(self):
        reply = self.send("/manda bruno Ci vediamo alle 18")
        self.assertIn("✅", reply)
        token, chat_id, text = self.runtime.messages[0]
        self.assertEqual(chat_id, 222)
        self.assertIn("Da anna", text)
        self.assertIn("Ci vediamo alle 18", text)
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["from"], "anna")
        self.assertEqual(items[0]["kind"], "testo")
        self.assertEqual(items[0]["text"], "Ci vediamo alle 18")
        path = Path(self.folder.name, "users", "bruno", "ricevuti.json")
        self.assertTrue(path.is_file())

    def test_link_is_marked_as_link(self):
        self.send("/manda bruno https://example.com/pagina")
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(items[0]["kind"], "link")

    def test_sending_to_yourself_is_refused(self):
        reply = self.send("/manda anna ciao")
        self.assertIn("te stesso", reply)
        self.assertEqual(self.runtime.messages, [])

    def test_unknown_name_sends_nothing(self):
        reply = self.send("/manda carla ciao")
        self.assertIn("⚠️", reply)
        self.assertEqual(self.runtime.messages, [])
        self.assertEqual(self.runtime.api_calls, [])

    def test_empty_message_shows_usage(self):
        self.assertIn("/manda", self.send("/manda bruno"))

    def test_delivery_error_is_reported_and_nothing_is_saved(self):
        self.runtime._send_error = "bot bloccato"
        reply = self.send("/manda bruno ciao")
        self.assertIn("Non riesco a consegnare", reply)
        self.assertEqual(
            telegram_transfer.load_received(
                {"username": "bruno", "server": False}
            ),
            [],
        )

    def test_contact_list_hides_unpaired_and_shows_codes(self):
        reply = self.send("/contatti")
        self.assertIn("bruno", reply)
        self.assertIn(telegram_transfer.user_code("bruno"), reply)
        self.assertNotIn("carla", reply)
        self.assertNotIn("anna ·", reply)


class FileTests(TransferTestCase):
    def document(self, size=1200, name="appunti.txt"):
        return {
            "file_id": "file-1", "file_name": name, "file_size": size,
            "mime_type": "text/plain",
        }

    def test_small_file_is_forwarded_with_the_sender_name(self):
        reply = self.send(
            "/manda bruno Ecco il file", document=self.document()
        )
        self.assertIn("file mandato a bruno", reply)
        _token, method, parameters = self.runtime.api_calls[0]
        self.assertEqual(method, "sendDocument")
        self.assertEqual(parameters["document"], "file-1")
        self.assertEqual(parameters["chat_id"], 222)
        self.assertIn("Da anna", parameters["caption"])
        self.assertIn("Ecco il file", parameters["caption"])
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(items[0]["kind"], "file")
        self.assertEqual(items[0]["file_name"], "appunti.txt")
        self.assertEqual(items[0]["size"], 1200)

    def test_caption_can_carry_the_command(self):
        reply = telegram_transfer.telegram_reply(
            {"caption": "/manda bruno nota", "document": self.document()},
            "123456:fake-token",
        )
        self.assertIn("✅", reply)

    def test_file_can_be_replied_to(self):
        reply = self.send(
            "/manda bruno",
            reply_to_message={"document": self.document()},
        )
        self.assertIn("✅", reply)
        self.assertEqual(self.runtime.api_calls[0][1], "sendDocument")

    def test_file_too_large_is_refused(self):
        reply = self.send(
            "/manda bruno file enorme",
            document=self.document(size=telegram_transfer.MAX_FILE_BYTES + 1),
        )
        self.assertIn("troppo grande", reply)
        self.assertEqual(self.runtime.api_calls, [])
        self.assertEqual(
            telegram_transfer.load_received(
                {"username": "bruno", "server": False}
            ),
            [],
        )

    def test_photo_is_sent_as_a_photo(self):
        reply = self.send(
            "/manda bruno",
            reply_to_message={"photo": [
                {"file_id": "small", "file_size": 100},
                {"file_id": "big", "file_size": 900},
            ]},
        )
        self.assertIn("foto mandato", reply)
        _token, method, parameters = self.runtime.api_calls[0]
        self.assertEqual(method, "sendPhoto")
        self.assertEqual(parameters["photo"], "big")
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(items[0]["kind"], "foto")


class LimitTests(TransferTestCase):
    def test_limit_blocks_after_five_sends(self):
        for index in range(telegram_transfer.MAX_SENDS_PER_MINUTE):
            reply = self.send(f"/manda bruno messaggio {index}")
            self.assertIn("✅", reply)
        blocked = self.send("/manda bruno ancora")
        self.assertIn("Troppi invii", blocked)
        self.assertEqual(
            len(self.runtime.messages), telegram_transfer.MAX_SENDS_PER_MINUTE
        )

    def test_window_opens_again_after_a_minute(self):
        now = 1000.0
        for _ in range(telegram_transfer.MAX_SENDS_PER_MINUTE):
            self.assertTrue(telegram_transfer.allow_send("anna", now))
            telegram_transfer.record_send("anna", now)
        self.assertFalse(telegram_transfer.allow_send("anna", now + 30))
        self.assertTrue(telegram_transfer.allow_send("anna", now + 61))

    def test_each_user_has_its_own_limit(self):
        for _ in range(telegram_transfer.MAX_SENDS_PER_MINUTE):
            telegram_transfer.record_send("anna")
        self.assertFalse(telegram_transfer.allow_send("anna"))
        self.assertTrue(telegram_transfer.allow_send("bruno"))


class ReceivedTests(TransferTestCase):
    def setUp(self):
        super().setUp()
        self.entry = {"username": "anna", "server": False}
        telegram_transfer.save_received(self.entry, {
            "id": "a", "from": "bruno", "kind": "testo",
            "text": "Comprare il pane", "date": "2026-12-25T18:00:00",
        })
        telegram_transfer.save_received(self.entry, {
            "id": "b", "from": "bruno", "kind": "file",
            "text": "", "file_name": "appunti.txt", "size": 2048,
            "date": "2026-12-25T18:05:00",
        })

    def test_list_shows_both_items(self):
        reply = self.send("/ricevuti")
        self.assertIn("1. da bruno", reply)
        self.assertIn("Comprare il pane", reply)
        self.assertIn("2. da bruno", reply)
        self.assertIn("appunti.txt", reply)

    def test_delete_removes_one_item(self):
        reply = self.send("/ricevuti cancella 1")
        self.assertIn("Cancellato", reply)
        items = telegram_transfer.load_received(self.entry)
        self.assertEqual([item["id"] for item in items], ["b"])

    def test_bad_number_is_refused(self):
        self.assertIn("⚠️", self.send("/ricevuti cancella 9"))
        self.assertIn("cancella", self.send("/ricevuti cancella"))
        self.assertEqual(len(telegram_transfer.load_received(self.entry)), 2)

    def test_nothing_received_message(self):
        personal_data.set_current_user("bruno")
        self.assertIn(
            "Non hai ancora ricevuto niente", telegram_transfer.received_text("")
        )
        self.assertEqual(
            telegram_transfer.load_received(
                {"username": "bruno", "server": False}
            ),
            [],
        )

    def test_old_items_are_dropped_beyond_the_limit(self):
        for index in range(telegram_transfer.MAX_RECEIVED_ITEMS + 5):
            telegram_transfer.save_received(
                {"username": "bruno", "server": False},
                {"id": str(index), "from": "anna", "kind": "testo", "text": "x"},
            )
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(len(items), telegram_transfer.MAX_RECEIVED_ITEMS)
        self.assertEqual(items[0]["id"], "5")


class CommandTests(TransferTestCase):
    def test_other_commands_are_left_to_nokk(self):
        self.assertIsNone(self.send("/briefing"))
        self.assertIsNone(self.send("ciao"))
        self.assertIsNone(telegram_transfer.telegram_reply({}, "token"))
        self.assertIsNone(telegram_transfer.telegram_reply(None, "token"))

    def test_admin_can_send_to_a_user(self):
        personal_data.set_current_user("")
        reply = self.send("/manda bruno ciao dal server")
        self.assertIn("✅", reply)
        items = telegram_transfer.load_received(
            {"username": "bruno", "server": False}
        )
        self.assertEqual(items[0]["from"], "nokk")


if __name__ == "__main__":
    unittest.main()
