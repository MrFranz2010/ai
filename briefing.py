"""Composizione del briefing giornaliero di NOKK.

Il modulo non possiede stato: legge planner, memoria e meteo dal runtime e
restituisce un testo pronto per Telegram, per l'API o per la chat.
"""

import datetime


def _event_lines(events, now):
    lines = []
    limit = now.date() + datetime.timedelta(days=7)
    for event in sorted(events, key=lambda item: str(item.get("starts_at") or "")):
        try:
            starts_at = datetime.datetime.fromisoformat(event["starts_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if not now.date() <= starts_at.date() <= limit:
            continue
        title = " ".join(str(event.get("title") or "").split())
        if not title:
            continue
        label = f"{starts_at.day}/{starts_at.month} alle {starts_at:%H:%M}"
        lines.append(f"• {title} — {label}")
    return lines


def build_briefing(runtime, now=None):
    """Return the daily briefing as plain text."""
    now = now or runtime._telegram_reminder_now()
    with runtime.config_lock:
        config = runtime.config.copy()
        events = [dict(item) for item in runtime.planner["events"]]
        tasks = [dict(item) for item in runtime.planner["tasks"]]

    date_label = (
        f"{runtime.TELEGRAM_WEEKDAYS[now.weekday()]} {now.day} "
        f"{runtime.TELEGRAM_MONTHS[now.month - 1]} {now.year}"
    )
    lines = [f"☀️ Briefing · {date_label}", ""]

    timetable = runtime.build_timetable_reminder(
        now, runtime._telegram_memory_facts()
    )
    if timetable:
        lines.extend([timetable, ""])

    open_tasks = [task for task in tasks if not task.get("completed")]
    if open_tasks:
        lines.extend([runtime.build_tasks_message(now, open_tasks), ""])

    event_lines = _event_lines(events, now)
    if event_lines:
        lines.extend(["📅 Prossimi eventi:", *event_lines, ""])

    if config.get("weather_enabled") and config.get("weather_city"):
        try:
            weather = runtime.fetch_weather(config["weather_city"])
        except (RuntimeError, OSError, ValueError):
            weather = None
        if weather:
            range_parts = [
                f"{weather[key]}°" for key in ("minimum", "maximum")
                if isinstance(weather.get(key), (int, float))
            ]
            detail = ", ".join(
                part for part in (
                    weather.get("description"),
                    " / ".join(range_parts) if range_parts else "",
                ) if part
            )
            temperature = weather.get("temperature")
            lines.extend([
                "🌤️ Meteo"
                + (f" · {temperature}°" if isinstance(temperature, (int, float)) else "")
                + (f" · {detail}" if detail else ""),
                "",
            ])

    if len(lines) <= 2:
        lines.append("Nessun impegno o attività in programma.")
    return "\n".join(lines).rstrip()
