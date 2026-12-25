"""NOKK Sentinella: controlla una pagina web e avvisa su Telegram quando cambia.

Ogni sentinella è un controllo salvato in ``sentinels.json`` accanto alla
configurazione: un indirizzo web, un testo o un numero da cercare nella pagina e
ogni quanti minuti controllare. Un thread in background apre le pagine, ricava
il valore, lo confronta con quello del giro precedente e, solo se è cambiato,
manda un messaggio alle chat Telegram collegate a NOKK.

Sui link Amazon la sentinella diventa una sentinella dei prezzi: legge il
prezzo italiano (``1.299,99 €``), lo salva e avvisa **solo quando scende**. Un
captcha, una pagina di errore o un prezzo assente non cambiano il prezzo
salvato; dopo tre letture fallite di fila arriva un solo avviso.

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
MISSING_TEXT = "Testo da cercare non trovato nella pagina."
MISSING_PRICE_TEXT = "Non riesco a leggere il prezzo in questa pagina."
FAILURE_ALERT_THRESHOLD = 3
PAUSE_BETWEEN_PAGES = 2.0
PRICE_CURRENCY = "€"
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.7,en;q=0.6",
    "Accept-Encoding": "identity",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Connection": "close",
}
AMAZON_HOST = re.compile(r"(?i)(^|\.)amazon\.[a-z.]{2,}$")

_STRUCK_CLASSES = ("a-text-price", "a-text-strike", "basisprice", "listprice")
_PRICE_CONTAINER_IDS = (
    "corePriceDisplay_desktop_feature_div",
    "corePriceDisplay_mobile_feature_div",
    "corePrice_feature_div",
    "priceblock_dealprice",
    "priceblock_saleprice",
    "priceblock_ourprice",
    "price_inside_buybox",
    "newBuyBoxPrice",
    "tp_price_block_total_price_ww",
)
_CAPTCHA_TEXT = (
    "inserisci i caratteri che vedi",
    "inserisci i caratteri",
    "digita i caratteri",
    "type the characters you see",
    "enter the characters you see",
    "non siamo un robot",
)
_ERROR_TEXT = (
    "qualcosa è andato storto",
    "si è verificato un problema",
    "something went wrong",
    "ci scusiamo per l'inconveniente",
    "sorry! something went wrong",
)
_SPAN_OPEN = re.compile(r"(?is)<span\b[^>]*class=\"([^\"]*)\"[^>]*>")
_ELEMENT_NAME = re.compile(r"(?is)<([a-zA-Z][a-zA-Z0-9]*)")
_META_PRICE = re.compile(
    r"(?is)<meta[^>]+itemprop=[\"']price[\"'][^>]+content=[\"']([^\"']+)[\"']"
)
_JSON_PRICE = re.compile(r"(?is)\"price\"\s*:\s*\"?(\d+(?:[.,]\d+)?)")
_PRICE_BODY = re.compile(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}")
_ODD_SPACES = "\u00a0\u202f\u2009\u2007\u2002\u2003\u2060"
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
    kind = str(item.get("kind") or "").strip().casefold()
    if kind not in {"price", "value"}:
        kind = ""
    price_cents = item.get("price_cents")
    if not isinstance(price_cents, int) or isinstance(price_cents, bool):
        price_cents = None
    failed_reads = item.get("failed_reads")
    if not isinstance(failed_reads, int) or isinstance(failed_reads, bool):
        failed_reads = 0
    return {
        "id": item.get("id"),
        "name": str(item.get("name") or "Controllo")[:MAX_NAME_LENGTH],
        "url": str(item.get("url") or "")[:2000],
        "match": str(item.get("match") or "")[:MAX_MATCH_LENGTH],
        "kind": kind,
        "price_cents": price_cents,
        "failed_reads": failed_reads,
        "failure_notified": bool(item.get("failure_notified")),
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


# -- prezzi (Amazon e negozi italiani) -----------------------------------

class PageBlocked(RuntimeError):
    """La pagina non mostra il prodotto: captcha, errore o pagina vuota."""


def check_kind(check):
    """``price`` per i prezzi (Amazon o scelta esplicita), ``value`` per il resto."""
    kind = str((check or {}).get("kind") or "").strip().casefold()
    if kind in {"price", "value"}:
        return kind
    netloc = urlsplit(str((check or {}).get("url") or "")).netloc.casefold()
    return "price" if AMAZON_HOST.search(netloc) else "value"


def normalise_price_text(value):
    """Testo del prezzo con spazi normali (anche quelli stretti di Amazon)."""
    text = str(value or "")
    for char in _ODD_SPACES:
        text = text.replace(char, " ")
    return _SPACE.sub(" ", text).strip()


def _price_cents(body):
    """Centesimi da un numero italiano (``1.299,99``) o con punto decimale."""
    raw = normalise_price_text(body).replace(" ", "")
    if not raw:
        return None
    if "," in raw:
        integer, _, decimals = raw.rpartition(",")
        integer = integer.replace(".", "")
        if not decimals.isdigit() or len(decimals) > 2:
            return None
        cents = int(decimals.ljust(2, "0"))
    elif "." in raw:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
            integer, cents = raw.replace(".", ""), 0
        elif re.fullmatch(r"\d+\.\d{1,2}", raw):
            integer, _, decimals = raw.partition(".")
            cents = int(decimals.ljust(2, "0"))
        else:
            return None
    else:
        integer, cents = raw, 0
    if not integer.isdigit():
        return None
    return int(integer) * 100 + cents


def parse_price(value):
    """Prezzo italiano in centesimi: ``(1999, '€')`` o ``None``.

    Legge ``19,99 €``, ``€ 19,99``, ``19,99€``, ``1.299,00 €``, ``7 €`` e
    ``19.99`` (punto decimale usato da alcuni negozi).
    """
    clean = normalise_price_text(value)
    if not clean:
        return None
    found = _PRICE_BODY.search(clean)
    if found is None:
        return None
    cents = _price_cents(found.group(0))
    if not cents or cents <= 0 or cents > 100_000_000:
        return None
    return cents, PRICE_CURRENCY


def format_price(cents):
    """Prezzo leggibile: ``1999`` diventa ``19,99 €``."""
    if not isinstance(cents, int) or isinstance(cents, bool) or cents <= 0:
        return ""
    whole = f"{cents // 100:,}".replace(",", ".")
    return f"{whole},{cents % 100:02d} {PRICE_CURRENCY}"


def _element_bounds(source, begin):
    """Inizio e fine del contenuto dell'elemento aperto alla posizione data."""
    opener = _ELEMENT_NAME.match(source, begin)
    if opener is None:
        return None
    name = opener.group(1).casefold()
    open_end = source.find(">", begin)
    if open_end < 0:
        return None
    open_end += 1
    depth = 1
    pattern = re.compile(rf"(?is)</?{name}\b[^>]*>")
    for match in pattern.finditer(source, open_end):
        token = match.group(0)
        if token.endswith("/>") or token.rstrip().endswith("/>"):
            continue
        if token[1:2] == "/":
            depth -= 1
            if depth == 0:
                return open_end, match.start()
        else:
            depth += 1
    return None


def _element_text(source, class_name):
    """Testo del primo elemento con quella classe, tag interni compresi."""
    for match in _SPAN_OPEN.finditer(source):
        if class_name not in match.group(1).casefold().split():
            continue
        bounds = _element_bounds(source, match.start())
        if bounds is None:
            continue
        return page_text(source[bounds[0]: bounds[1]])
    return ""


def _visible_price_text(block):
    """Prezzo ricostruito da simbolo, intero e decimali (senza ``a-offscreen``)."""
    whole = re.sub(r"[^\d.,]", "", _element_text(block, "a-price-whole"))
    fraction = re.sub(r"\D", "", _element_text(block, "a-price-fraction"))
    symbol = _element_text(block, "a-price-symbol")
    whole = whole.rstrip(".,")
    if not whole:
        return ""
    number = f"{whole},{fraction}" if fraction else whole
    return normalise_price_text(f"{symbol} {number}")


def _without_struck(source):
    """Toglie dal frammento i prezzi barrati e i «Prezzo consigliato»."""
    for marker in _STRUCK_CLASSES:
        changed = True
        while changed:
            changed = False
            for match in _SPAN_OPEN.finditer(source):
                classes = match.group(1).casefold().split()
                struck = (
                    marker in classes
                    or 'data-a-strike' in match.group(0).casefold()
                )
                if not struck:
                    continue
                bounds = _element_bounds(source, match.start())
                if bounds is None:
                    continue
                source = source[: match.start()] + " " + source[bounds[1]:]
                changed = True
                break
    return source


def _by_id(source, element_id):
    """Contenuto dell'elemento con quell'id, o stringa vuota."""
    pattern = re.compile(
        rf"(?is)<[a-zA-Z][a-zA-Z0-9]*\b[^>]*\bid=[\"']{re.escape(element_id)}[\"'][^>]*>"
    )
    match = pattern.search(source)
    if match is None:
        return ""
    bounds = _element_bounds(source, match.start())
    if bounds is None:
        return ""
    return source[bounds[0]: bounds[1]]


def _price_candidates(source):
    """Testi candidati per il prezzo attuale, dal più affidabile."""
    candidates = []
    for match in _SPAN_OPEN.finditer(source):
        classes = match.group(1).casefold().split()
        if "a-price" not in classes:
            continue
        if any(marker in classes for marker in _STRUCK_CLASSES):
            continue
        if 'data-a-strike' in match.group(0).casefold():
            continue
        bounds = _element_bounds(source, match.start())
        if bounds is None:
            continue
        block = source[bounds[0]: bounds[1]]
        text = _element_text(block, "a-offscreen") or _visible_price_text(block)
        if text:
            candidates.append(text)
    for element_id in _PRICE_CONTAINER_IDS:
        block = _by_id(source, element_id)
        if not block:
            continue
        block = _without_struck(block)
        text = _element_text(block, "a-offscreen")
        if not text:
            plain = page_text(block)[:60]
            text = plain if parse_price(plain) else ""
        if text:
            candidates.append(text)
    for match in _META_PRICE.finditer(source):
        candidates.append(match.group(1))
    for match in _JSON_PRICE.finditer(source):
        candidates.append(match.group(1))
    return candidates


def blocked_reason(source):
    """Motivo per cui la pagina non mostra il prodotto, o stringa vuota."""
    if not isinstance(source, str) or not source.strip():
        return ""
    if "validatecaptcha" in source.casefold():
        return "La pagina chiede di inserire un captcha."
    lowered = page_text(source).casefold()
    for marker in _CAPTCHA_TEXT:
        if marker in lowered:
            return "La pagina chiede di inserire un captcha."
    for marker in _ERROR_TEXT:
        if marker in lowered:
            return "La pagina mostra un errore invece del prodotto."
    return ""


def amazon_price(source):
    """Prezzo attuale della pagina come ``19,99 €``; ``None`` se non c'è.

    Solleva ``PageBlocked`` per captcha e pagine di errore: così il prezzo
    salvato non cambia e non partono falsi ribassi.
    """
    reason = blocked_reason(source)
    if reason:
        raise PageBlocked(reason)
    for text in _price_candidates(source):
        parsed = parse_price(text)
        if parsed:
            return format_price(parsed[0])
    return None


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
    """Scarica la pagina come farebbe un browser; errori con testo leggibile."""
    request = Request(url, headers=dict(BROWSER_HEADERS))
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
        code = error.code
        try:
            raw = error.read(MAX_PAGE_BYTES)
        except (OSError, AttributeError):
            raw = b""
        finally:
            try:
                error.close()
            except OSError:
                pass
        body = _decode(raw, error) if raw else ""
        if blocked_reason(body):
            raise PageBlocked(f"La pagina ha bloccato la richiesta ({code}).") from None
        raise RuntimeError(f"La pagina ha risposto con un errore ({code}).") from None
    except URLError:
        raise RuntimeError("La pagina non è raggiungibile.") from None
    except (OSError, TimeoutError):
        raise RuntimeError("La pagina non ha risposto in tempo.") from None


def read_value(check, opener=None):
    """Valore della pagina: prezzo per le sentinelle dei prezzi, testo per le altre."""
    source = fetch_page(check["url"], opener)
    if check_kind(check) == "price":
        return amazon_price(source)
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
    kind = str(data.get("kind") or "").strip().casefold()
    if kind not in {"", "price", "value"}:
        raise ValueError("Tipo di sentinella non valido: usa price o value.")
    clean = {
        "id": existing.get("id") or uuid.uuid4().hex,
        "name": name,
        "url": _validate_url(data.get("url")),
        "match": match,
        "kind": kind,
        "price_cents": existing.get("price_cents"),
        "failed_reads": existing.get("failed_reads") or 0,
        "failure_notified": bool(existing.get("failure_notified")),
        "interval_minutes": _validate_interval(data.get("interval_minutes")),
        "last_value": existing.get("last_value") or "",
        "previous_value": existing.get("previous_value") or "",
        "last_checked_at": existing.get("last_checked_at") or "",
        "last_changed_at": existing.get("last_changed_at") or "",
        "last_error": "",
        "created_at": existing.get("created_at") or _iso(_now()),
    }
    if not clean["kind"]:
        clean["kind"] = check_kind(clean)
    return clean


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


def _send(send, text):
    """Manda un messaggio con il mittente indicato o con Telegram."""
    if not text:
        return 0
    if send is not None:
        send(text)
        return 1
    return notify(text)


def format_baseline(check):
    """Conferma del primo controllo di una sentinella dei prezzi."""
    return (
        f"🛡️ Sentinella aggiunta: {check.get('name') or 'Controllo'}, "
        f"prezzo attuale {check.get('last_value') or '—'}.\n"
        "Ti avviso solo quando il prezzo scende."
    )


def format_price_drop(check, previous_cents):
    """Messaggio Telegram per un prezzo sceso."""
    current = check.get("last_value") or "—"
    lines = [
        f"📉 {check.get('name') or 'Controllo'}",
        f"Prezzo sceso: {format_price(previous_cents) or '—'} → {current}",
    ]
    now_cents = check.get("price_cents")
    if isinstance(now_cents, int) and isinstance(previous_cents, int):
        saved = previous_cents - now_cents
        if saved > 0 and previous_cents > 0:
            percent = round(saved * 100 / previous_cents)
            lines.append(f"Risparmi: {format_price(saved)} (-{percent}%)")
    if check.get("url"):
        lines.append(check["url"])
    lines.append(f"Controllato: {check.get('last_checked_at') or '—'}")
    return "\n".join(lines)


def format_read_failure(check, failures):
    """Avviso unico dopo più letture fallite di fila."""
    return (
        f"⚠️ Sentinella {check.get('name') or 'Controllo'}: non riesco a "
        f"leggere il prezzo da {failures} controlli.\n"
        f"Il prezzo salvato resta {check.get('last_value') or '—'}. "
        "Riprovo al prossimo giro."
    )


def format_recovery(check):
    """Messaggio di ripresa quando la pagina torna leggibile."""
    return (
        f"✅ Sentinella {check.get('name') or 'Controllo'}: di nuovo leggo il "
        f"prezzo, {check.get('last_value') or '—'}."
    )


def _read_failed(check, checked_at, message, kind, send=None, status="error"):
    """Lettura non riuscita: il valore salvato resta e il fallimento si conta."""
    failures = int(check.get("failed_reads") or 0) + 1
    alert = (
        kind == "price"
        and failures >= FAILURE_ALERT_THRESHOLD
        and not check.get("failure_notified")
    )
    fields = {
        "last_checked_at": checked_at,
        "last_error": str(message)[:200],
        "failed_reads": failures,
    }
    if alert:
        fields["failure_notified"] = True
    saved = _update_check(check["id"], **fields)
    text = format_read_failure(saved or check, failures) if alert else ""
    _send(send, text)
    return {"status": status, "check": saved, "message": text}


def _run_price_check(check, checked_at, current, send=None):
    """Confronto dei prezzi: avviso solo quando il prezzo scende."""
    parsed = parse_price(current) if isinstance(current, str) else None
    if not parsed:
        return _read_failed(
            check, checked_at, MISSING_PRICE_TEXT, "price", send, status="missing",
        )
    cents, _currency = parsed
    display = format_price(cents)
    previous = check.get("price_cents")
    if not isinstance(previous, int) or isinstance(previous, bool):
        previous = None
    failures = int(check.get("failed_reads") or 0)
    fields = {
        "last_value": display,
        "price_cents": cents,
        "last_checked_at": checked_at,
        "last_error": "",
        "failed_reads": 0,
        "failure_notified": False,
    }
    if previous is None:
        saved = _update_check(check["id"], **fields)
        text = format_baseline(saved or check)
        _send(send, text)
        return {"status": "baseline", "check": saved, "message": text}
    if cents == previous:
        saved = _update_check(check["id"], **fields)
        text = ""
        if failures:
            text = format_recovery(saved or check)
            _send(send, text)
        return {"status": "same", "check": saved, "message": text}
    fields["previous_value"] = str(check.get("last_value") or "")
    fields["last_changed_at"] = checked_at
    saved = _update_check(check["id"], **fields)
    if failures:
        _send(send, format_recovery(saved or check))
    if cents < previous:
        text = format_price_drop(saved or check, previous)
        _send(send, text)
        return {"status": "price_down", "check": saved, "message": text}
    return {"status": "price_up", "check": saved, "message": ""}


def run_check(check, fetch=None, send=None, now=None):
    """Controlla una sentinella e avvisa solo quando serve.

    Per le sentinelle dei prezzi il primo controllo salva il prezzo e manda la
    conferma di aggiunta; poi un messaggio parte solo se il prezzo scende. Una
    pagina bloccata non cambia il prezzo salvato e non crea falsi ribassi.
    """
    now = now or _now()
    checked_at = _iso(now)
    kind = check_kind(check)
    fetcher = fetch or (lambda item: read_value(item))
    try:
        current = fetcher(check)
    except PageBlocked as error:
        return _read_failed(
            check, checked_at, str(error), kind, send, status="blocked",
        )
    except Exception as error:  # noqa: BLE001 - una pagina rotta non ferma il giro
        return _read_failed(
            check, checked_at, str(error)[:200] or MISSING_TEXT, kind, send,
        )
    if kind == "price":
        return _run_price_check(check, checked_at, current, send)
    outcome = evaluate(check.get("last_value"), current)
    if outcome == "missing":
        return _read_failed(
            check, checked_at, MISSING_TEXT, kind, send, status="missing",
        )
    if outcome == "same":
        saved = _update_check(
            check["id"], last_checked_at=checked_at, last_error="",
            failed_reads=0, failure_notified=False,
        )
        return {"status": "same", "check": saved, "message": ""}
    previous = check.get("last_value") or ""
    fields = {
        "last_value": str(current)[:MAX_VALUE_LENGTH],
        "last_checked_at": checked_at,
        "last_error": "",
        "failed_reads": 0,
        "failure_notified": False,
    }
    if outcome == "changed":
        fields["previous_value"] = str(previous)[:MAX_VALUE_LENGTH]
        fields["last_changed_at"] = checked_at
    saved = _update_check(check["id"], **fields)
    if outcome == "baseline":
        return {"status": "baseline", "check": saved, "message": ""}
    text = format_change(saved or check, previous)
    _send(send, text)
    return {"status": "changed", "check": saved, "message": text}


def run_due(now=None, fetch=None, send=None, pause=None):
    """Controlla le sentinelle scadute; spento, non fa nulla.

    Tra una pagina e l'altra c'è una piccola pausa, per non martellare i siti.
    """
    if not enabled():
        return []
    now = now or _now()
    results = []
    due = [item for item in list_checks() if is_due(item, now)]
    for index, check in enumerate(due):
        if index and fetch is None:
            time.sleep(PAUSE_BETWEEN_PAGES if pause is None else pause)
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
    "/prova — messaggio di prova\n"
    "Con un link Amazon la sentinella legge il prezzo e avvisa solo "
    "quando scende."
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
        if check_kind(check) == "price" and check.get("last_value"):
            label = f"prezzo: {value}"
            if check.get("previous_value"):
                label += f" (prima {check['previous_value']})"
        elif check.get("match") and check.get("last_value"):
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
            if check_kind(check) == "price":
                return (
                    f"✅ Sentinella «{check['name']}» salvata: leggo il prezzo "
                    f"ogni {check['interval_minutes']} minuti. Il primo "
                    "controllo ti manda il prezzo attuale, poi ti avviso solo "
                    "quando scende."
                )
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
