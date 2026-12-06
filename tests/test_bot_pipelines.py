"""Test delle pipeline tra bot: stato, scelta, report e comandi Telegram."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import bot_pipelines
import bots


IDEAS = (
    "1. Aggiungere i promemoria vocali\n"
    "2. Esportare le chat in PDF\n"
    "3. Un widget con l'ultima risposta\n"
)
IDEA = "a" * 32
BUILD = "b" * 32
REVIEW = "c" * 32


def make_bot(bot_id, name, role):
    return {
        "id": bot_id,
        "name": name,
        "emoji": "🤖",
        "role": role,
        "memory": [],
        "tools": {"terminal": False, "app_tools": True},
    }


class PipelineTestCase(unittest.TestCase):
    def setUp(self):
        bot_pipelines.reset_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime = SimpleNamespace(
            CONFIG_FILE=Path(self.tmp.name) / "config.json",
            save_json_file=self._save,
            telegram_lock=threading.Lock(),
            telegram_config={"token": "", "authorized_chats": []},
            _send_telegram_message=lambda *args, **kwargs: None,
            _send_push_notification=lambda *args, **kwargs: None,
        )
        bot_pipelines.runtime = self.runtime
        self.bots = [
            make_bot(IDEA, "Ideatore", "Propone idee nuove per il progetto"),
            make_bot(BUILD, "Sviluppatore", "Sviluppa il codice e i test"),
            make_bot(REVIEW, "Revisore", "Revisiona il lavoro e verifica i test"),
        ]
        self.start_stage = mock.patch.object(bot_pipelines, "_start_stage")
        self.start_stage_mock = self.start_stage.start()
        self.addCleanup(self.start_stage.stop)
        for name, value in (
            ("list_bots", lambda: [dict(item) for item in self.bots]),
            (
                "get_bot",
                lambda bot_id: next(
                    (dict(item) for item in self.bots if item["id"] == bot_id),
                    None,
                ),
            ),
        ):
            patch = mock.patch.object(bot_pipelines.bots, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)

    def _save(self, path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    def create(self, **extra):
        data = {
            "topic": "Migliorare i bot",
            "idea_bot": IDEA,
            "build_bot": BUILD,
            "review_bot": REVIEW,
        }
        data.update(extra)
        return bot_pipelines.create_pipeline(data)

    def choose(self, pipeline_id=IDEA):
        bot_pipelines._update(
            pipeline_id,
            status="choosing",
            stages={"ideas": IDEAS, "build": "", "review": ""},
        )


class PipelineCreationTests(PipelineTestCase):
    def test_requires_a_topic(self):
        with self.assertRaises(ValueError):
            self.create(topic="   ")

    def test_requires_three_distinct_bots(self):
        with self.assertRaises(ValueError):
            self.create(build_bot=IDEA)
        with self.assertRaises(ValueError):
            self.create(review_bot="d" * 32)

    def test_starts_with_ideas_and_persists(self):
        pipeline = self.create()
        self.assertEqual(pipeline["status"], "ideas_running")
        self.assertEqual(pipeline["stages"], {"ideas": "", "build": "", "review": ""})
        self.start_stage_mock.assert_called_once_with(pipeline["id"], "ideas")
        stored = json.loads(
            (Path(self.tmp.name) / "bot_pipelines.json").read_text(encoding="utf-8")
        )
        self.assertEqual(stored["pipelines"][0]["topic"], "Migliorare i bot")
        bot_pipelines.reset_cache()
        self.assertEqual(bot_pipelines.list_pipelines()[0]["id"], pipeline["id"])

    def test_limit_is_enforced(self):
        for index in range(bot_pipelines.MAX_PIPELINES):
            self.create(topic=f"Pipeline {index}")
        with self.assertRaises(ValueError):
            self.create(topic="Una di troppo")


class PipelineChoiceTests(PipelineTestCase):
    def test_numbered_choice_uses_the_idea_text(self):
        pipeline = self.create()
        self.choose(pipeline["id"])
        updated = bot_pipelines.advance_pipeline(pipeline["id"], "2")
        self.assertEqual(updated["choice"], "Esportare le chat in PDF")
        self.assertEqual(updated["status"], "build_running")
        self.start_stage_mock.assert_called_with(pipeline["id"], "build")

    def test_unknown_number_is_rejected(self):
        pipeline = self.create()
        self.choose(pipeline["id"])
        with self.assertRaises(ValueError):
            bot_pipelines.advance_pipeline(pipeline["id"], "9")

    def test_choice_needs_the_right_state(self):
        pipeline = self.create()
        with self.assertRaises(ValueError):
            bot_pipelines.advance_pipeline(pipeline["id"], "1")

    def test_free_text_choice_is_kept(self):
        pipeline = self.create()
        self.choose(pipeline["id"])
        updated = bot_pipelines.advance_pipeline(
            pipeline["id"], "Fai solo il widget dei bot",
        )
        self.assertEqual(updated["choice"], "Fai solo il widget dei bot")


class PipelineReportTests(PipelineTestCase):
    def test_report_lists_both_stages(self):
        report = bot_pipelines._compose_report({
            "topic": "Widget",
            "names": {"idea": "Ideatore", "build": "Sviluppatore", "review": "Revisore"},
            "choice": "Widget con ultima risposta",
            "stages": {
                "ideas": IDEAS,
                "build": "Ho aggiunto web/widget.js",
                "review": "Test verdi.\nCommit: sì",
            },
        })
        self.assertIn("Report finale", report)
        self.assertIn("Widget con ultima risposta", report)
        self.assertIn("Ho aggiunto web/widget.js", report)
        self.assertIn("Commit: sì", report)


class BotExecutionTests(unittest.TestCase):
    """Il bot che esegue uno stadio riceve la risposta e i permessi giusti."""

    def setUp(self):
        bots.reset_cache()
        self.addCleanup(bots.reset_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime = SimpleNamespace(
            CONFIG_FILE=Path(self.tmp.name) / "config.json",
            save_json_file=lambda path, data: Path(path).write_text(
                json.dumps(data), encoding="utf-8",
            ),
            config_lock=threading.RLock(),
            config={"api_key": "test", "workspace": ""},
            APP_DIR=Path(self.tmp.name),
            chat_jobs_lock=threading.Lock(),
            chat_jobs={},
        )
        bots.runtime = self.runtime
        self.bot = bots.save_bot({
            "name": "Sviluppatore",
            "role": "Scrive codice",
            "tools": {"terminal": True, "app_tools": True},
        })[0]

    def test_answer_as_bot_returns_reply_and_authorises_commands(self):
        captured = {}

        def run_chat_job(job_id, messages, config):
            captured.update(config)
            captured["prompt"] = messages[0]["content"]
            self.runtime.chat_jobs[job_id].update({
                "status": "complete",
                "reply": "Fatto: ho aggiornato il file.",
            })

        self.runtime.run_chat_job = run_chat_job
        result = bots.answer_as_bot(self.bot["id"], "Sistema il bug", allow_terminal=True)
        self.assertTrue(result["ok"])
        self.assertEqual(result["reply"], "Fatto: ho aggiornato il file.")
        self.assertEqual(captured["terminal_enabled"], True)
        self.assertEqual(captured["approval_mode"], "auto")
        self.assertEqual(captured["bot"]["name"], "Sviluppatore")
        self.assertEqual(captured["prompt"], "Sistema il bug")

    def test_without_api_key_the_bot_reports_the_problem(self):
        self.runtime.config["api_key"] = ""
        result = bots.answer_as_bot(self.bot["id"], "Fai qualcosa")
        self.assertFalse(result["ok"])
        self.assertIn("provider", result["error"])

    def test_unknown_bot_is_an_error(self):
        with self.assertRaises(ValueError):
            bots.answer_as_bot("f" * 32, "Fai qualcosa")


class PipelineTelegramTests(PipelineTestCase):
    def test_create_and_choose_from_telegram(self):
        reply = bot_pipelines.telegram_reply("/pipeline nuovo Widget dei bot")
        self.assertIn("Pipeline avviata", reply)
        pipeline = bot_pipelines.list_pipelines()[0]
        self.assertEqual(pipeline["topic"], "Widget dei bot")
        self.assertFalse(pipeline["allow_terminal"])
        self.choose(pipeline["id"])
        chosen = bot_pipelines.telegram_reply("/scegli 1")
        self.assertIn("Scelta registrata", chosen)
        self.assertEqual(
            bot_pipelines.get_pipeline(pipeline["id"])["choice"],
            "Aggiungere i promemoria vocali",
        )

    def test_unknown_commands_are_left_to_the_chat(self):
        self.assertIsNone(bot_pipelines.telegram_reply("ciao NOKK"))
        self.assertIsNone(bot_pipelines.telegram_reply("/briefing"))

    def test_status_needs_pipelines(self):
        self.assertIn("Nessuna pipeline", bot_pipelines.telegram_reply("/pipeline"))

    def test_needs_three_bots(self):
        self.bots = self.bots[:2]
        with self.assertRaises(ValueError):
            bot_pipelines.default_bots()
