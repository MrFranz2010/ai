"""Test del riepilogo del giorno con fonti finte."""

import contextlib
import datetime
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import daily_briefing


NOW = datetime.datetime(2026, 12, 22, 7, 30)


def make_runtime(folder=None, enabled=True, token="fake-token"):
    return type("FakeRuntime", (), {
        "config_lock": threading.RLock(),
        "config": {
            "daily_briefing_enabled": enabled,
            "weather_city": "Milano",
        },
        "CONFIG_FILE": Path(folder or tempfile.gettempdir()) / "config.json",
        "GITHUB_TOKEN": token,
        "_telegram_reminder_now": lambda self: NOW,
        "save_json_file": staticmethod(
            lambda path, data: Path(path).write_text(
                json.dumps(data), encoding="utf-8"
            )
        ),
    })()


WEATHER = {
    "city": "Milano",
    "temperature": 8.4,
    "minimum": 3,
    "maximum": 12,
    "description": "sereno",
}

EVENTS = [
    {
        "title": "Riunione",
        "start": "2026-12-22T10:00:00",
        "all_day": False,
    },
    {
        "title": "Dentista",
        "start": "2026-12-23T09:00:00",
        "all_day": False,
    },
    {
        "title": "Fuori intervallo",
        "start": "2026-12-27T09:00:00",
        "all_day": False,
    },
]

COMMITS = [
    {"repo": "MrFranz2010/ai", "message": "Aggiunge il riepilogo del giorno"},
    {"repo": "MrFranz2010/ai", "message": "Aggiorna i test"},
    {"repo": "MrFranz2010/nokk-cli", "message": "Corregge un comando"},
]


class ComposeTests(unittest.TestCase):
    def test_summary_has_greeting_weather_events_and_commits(self):
        events = daily_briefing.normalize_events(EVENTS, NOW)
        result = daily_briefing.compose_summary(
            NOW, weather=WEATHER, events=events, commits=COMMITS, city="Milano"
        )
        text = result["text"]
        self.assertIn("Buongiorno", text)
        self.assertIn("martedì 22 dicembre 2026", text)
        self.assertIn("Meteo · Milano · 8°", text)
        self.assertIn("sereno", text)
        self.assertIn("Oggi", text)
        self.assertIn("10:00 Riunione", text)
        self.assertIn("Domani", text)
        self.assertIn("09:00 Dentista", text)
        self.assertNotIn("Fuori intervallo", text)
        self.assertIn("Commit di oggi · MrFranz2010 (3)", text)
        self.assertIn("MrFranz2010/ai · 2 commit", text)
        self.assertEqual(result["sections"], {"weather": True, "events": 2, "commits": 3})

    def test_missing_weather_is_skipped(self):
        result = daily_briefing.compose_summary(
            NOW, weather=None, events=[], commits=[]
        )
        self.assertNotIn("Meteo", result["text"])
        self.assertIn("Nessuna informazione disponibile per oggi", result["text"])
        self.assertEqual(result["sections"], {"weather": False, "events": 0, "commits": 0})

    def test_missing_calendar_keeps_the_rest(self):
        result = daily_briefing.compose_summary(
            NOW, weather=WEATHER, events=[], commits=COMMITS, city="Milano"
        )
        self.assertIn("Meteo", result["text"])
        self.assertIn("Commit di oggi", result["text"])
        self.assertNotIn("📅", result["text"])

    def test_missing_commits_keeps_the_rest(self):
        events = daily_briefing.normalize_events(EVENTS, NOW)
        result = daily_briefing.compose_summary(
            NOW, weather=WEATHER, events=events, commits=[], city="Milano"
        )
        self.assertIn("Riunione", result["text"])
        self.assertNotIn("Commit di oggi", result["text"])

    def test_default_city_is_named(self):
        result = daily_briefing.compose_summary(
            NOW, weather=WEATHER, events=[], commits=[], city="Roma",
            default_city=True,
        )
        self.assertIn("Città predefinita", result["text"])
        self.assertIn("Impostazioni", result["text"])


class SourceTests(unittest.TestCase):
    def test_github_commits_keep_only_today_push_events(self):
        payload = [
            {
                "type": "PushEvent",
                "created_at": "2026-12-22T06:00:00Z",
                "repo": {"name": "MrFranz2010/ai"},
                "payload": {"commits": [
                    {"sha": "abc", "message": "Aggiunge il riepilogo"},
                    {"sha": "abc", "message": "Aggiunge il riepilogo"},
                ]},
            },
            {
                "type": "PushEvent",
                "created_at": "2026-12-20T06:00:00Z",
                "repo": {"name": "MrFranz2010/ai"},
                "payload": {"commits": [{"sha": "old", "message": "Vecchio"}]},
            },
            {
                "type": "WatchEvent",
                "created_at": "2026-12-22T06:00:00Z",
                "repo": {"name": "MrFranz2010/ai"},
                "payload": {},
            },
        ]
        commits = daily_briefing.github_commits(payload, NOW)
        self.assertEqual(commits, [{"repo": "MrFranz2010/ai", "message": "Aggiunge il riepilogo"}])

    def test_calendar_errors_do_not_break_the_summary(self):
        runtime = make_runtime()
        with patch.object(
            daily_briefing, "fetch_weather", side_effect=RuntimeError("offline")
        ), patch.object(
            daily_briefing, "fetch_calendar", side_effect=RuntimeError("scaduto")
        ), patch.object(
            daily_briefing, "fetch_commits", side_effect=RuntimeError("403")
        ):
            result = daily_briefing.build_summary(runtime, NOW)
        self.assertIn("Nessuna informazione disponibile", result["text"])
        self.assertFalse(any(result["sections"].values()))

    def test_disabled_summary_returns_none(self):
        runtime = make_runtime(enabled=False)
        self.assertIsNone(daily_briefing.build_summary(runtime, NOW))

    def test_sources_are_used_when_present(self):
        runtime = make_runtime()
        with patch.object(daily_briefing, "fetch_weather", return_value=WEATHER), \
                patch.object(
                    daily_briefing, "fetch_calendar",
                    return_value=daily_briefing.normalize_events(EVENTS, NOW),
                ), \
                patch.object(daily_briefing, "fetch_commits", return_value=COMMITS):
            result = daily_briefing.build_summary(runtime, NOW)
        self.assertTrue(result["sections"]["weather"])
        self.assertEqual(result["sections"]["events"], 2)
        self.assertEqual(result["sections"]["commits"], 3)
        self.assertEqual(result["date"], "2026-12-22")

    def test_payload_returns_disabled_without_text(self):
        runtime = make_runtime(enabled=False)
        result = daily_briefing.payload(runtime, NOW)
        self.assertFalse(result["enabled"])
        self.assertEqual(result["text"], "")


class SchedulerTests(unittest.TestCase):
    def test_should_refresh_cases(self):
        fresh = {
            "date": "2026-12-22",
            "text": "Buongiorno",
            "generated_at": NOW.timestamp(),
        }
        later = NOW + datetime.timedelta(minutes=10)
        self.assertFalse(daily_briefing.should_refresh(fresh, later))
        self.assertTrue(
            daily_briefing.should_refresh(fresh, NOW + datetime.timedelta(hours=1))
        )
        self.assertTrue(
            daily_briefing.should_refresh(fresh, NOW + datetime.timedelta(days=1))
        )
        self.assertTrue(daily_briefing.should_refresh({}, NOW))
        self.assertTrue(
            daily_briefing.should_refresh(
                {"date": "2026-12-22", "text": "  ", "generated_at": 0}, NOW
            )
        )

    def test_scheduler_refreshes_yesterday_summary_once(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = make_runtime(folder)
            path = Path(folder) / "daily_briefing.json"
            path.write_text(
                json.dumps({"date": "2026-12-21", "text": "Vecchio", "generated_at": 0}),
                encoding="utf-8",
            )
            stop = threading.Event()
            calls = []

            def fake_refresh(runtime_arg, now=None):
                calls.append(now)
                path.write_text(
                    json.dumps({
                        "date": "2026-12-22",
                        "text": "Nuovo",
                        "generated_at": NOW.timestamp(),
                    }),
                    encoding="utf-8",
                )
                stop.set()
                return {}

            with patch.object(daily_briefing, "refresh", side_effect=fake_refresh):
                daily_briefing.run_scheduler(
                    runtime, stop=stop, check=0.01, clock=lambda: NOW
                )
            self.assertEqual(len(calls), 1)

    def test_scheduler_keeps_fresh_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = make_runtime(folder)
            (Path(folder) / "daily_briefing.json").write_text(
                json.dumps({
                    "date": "2026-12-22",
                    "text": "Buongiorno",
                    "generated_at": NOW.timestamp(),
                }),
                encoding="utf-8",
            )
            stop = threading.Event()
            with patch.object(daily_briefing, "refresh") as refresh:
                thread = threading.Thread(
                    target=daily_briefing.run_scheduler,
                    args=(runtime,),
                    kwargs={"stop": stop, "check": 0.01, "clock": lambda: NOW},
                )
                thread.start()
                threading.Event().wait(0.05)
                stop.set()
                thread.join(timeout=2)
            refresh.assert_not_called()

    def test_scheduler_survives_source_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = make_runtime(folder)
            stop = threading.Event()
            calls = []

            def failing_refresh(runtime_arg, now=None):
                calls.append(now)
                if len(calls) >= 2:
                    stop.set()
                raise RuntimeError("rete assente")

            with patch.object(daily_briefing, "refresh", side_effect=failing_refresh):
                daily_briefing.run_scheduler(
                    runtime, stop=stop, check=0.01, clock=lambda: NOW
                )
            self.assertEqual(len(calls), 2)


class StateTests(unittest.TestCase):
    def test_refresh_saves_today_and_payload_reuses_it(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = make_runtime(folder)
            with patch.object(daily_briefing, "fetch_weather", return_value=WEATHER), \
                    patch.object(daily_briefing, "fetch_calendar", return_value=[]), \
                    patch.object(daily_briefing, "fetch_commits", return_value=COMMITS):
                saved = daily_briefing.refresh(runtime, NOW)
            self.assertIn("Commit di oggi", saved["text"])
            path = Path(folder) / "daily_briefing.json"
            self.assertTrue(path.exists())
            with patch.object(daily_briefing, "fetch_commits") as commits:
                result = daily_briefing.payload(runtime, NOW)
            commits.assert_not_called()
            self.assertEqual(result["text"], saved["text"])
            self.assertEqual(result["date"], "2026-12-22")

    def test_payload_rebuilds_when_day_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = make_runtime(folder)
            (Path(folder) / "daily_briefing.json").write_text(
                json.dumps({
                    "date": "2026-12-21",
                    "text": "Riepilogo di ieri",
                    "generated_at": 0,
                }),
                encoding="utf-8",
            )
            tomorrow = NOW + datetime.timedelta(days=1)
            with patch.object(daily_briefing, "fetch_weather", return_value=None), \
                    patch.object(daily_briefing, "fetch_calendar", return_value=[]), \
                    patch.object(daily_briefing, "fetch_commits", return_value=COMMITS):
                result = daily_briefing.payload(runtime, tomorrow)
            self.assertEqual(result["date"], "2026-12-23")
            self.assertIn("Commit di oggi", result["text"])
            self.assertNotEqual(result["text"], "Riepilogo di ieri")


if __name__ == "__main__":
    unittest.main()
