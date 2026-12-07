"""Stato personale su file: una cartella per utente.

Telegram, Google Calendar, procedure, memorie, consumi, notifiche, chiavi API
e impostazioni dell'hub appartengono alla persona, non all'installazione.
L'amministratore (nessun utente nella richiesta) continua a usare i file del
server, che restano il valore di partenza.
"""

import copy
import re
import threading

runtime = None
_lock = threading.Lock()
_last_user = ""
_admin_snapshot = None


def _safe(username):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", username or "")[:64]


def path(filename, server_path):
    """Percorso del file per l'utente della richiesta, o quello del server."""
    user = runtime.personal_data.current_user()
    if not user:
        return server_path
    folder = server_path.parent / "users" / _safe(user)
    with _lock:
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / filename


def _capture():
    return {
        "workflows": copy.deepcopy(runtime.workflows),
        "usage": copy.deepcopy(runtime.usage),
        "push": copy.deepcopy(runtime.push),
        "telegram": copy.deepcopy(runtime.telegram_config),
        "api": copy.deepcopy(runtime.api_config),
        "calendar": copy.deepcopy(runtime.google_calendar_config),
        "hub": copy.deepcopy(runtime.hub_settings),
    }


def _apply(snapshot):
    runtime.workflows[:] = snapshot["workflows"]
    runtime.usage.clear()
    runtime.usage.update(snapshot["usage"])
    runtime.push.clear()
    runtime.push.update(snapshot["push"])
    runtime.telegram_config.clear()
    runtime.telegram_config.update(snapshot["telegram"])
    runtime.api_config.clear()
    runtime.api_config.update(snapshot["api"])
    runtime.google_calendar_config.clear()
    runtime.google_calendar_config.update(snapshot["calendar"])
    runtime.hub_settings.clear()
    runtime.hub_settings.update(snapshot["hub"])


def scope():
    """Carica stato personale o del server in base alla richiesta in corso."""
    global _last_user, _admin_snapshot
    user = runtime.personal_data.current_user()
    if user == _last_user:
        return
    if not user:
        if _admin_snapshot is not None:
            _apply(copy.deepcopy(_admin_snapshot))
        _last_user = ""
        return
    if _last_user == "" and _admin_snapshot is None:
        _admin_snapshot = _capture()
    try:
        runtime.workflows[:] = runtime.load_workflows_file()
        runtime.usage.clear()
        runtime.usage.update(runtime.load_usage_file())
        runtime.push.clear()
        runtime.push.update(runtime.load_push_file())
        runtime.telegram_config.clear()
        runtime.telegram_config.update(runtime.load_telegram_file())
        runtime.api_config.clear()
        runtime.api_config.update(runtime.load_api_file())
        runtime.google_calendar_config.clear()
        runtime.google_calendar_config.update(
            runtime.load_google_calendar_file()
        )
        runtime.hub_settings.clear()
        runtime.hub_settings.update(runtime.load_hub_file())
        _last_user = user
    except Exception as error:  # un file rovinato non blocca l'app
        print(f"Stato personale non caricato: {error}")
