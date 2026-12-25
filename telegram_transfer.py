"""Scambio di note, link e file piccoli tra utenti NOKK su Telegram.

Ogni utente collega la propria chat con ``/pair``, come sempre. Le chat
autorizzate di ogni profilo formano la rubrica: ``/contatti`` mostra chi è
collegato, ``/manda`` consegna il contenuto alla chat del destinatario,
``/ricevuti`` mostra e cancella ciò che si è ricevuto.

I contenuti passano dai server Telegram e vengono salvati anche in
``ricevuti.json`` accanto alla configurazione dell'utente che li riceve (o in
``users/<nome>/ricevuti.json`` per gli altri profili), così restano anche se la
chat viene cancellata.

Regole: solo chat private già collegate, nessun invio a chat sconosciute, file
fino a 5 MB e un limite semplice di invii al minuto per non fare spam.
"""

import hashlib
import json
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path

import personal_data

runtime = None

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 4000
MAX_CAPTION_LENGTH = 1024
MAX_RECEIVED_ITEMS = 200
MAX_SENDS_PER_MINUTE = 5
SEND_WINDOW_SECONDS = 60
MAX_LISTED_ITEMS = 20
NAME_PATTERN = re.compile(r"[^a-z0-9_.-]+")

USAGE_TEXT = (
    "Per mandare qualcosa:\n"
    "/manda <nome utente o codice> <testo>\n"
    "/manda <nome utente o codice> — con un file allegato, o come risposta a "
    "un file\n"
    "/contatti — chi è collegato e il codice\n"
    "/ricevuti — cosa hai ricevuto\n"
    "/ricevuti cancella <numero>"
)

_lock = threading.RLock()
_sends = {}


# -- nomi ----------------------------------------------------------------

def normalize_name(value):
    """Nome utente confrontabile: minuscolo, senza accenti, spazi o simboli."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.strip().lstrip("@").casefold()
    return NAME_PATTERN.sub("", text)


def user_code(name):
    """Codice breve e stabile per un utente, usato quando il nome è scomodo."""
    digest = hashlib.sha256(normalize_name(name).encode("utf-8")).hexdigest()
    return digest[:6].upper()


# -- rubrica -------------------------------------------------------------

def _safe(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name or "")[:64]


def _admin_name():
    auth = getattr(runtime, "AUTH", None)
    return getattr(auth, "username", "") or "nokk"


def _admin_path():
    return Path(runtime.CONFIG_FILE.with_name("telegram.json"))


def _user_telegram_path(name):
    return Path(runtime.CONFIG_FILE).parent / "users" / _safe(name) / "telegram.json"


def _chats_from(path):
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
        return []
    if not isinstance(saved, dict):
        return []
    chats = []
    for chat_id in saved.get("authorized_chats") or []:
        text = str(chat_id).strip()
        if re.fullmatch(r"-?[0-9]+", text) and text not in chats:
            chats.append(text)
    return chats


def _listed_users():
    auth = getattr(runtime, "AUTH", None)
    lister = getattr(auth, "list_users", None)
    if not callable(lister):
        return []
    names = []
    admin = _admin_name().casefold()
    for user in lister() or []:
        name = user.get("username") if isinstance(user, dict) else ""
        if isinstance(name, str) and name and name.casefold() != admin:
            if name not in names:
                names.append(name)
    return names


def _entry(name, chats, server=False):
    return {
        "username": name,
        "name": name,
        "norm": normalize_name(name),
        "code": user_code(name),
        "chats": list(chats),
        "server": server,
    }


def directory():
    """Utenti collegati con /pair: nome, codice e chat del destinatario."""
    entries = []
    chats = _chats_from(_admin_path())
    if chats:
        entries.append(_entry(_admin_name(), chats, server=True))
    for name in _listed_users():
        chats = _chats_from(_user_telegram_path(name))
        if chats:
            entries.append(_entry(name, chats))
    return entries


def chat_owner(chat_id):
    """Profilo NOKK che ha collegato quella chat, o None se non è collegata."""
    wanted = str(chat_id)
    for entry in directory():
        if wanted in entry["chats"]:
            return entry
    return None


def resolve_target(value):
    """Trova il destinatario per nome o codice; errore chiaro se non c'è."""
    wanted = normalize_name(value)
    if not wanted:
        raise ValueError("Scrivi a chi mandare: /manda <nome utente> <testo>.")
    matches = [
        entry for entry in directory()
        if entry["norm"] == wanted or entry["code"].casefold() == wanted
    ]
    if not matches:
        names = ", ".join(entry["name"] for entry in directory()) or "nessuno"
        raise ValueError(
            f"Utente «{value}» non trovato. Collegati: {names}."
        )
    if len(matches) > 1:
        raise ValueError(
            f"«{value}» è ambiguo: usa il codice dell'utente (/contatti)."
        )
    return matches[0]


def current_sender():
    """Nome di chi scrive al bot: il profilo NOKK, o l'amministratore."""
    return personal_data.current_user() or _admin_name()


def _current_entry():
    name = current_sender()
    return _entry(
        name, [], server=not personal_data.current_user(),
    )


# -- cose ricevute -------------------------------------------------------

def _received_path(entry):
    if entry.get("server"):
        return Path(runtime.CONFIG_FILE.with_name("ricevuti.json"))
    parent = Path(runtime.CONFIG_FILE).parent / "users" / _safe(entry["username"])
    return parent / "ricevuti.json"


def load_received(entry):
    """Elenco delle cose ricevute da un utente, dalla più vecchia."""
    try:
        saved = json.loads(_received_path(entry).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
        return []
    items = saved.get("items") if isinstance(saved, dict) else saved
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _save_received(entry, items):
    path = _received_path(entry)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    runtime.save_json_file(path, {"version": 1, "items": list(items)})


def save_received(entry, item):
    """Aggiunge una cosa ricevuta al profilo del destinatario."""
    with _lock:
        items = load_received(entry)
        items.append(item)
        _save_received(entry, items[-MAX_RECEIVED_ITEMS:])
    return item


def delete_received(entry, number):
    """Cancella la voce con quel numero nell'elenco di /ricevuti."""
    with _lock:
        items = load_received(entry)
        if not isinstance(number, int) or isinstance(number, bool):
            raise ValueError("Scrivi /ricevuti cancella <numero>.")
        if not 1 <= number <= len(items):
            raise ValueError("Voce non trovata: guarda il numero in /ricevuti.")
        removed = items.pop(number - 1)
        _save_received(entry, items)
    return removed


# -- limite anti-spam ----------------------------------------------------

def allow_send(sender, now=None):
    """True se l'utente non ha superato gli invii del minuto."""
    now = time.time() if now is None else float(now)
    key = normalize_name(sender)
    with _lock:
        stamps = [
            stamp for stamp in _sends.get(key, [])
            if now - stamp < SEND_WINDOW_SECONDS
        ]
        _sends[key] = stamps
        return len(stamps) < MAX_SENDS_PER_MINUTE


def record_send(sender, now=None):
    now = time.time() if now is None else float(now)
    key = normalize_name(sender)
    with _lock:
        _sends.setdefault(key, []).append(now)


def reset_limits():
    """Svuota i conteggi (utile nei test e dopo un riavvio)."""
    with _lock:
        _sends.clear()


# -- allegati ------------------------------------------------------------

def _attachment_in(message):
    if not isinstance(message, dict):
        return None
    document = message.get("document")
    if isinstance(document, dict) and document.get("file_id"):
        size = document.get("file_size")
        return {
            "kind": "file",
            "file_id": str(document["file_id"]),
            "file_name": str(document.get("file_name") or "file")[:120],
            "mime_type": str(document.get("mime_type") or "")[:120],
            "size": int(size) if isinstance(size, int) else 0,
        }
    photos = message.get("photo")
    if isinstance(photos, list):
        best = None
        for photo in photos:
            if not isinstance(photo, dict) or not photo.get("file_id"):
                continue
            size = photo.get("file_size")
            size = int(size) if isinstance(size, int) else 0
            if best is None or size > best["size"]:
                best = {
                    "kind": "foto",
                    "file_id": str(photo["file_id"]),
                    "file_name": f"foto-{str(photo['file_id'])[-6:]}.jpg",
                    "mime_type": "image/jpeg",
                    "size": size,
                }
        return best
    return None


def attachment_of(message):
    """Allegato della richiesta, anche se il comando è una risposta a un file."""
    found = _attachment_in(message)
    reply = message.get("reply_to_message") if isinstance(message, dict) else None
    if found is None:
        found = _attachment_in(reply)
    if found is None:
        return None
    if found["size"] > MAX_FILE_BYTES:
        limit = MAX_FILE_BYTES // (1024 * 1024)
        raise ValueError(f"Il file è troppo grande: il limite è {limit} MB.")
    return found


def _send_attachment(token, chat_id, attachment, caption):
    if attachment["kind"] == "foto":
        parameters = {
            "chat_id": chat_id,
            "photo": attachment["file_id"],
            "caption": caption[:MAX_CAPTION_LENGTH],
        }
        method = "sendPhoto"
    else:
        parameters = {
            "chat_id": chat_id,
            "document": attachment["file_id"],
            "caption": caption[:MAX_CAPTION_LENGTH],
        }
        method = "sendDocument"
    runtime.telegram_api_call(token, method, parameters)


# -- comandi Telegram ----------------------------------------------------

def _describe(item):
    kind = item.get("kind") or "testo"
    if kind in {"file", "foto"}:
        name = item.get("file_name") or kind
        size = int(item.get("size") or 0)
        if size:
            name += f" ({size // 1024} KB)" if size >= 1024 else f" ({size} B)"
        text = (item.get("text") or "").strip()
        return f"{name} · {text[:80]}".strip(" ·")
    label = "link" if kind == "link" else "nota"
    return f"{label}: {(item.get('text') or '')[:100]}"


def _display_date(value):
    try:
        return datetime.fromisoformat(str(value)).strftime("%d/%m %H:%M")
    except ValueError:
        return ""


def received_text(rest):
    """/ricevuti e /ricevuti cancella <numero>."""
    args = str(rest or "").split()
    entry = _current_entry()
    if args and args[0].casefold() in {"cancella", "elimina"}:
        if len(args) < 2 or not args[1].isdigit():
            return "Scrivi /ricevuti cancella <numero>."
        try:
            removed = delete_received(entry, int(args[1]))
        except ValueError as error:
            return f"⚠️ {error}"
        return f"🗑️ Cancellato: {_describe(removed)}"
    items = load_received(entry)
    if not items:
        return "📭 Non hai ancora ricevuto niente."
    start = max(0, len(items) - MAX_LISTED_ITEMS)
    lines = [f"📥 Ricevuti · {len(items)}", ""]
    for index in range(start, len(items)):
        item = items[index]
        when = _display_date(item.get("date"))
        lines.append(f"{index + 1}. da {item.get('from') or '?'} · {when}")
        lines.append(f"   {_describe(item)}")
    if start:
        lines.append("")
        lines.append(f"Mostro gli ultimi {MAX_LISTED_ITEMS}.")
    lines.append("")
    lines.append("/ricevuti cancella <numero> per togliere una voce.")
    return "\n".join(lines)


def contacts_text():
    sender = normalize_name(current_sender())
    entries = [entry for entry in directory() if entry["norm"] != sender]
    if not entries:
        return (
            "👥 Non ci sono altri utenti NOKK collegati.\n"
            "Ognuno collega la sua chat con /pair <codice> da Impostazioni → "
            "Telegram."
        )
    lines = ["👥 Utenti NOKK collegati", ""]
    for entry in entries:
        lines.append(f"• {entry['name']} · codice {entry['code']}")
    lines.append("")
    lines.append("/manda <nome o codice> <testo> per mandare una nota o un link.")
    return "\n".join(lines)


def _kind_for(attachment, body):
    if attachment is not None:
        return "foto" if attachment["kind"] == "foto" else "file"
    text = body.strip()
    if text and " " not in text and text.startswith(("http://", "https://")):
        return "link"
    return "testo"


def send_reply(message, rest, token):
    """/manda: consegna nota, link o file a un altro utente collegato."""
    try:
        attachment = attachment_of(message)
    except ValueError as error:
        return f"⚠️ {error}"
    parts = str(rest or "").split(maxsplit=1)
    target_text = parts[0].strip() if parts else ""
    body = parts[1].strip() if len(parts) > 1 else ""
    if not target_text:
        return USAGE_TEXT
    if not body and attachment is None:
        return USAGE_TEXT
    if len(body) > MAX_TEXT_LENGTH:
        return f"⚠️ Il testo è troppo lungo (massimo {MAX_TEXT_LENGTH} caratteri)."
    try:
        target = resolve_target(target_text)
    except ValueError as error:
        return f"⚠️ {error}"
    sender = current_sender()
    if target["norm"] == normalize_name(sender):
        return "⚠️ Stai mandando il contenuto a te stesso."
    if not allow_send(sender):
        return (
            f"⚠️ Troppi invii: massimo {MAX_SENDS_PER_MINUTE} al minuto. "
            "Riprova tra poco."
        )
    chat_id = int(target["chats"][-1])
    caption = f"📨 Da {sender}" + (f": {body}" if body else "")
    try:
        if attachment is None:
            runtime._send_telegram_message(
                token, chat_id, f"📨 Da {sender}:\n{body}"
            )
        else:
            _send_attachment(token, chat_id, attachment, caption)
    except (RuntimeError, OSError, ValueError) as error:
        print(f"Invio tra utenti non riuscito: {error}")
        return (
            f"⚠️ Non riesco a consegnare a {target['name']}. Controlla che la "
            "sua chat sia collegata con /pair."
        )
    record_send(sender)
    item = {
        "id": uuid.uuid4().hex,
        "from": sender,
        "kind": _kind_for(attachment, body),
        "text": body[:MAX_TEXT_LENGTH],
        "file_name": attachment["file_name"] if attachment else "",
        "size": attachment["size"] if attachment else 0,
        "date": datetime.now().replace(microsecond=0).isoformat(),
    }
    save_received(target, item)
    if attachment is not None:
        label = "file" if attachment["kind"] == "file" else "foto"
        return f"✅ {label} mandato a {target['name']}."
    return f"✅ Mandato a {target['name']}."


def telegram_reply(message, token):
    """Risponde ai comandi /manda, /ricevuti e /contatti; None per gli altri."""
    if runtime is None or not isinstance(message, dict):
        return None
    text = message.get("text")
    if not isinstance(text, str) or not text.strip():
        text = message.get("caption")
    if not isinstance(text, str) or not text.strip():
        return None
    clean = text.strip()
    if not clean.startswith("/"):
        return None
    parts = clean.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].casefold()
    rest = parts[1] if len(parts) > 1 else ""
    if command == "/contatti":
        return contacts_text()
    if command == "/ricevuti":
        return received_text(rest)
    if command == "/manda":
        return send_reply(message, rest, token)
    return None


def install(app):
    """Collega il modulo al server NOKK in esecuzione."""
    global runtime
    runtime = app
