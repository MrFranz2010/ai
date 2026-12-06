import contextlib
import datetime
import unittest

from briefing import build_briefing


class FakeRuntime:
    config_lock = contextlib.nullcontext()
    TELEGRAM_WEEKDAYS = ("lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica")
    TELEGRAM_MONTHS = (
        "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
        "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
    )

    def __init__(self):
        self.config = {"weather_enabled": False, "weather_city": ""}
        self.planner = {
            "events": [{
                "id": "a" * 32,
                "title": "Colloquio",
                "starts_at": "2026-12-07T10:00",
                "description": "",
            }],
            "tasks": [{
                "id": "b" * 32,
                "title": "Verifica di matematica",
                "due_date": "2026-12-08",
                "completed": False,
            }],
        }

    def _telegram_reminder_now(self):
        return datetime.datetime(2026, 12, 6, 7, 0)

    def _telegram_memory_facts(self):
        return ["[orario] Lunedi: Italiano, Matematica"]

    def build_timetable_reminder(self, now, facts):
        return "📚 Materie di oggi, lunedi 6 dicembre 2026:\n\n• Italiano"

    def build_tasks_message(self, now, tasks):
        return "📝 Compiti e verifiche aperte:\n\n• Verifica di matematica — domani"


class BriefingTests(unittest.TestCase):
    def test_the_briefing_combines_schedule_tasks_and_events(self):
        text = build_briefing(FakeRuntime())
        self.assertIn("Briefing", text)
        self.assertIn("Italiano", text)
        self.assertIn("Verifica di matematica", text)
        self.assertIn("Colloquio", text)
        self.assertIn("7/12 alle 10:00", text)

    def test_weather_is_optional_and_failures_do_not_break_the_briefing(self):
        runtime = FakeRuntime()
        runtime.config = {"weather_enabled": True, "weather_city": "Roma"}

        def fail(_city):
            raise RuntimeError("offline")

        runtime.fetch_weather = fail
        text = build_briefing(runtime)
        self.assertIn("Verifica di matematica", text)
        self.assertNotIn("Meteo", text)


if __name__ == "__main__":
    unittest.main()
