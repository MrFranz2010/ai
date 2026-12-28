"""Rotte HTTP per gli eventi del calendario e le task della dock.

Questo modulo non è un modulo leaf: può importare altri moduli del server.
"""

import re

import dock_store


def handle_get(self, runtime):
    path = self.path.split("?", 1)[0]
    if path == "/api/v1/calendar/events":
        from urllib.parse import parse_qs, urlsplit

        query = parse_qs(urlsplit(self.path).query)
        from_date = (query.get("from") or [None])[0]
        to_date = (query.get("to") or [None])[0]
        events = dock_store.list_calendar_events(from_date, to_date)
        self._send_json(200, {"events": events})
        return True
    if path == "/api/v1/tasks":
        self._send_json(200, {"tasks": dock_store.list_tasks()})
        return True
    return False


def handle_post(self, runtime, data):
    path = self.path.split("?", 1)[0]
    if path == "/api/v1/calendar/events":
        try:
            event = dock_store.create_calendar_event(data)
        except ValueError:
            raise
        except OSError as error:
            self.log_error("Evento calendario non salvato: %s", error)
            self._send_json(500, {
                "error": "Impossibile salvare l'evento su disco."
            })
            return True
        self._send_json(200, {
            "message": "Evento creato.",
            "id": event["id"],
            "event": event,
        })
        return True
    if path == "/api/v1/tasks":
        try:
            task = dock_store.create_task(data)
        except ValueError:
            raise
        except OSError as error:
            self.log_error("Task non salvata: %s", error)
            self._send_json(500, {
                "error": "Impossibile salvare la task su disco."
            })
            return True
        self._send_json(200, {
            "id": task["id"],
            "updated_at": task["updated_at"],
            "task": task,
        })
        return True
    return False


def handle_patch(self, runtime, data, path):
    task_match = re.fullmatch(r"/api/v1/tasks/([^/]+)", path)
    event_match = re.fullmatch(r"/api/v1/calendar/events/([^/]+)", path)
    if task_match:
        task_id = task_match.group(1)
        try:
            task = dock_store.update_task(task_id, data)
        except ValueError:
            raise
        except OSError as error:
            self.log_error("Task non aggiornata: %s", error)
            self._send_json(500, {
                "error": "Impossibile aggiornare la task su disco."
            })
            return True
        if task is None:
            self._send_json(404, {"error": "Task non trovata."})
            return True
        self._send_json(200, task)
        return True
    if event_match:
        event_id = event_match.group(1)
        try:
            event = dock_store.update_calendar_event(event_id, data)
        except ValueError:
            raise
        except OSError as error:
            self.log_error("Evento non aggiornato: %s", error)
            self._send_json(500, {
                "error": "Impossibile aggiornare l'evento su disco."
            })
            return True
        if event is None:
            self._send_json(404, {"error": "Evento non trovato."})
            return True
        self._send_json(200, event)
        return True
    return False


def handle_delete(self, runtime, path):
    task_match = re.fullmatch(r"/api/v1/tasks/([^/]+)", path)
    event_match = re.fullmatch(r"/api/v1/calendar/events/([^/]+)", path)
    if task_match:
        task_id = task_match.group(1)
        try:
            deleted = dock_store.delete_task(task_id)
        except OSError as error:
            self.log_error("Task non eliminata: %s", error)
            self._send_json(500, {
                "error": "Impossibile eliminare la task su disco."
            })
            return True
        self._send_json(200, {"ok": True})
        return True
    if event_match:
        event_id = event_match.group(1)
        try:
            deleted = dock_store.delete_calendar_event(event_id)
        except OSError as error:
            self.log_error("Evento non eliminato: %s", error)
            self._send_json(500, {
                "error": "Impossibile eliminare l'evento su disco."
            })
            return True
        self._send_json(200, {"ok": True})
        return True
    return False


def patch(self, runtime):
    self._api_cors = True
    path = self.path.split("?", 1)[0]
    if self._api_key_record() is None:
        return
    try:
        data = self._read_json()
        if not isinstance(data, dict):
            raise ValueError("Il corpo della richiesta deve essere un oggetto JSON.")
        if handle_patch(self, runtime, data, path):
            return
        self._send_json(404, {"error": "Endpoint non trovato."})
    except ValueError as error:
        self._send_json(400, {"error": str(error)})
    except RuntimeError as error:
        self._send_json(502, {"error": str(error)})
    except Exception as error:  # noqa: BLE001
        self.log_error("Errore imprevisto su %s: %r", self.path, error)
        self._send_json(500, {"error": "Errore interno del server. Riprova."})


def delete(self, runtime):
    self._api_cors = True
    path = self.path.split("?", 1)[0]
    if self._api_key_record() is None:
        return
    if handle_delete(self, runtime, path):
        return
    self._send_json(404, {"error": "Endpoint non trovato."})
