import unittest

from calendar_utils import build_calendar_ics, recurrence_rule
from planner_model import normalize_recurrence, validate_planner


class RecurrenceTests(unittest.TestCase):
    def test_weekly_rule_is_normalized_and_exported(self):
        recurrence = normalize_recurrence({
            "frequency": "weekly",
            "interval": 2,
            "weekdays": [2, 0],
            "until": "2027-01-31",
        })
        self.assertEqual(recurrence["weekdays"], [0, 2])
        planner = validate_planner({"events": [{
            "id": "a" * 32,
            "title": "Lezione",
            "starts_at": "2026-12-07T09:00",
            "description": "",
            "recurrence": recurrence,
        }], "tasks": []})
        self.assertEqual(planner["events"][0]["recurrence"], recurrence)
        ics = build_calendar_ics(planner["events"], planner["tasks"])
        self.assertIn("RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE", ics)

    def test_invalid_recurrence_is_refused(self):
        for value in (
            {"frequency": "hourly"},
            {"frequency": "weekly", "interval": 0},
            {"frequency": "weekly", "weekdays": [7]},
            {"frequency": "daily", "until": "non-data"},
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_recurrence(value)

    def test_recurrence_rule_uses_the_start_weekday_when_missing(self):
        import datetime
        rule = recurrence_rule(
            {"frequency": "weekly", "interval": 1},
            datetime.date(2026, 12, 7),
        )
        self.assertEqual(rule, "RRULE:FREQ=WEEKLY;BYDAY=MO")


if __name__ == "__main__":
    unittest.main()
