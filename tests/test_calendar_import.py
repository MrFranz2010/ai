import unittest

from calendar_import import merge_events, parse_ics


ICS = "\r\n".join([
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "BEGIN:VEVENT",
    "UID:lezione-1",
    "SUMMARY:Lezione di fisica",
    "DESCRIPTION:Portare il quaderno\\n e la calcolatrice",
    "DTSTART:20261207T090000",
    "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20270131T235959",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:compleanno",
    "SUMMARY:Compleanno",
    "DTSTART;VALUE=DATE:20261220",
    "END:VEVENT",
    "END:VCALENDAR",
])


class CalendarImportTests(unittest.TestCase):
    def test_events_dates_and_weekly_rule_are_parsed(self):
        events = parse_ics(ICS)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["title"], "Lezione di fisica")
        self.assertEqual(events[0]["starts_at"], "2026-12-07T09:00")
        self.assertEqual(events[0]["recurrence"]["weekdays"], [0, 2])
        self.assertEqual(events[0]["recurrence"]["until"], "2027-01-31")
        self.assertIn("quaderno", events[0]["description"])
        self.assertEqual(events[1]["starts_at"], "2026-12-20T09:00")

    def test_a_folded_line_is_joined(self):
        events = parse_ics(
            "BEGIN:VEVENT\nSUMMARY:Una riga\n  molto lunga\n"
            "DTSTART:20261207T090000\nEND:VEVENT\n"
        )
        self.assertEqual(events[0]["title"], "Una riga molto lunga")

    def test_duplicate_events_are_skipped(self):
        events = parse_ics(ICS)
        fresh, skipped = merge_events([events[0]], events)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]["title"], "Compleanno")

    def test_an_empty_calendar_is_refused(self):
        with self.assertRaises(ValueError):
            parse_ics(None)


if __name__ == "__main__":
    unittest.main()
