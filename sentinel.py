"""NOKK Sentinella: controlla una pagina web e avvisa su Telegram quando cambia.

Ogni sentinella è un controllo salvato in ``sentinels.json`` accanto alla
configurazione: un indirizzo web, un testo o un numero da cercare nella pagina e
ogni quanti minuti controllare. Un thread in background apre le pagine, ricava
il valore, lo confronta con quello del giro precedente e, solo se è cambiato,
manda un messaggio alle chat Telegram collegate a NOKK.

Il token del bot non è scritto qui: arriva dalla configurazione di NOKK o dalla
variabile d'ambiente ``NOKK_TELEGRAM_TOKEN``.

I comandi Telegram sono ``/stato``, ``/sentinelle``, ``/sentinella`` e
``/prova``; le stesse azioni sono disponibili su ``/api/sentinels``.
"""

import hashlib
import html as html_module
import json
import re
import threading
import time
import uuid
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

runtime = None

MAX_CHECKS = 20
MAX_NAME_LENGTH = 60
MAX_MATCH_LENGTH = 120
MAX_VALUE_LENGTH = 200
MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 7 * 24 * 60
DEFAULT_INTERVAL_MINUTES = 60
MAX_PAGE_BYTES = 512 * 1024
REQUEST_TIMEOUT = 15
CHECK_TICK_SECONDS = 30
USER_AGENT = "NOKK-Sentinel/1.0"
MISSING_TEXT = "Testo da cercare non trovato nella pagina."
ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")

_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style)\b.*?</\1>")
_TAG = re.compile(r"(?s)<[^>]*>")
_SPACE = re.compile(r"\s+")
_TRIM = " \t\n\r:=–-"

_lock = threading.RLock()
_state = None
_loop_thread = None
_loop_stop = threading.Event()


# -- stato ---------------------------------------------------------------

def _now():
    return datetime.now().replace(microsecond=0)


def _iso(moment):
    return moment.replace(microsecond=0).isoformat()


def _parse_iso(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _path():
    return runtime.CONFIG_FILE.with_name("sentinels.json")


def _default_state():
    return {"version": 1, "enabled": True, "checks": []}


def _read_file():
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
        return _default_state()
    if not isinstance(raw, dict):
        return _default_state()
    return raw


def _persist_locked(state):
    runtime.save_json_file(_path(), state)


def reset_cache():
    """Svuota la cache in memoria (utile nei test e dopo un ripristino)."""
    global _state
    with _lock:
        _state = None


def _normalise(item):
    """Una sentinella salvata, ridotta ai campi noti e con tipi sicuri."""
    interval = item.get("interval_minutes")
    if not isinstance(interval, int) or isinstance(interval, bool):
        interval = DEFAULT_INTERVAL_MINUTES
    interval = min(max(interval, MIN_INTERVAL_MINUTES), MAX_INTERVAL_MINUTES)
    return {
        "id": item.get("id"),
        "name": str(item.get("name") or "Controllo")[:MAX_NAME_LENGTH],
        "url": str(item.get("url") or "")[:2000],
        "match": str(item.get("match") or "")[:MAX_MATCH_LENGTH],
        "interval_minutes": interval,
        "last_value": str(item.get("last_value") or "")[:MAX_VALUE_LENGTH],
        "previous_value": str(item.get("previous_value") or "")[:MAX_VALUE_LENGTH],
        "last_checked_at": item.get("last_checked_at") or "",
        "last_changed_at": item.get("last_changed_at") or "",
        "last_error": str(item.get("last_error") or "")[:200],
        "created_at": item.get("created_at") or _iso(_now()),
    }


def _ensure_loaded_locked():
    global _state
    if _state is not None:
        return _state
    raw = _read_file()
    checks = []
    for item in raw.get("checks") if isinstance(raw.get("checks"), list) else []:
        if not isinstance(item, dict):
            continue
        check_id = item.get("id")
        if not isinstance(check_id, str) or not ID_PATTERN.fullmatch(check_id):
            continue
        checks.append(_normalise(item))
    _state = {
        "version": 1,
        "enabled": raw.get("enabled") is not False,
        "checks": checks[:MAX_CHECKS],
    }
    return _state


def _save_locked():
    _persist_locked(_ensure_loaded_locked())


def list_checks():
    with _lock:
        return [dict(item) for item in _ensure_loaded_locked()["checks"]]


def get_check(check_id):
    if not isinstance(check_id, str) or not ID_PATTERN.fullmatch(check_id):
        return None
    with _lock:
        for item in _ensure_loaded_locked()["checks"]:
            if item["id"] == check_id:
                return dict(item)
    return None


def enabled():
    with _lock:
        return bool(_ensure_loaded_locked()["enabled"])


def set_enabled(value):
    if not isinstance(value, bool):
        raise ValueError("Stato della Sentinella non valido.")
    with _lock:
        state = _ensure_loaded_locked()
        state["enabled"] = value
        _save_locked()
    return value


def payload():
    checks = list_checks()
    return {
        "enabled": enabled(),
        "checks": checks,
        "count": len(checks),
        "interval_minutes": {
            "min": MIN_INTERVAL_MINUTES,
            "max": MAX_INTERVAL_MINUTES,
            "default": DEFAULT_INTERVAL_MINUTES,
        },
        "max_checks": MAX_CHECKS,
    }


# -- lettura delle pagine ------------------------------------------------

def page_text(source):
    """Testo visibile della pagina: via script, stili e tag HTML."""
    if not isinstance(source, str):
        return ""
    text = _SCRIPT_STYLE.sub(" ", source)
    text = _TAG.sub(" ", text)
    text = html_module.unescape(text)
    return _SPACE.sub(" ", text).strip()


def _collapse(value):
    return _SPACE.sub(" ", str(value or "")).strip()


def extract_value(text, match):
    """Valore da confrontare: il numero vicino al testo, o l'impronta pagina.

    Con un testo da cercare si prende il primo numero che lo segue (per esempio
    ``Prezzo: 19,99 €`` con ``Prezzo`` dà ``19,99``); se non c'è un numero si
    prendono i caratteri successivi. Senza testo da cercare si usa l'impronta
    dell'intero testo della pagina, così qualsiasi modifica si vede.
    """
    clean = _collapse(text)
    if not clean:
        return None
    needle = _collapse(match)
    if not needle:
        return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]
    position = clean.casefold().find(needle.casefold())
    if position < 0:
        return None
    tail = clean[position + len(needle): position + len(needle) + MAX_VALUE_LENGTH]
    tail = tail.lstrip(_TRIM)
    number = _NUMBER.search(tail)
    if number:
        return number.group(0)
    tail = tail[:80].strip()
    return tail if len(tail) > 1 else needle


def evaluate(previous, current):
    """Esito del confronto tra il valore salvato e quello nuovo."""
    if current is None or str(current).strip() == "":
        return "missing"
    if not str(previous or "").strip():
        return "baseline"
    return "same" if str(current) == str(previous) else "changed"


def _decode(raw, response):
    try:
        charset = response.headers.get_content_charset() or "utf-8"
    except AttributeError:
        charset = "utf-8"
    try:
        return raw.decode(charset, "replace")
    except (LookupError, AttributeError):
        return raw.decode("utf-8", "replace")


def fetch_page(url, opener=None):
    """Scarica la pagina; solleva RuntimeError con un messaggio leggibile."""
    request = Request(url, headers={"User-Agent": USER_AGENT})
    if opener is None:
        opener = getattr(runtime, "urlopen", None)
    if not callable(opener):
        print("Sentinella: nessun lettore di pagine disponibile.")
        raise RuntimeError("Impossibile scaricare la pagina.")
    try:
        with opener(request, timeout=REQUEST_TIMEOUT) as response:
            raw = response.read(MAX_PAGE_BYTES)
            return _decode(raw, response)
    except HTTPError as error:
        error.close()
        raise RuntimeError(f"La pagina ha risposto con un errore ({error.code}).") from None
    except URLError:
        raise RuntimeError("La pagina non è raggiungibile.") from None
    except (OSError, TimeoutError):
        raise RuntimeError("La pagina non ha risposto in tempo.") from None


def read_value(check, opener=None):
    source = fetch_page(check["url"], opener)
    return extract_value(page_text(source), check.get("match"))


# -- gestione delle sentinelle ------------------------------------------

def _validate_url(value):
    url = _collapse(value)
    if not url or len(url) > 2000:
        raise ValueError("Indirizzo della pagina non valido: usa http:// o https://.")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("Indirizzo della pagina non valido: usa http:// o https://.")
    if parts.username or parts.password:
        raise ValueError("L'indirizzo non deve contenere nome utente o password.")
    return url


def _validate_interval(value):
    if value in (None, ""):
        return DEFAULT_INTERVAL_MINUTES
    if isinstance(value, bool):
        raise ValueError("Intervallo di controllo non valido.")
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int):
        raise ValueError("Intervallo di controllo non valido: scrivi i minuti.")
    if value < MIN_INTERVAL_MINUTES:
        raise ValueError(
            f"Controlla almeno ogni {MIN_INTERVAL_MINUTES} minuti."
        )
    if value > MAX_INTERVAL_MINUTES:
        raise ValueError("L'intervallo massimo è di 10080 minuti (7 giorni).")
    return value


def validate_check(data, existing=None):
    """Controlla i dati di una sentinella e restituisce la versione pulita."""
    if not isinstance(data, dict):
        raise ValueError("Dati della sentinella non validi.")
    existing = existing if isinstance(existing, dict) else {}
    name = _collapse(data.get("name"))
    if not name:
        raise ValueError("Dai un nome alla sentinella.")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"Il nome può avere al massimo {MAX_NAME_LENGTH} caratteri.")
    match = _collapse(data.get("match"))
    if len(match) > MAX_MATCH_LENGTH:
        raise ValueError("Il testo da cercare è troppo lungo.")
    return {
        "id": existing.get("id") or uuid.uuid4().hex,
        "name": name,
        "url": _validate_url(data.get("url")),
        "match": match,
        "interval_minutes": _validate_interval(data.get("interval_minutes")),
        "last_value": existing.get("last_value") or "",
        "previous_value": existing.get("previous_value") or "",
        "last_checked_at": existing.get("last_checked_at") or "",
        "last_changed_at": existing.get("last_changed_at") or "",
        "last_error": "",
        "created_at": existing.get("created_at") or _iso(_now()),
    }


def add_check(data):
    check = validate_check(data)
    with _lock:
        state = _ensure_loaded_locked()
        if len(state["checks"]) >= MAX_CHECKS:
            raise ValueError(f"Hai raggiunto il limite di {MAX_CHECKS} sentinelle.")
        state["checks"].append(check)
        _save_locked()
    return check


def _find_index(state, identifier):
    value = str(identifier or "").strip()
    if not value:
        raise ValueError("Indica quale sentinella.")
    if value.isdigit():
        index = int(value) - 1
        if not 0 <= index < len(state["checks"]):
            raise ValueError("Sentinella non trovata.")
        return index
    if ID_PATTERN.fullmatch(value):
        for index, item in enumerate(state["checks"]):
            if item["id"] == value:
                return index
    raise ValueError("Sentinella non trovata.")


def remove_check(identifier):
    with _lock:
        state = _ensure_loaded_locked()
        index = _find_index(state, identifier)
        removed = state["checks"].pop(index)
        _save_locked()
    return removed


def _update_check(check_id, **fields):
    with _lock:
        state = _ensure_loaded_locked()
        for item in state["checks"]:
            if item["id"] == check_id:
                item.update(fields)
                _save_locked()
                return dict(item)
    return None


# -- controlli -----------------------------------------------------------

def is_due(check, now=None):
    """Vero quando l'intervallo della sentinella è scaduto."""
    now = now or _now()
    interval = check.get("interval_minutes") or DEFAULT_INTERVAL_MINUTES
    last = _parse_iso(check.get("last_checked_at"))
    if last is None:
        return True
    return (now - last).total_seconds() >= interval * 60


def format_change(check, previous=""):
    """Messaggio Telegram per un valore cambiato."""
    lines = [
        f"🔔 Sentinella · {check.get('name') or 'Controllo'}",
        f"Nuovo valore: {check.get('last_value') or '—'}",
    ]
    if previous:
        lines.append(f"Prima: {previous}")
    if check.get("match"):
        lines.append(f"Testo cercato: {check['match']}")
    if check.get("url"):
        lines.append(check["url"])
    if check.get("last_checked_at"):
        lines.append(f"Controllato: {check['last_checked_at']}")
    return "\n".join(lines)


def notify(text):
    """Manda un messaggio alle chat Telegram collegate; 0 se non è possibile."""
    if not text or runtime is None:
        return 0
    lock = getattr(runtime, "telegram_lock", None)
    try:
        if lock is not None:
            with lock:
                bot = dict(runtime.telegram_config)
        else:
            bot = dict(runtime.telegram_config)
    except (AttributeError, TypeError):
        return 0
    token = bot.get("token")
    sender = getattr(runtime, "_send_telegram_message", None)
    if not token or not callable(sender):
        return 0
    sent = 0
    for chat_id in bot.get("authorized_chats") or []:
        try:
            sender(token, int(chat_id), text)
            sent += 1
        except (RuntimeError, ValueError, OSError) as error:
            print(f"Sentinella: invio non riuscito: {error}")
    return sent


def run_check(check, fetch=None, send=None, now=None):
    """Controlla una sentinella e avvisa solo se il valore è cambiato.

    Il primo controllo salva il valore di partenza senza mandare messaggi, e
    un errore non manda niente: solo un cambiamento produce un messaggio.
    """
    now = now or _now()
    checked_at = _iso(now)
    fetcher = fetch or (lambda item: read_value(item))
    try:
        current = fetcher(check)
    except Exception as error:  # noqa: BLE001 - una pagina rotta non ferma il giro
        saved = _update_check(
            check["id"], last_checked_at=checked_at,
            last_error=str(error)[:200],
        )
        return {"status": "error", "check": saved, "message": str(error)[:200]}
    outcome = evaluate(check.get("last_value"), current)
    if outcome == "missing":
        saved = _update_check(
            check["id"], last_checked_at=checked_at, last_error=MISSING_TEXT,
        )
        return {"status": "missing", "check": saved, "message": MISSING_TEXT}
    if outcome == "same":
        saved = _update_check(
            check["id"], last_checked_at=checked_at, last_error="",
        )
        return {"status": "same", "check": saved, "message": ""}
    previous = check.get("last_value") or ""
    fields = {
        "last_value": str(current)[:MAX_VALUE_LENGTH],
        "last_checked_at": checked_at,
        "last_error": "",
    }
    if outcome == "changed":
        fields["previous_value"] = str(previous)[:MAX_VALUE_LENGTH]
        fields["last_changed_at"] = checked_at
    saved = _update_check(check["id"], **fields)
    if outcome == "baseline":
        return {"status": "baseline", "check": saved, "message": ""}
    text = format_change(saved or check, previous)
    if send is not None:
        send(text)
    else:
        notify(text)
    return {"status": "changed", "check": saved, "message": text}


def run_due(now=None, fetch=None, send=None):
    """Controlla le sentinelle scadute; spento, non fa nulla."""
    if not enabled():
        return []
    now = now or _now()
    results = []
    for check in list_checks():
        if not is_due(check, now):
            continue
        results.append(run_check(check, fetch=fetch, send=send, now=now))
    return results


def check_now(identifier=None):
    """Controllo immediato di una sentinella o di tutte."""
    checks = list_checks()
    if identifier not in (None, ""):
        with _lock:
            index = _find_index(_ensure_loaded_locked(), identifier)
        checks = [checks[index]]
    return [run_check(check) for check in checks]


def run_loop(stop_event, tick=CHECK_TICK_SECONDS):
    """Giro periodico dei controlli, finché il server è acceso."""
    while not stop_event.is_set():
        waiter = getattr(runtime, "_wait_while_paused", None)
        if callable(waiter):
            waiter(stop_event)
        if stop_event.is_set():
            return
        try:
            run_due()
        except Exception as error:  # noqa: BLE001 - il thread non deve morire
            print(f"Sentinella: giro di controllo non riuscito: {error}")
        stop_event.wait(tick)


def start():
    """Avvia il thread dei controlli (uno solo per processo)."""
    global _loop_thread
    with _lock:
        if _loop_thread is not None and _loop_thread.is_alive():
            return _loop_thread
        _loop_stop.clear()
        _loop_thread = threading.Thread(
            target=run_loop,
            args=(_loop_stop,),
            name="nokk-sentinella",
            daemon=True,
        )
        _loop_thread.start()
    return _loop_thread


def stop():
    _loop_stop.set()


# -- Telegram ------------------------------------------------------------

HELP_TEXT = (
    "🛡️ NOKK Sentinella\n"
    "/sentinelle — elenco dei controlli\n"
    "/sentinella aggiungi Nome | https://pagina | testo o numero | minuti\n"
    "/sentinella rimuovi <numero>\n"
    "/sentinella controlla — controllo subito\n"
    "/sentinella accendi — oppure spegni\n"
    "/stato — stato di NOKK\n"
    "/prova — messaggio di prova"
)


def _display_moment(value):
    moment = _parse_iso(value)
    if moment is None:
        return "mai"
    return moment.strftime("%d/%m %H:%M")


def status_text():
    checks = list_checks()
    state = "accesa" if enabled() else "spenta"
    token, chats = _telegram_summary()
    latest = max(
        (item.get("last_checked_at") or "" for item in checks), default="",
    )
    lines = [
        "🟢 NOKK è acceso.",
        f"Sentinella: {state} · {len(checks)} controlli.",
        f"Ultimo controllo: {_display_moment(latest)}",
        (
            f"Bot Telegram: {'collegato' if token else 'non collegato'}"
            f" · {chats} chat"
        ),
    ]
    return "\n".join(lines)


def list_text():
    checks = list_checks()
    head = (
        f"🛡️ Sentinelle · {len(checks)} · "
        f"{'accesa' if enabled() else 'spenta'}"
    )
    if not checks:
        return head + "\nNessun controllo. " + HELP_TEXT.splitlines()[2]
    lines = [head, ""]
    for index, check in enumerate(checks, start=1):
        value = check.get("last_value") or "—"
        if check.get("match") and check.get("last_value"):
            label = f"{check['match']}: {value}"
        elif check.get("last_value"):
            label = "pagina diversa dall'ultima volta" if check.get(
                "previous_value"
            ) else "pagina monitorata"
        else:
            label = "in attesa del primo controllo"
        lines.append(
            f"{index}. {check['name']} · ogni {check['interval_minutes']} min"
        )
        lines.append(f"   {label}")
        lines.append(f"   {check['url']}")
        if check.get("last_error"):
            lines.append(f"   ⚠️ {check['last_error']}")
        if check.get("last_changed_at"):
            lines.append(
                f"   Ultimo cambio: {_display_moment(check['last_changed_at'])}"
            )
    return "\n".join(lines)


def parse_add(text):
    """Legge ``Nome | indirizzo | testo | minuti`` dal comando Telegram."""
    parts = [part.strip() for part in str(text or "").split("|")]
    if len(parts) < 2:
        raise ValueError(
            "Scrivi: /sentinella aggiungi Nome | https://pagina | "
            "testo o numero | minuti"
        )
    return {
        "name": parts[0],
        "url": parts[1],
        "match": parts[2] if len(parts) > 2 else "",
        "interval_minutes": parts[3] if len(parts) > 3 else "",
    }


def _telegram_summary():
    """Token del bot e numero di chat collegate, senza errori se mancano."""
    bot = getattr(runtime, "telegram_config", None)
    if bot is None:
        return None, 0
    try:
        return bot.get("token"), len(bot.get("authorized_chats") or [])
    except (AttributeError, TypeError):
        return None, 0


def telegram_reply(text):
    """Risponde ai comandi della Sentinella, o None se non lo sono."""
    if runtime is None or not isinstance(text, str):
        return None
    clean = text.strip()
    if not clean.startswith("/"):
        return None
    parts = clean.split(maxsplit=2)
    command = parts[0].split("@", 1)[0].casefold()
    if command == "/prova":
        checks = len(list_checks())
        return (
            "✅ Prova dal bot NOKK: il messaggio è arrivato.\n"
            f"Sentinella: {'accesa' if enabled() else 'spenta'} · "
            f"{checks} controlli."
        )
    if command == "/stato":
        return status_text()
    if command == "/sentinelle":
        return list_text()
    if command != "/sentinella":
        return None
    if len(parts) == 1:
        return HELP_TEXT
    action = parts[1].casefold()
    rest = parts[2] if len(parts) > 2 else ""
    try:
        if action == "aggiungi" or action == "nuova":
            check = add_check(parse_add(rest))
            return (
                f"✅ Sentinella «{check['name']}» salvata: controllo ogni "
                f"{check['interval_minutes']} minuti. Il primo giro salva il "
                "valore di partenza, poi ti avviso solo se cambia."
            )
        if action == "rimuovi" or action == "elimina":
            removed = remove_check(rest)
            return f"🗑️ Sentinella «{removed['name']}» rimossa."
        if action in {"accendi", "spegni", "on", "off"}:
            wanted = action in {"accendi", "on"}
            set_enabled(wanted)
            return (
                "🛡️ Sentinella accesa: i controlli ripartono."
                if wanted else "🛑 Sentinella spenta: nessun controllo."
            )
        if action == "controlla" or action == "adesso":
            results = check_now(rest.strip() or None)
            if not results:
                return "Nessuna sentinella da controllare."
            changed = sum(1 for item in results if item["status"] == "changed")
            errors = sum(1 for item in results if item["status"] == "error")
            lines = [
                f"🔍 Controlli eseguiti: {len(results)} · "
                f"cambiati: {changed} · errori: {errors}"
            ]
            lines.extend(
                f"• {item['check']['name']}"
                + (f" → {item['check']['last_value']}"
                   if item["check"] and item["check"].get("last_value") else "")
                for item in results
            )
            if changed:
                lines.append("Ti ho mandato un messaggio per ogni cambiamento.")
            return "\n".join(lines)
    except ValueError as error:
        return f"⚠️ {error}"
    return HELP_TEXT


# -- rotte HTTP ----------------------------------------------------------

def handle_action(data):
    """Esegue un'azione su /api/sentinels e restituisce lo stato aggiornato."""
    if not isinstance(data, dict):
        raise ValueError("Dati della sentinella non validi.")
    action = data.get("action") or "list"
    if action == "add":
        add_check(data)
    elif action == "remove":
        remove_check(data.get("id"))
    elif action == "toggle":
        value = data.get("enabled")
        if not isinstance(value, bool):
            raise ValueError("Stato della Sentinella non valido.")
        set_enabled(value)
    elif action == "check":
        check_now(data.get("id"))
    elif action != "list":
        raise ValueError("Azione della Sentinella non supportata.")
    return {"ok": True, **payload()}


def install(app, handler_class):
    """Aggiunge GET e POST /api/sentinels al gestore HTTP."""
    global runtime
    runtime = app
    if getattr(handler_class, "_sentinel_installed", False):
        return
    original_get = handler_class.do_GET
    original_post = handler_class.do_POST

    def do_get(self):
        if self.path.split("?", 1)[0] != "/api/sentinels":
            return original_get(self)
        if not self._require_web_auth():
            return
        try:
            self._send_json(200, payload())
        except Exception as error:  # noqa: BLE001 - il browser vuole JSON
            print(f"Sentinelle non lette: {error}")
            self._send_json(500, {"error": "Impossibile leggere le sentinelle."})

    def do_post(self):
        if self.path.split("?", 1)[0] != "/api/sentinels":
            return original_post(self)
        if not self._require_web_auth():
            return
        guard = getattr(self, "_require_permission", None)
        if callable(guard) and not guard("settings"):
            return
        try:
            data = self._read_json()
            self._send_json(200, handle_action(data))
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except Exception as error:  # noqa: BLE001 - il browser vuole JSON
            print(f"Sentinelle non salvate: {error}")
            self._send_json(500, {"error": "Impossibile salvare la sentinella."})

    handler_class.do_GET = do_get
    handler_class.do_POST = do_post
    handler_class._sentinel_installed = True
