"""Test della Sentinella: confronto dei valori, avvisi e comandi Telegram."""

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import URLError

import sentinel

NOW = datetime(2026, 12, 25, 9, 0, 0)
PAGE = """
<html><head><style>.prezzo { color: red; }</style>
<script>var prezzo = "99,99";</script></head>
<body><h1>Negozio</h1>
<p>Prezzo: 19,99 &euro; (prima 24,99 &euro;)</p></body></html>
"""


class FakeRuntime:
    def __init__(self, folder, messages):
        self.CONFIG_FILE = Path(folder) / "config.json"
        self.telegram_lock = threading.RLock()
        self.telegram_config = {
            "token": "123456:fake-token", "authorized_chats": ["42", "43"],
        }
        self._send_telegram_message = (
            lambda token, chat_id, text: messages.append((token, chat_id, text))
        )

    def save_json_file(self, path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")


class SentinelTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.messages = []
        self.runtime = FakeRuntime(self.folder.name, self.messages)
        sentinel.runtime = self.runtime
        sentinel.reset_cache()
        self.addCleanup(sentinel.reset_cache)
        self.addCleanup(setattr, sentinel, "runtime", None)

    def add(self, **overrides):
        data = {
            "name": "Prezzo negozio",
            "url": "https://example.com/pagina",
            "match": "Prezzo",
            "interval_minutes": 60,
        }
        data.update(overrides)
        return sentinel.add_check(data)


class PageTests(unittest.TestCase):
    def test_page_text_skips_scripts_styles_and_tags(self):
        text = sentinel.page_text(PAGE)
        self.assertIn("Negozio", text)
        self.assertIn("Prezzo: 19,99", text)
        self.assertIn("€", text)
        self.assertNotIn("color", text)
        self.assertNotIn("99,99", text)
        self.assertNotIn("<", text)

    def test_value_is_the_number_near_the_text(self):
        text = sentinel.page_text(PAGE)
        self.assertEqual(sentinel.extract_value(text, "Prezzo"), "19,99")
        self.assertEqual(sentinel.extract_value(text, "prezzo"), "19,99")
        self.assertEqual(sentinel.extract_value(text, "prima"), "24,99")

    def test_missing_text_has_no_value(self):
        self.assertIsNone(sentinel.extract_value("Pagina vuota", "Prezzo"))

    def test_without_text_the_whole_page_is_compared(self):
        first = sentinel.extract_value("Ciao mondo", "")
        self.assertEqual(first, sentinel.extract_value("Ciao   mondo", ""))
        self.assertNotEqual(first, sentinel.extract_value("Ciao mondo!", ""))
        self.assertIsNone(sentinel.extract_value("   ", ""))


class CompareTests(unittest.TestCase):
    def test_first_check_is_only_a_baseline(self):
        self.assertEqual(sentinel.evaluate("", "19,99"), "baseline")

    def test_same_value_is_not_a_change(self):
        self.assertEqual(sentinel.evaluate("19,99", "19,99"), "same")

    def test_new_value_is_a_change(self):
        self.assertEqual(sentinel.evaluate("19,99", "17,50"), "changed")

    def test_missing_value_is_not_a_change(self):
        self.assertEqual(sentinel.evaluate("19,99", None), "missing")
        self.assertEqual(sentinel.evaluate("19,99", ""), "missing")


class MissingPageTests(unittest.TestCase):
    def test_fetch_error_becomes_a_readable_message(self):
        def opener(request, timeout=None):
            raise URLError("offline")

        with self.assertRaises(RuntimeError) as caught:
            sentinel.fetch_page("https://example.com", opener)
        self.assertIn("non è raggiungibile", str(caught.exception))


class ConfigTests(unittest.TestCase):
    def test_parse_add_reads_the_command_parts(self):
        data = sentinel.parse_add(
            "Prezzo negozio | https://example.com/p | Prezzo | 90"
        )
        self.assertEqual(data["name"], "Prezzo negozio")
        self.assertEqual(data["url"], "https://example.com/p")
        self.assertEqual(data["match"], "Prezzo")
        self.assertEqual(data["interval_minutes"], "90")

    def test_parse_add_without_separator_is_an_error(self):
        with self.assertRaises(ValueError):
            sentinel.parse_add("solo un nome")

    def test_interval_defaults_and_limits(self):
        check = sentinel.validate_check({
            "name": "Sito", "url": "https://example.com",
        })
        self.assertEqual(
            check["interval_minutes"], sentinel.DEFAULT_INTERVAL_MINUTES
        )
        self.assertEqual(check["match"], "")
        with self.assertRaises(ValueError):
            sentinel.validate_check({
                "name": "Sito", "url": "https://example.com",
                "interval_minutes": 1,
            })
        with self.assertRaises(ValueError):
            sentinel.validate_check({
                "name": "Sito", "url": "https://example.com",
                "interval_minutes": 100000,
            })

    def test_name_and_url_are_required(self):
        with self.assertRaises(ValueError):
            sentinel.validate_check({"url": "https://example.com"})
        for url in ("example.com", "ftp://example.com", "https://user:pw@x.it"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                sentinel.validate_check({"name": "Sito", "url": url})


class StoreTests(SentinelTestCase):
    def test_checks_are_saved_and_reloaded(self):
        self.add()
        sentinel.reset_cache()
        payload = sentinel.payload()
        self.assertEqual(payload["count"], 1)
        check = payload["checks"][0]
        self.assertEqual(check["name"], "Prezzo negozio")
        self.assertEqual(check["last_value"], "")
        self.assertTrue(Path(self.folder.name, "sentinels.json").is_file())

    def test_remove_accepts_number_or_id(self):
        self.add()
        second = self.add(name="Secondo", url="https://example.com/due")
        sentinel.remove_check("1")
        self.assertEqual([item["name"] for item in sentinel.list_checks()], ["Secondo"])
        sentinel.remove_check(second["id"])
        self.assertEqual(sentinel.list_checks(), [])
        with self.assertRaises(ValueError):
            sentinel.remove_check(second["id"])

    def test_toggle_switches_the_whole_sentinel(self):
        self.add()
        self.assertTrue(sentinel.payload()["enabled"])
        sentinel.set_enabled(False)
        self.assertEqual(sentinel.run_due(now=NOW, fetch=lambda item: "1"), [])
        sentinel.set_enabled(True)
        self.assertEqual(len(sentinel.run_due(now=NOW, fetch=lambda item: "1")), 1)

    def test_broken_file_does_not_block(self):
        Path(self.folder.name, "sentinels.json").write_text("{", encoding="utf-8")
        self.assertEqual(sentinel.payload()["count"], 0)


class CheckTests(SentinelTestCase):
    def test_baseline_then_same_value_sends_nothing(self):
        self.add()
        first = sentinel.run_check(
            sentinel.list_checks()[0], fetch=lambda item: "19,99", now=NOW,
        )
        self.assertEqual(first["status"], "baseline")
        self.assertEqual(self.messages, [])
        second = sentinel.run_check(
            sentinel.list_checks()[0], fetch=lambda item: "19,99",
            now=NOW + timedelta(hours=1),
        )
        self.assertEqual(second["status"], "same")
        self.assertEqual(self.messages, [])

    def test_change_sends_one_message_with_both_values(self):
        self.add()
        sentinel.run_check(sentinel.list_checks()[0], fetch=lambda item: "19,99", now=NOW)
        result = sentinel.run_check(
            sentinel.list_checks()[0], fetch=lambda item: "17,50",
            now=NOW + timedelta(hours=1),
        )
        self.assertEqual(result["status"], "changed")
        self.assertEqual(len(self.messages), 2)  # due chat collegate
        token, chat_id, text = self.messages[0]
        self.assertEqual(token, "123456:fake-token")
        self.assertEqual(chat_id, 42)
        self.assertIn("Prezzo negozio", text)
        self.assertIn("Nuovo valore: 17,50", text)
        self.assertIn("Prima: 19,99", text)
        self.assertIn("https://example.com/pagina", text)

    def test_no_spam_on_repeated_checks(self):
        self.add(match="")
        sentinel.run_check(sentinel.list_checks()[0], fetch=lambda item: "hash-1", now=NOW)
        for hour in (1, 2, 3):
            sentinel.run_check(
                sentinel.list_checks()[0], fetch=lambda item: "hash-1",
                now=NOW + timedelta(hours=hour),
            )
        self.assertEqual(self.messages, [])
        sentinel.run_check(
            sentinel.list_checks()[0], fetch=lambda item: "hash-2",
            now=NOW + timedelta(hours=4),
        )
        self.assertEqual(len(self.messages), 2)

    def test_errors_set_last_error_and_send_nothing(self):
        def broken(item):
            raise RuntimeError("La pagina non ha risposto in tempo.")

        self.add()
        result = sentinel.run_check(sentinel.list_checks()[0], fetch=broken, now=NOW)
        self.assertEqual(result["status"], "error")
        self.assertEqual(self.messages, [])
        saved = sentinel.list_checks()[0]
        self.assertIn("non ha risposto", saved["last_error"])
        self.assertEqual(saved["last_value"], "")

    def test_missing_text_sends_nothing(self):
        self.add()
        sentinel.run_check(sentinel.list_checks()[0], fetch=lambda item: "19,99", now=NOW)
        result = sentinel.run_check(
            sentinel.list_checks()[0], fetch=lambda item: None,
            now=NOW + timedelta(hours=1),
        )
        self.assertEqual(result["status"], "missing")
        self.assertEqual(self.messages, [])
        self.assertEqual(sentinel.list_checks()[0]["last_error"], sentinel.MISSING_TEXT)

    def test_due_respects_the_interval(self):
        self.add(interval_minutes=60)
        sentinel.run_check(sentinel.list_checks()[0], fetch=lambda item: "1", now=NOW)
        self.assertEqual(
            sentinel.run_due(now=NOW + timedelta(minutes=30), fetch=lambda item: "1"),
            [],
        )
        results = sentinel.run_due(
            now=NOW + timedelta(minutes=61), fetch=lambda item: "1",
        )
        self.assertEqual([item["status"] for item in results], ["same"])


class TelegramTests(SentinelTestCase):
    def test_help_and_status_commands(self):
        self.assertIn("/sentinelle", sentinel.telegram_reply("/sentinella"))
        self.assertIn("NOKK è acceso", sentinel.telegram_reply("/stato"))
        self.assertIn("Nessun controllo", sentinel.telegram_reply("/sentinelle"))
        self.assertIn("Prova", sentinel.telegram_reply("/prova"))

    def test_add_list_remove_from_telegram(self):
        reply = sentinel.telegram_reply(
            "/sentinella aggiungi Prezzo | https://example.com/p | Prezzo | 30"
        )
        self.assertIn("salvata", reply)
        listing = sentinel.telegram_reply("/sentinelle")
        self.assertIn("1. Prezzo", listing)
        self.assertIn("ogni 30 min", listing)
        self.assertIn("rimossa", sentinel.telegram_reply("/sentinella rimuovi 1"))
        self.assertEqual(sentinel.list_checks(), [])

    def test_add_with_a_bad_address_reports_the_error(self):
        reply = sentinel.telegram_reply(
            "/sentinella aggiungi Prezzo | example.com | Prezzo | 30"
        )
        self.assertIn("⚠️", reply)
        self.assertEqual(sentinel.list_checks(), [])

    def test_on_off_and_immediate_check(self):
        self.add()
        self.assertIn("spenta", sentinel.telegram_reply("/sentinella spegni"))
        self.assertFalse(sentinel.enabled())
        self.assertIn("accesa", sentinel.telegram_reply("/sentinella accendi"))
        self.assertTrue(sentinel.enabled())

    def test_other_commands_are_left_to_nokk(self):
        self.assertIsNone(sentinel.telegram_reply("/briefing"))
        self.assertIsNone(sentinel.telegram_reply("ciao"))
        self.assertIsNone(sentinel.telegram_reply(None))


class InstallTests(unittest.TestCase):
    def test_routes_are_installed_once(self):
        class Handler:
            def do_GET(self):
                raise AssertionError("rotta non gestita")

            def do_POST(self):
                raise AssertionError("rotta non gestita")

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        sentinel.runtime = FakeRuntime(folder.name, [])
        sentinel.reset_cache()
        self.addCleanup(sentinel.reset_cache)
        sentinel.install(sentinel.runtime, Handler)
        sentinel.install(sentinel.runtime, Handler)
        self.assertTrue(Handler._sentinel_installed)

        class FakeHandler:
            path = "/api/sentinels"

            def __init__(self):
                self.sent = None

            def _require_web_auth(self):
                return True

            def _read_json(self):
                return {"action": "add", "name": "Sito", "url": "https://example.com"}

            def _send_json(self, code, data):
                self.sent = (code, data)

        fake = FakeHandler()
        Handler.do_POST(fake)
        self.assertEqual(fake.sent[0], 200)
        self.assertEqual(fake.sent[1]["count"], 1)

        fake.sent = None
        Handler.do_GET(fake)
        self.assertEqual(fake.sent[0], 200)
        self.assertEqual(fake.sent[1]["checks"][0]["name"], "Sito")


if __name__ == "__main__":
    unittest.main()
