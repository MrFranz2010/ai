"""Riepilogo del giorno di NOKK per la variante desktop.

Alla partenza il server prepara un messaggio breve con data e saluto, meteo
della città configurata, impegni di oggi e domani dal Google Calendar collegato
e i commit GitHub di oggi di MrFranz2010. Ogni fonte è facoltativa: se manca o
non risponde, la sezione viene saltata senza errori.

Il testo resta in ``daily_briefing.json`` accanto alla configurazione e si legge
con ``GET /api/daily-briefing``, così è disponibile anche dal telefono.

Un thread in background aggiorna il riepilogo durante la giornata: ogni ora
(``REFRESH_INTERVAL``) e subito dopo la mezzanotte, quando il giorno cambia.
"""

import datetime
import json
import os
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request

DEFAULT_CITY = "Roma"
GITHUB_USER = "MrFranz2010"
GITHUB_EVENTS_URL = (
    "https://api.github.com/users/{user}/events/public?per_page=100"
)
USER_AGENT = "NOKK-Daily-Briefing/1.0"
REQUEST_TIMEOUT = 10
MAX_EVENTS = 20
MAX_COMMITS = 8
MAX_COMMIT_MESSAGE = 70
MAX_REPO_NAME = 60
# Ogni quanto rifare il riepilogo e ogni quanto controllare l'orologio.
REFRESH_INTERVAL = 3600
CHECK_INTERVAL = 60
WEEKDAYS = (
    "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica",
)
MONTHS = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)

_lock = threading.Lock()


def _app():
    """Il modulo app, importato solo quando serve (evita cicli di import)."""
    import app as app_module

    return app_module


# -- stato -------------------------------------------------------------

def _state_path(runtime):
    return runtime.CONFIG_FILE.with_name("daily_briefing.json")


def load_state(runtime):
    path = _state_path(runtime)
    loader = getattr(runtime, "state_load", None)
    saved = None
    if callable(loader):
        try:
            saved = loader(path.name)
        except Exception:  # noqa: BLE001 - uno stato rotto non blocca l'avvio
            saved = None
    if not isinstance(saved, dict):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
            saved = {}
    if not isinstance(saved, dict):
        return {}
    return saved


def save_state(runtime, state):
    runtime.save_json_file(_state_path(runtime), state)


def cached_summary(runtime, now=None):
    """Il riepilogo di oggi, se è già stato preparato."""
    now = now or datetime.datetime.now()
    state = load_state(runtime)
    if state.get("date") != now.date().isoformat():
        return None
    if not isinstance(state.get("text"), str) or not state["text"].strip():
        return None
    return state


# -- fonti -------------------------------------------------------------

def _plain(value, limit=200):
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _parse_moment(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def normalize_events(events, now=None):
    """Eventi Google Calendar ridotti a titolo, giorno e ora locale."""
    now = now or datetime.datetime.now()
    today = now.date()
    tomorrow = today + datetime.timedelta(days=1)
    clean = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        title = _plain(event.get("title"), 120)
        if not title:
            continue
        start = _parse_moment(event.get("start"))
        if start is None:
            continue
        if start.tzinfo is not None:
            start = start.astimezone()
        if start.date() not in (today, tomorrow):
            continue
        clean.append({
            "title": title,
            "day": "Oggi" if start.date() == today else "Domani",
            "time": "" if event.get("all_day") else start.strftime("%H:%M"),
            "moment": start,
        })
    clean.sort(key=lambda item: item["moment"])
    return clean[:MAX_EVENTS]


def fetch_calendar(runtime, now=None):
    """Impegni di oggi e domani; solleva se il calendario non risponde."""
    now = now or datetime.datetime.now()
    start = datetime.datetime.combine(now.date(), datetime.time.min)
    end = start + datetime.timedelta(days=2)
    result = runtime.google_calendar_list(
        time_min=start.isoformat(timespec="seconds"),
        time_max=end.isoformat(timespec="seconds"),
        max_results=MAX_EVENTS,
    )
    events = result.get("events") if isinstance(result, dict) else None
    return normalize_events(events, now)


def fetch_weather(runtime, city):
    """Meteo della città; solleva se il servizio non risponde."""
    data = runtime.fetch_weather(city)
    return data if isinstance(data, dict) else None


def github_commits(payload, now=None):
    """Commit di oggi dai PushEvent pubblici, senza doppioni."""
    now = now or datetime.datetime.now()
    today = now.date()
    commits = []
    seen = set()
    for entry in payload if isinstance(payload, list) else []:
        if not isinstance(entry, dict) or entry.get("type") != "PushEvent":
            continue
        created = _parse_moment(entry.get("created_at"))
        if created is None:
            continue
        if created.tzinfo is not None:
            created = created.astimezone()
        if created.date() != today:
            continue
        repo = entry.get("repo") if isinstance(entry.get("repo"), dict) else {}
        repo_name = _plain(repo.get("name"), MAX_REPO_NAME)
        if not repo_name:
            continue
        body = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        for item in body.get("commits") or []:
            if not isinstance(item, dict):
                continue
            sha = str(item.get("sha") or "").strip()
            message = _plain(item.get("message"), MAX_COMMIT_MESSAGE)
            if not message:
                continue
            key = (repo_name, sha or message)
            if key in seen:
                continue
            seen.add(key)
            commits.append({"repo": repo_name, "message": message})
            if len(commits) >= MAX_COMMITS:
                return commits
    return commits


def fetch_commits(runtime, now=None):
    """Commit di oggi di MrFranz2010; solleva se GitHub non risponde."""
    token = str(getattr(runtime, "GITHUB_TOKEN", "") or "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(GITHUB_EVENTS_URL.format(user=GITHUB_USER), headers=headers)
    opener = getattr(runtime, "urlopen", None)
    if not callable(opener):
        from urllib.request import urlopen as opener
    try:
        with opener(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8") or "[]")
    except (HTTPError, URLError, OSError, TimeoutError, ValueError) as error:
        raise RuntimeError(f"GitHub non è raggiungibile: {error}") from None
    return github_commits(payload, now)


# -- composizione ------------------------------------------------------

def _greeting(now):
    if now.hour < 12:
        return "Buongiorno"
    if now.hour < 18:
        return "Buon pomeriggio"
    return "Buonasera"


def _weather_line(weather, city, default_city):
    if not weather:
        return []
    temperature = weather.get("temperature")
    range_parts = [
        f"{weather[key]}°" for key in ("minimum", "maximum")
        if isinstance(weather.get(key), (int, float))
        and not isinstance(weather.get(key), bool)
    ]
    detail = ", ".join(
        part for part in (
            _plain(weather.get("description"), 80),
            " / ".join(range_parts) if range_parts else "",
        ) if part
    )
    head = "🌤️ Meteo"
    if city:
        head += f" · {city}"
    if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
        head += f" · {round(temperature)}°"
    if detail:
        head += f" · {detail}"
    lines = [head]
    if default_city:
        lines.append("   Città predefinita: cambiala in Impostazioni → Dati e notifiche.")
    return lines


def _event_lines(events):
    if not events:
        return []
    lines = []
    for day in ("Oggi", "Domani"):
        group = [event for event in events if event["day"] == day]
        if not group:
            continue
        lines.append(f"📅 {day}")
        for event in group:
            when = f"{event['time']} " if event["time"] else "tutto il giorno "
            lines.append(f"• {when}{event['title']}")
    return lines


def _commit_lines(commits, user):
    if not commits:
        return []
    grouped = {}
    for commit in commits:
        grouped.setdefault(commit["repo"], []).append(commit["message"])
    lines = [f"🐙 Commit di oggi · {user} ({len(commits)})"]
    for repo, messages in list(grouped.items())[:5]:
        count = len(messages)
        suffix = f"{count} commit" if count > 1 else "1 commit"
        lines.append(f"• {repo} · {suffix}")
        lines.append(f"   {messages[0]}")
    return lines


def compose_summary(
    now, weather=None, events=None, commits=None, city="", default_city=False,
    user=GITHUB_USER,
):
    """Testo del riepilogo. Le fonti mancanti vengono saltate in silenzio."""
    date_label = f"{WEEKDAYS[now.weekday()]} {now.day} {MONTHS[now.month - 1]} {now.year}"
    lines = [f"☀️ {_greeting(now)} · {date_label}", ""]
    sections = {
        "weather": bool(weather),
        "events": len(events or []),
        "commits": len(commits or []),
    }
    blocks = [
        _weather_line(weather, city, default_city),
        _event_lines(events or []),
        _commit_lines(commits or [], user),
    ]
    for block in blocks:
        if block:
            lines.extend(block + [""])
    if len(lines) <= 2:
        lines.append("Nessuna informazione disponibile per oggi.")
    return {"text": "\n".join(lines).rstrip(), "sections": sections}


def build_summary(runtime, now=None):
    """Raccoglie le fonti disponibili e restituisce testo e sezioni."""
    now = now or runtime._telegram_reminder_now()
    with runtime.config_lock:
        config = runtime.config.copy()
    if config.get("daily_briefing_enabled", True) is not True:
        return None
    city = " ".join(str(config.get("weather_city") or "").split())
    default_city = not city
    if default_city:
        city = DEFAULT_CITY
    weather = None
    events = []
    commits = []
    try:
        weather = fetch_weather(runtime, city)
    except (RuntimeError, OSError, ValueError):
        weather = None
    try:
        events = fetch_calendar(runtime, now)
    except (RuntimeError, OSError, ValueError):
        events = []
    try:
        commits = fetch_commits(runtime, now)
    except (RuntimeError, OSError, ValueError):
        commits = []
    result = compose_summary(
        now, weather=weather, events=events, commits=commits, city=city,
        default_city=default_city,
    )
    result.update({
        "date": now.date().isoformat(),
        "generated_at": float(now.timestamp()),
    })
    return result


def refresh(runtime, now=None):
    """Prepara e salva il riepilogo di oggi. Non solleva mai errori."""
    try:
        with _lock:
            result = build_summary(runtime, now)
            if result is None:
                return None
            save_state(runtime, {"version": 1, **result})
            return result
    except Exception as error:  # noqa: BLE001 - l'avvio non deve fallire
        print(f"Riepilogo del giorno non disponibile: {error}")
        return None


def start_refresh(runtime):
    """Prepara il riepilogo in background durante la partenza del server."""

    def work():
        refresh(runtime)

    thread = threading.Thread(target=work, name="daily-briefing", daemon=True)
    thread.start()
    return thread


def should_refresh(state, now=None, interval=REFRESH_INTERVAL):
    """Vero se il riepilogo salvato è di un altro giorno o troppo vecchio."""
    now = now or datetime.datetime.now()
    if not isinstance(state, dict) or not str(state.get("text") or "").strip():
        return True
    if state.get("date") != now.date().isoformat():
        return True
    try:
        generated = float(state.get("generated_at") or 0)
    except (TypeError, ValueError):
        return True
    return float(now.timestamp()) - generated >= interval


def run_scheduler(
    runtime, stop=None, interval=REFRESH_INTERVAL, check=CHECK_INTERVAL,
    clock=datetime.datetime.now,
):
    """Aggiorna il riepilogo durante la giornata, finché il server è acceso."""
    stop = stop or threading.Event()
    while not stop.is_set():
        try:
            if should_refresh(load_state(runtime), clock(), interval):
                refresh(runtime)
        except Exception as error:  # noqa: BLE001 - il thread non deve morire
            print(f"Riepilogo del giorno non aggiornato: {error}")
        stop.wait(check)
    return stop


def start_scheduler(runtime):
    """Avvia l'aggiornamento periodico del riepilogo in un thread daemon."""
    thread = threading.Thread(
        target=run_scheduler, args=(runtime,), name="daily-briefing-loop",
        daemon=True,
    )
    thread.start()
    return thread


def payload(runtime, now=None):
    """Dati per GET /api/daily-briefing."""
    now = now or datetime.datetime.now()
    with runtime.config_lock:
        enabled = runtime.config.get("daily_briefing_enabled", True) is True
    if not enabled:
        return {
            "enabled": False,
            "date": now.date().isoformat(),
            "text": "",
            "sections": {},
        }
    state = cached_summary(runtime, now)
    if state is None:
        state = refresh(runtime, now)
    if state is None:
        result = build_summary(runtime, now) or {}
        state = {"version": 1, **result}
    return {
        "enabled": True,
        "date": state.get("date", now.date().isoformat()),
        "generated_at": state.get("generated_at", 0),
        "text": state.get("text", ""),
        "sections": state.get("sections", {}),
    }


# -- rotte HTTP --------------------------------------------------------

def _bind_user(handler):
    app_module = _app()
    token = handler._current_user() if hasattr(handler, "_current_user") else None
    username = app_module.personal_data.data_username(token)
    return app_module.request_state.bind(username)


def install(app, handler_class):
    """Aggiunge GET /api/daily-briefing al gestore HTTP."""
    if getattr(handler_class, "_daily_briefing_installed", False):
        return
    original_get = handler_class.do_GET

    def do_get(self):
        if self.path.split("?", 1)[0] != "/api/daily-briefing":
            return original_get(self)
        if not self._require_web_auth():
            return
        token = _bind_user(self)
        try:
            self._send_json(200, payload(_app()))
        except Exception as error:  # noqa: BLE001 - il browser vuole JSON
            print(f"Riepilogo del giorno non letto: {error}")
            self._send_json(500, {"error": "Riepilogo non disponibile."})
        finally:
            _app().request_state.unbind(token)

    handler_class.do_GET = do_get
    handler_class._daily_briefing_installed = True
