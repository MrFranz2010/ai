"""Test dello spazio personale NOKK e dei suoi comandi Telegram."""

import datetime
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import bots
import nokk_workspace


NOW = datetime.datetime(2026, 12, 6, 10, 0)
TASK_ID = "a" * 32


def make_runtime(folder, planner_tasks=None, push_count=1):
    def save_json_file(path, data):
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    return SimpleNamespace(
        CONFIG_FILE=Path(folder) / "config.json",
        save_json_file=save_json_file,
        config_lock=threading.RLock(),
        planner={"events": [], "tasks": list(planner_tasks or [])},
        _local_now=lambda: NOW,
        _send_push_notification=lambda title, body, tag=None: push_count,
    )


class WorkspaceTestCase(unittest.TestCase):
    planner_tasks = [
        {
            "id": TASK_ID,
            "title": "Verifica di matematica",
            "due_date": "2026-12-08",
            "completed": False,
        },
        {
            "id": "b" * 32,
            "title": "Compito di italiano",
            "due_date": "2026-12-06",
            "completed": False,
        },
        {
            "id": "c" * 32,
            "title": "Relazione",
            "due_date": "2026-12-05",
            "completed": True,
        },
    ]

    def setUp(self):
        nokk_workspace.reset_cache()
        bots.reset_cache()
        self.addCleanup(nokk_workspace.reset_cache)
        self.addCleanup(bots.reset_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime = make_runtime(self.tmp.name, self.planner_tasks)
        nokk_workspace.runtime = self.runtime
        bots.runtime = self.runtime

    def note(self, **extra):
        data = {"title": "Idee", "body": "Prima idea", "tags": ["scuola"]}
        data.update(extra)
        return nokk_workspace.save_note(data, NOW)

    def habit(self, name="Allenamento"):
        return nokk_workspace.save_habit({"name": name}, NOW)


class NoteTests(WorkspaceTestCase):
    def test_note_crud_and_pin_order(self):
        first = self.note(title="Prima")
        second = self.note(title="Seconda", pinned=True)
        listed = nokk_workspace.list_notes()
        self.assertEqual([item["title"] for item in listed], ["Seconda", "Prima"])
        updated = nokk_workspace.save_note(
            {"id": first["id"], "title": "Prima modificata", "body": "Nuovo testo"}, NOW
        )
        self.assertEqual(updated["id"], first["id"])
        self.assertEqual(updated["title"], "Prima modificata")
        nokk_workspace.delete_note(second["id"])
        self.assertEqual(
            [item["id"] for item in nokk_workspace.list_notes()], [first["id"]]
        )

    def test_notes_filter_by_tag_and_search(self):
        self.note(title="Storia", tags=["scuola", "lettura"])
        self.note(title="Spesa", tags=["casa"])
        self.assertEqual(len(nokk_workspace.list_notes(tag="scuola")), 1)
        self.assertEqual(len(nokk_workspace.list_notes(query="spesa")), 1)
        self.assertEqual(nokk_workspace.list_notes(query="inesistente"), [])

    def test_note_requires_title_or_body_and_valid_id(self):
        with self.assertRaises(ValueError):
            nokk_workspace.save_note({}, NOW)
        with self.assertRaises(ValueError):
            nokk_workspace.delete_note("non-valido")
        with self.assertRaises(ValueError):
            nokk_workspace.delete_note("f" * 32)

    def test_note_is_persisted(self):
        note = self.note()
        nokk_workspace.reset_cache()
        stored = json.loads(
            (Path(self.tmp.name) / "workspace.json").read_text(encoding="utf-8")
        )
        self.assertEqual(stored["notes"][0]["id"], note["id"])
        self.assertEqual(nokk_workspace.list_notes()[0]["id"], note["id"])


class FocusTests(WorkspaceTestCase):
    def test_start_and_stop_counts_minutes(self):
        nokk_workspace.start_focus("Matematica", NOW)
        with self.assertRaises(ValueError):
            nokk_workspace.start_focus("Doppio", NOW)
        result = nokk_workspace.stop_focus(NOW + datetime.timedelta(minutes=42))
        self.assertEqual(result["minutes"], 42)
        self.assertEqual(result["focus"]["today_minutes"], 42)
        self.assertIsNone(result["focus"]["running"])

    def test_stop_without_session_is_rejected(self):
        with self.assertRaises(ValueError):
            nokk_workspace.stop_focus(NOW)

    def test_focus_streak_and_week_totals(self):
        nokk_workspace.start_focus("Ieri", NOW - datetime.timedelta(days=1, hours=1))
        nokk_workspace.stop_focus(NOW - datetime.timedelta(days=1))
        nokk_workspace.start_focus("Oggi", NOW)
        nokk_workspace.stop_focus(NOW + datetime.timedelta(minutes=25))
        stats = nokk_workspace.focus_stats(NOW)
        self.assertEqual(stats["today_minutes"], 25)
        self.assertEqual(stats["week_minutes"], 85)
        self.assertEqual(stats["streak_days"], 2)


class HabitTests(WorkspaceTestCase):
    def test_toggle_and_streak(self):
        habit = self.habit()
        toggled = nokk_workspace.toggle_habit(habit["id"], NOW)
        self.assertTrue(toggled["done_today"])
        self.assertEqual(toggled["streak"], 1)
        yesterday = NOW - datetime.timedelta(days=1)
        nokk_workspace.toggle_habit(habit["id"], yesterday)
        self.assertEqual(nokk_workspace.toggle_habit(habit["id"], NOW)["streak"], 1)
        self.assertFalse(nokk_workspace.snapshot(NOW)["habits"][0]["done_today"])

    def test_week_grid_and_delete(self):
        habit = self.habit()
        self.assertEqual(len(habit["week"]), 7)
        self.assertTrue(habit["week"][-1]["done"] is False)
        nokk_workspace.delete_habit(habit["id"])
        self.assertEqual(nokk_workspace.snapshot(NOW)["habits"], [])

    def test_toggle_by_name(self):
        self.habit("Leggere")
        habit = nokk_workspace.toggle_habit_named("legg", NOW)
        self.assertTrue(habit["done_today"])
        with self.assertRaises(ValueError):
            nokk_workspace.toggle_habit_named("inesistente", NOW)


class JournalTests(WorkspaceTestCase):
    def test_mood_entry_and_average(self):
        nokk_workspace.save_journal({"mood": 4, "text": "Buona giornata"}, NOW)
        nokk_workspace.save_journal(
            {"mood": 2, "text": "Stanca"}, NOW - datetime.timedelta(days=1)
        )
        self.assertEqual(nokk_workspace.mood_average(7, NOW), 3.0)
        self.assertIsNone(nokk_workspace.mood_average(1, NOW - datetime.timedelta(days=5)))

    def test_mood_is_validated_and_deletable(self):
        for mood in (0, 6, "4", True):
            with self.assertRaises(ValueError):
                nokk_workspace.save_journal({"mood": mood}, NOW)
        entry = nokk_workspace.save_journal({"mood": 3}, NOW)
        nokk_workspace.delete_journal(entry["id"])
        self.assertIsNone(nokk_workspace.mood_average(7, NOW))


class PrioritiesTests(WorkspaceTestCase):
    def test_set_and_read(self):
        items = nokk_workspace.set_priorities("Studiare; Riposare", NOW)
        self.assertEqual(items, ["Studiare", "Riposare"])
        self.assertEqual(nokk_workspace.snapshot(NOW)["priorities"], items)

    def test_limit_and_clear(self):
        with self.assertRaises(ValueError):
            nokk_workspace.set_priorities(["a", "b", "c", "d"], NOW)
        nokk_workspace.set_priorities(["a"], NOW)
        self.assertEqual(nokk_workspace.set_priorities([], NOW), [])
        self.assertEqual(nokk_workspace.snapshot(NOW)["priorities"], [])


class CountdownAndPromptTests(WorkspaceTestCase):
    def test_countdown_days_and_delete(self):
        item = nokk_workspace.save_countdown(
            {"title": "Esame", "date": "2026-12-16"}, NOW
        )
        self.assertEqual(item["days_left"], 10)
        items = nokk_workspace.countdowns(NOW)
        self.assertEqual(items[0]["title"], "Esame")
        nokk_workspace.delete_countdown(item["id"])
        self.assertEqual(nokk_workspace.countdowns(NOW), [])

    def test_countdown_needs_valid_date(self):
        with self.assertRaises(ValueError):
            nokk_workspace.save_countdown({"title": "X", "date": "16/12"}, NOW)

    def test_prompt_save_and_delete(self):
        prompt = nokk_workspace.save_prompt(
            {"title": "Spiega semplice", "text": "Spiega come a un bambino"}, NOW
        )
        self.assertIn("bambino", prompt["text"])
        nokk_workspace.delete_prompt(prompt["id"])
        self.assertEqual(nokk_workspace.snapshot(NOW)["prompts"], [])


class SearchTests(WorkspaceTestCase):
    def test_search_across_types(self):
        self.note(title="Fisica", body="Legge di Ohm")
        nokk_workspace.save_journal({"mood": 4, "text": "Ripasso di fisica"}, NOW)
        nokk_workspace.save_prompt({"title": "Fisica facile", "text": "Spiega"}, NOW)
        results = nokk_workspace.search("fisica")
        kinds = {item["kind"] for item in results}
        self.assertEqual(kinds, {"nota", "diario", "prompt"})

    def test_search_needs_two_characters(self):
        with self.assertRaises(ValueError):
            nokk_workspace.search("a")


class PlannerIntegrationTests(WorkspaceTestCase):
    def test_deadlines_are_sorted_and_labelled(self):
        items = nokk_workspace.deadlines(NOW)
        self.assertEqual([item["title"] for item in items], ["Compito di italiano", "Verifica di matematica"])
        self.assertEqual(items[0]["label"], "oggi")
        self.assertEqual(items[1]["label"], "tra 2 giorni")

    def test_study_plan_skips_completed(self):
        plan = nokk_workspace.study_plan(NOW)
        self.assertEqual(len(plan), 7)
        titles = [title for day in plan for title in day["tasks"]]
        self.assertIn("Verifica di matematica", titles)
        self.assertNotIn("Relazione", titles)

    def test_review_and_digest(self):
        self.habit("Acqua")
        nokk_workspace.toggle_habit(nokk_workspace.snapshot(NOW)["habits"][0]["id"], NOW)
        nokk_workspace.set_priorities(["Studiare"], NOW)
        review = nokk_workspace.review(NOW)
        self.assertEqual(review["tasks_open"], 2)
        self.assertEqual(review["habits"], 1)
        self.assertEqual(review["habit_checks"], 1)
        digest = nokk_workspace.digest_text(NOW)
        self.assertIn("Studiare", digest)
        self.assertIn("Compito di italiano", digest)
        self.assertIn("Revisione", nokk_workspace.review_text(NOW))


class BackupTests(WorkspaceTestCase):
    def test_backup_contains_workspace_and_tasks(self):
        self.note()
        data = nokk_workspace.backup(NOW)
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["workspace"]["notes"]), 1)
        self.assertEqual(len(data["tasks"]), 3)
        self.assertEqual(data["exported_at"], "2026-12-06T10:00:00")

    def test_storage_report_counts_files(self):
        self.note()
        report = nokk_workspace.storage_report()
        self.assertTrue(report["files"])
        self.assertGreater(report["total_bytes"], 0)
        self.assertEqual(report["folder"], self.tmp.name)


class BotWorkspaceTests(WorkspaceTestCase):
    def bot(self):
        return bots.save_bot({
            "name": "Tutor",
            "emoji": "🎓",
            "role": "Spiega le cose",
            "tools": {"terminal": False, "app_tools": True},
            "memory": ["Preferisce esempi semplici"],
        })[0]

    def test_memory_add_and_remove(self):
        bot = self.bot()
        added = nokk_workspace.bot_memory_add(bot["id"], "Studia la mattina")
        self.assertIn("Studia la mattina", added["memory"])
        removed = nokk_workspace.bot_memory_remove(bot["id"], 1)
        self.assertEqual(removed["removed"], "Preferisce esempi semplici")
        with self.assertRaises(ValueError):
            nokk_workspace.bot_memory_remove(bot["id"], "Non c'è")

    def test_clone_and_export_import(self):
        bot = self.bot()
        clone = nokk_workspace.bot_clone(bot["id"])
        self.assertIn("copia", clone["name"])
        exported = nokk_workspace.bot_export(bot["id"])
        self.assertNotIn("id", exported["bot"])
        self.assertEqual(exported["bot"]["name"], "Tutor")
        imported = nokk_workspace.bot_import(exported)
        self.assertEqual(len(imported), 3)
        with self.assertRaises(ValueError):
            nokk_workspace.bot_import("non json")

    def test_push_test(self):
        self.assertEqual(nokk_workspace.push_test(), {"delivered": 1})
        with self.assertRaises(ValueError):
            nokk_workspace.bot_memory_add("f" * 32, "x")


class ActionTests(WorkspaceTestCase):
    def test_action_dispatches_and_returns_snapshot(self):
        result = nokk_workspace.action(
            {"action": "note_save", "title": "Da API", "body": "Testo"}
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"]["title"], "Da API")
        self.assertEqual(len(result["workspace"]["notes"]), 1)

    def test_action_search_and_push(self):
        self.note(body="contenuto speciale")
        result = nokk_workspace.action({"action": "search", "query": "speciale"})
        self.assertEqual(result["result"][0]["kind"], "nota")
        self.assertEqual(
            nokk_workspace.action({"action": "push_test"})["result"]["delivered"], 1
        )

    def test_unknown_action_is_rejected(self):
        with self.assertRaises(ValueError):
            nokk_workspace.action({"action": "boh"})
        with self.assertRaises(ValueError):
            nokk_workspace.action({})

    def test_payload_has_every_section(self):
        data = nokk_workspace.payload()
        for key in (
            "notes", "habits", "journal", "priorities", "countdowns", "prompts",
            "focus", "deadlines", "study_plan", "review", "digest", "storage",
        ):
            self.assertIn(key, data)


class TelegramWorkspaceTests(WorkspaceTestCase):
    def test_notes_commands(self):
        reply = nokk_workspace.telegram_reply("/nota Comprare il pane #casa", NOW)
        self.assertIn("Nota salvata", reply)
        self.assertIn("Comprare il pane", nokk_workspace.telegram_reply("/note", NOW))
        self.assertIn("nota", nokk_workspace.telegram_reply("/cerca pane", NOW))

    def test_focus_commands_toggle(self):
        started = nokk_workspace.telegram_reply("/focus Ripasso", NOW)
        self.assertIn("avviato", started)
        closed = nokk_workspace.telegram_reply("/focus", NOW + datetime.timedelta(minutes=30))
        self.assertIn("30 minuti", closed)

    def test_habit_commands(self):
        self.assertIn("Nessuna abitudine", nokk_workspace.telegram_reply("/abitudini", NOW))
        created = nokk_workspace.telegram_reply("/abitudini nuovo Corsa", NOW)
        self.assertIn("Corsa", created)
        done = nokk_workspace.telegram_reply("/fatto corsa", NOW)
        self.assertIn("✅", done)

    def test_mood_priority_and_review_commands(self):
        self.assertIn("Umore 4/5", nokk_workspace.telegram_reply("/umore 4 bene", NOW))
        self.assertIn("bene", nokk_workspace.telegram_reply("/diario", NOW))
        priorities = nokk_workspace.telegram_reply("/priorità Studiare; Riposare", NOW)
        self.assertIn("Studiare", priorities)
        self.assertIn("Revisione", nokk_workspace.telegram_reply("/review", NOW))
        self.assertIn("Oggi", nokk_workspace.telegram_reply("/digest", NOW))

    def test_countdown_and_prompt_commands(self):
        self.assertIn("10 giorni", nokk_workspace.telegram_reply(
            "/conta Esame | 2026-12-16", NOW
        ))
        self.assertIn("Esame", nokk_workspace.telegram_reply("/conta-lista", NOW))
        self.assertIn("salvato", nokk_workspace.telegram_reply(
            "/prompt Spiega | Fai un esempio", NOW
        ))
        self.assertIn("Spiega", nokk_workspace.telegram_reply("/prompt-lista", NOW))

    def test_promemoria_commands(self):
        reply = nokk_workspace.telegram_reply(
            "/promemoria Riunione domani alle 10", NOW
        )
        self.assertIn("Promemoria salvato", reply)
        listing = nokk_workspace.telegram_reply("/promemoria", NOW)
        self.assertIn("Riunione", listing)
        removed = nokk_workspace.telegram_reply("/promemoria rimuovi 3", NOW)
        self.assertIn("rimosso", removed)
        self.assertIn("Riunione", removed)
        titles = [task.get("title") for task in nokk_workspace._reminder_rows()]
        self.assertNotIn("Riunione", titles)

    def test_liste_command(self):
        self.note(title="Nota di prova")
        reply = nokk_workspace.telegram_reply("/liste", NOW)
        self.assertIn("Liste", reply)
        self.assertIn("Nota di prova", reply)

    def test_deadlines_command_and_passthrough(self):
        self.assertIn("Compito di italiano", nokk_workspace.telegram_reply("/scadenze", NOW))
        self.assertIsNone(nokk_workspace.telegram_reply("ciao NOKK", NOW))
        self.assertIsNone(nokk_workspace.telegram_reply("/briefing", NOW))


if __name__ == "__main__":
    unittest.main()
