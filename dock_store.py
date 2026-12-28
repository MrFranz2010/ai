"""Archivio locale per gli eventi del calendario e le task della dock.

Salva gli eventi (formato della dock NOKK) e le task su file JSON accanto alla
configurazione del server, con le stesse convenzioni degli altri dati locali.
"""

import os
import time
import uuid
from planner_model import PLANNER_ID_PATTERN, MAX_PLANNER_TITLE_LENGTH

runtime = None

_calendar_events = []
_tasks = []


def _normalize_calendar_event(item, event_id=None):
    if not isinstance(item, dict):
        raise ValueError("Evento non valido.")
    if event_id is None:
        event_id = item.get("id")
    if event_id is None:
        event_id = uuid.uuid4().hex
    event_id = str(event_id).strip()
    if not event_id:
        raise ValueError("Identificativo evento non valido.")
    title = item.get("title") or item.get("summary") or item.get("name")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Il titolo dell'evento è obbligatorio.")
    if len(title.strip()) > MAX_PLANNER_TITLE_LENGTH:
        raise ValueError("Titolo evento troppo lungo.")
    start = (
        item.get("start")
        or item.get("start_date")
        or item.get("date")
        or item.get("datetime")
    )
    if not isinstance(start, str) or not start.strip():
        raise ValueError("La data di inizio è obbligatoria.")
    start = start.strip()
    end = item.get("end") or item.get("end_date")
    if end is not None and not isinstance(end, str):
        end = str(end)
    if isinstance(end, str):
        end = end.strip() or None
    location = item.get("location") or item.get("place")
    if location is not None and not isinstance(location, str):
        location = str(location)
    if isinstance(location, str):
        location = location.strip() or None
    all_day = item.get("all_day")
    all_day = bool(all_day) if isinstance(all_day, bool) else False
    return {
        "id": event_id,
        "title": title.strip(),
        "start": start,
        "end": end,
        "location": location,
        "all_day": all_day,
    }


def _normalize_task(item, task_id=None, create=False):
    if not isinstance(item, dict):
        raise ValueError("Task non valida.")
    if task_id is None:
        task_id = item.get("id")
    if task_id is None:
        task_id = uuid.uuid4().hex
    task_id = str(task_id).strip()
    if not task_id:
        raise ValueError("Identificativo task non valido.")
    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Il titolo della task è obbligatorio.")
    if len(title.strip()) > MAX_PLANNER_TITLE_LENGTH:
        raise ValueError("Titolo task troppo lungo.")
    done = item.get("done", False)
    if not isinstance(done, bool):
        raise ValueError("Stato task non valido.")
    due = item.get("due")
    if due is not None:
        if not isinstance(due, str):
            due = str(due)
        due = due.strip() or None
    priority = item.get("priority", 1)
    if isinstance(priority, bool) or not isinstance(priority, int):
        try:
            priority = int(priority)
        except (TypeError, ValueError):
            raise ValueError("Priorità task non valida.")
    if priority < 0 or priority > 2:
        raise ValueError("Priorità task non valida.")
    updated_at = item.get("updated_at")
    if updated_at is None:
        updated_at = int(time.time()) if create else 0
    if isinstance(updated_at, bool) or not isinstance(updated_at, int):
        try:
            updated_at = int(updated_at)
        except (TypeError, ValueError):
            raise ValueError("Data di modifica non valida.")
    return {
        "id": task_id,
        "title": title.strip(),
        "done": done,
        "due": due,
        "priority": priority,
        "updated_at": updated_at,
    }


def load_calendar_file():
    path = runtime.DOCK_CALENDAR_FILE
    try:
        if os.name != "nt":
            os.chmod(path, 0o600)
        with path.open("r", encoding="utf-8") as calendar_file:
            import json

            saved = json.load(calendar_file)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise RuntimeError(
            f"Impossibile leggere gli eventi del calendario {path}: {error}"
        ) from error
    if not isinstance(saved, list):
        raise ValueError("Formato calendario non valido.")
    cleaned = []
    seen = set()
    for item in saved:
        event = _normalize_calendar_event(item)
        if event["id"] in seen:
            continue
        seen.add(event["id"])
        cleaned.append(event)
    return cleaned


def save_calendar_file(events):
    import json

    events = [_normalize_calendar_event(item) for item in events]
    runtime.save_json_file(runtime.DOCK_CALENDAR_FILE, events)


def load_tasks_file():
    path = runtime.DOCK_TASKS_FILE
    try:
        if os.name != "nt":
            os.chmod(path, 0o600)
        with path.open("r", encoding="utf-8") as tasks_file:
            import json

            saved = json.load(tasks_file)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise RuntimeError(
            f"Impossibile leggere le task {path}: {error}"
        ) from error
    if not isinstance(saved, list):
        raise ValueError("Formato task non valido.")
    cleaned = []
    seen = set()
    for item in saved:
        task = _normalize_task(item)
        if task["id"] in seen:
            continue
        seen.add(task["id"])
        cleaned.append(task)
    return cleaned


def save_tasks_file(tasks):
    tasks = [_normalize_task(item) for item in tasks]
    runtime.save_json_file(runtime.DOCK_TASKS_FILE, tasks)


def load():
    global _calendar_events, _tasks
    try:
        loaded = load_calendar_file()
    except (OSError, RuntimeError, ValueError):
        loaded = []
    _calendar_events.clear()
    _calendar_events.extend(loaded)
    try:
        loaded_tasks = load_tasks_file()
    except (OSError, RuntimeError, ValueError):
        loaded_tasks = []
    _tasks.clear()
    _tasks.extend(loaded_tasks)


def list_calendar_events(from_date=None, to_date=None):
    with runtime.config_lock:
        events = [dict(item) for item in _calendar_events]
    if not from_date or not to_date:
        return events
    result = []
    for event in events:
        start = str(event.get("start") or "")
        prefix = start[:10] if len(start) >= 10 else start
        if from_date <= prefix <= to_date:
            result.append(event)
    return result


def create_calendar_event(data):
    event = _normalize_calendar_event(data or {})
    with runtime.config_lock:
        if any(item["id"] == event["id"] for item in _calendar_events):
            event["id"] = uuid.uuid4().hex
            event = _normalize_calendar_event(event)
        _calendar_events.append(event)
        save_calendar_file(_calendar_events)
    return dict(event)


def update_calendar_event(event_id, data):
    event_id = str(event_id).strip()
    with runtime.config_lock:
        index = next(
            (i for i, item in enumerate(_calendar_events) if item["id"] == event_id),
            None,
        )
        if index is None:
            return None
        merged = dict(_calendar_events[index])
        merged.update(data or {})
        merged["id"] = event_id
        event = _normalize_calendar_event(merged)
        _calendar_events[index] = event
        save_calendar_file(_calendar_events)
        return dict(event)


def delete_calendar_event(event_id):
    event_id = str(event_id).strip()
    with runtime.config_lock:
        before = len(_calendar_events)
        remaining = [item for item in _calendar_events if item["id"] != event_id]
        if len(remaining) == before:
            return False
        _calendar_events[:] = remaining
        save_calendar_file(_calendar_events)
        return True


def list_tasks():
    with runtime.config_lock:
        return [dict(item) for item in _tasks]


def create_task(data):
    task = _normalize_task(data or {}, create=True)
    if not task["updated_at"]:
        task["updated_at"] = int(time.time())
    with runtime.config_lock:
        if any(item["id"] == task["id"] for item in _tasks):
            task["id"] = uuid.uuid4().hex
            task = _normalize_task(task, create=True)
            if not task["updated_at"]:
                task["updated_at"] = int(time.time())
        _tasks.append(task)
        save_tasks_file(_tasks)
    return dict(task)


def update_task(task_id, data):
    task_id = str(task_id).strip()
    with runtime.config_lock:
        index = next(
            (i for i, item in enumerate(_tasks) if item["id"] == task_id),
            None,
        )
        if index is None:
            return None
        merged = dict(_tasks[index])
        merged.update(data or {})
        merged["id"] = task_id
        task = _normalize_task(merged)
        if isinstance((data or {}).get("updated_at"), int):
            task["updated_at"] = (data or {})["updated_at"]
        _tasks[index] = task
        save_tasks_file(_tasks)
        return dict(task)


def delete_task(task_id):
    task_id = str(task_id).strip()
    with runtime.config_lock:
        before = len(_tasks)
        remaining = [item for item in _tasks if item["id"] != task_id]
        if len(remaining) == before:
            return False
        _tasks[:] = remaining
        save_tasks_file(_tasks)
        return True
