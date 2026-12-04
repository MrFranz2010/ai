"""Google Calendar e OAuth."""

import datetime
import json
import re
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode
from urllib.request import Request, urlopen



runtime = None

def google_search(query, num_results=None):
    if num_results is None:
        num_results = runtime.DEFAULT_SEARCH_RESULTS
    """Backward-compatible alias for older chats and tool calls."""
    return runtime.web_search(query, num_results)


def _google_calendar_text(saved, key, max_length):
    value = saved.get(key)
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > max_length
        or not value.isprintable()
        or any(character.isspace() for character in value.strip())
    ):
        raise ValueError(f"Configurazione Google Calendar non valida: {key}.")
    return value.strip()


def google_calendar_credentials():
    """Client credentials from the saved config, with env vars as fallback."""
    with runtime.google_calendar_lock:
        client_id = runtime.google_calendar_config["client_id"] or runtime.GOOGLE_CLIENT_ID
        client_secret = (
            runtime.google_calendar_config["client_secret"] or runtime.GOOGLE_CLIENT_SECRET
        )
    return client_id, client_secret


def _google_http_json(
    url, data=None, headers=None, method=None, provider="Google", timeout=20,
):
    request = Request(url, data=data, headers=headers or {}, method=method)
    body = b""
    try:
        with runtime.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except HTTPError as error:
        code = error.code
        try:
            raw = error.read()
        except OSError:
            raw = b""
        error.close()
        detail = ""
        error_code = ""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = None
        if isinstance(payload, dict):
            google_error = payload.get("error")
            if isinstance(google_error, dict):
                detail = str(google_error.get("message") or "")
            elif isinstance(google_error, str):
                error_code = google_error
                detail = str(payload.get("error_description") or google_error)
            if not detail:
                detail = str(payload.get("error_description") or "")
        detail = re.sub(r"\s+", " ", detail).strip()[:200]
        if code == 400 and "invalid_grant" in f"{error_code} {detail}":
            raise RuntimeError(
                "Il collegamento a Google Calendar è scaduto o è stato "
                "revocato. Ricollegalo dalle impostazioni."
            ) from None
        suffix = f" {detail}" if detail else ""
        raise RuntimeError(
            f"{provider} ha rifiutato la richiesta (HTTP {code}).{suffix}"
        ) from None
    except URLError:
        raise RuntimeError(
            f"Impossibile raggiungere {provider}. Controlla la connessione."
        ) from None
    except (OSError, TimeoutError):
        raise RuntimeError(
            f"Timeout durante la comunicazione con {provider}."
        ) from None
    if not body:
        return {}
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(
            f"{provider} ha restituito una risposta non valida."
        ) from None
    if not isinstance(payload, dict):
        raise RuntimeError(f"{provider} ha restituito una risposta non valida.")
    return payload


def google_calendar_status(redirect_uri):
    client_id, client_secret = runtime.google_calendar_credentials()
    with runtime.google_calendar_lock:
        refresh_token = runtime.google_calendar_config["refresh_token"]
        calendar_id = runtime.google_calendar_config["calendar_id"]
        account = runtime.google_calendar_config["account"]
    return {
        "configured": bool(client_id and client_secret),
        "connected": bool(refresh_token),
        "client_id": client_id or "",
        "calendar_id": calendar_id,
        "account": account,
        "redirect_uri": redirect_uri,
        "scope": runtime.GOOGLE_CALENDAR_SCOPE,
    }


def google_calendar_access_token():
    now = runtime.time.time()
    with runtime.google_calendar_lock:
        token = runtime.google_access_token_cache["token"]
        expires_at = runtime.google_access_token_cache["expires_at"]
        refresh_token = runtime.google_calendar_config["refresh_token"]
    if token and expires_at > now:
        return token
    if not refresh_token:
        raise RuntimeError(
            "Google Calendar non è collegato. Collegalo dalle impostazioni."
        )
    client_id, client_secret = runtime.google_calendar_credentials()
    if not client_id or not client_secret:
        raise RuntimeError(
            "Mancano client ID e client secret di Google Calendar: "
            "inseriscili nelle impostazioni."
        )
    payload = runtime._google_http_json(
        runtime.GOOGLE_OAUTH_TOKEN_URL,
        data=urlencode({
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Google non ha restituito un token di accesso valido.")
    try:
        expires_in = float(payload.get("expires_in", 3600))
    except (TypeError, ValueError):
        expires_in = 3600.0
    with runtime.google_calendar_lock:
        runtime.google_access_token_cache["token"] = token
        runtime.google_access_token_cache["expires_at"] = runtime.time.time() + max(
            expires_in - runtime.GOOGLE_ACCESS_TOKEN_MARGIN_SECONDS, 30
        )
    return token


def _google_calendar_request(method, path, params=None, body=None):
    token = runtime.google_calendar_access_token()
    url = runtime.GOOGLE_CALENDAR_API_URL + path
    if params:
        url += "?" + urlencode({
            key: value for key, value in params.items() if value is not None
        })
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    return runtime._google_http_json(
        url, data=data, headers=headers, method=method, provider="Google Calendar",
    )


def google_calendar_list(
    time_min=None, time_max=None, query=None, max_results=10,
):
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= runtime.MAX_GOOGLE_CALENDAR_RESULTS
    ):
        raise ValueError(f"Chiedi da 1 a {runtime.MAX_GOOGLE_CALENDAR_RESULTS} eventi.")
    if query is not None and not isinstance(query, str):
        raise ValueError("Testo di ricerca eventi non valido.")
    if isinstance(query, str) and len(query.strip()) > 200:
        raise ValueError("La ricerca eventi può avere al massimo 200 caratteri.")
    start = (
        runtime._google_parse_datetime(time_min, "l'inizio dell'intervallo")
        if time_min
        else datetime.datetime.now().astimezone()
    )
    end = (
        runtime._google_parse_datetime(time_max, "la fine dell'intervallo")
        if time_max
        else start + datetime.timedelta(days=30)
    )
    if end <= start:
        raise ValueError("La fine dell'intervallo deve essere dopo l'inizio.")
    with runtime.google_calendar_lock:
        calendar_id = runtime.google_calendar_config["calendar_id"]
    payload = runtime._google_calendar_request(
        "GET",
        f"/calendars/{quote(calendar_id, safe='')}/events",
        params={
            "timeMin": start.isoformat(timespec="seconds"),
            "timeMax": end.isoformat(timespec="seconds"),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": max_results,
            "q": query.strip() if isinstance(query, str) and query.strip() else None,
        },
    )
    items = payload.get("items")
    if not isinstance(items, list):
        raise RuntimeError("Google Calendar ha restituito una risposta non valida.")
    return {
        "ok": True,
        "calendar": calendar_id,
        "time_min": start.isoformat(timespec="seconds"),
        "time_max": end.isoformat(timespec="seconds"),
        "events": [runtime._google_event(item, calendar_id) for item in items],
    }


def google_calendar_create(
    title, start, end=None, description="", location="",
):
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError("Il titolo dell'evento deve avere da 1 a 200 caratteri.")
    if description is None:
        description = ""
    if (
        not isinstance(description, str)
        or len(description) > runtime.MAX_GOOGLE_CALENDAR_DESCRIPTION
    ):
        raise ValueError(
            "La descrizione dell'evento può avere al massimo "
            f"{runtime.MAX_GOOGLE_CALENDAR_DESCRIPTION} caratteri."
        )
    if location is None:
        location = ""
    if not isinstance(location, str) or len(location) > 300:
        raise ValueError("Il luogo dell'evento può avere al massimo 300 caratteri.")
    start_dt = runtime._google_parse_datetime(start, "l'inizio dell'evento")
    end_dt = (
        runtime._google_parse_datetime(end, "la fine dell'evento")
        if end
        else start_dt + datetime.timedelta(hours=1)
    )
    if end_dt <= start_dt:
        raise ValueError("La fine dell'evento deve essere dopo l'inizio.")
    with runtime.google_calendar_lock:
        calendar_id = runtime.google_calendar_config["calendar_id"]
    payload = runtime._google_calendar_request(
        "POST",
        f"/calendars/{quote(calendar_id, safe='')}/events",
        body={
            "summary": title.strip(),
            "description": description.strip(),
            "location": location.strip(),
            "start": {"dateTime": start_dt.isoformat(timespec="seconds")},
            "end": {"dateTime": end_dt.isoformat(timespec="seconds")},
        },
    )
    return {"ok": True, "event": runtime._google_event(payload, calendar_id)}


def google_calendar_delete(event_id):
    if not isinstance(event_id, str) or not runtime.GOOGLE_EVENT_ID_PATTERN.fullmatch(
        event_id
    ):
        raise ValueError("Identificativo evento Google non valido.")
    with runtime.google_calendar_lock:
        calendar_id = runtime.google_calendar_config["calendar_id"]
    runtime._google_calendar_request(
        "DELETE",
        f"/calendars/{quote(calendar_id, safe='')}/events/"
        f"{quote(event_id, safe='')}",
    )
    return {"ok": True, "id": event_id}


def google_oauth_start(redirect_uri):
    client_id, client_secret = runtime.google_calendar_credentials()
    if not client_id or not client_secret:
        raise ValueError(
            "Inserisci client ID e client secret di Google Calendar "
            "prima di collegarlo."
        )
    state = secrets.token_urlsafe(24)
    now = runtime.time.time()
    with runtime.google_calendar_lock:
        for expired in [
            key for key, expires in runtime.google_oauth_states.items()
            if expires <= now
        ]:
            runtime.google_oauth_states.pop(expired, None)
        runtime.google_oauth_states[state] = now + runtime.GOOGLE_OAUTH_STATE_TTL_SECONDS
    return runtime.GOOGLE_OAUTH_AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": runtime.GOOGLE_CALENDAR_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    })


def google_oauth_complete(code, state, redirect_uri):
    if not isinstance(code, str) or not code.strip() or len(code) > 2048:
        raise ValueError(
            "Google non ha restituito un codice di autorizzazione valido."
        )
    if not isinstance(state, str) or not state:
        raise ValueError("Richiesta di collegamento a Google non valida.")
    now = runtime.time.time()
    with runtime.google_calendar_lock:
        expires = runtime.google_oauth_states.pop(state, None)
    if expires is None or expires <= now:
        raise ValueError(
            "La richiesta di collegamento a Google è scaduta. Riprovala."
        )
    client_id, client_secret = runtime.google_calendar_credentials()
    if not client_id or not client_secret:
        raise RuntimeError(
            "Mancano client ID e client secret di Google Calendar."
        )
    payload = runtime._google_http_json(
        runtime.GOOGLE_OAUTH_TOKEN_URL,
        data=urlencode({
            "code": code.strip(),
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    refresh_token = payload.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise RuntimeError(
            "Google non ha restituito un token di aggiornamento. Rimuovi "
            "l'accesso di NOKK dall'account Google e riprova il collegamento."
        )
    with runtime.google_calendar_lock:
        updated = dict(runtime.google_calendar_config)
        updated["refresh_token"] = refresh_token
        runtime.save_google_calendar_file(updated)
        runtime.google_calendar_config.clear()
        runtime.google_calendar_config.update(updated)
        runtime.google_access_token_cache["token"] = None
        runtime.google_access_token_cache["expires_at"] = 0.0
    return runtime.google_calendar_status(redirect_uri)
