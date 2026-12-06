"""Import a small iCalendar file without extra dependencies."""

import datetime

MAX_ICS_BYTES = 2 * 1024 * 1024
MAX_IMPORTED_EVENTS = 500
WEEKDAY_CODES = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _unfold(text):
    lines = []
    for raw in text.splitlines():
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _property(line):
    head, _, value = line.partition(":")
    name = head.split(";", 1)[0].upper()
    return name, value.strip()


def _parse_datetime(value):
    clean = value.strip().split(";", 1)[0]
    if clean.endswith("Z"):
        clean = clean[:-1]
    if "T" in clean:
        base, clock = clean.split("T", 1)
        clock = clock[:6]
        if len(clock) == 4:
            clock += "00"
        try:
            return datetime.datetime.strptime(base + clock, "%Y%m%d%H%M%S")
        except ValueError:
            return None
    try:
        day = datetime.datetime.strptime(clean, "%Y%m%d")
    except ValueError:
        return None
    return day.replace(hour=9, minute=0)


def _parse_rule(value, start):
    parts = {}
    for item in value.split(";"):
        key, _, entry = item.partition("=")
        parts[key.upper()] = entry
    frequency = {"DAILY": "daily", "WEEKLY": "weekly",
                 "MONTHLY": "monthly", "YEARLY": "yearly"}.get(
        parts.get("FREQ", "").upper()
    )
    if not frequency:
        return None
    try:
        interval = int(parts.get("INTERVAL", "1"))
    except ValueError:
        interval = 1
    weekdays = []
    for code in parts.get("BYDAY", "").split(","):
        code = code[-2:].upper()
        if code in WEEKDAY_CODES:
            weekdays.append(WEEKDAY_CODES[code])
    until = None
    if parts.get("UNTIL"):
        parsed = _parse_datetime(parts["UNTIL"])
        if parsed:
            until = parsed.date().isoformat()
    return {
        "frequency": frequency,
        "interval": max(1, min(12, interval)),
        "weekdays": sorted(set(weekdays)),
        "until": until,
        "exceptions": [],
    }


def parse_ics(text):
    """Return event drafts from an iCalendar VEVENT stream."""
    if not isinstance(text, str):
        raise ValueError("Il file iCalendar deve essere testo.")
    if len(text.encode("utf-8", errors="replace")) > MAX_ICS_BYTES:
        raise ValueError("Il file iCalendar è troppo grande.")
    events = []
    current = None
    for line in _unfold(text):
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            current = {}
            continue
        if upper == "END:VEVENT":
            if current:
                event = _finish_event(current)
                if event:
                    events.append(event)
            current = None
            continue
        if current is None or not line.strip():
            continue
        name, value = _property(line)
        if name == "SUMMARY":
            current["title"] = value
        elif name == "DESCRIPTION":
            current["description"] = value.replace("\\n", "\n").replace("\\,", ",")
        elif name == "DTSTART":
            current["start"] = _parse_datetime(value)
        elif name == "UID":
            current["uid"] = value
        elif name == "RRULE":
            current["rrule"] = value
    return events[:MAX_IMPORTED_EVENTS]


def _finish_event(raw):
    title = " ".join(str(raw.get("title") or "").split())
    start = raw.get("start")
    if not title or not isinstance(start, datetime.datetime):
        return None
    event = {
        "title": title[:160],
        "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
        "description": str(raw.get("description") or "")[:2000],
    }
    if raw.get("rrule"):
        recurrence = _parse_rule(raw["rrule"], start)
        if recurrence:
            event["recurrence"] = recurrence
    return event


def merge_events(existing, incoming):
    """Return new events and the drafts already present in the planner."""
    known = {
        (str(item.get("title") or "").casefold(), item.get("starts_at"))
        for item in existing
        if isinstance(item, dict)
    }
    fresh, skipped = [], 0
    for event in incoming:
        key = (event["title"].casefold(), event["starts_at"])
        if key in known:
            skipped += 1
            continue
        known.add(key)
        fresh.append(event)
    return fresh, skipped
