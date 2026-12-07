"""Bot persistenti di NOKK: ruolo, memoria, strumenti e controlli programmati.

Un bot è un assistente con un compito stabile. A differenza di un prompt
salvato, vive sul server, ha una memoria propria, può limitare gli strumenti
e può eseguire un controllo a orari fissi, lasciando il risultato nella chat
e, se le notifiche sono attive, sul dispositivo.
"""

import json
import re
import threading

import personal_data
import time
import uuid
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

runtime = None

MAX_BOTS = 20
MAX_NAME_LENGTH = 60
MAX_EMOJI_LENGTH = 8
MAX_ROLE_LENGTH = 4000
MAX_MEMORY_FACTS = 50
MAX_MEMORY_LENGTH = 500
MAX_SCHEDULE_PROMPT_LENGTH = 2000
MAX_STORED_RUNS = 10
MAX_REPLY_EXCERPT = 2000
SCHEDULE_WINDOW_SECONDS = 15 * 60
BOT_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

TEMPLATES = (
    {
        "name": "Ricercatore",
        "emoji": "🔎",
        "role": (
            "Cerchi informazioni aggiornate sul web, confronti le fonti e "
            "riporti solo ciò che hai verificato, citando gli indirizzi. "
            "Distingui sempre i fatti dalle ipotesi."
        ),
        "tools": {"terminal": False, "app_tools": True},
        "schedule_prompt": (
            "Cerca le novità più importanti del giorno sugli argomenti che "
            "seguo e prepara un riassunto breve con le fonti."
        ),
    },
    {
        "name": "Studio",
        "emoji": "📚",
        "role": (
            "Spieghi passo per passo, con esempi brevi e domande di controllo. "
            "Usi l'orario e le attività salvate per restare coerente con lo "
            "studio dell'utente."
        ),
        "tools": {"terminal": False, "app_tools": True},
        "schedule_prompt": (
            "Controlla le attività e le verifiche in arrivo e proponi cosa "
            "studiare oggi, in ordine di urgenza."
        ),
    },
    {
        "name": "Sviluppatore",
        "emoji": "🛠️",
        "role": (
            "Lavori come ingegnere del software: leggi il codice prima di "
            "proporre modifiche, preferisci passi piccoli e verificabili e "
            "segnali rischi e compromessi."
        ),
        "tools": {"terminal": True, "app_tools": True},
        "schedule_prompt": (
            "Controlla lo stato del repository, segnala test rotti o "
            "modifiche non committate e proponi il prossimo passo."
        ),
    },
    {
        "name": "Casa",
        "emoji": "🏠",
        "role": (
            "Ti occupi di casa, spesa, promemoria e piccole automazioni. "
            "Rispondi in modo concreto e chiedi conferma prima di modificare "
            "calendario o attività."
        ),
        "tools": {"terminal": False, "app_tools": True},
        "schedule_prompt": (
            "Controlla gli eventi e le attività di oggi e segnala cosa "
            "richiede la mia attenzione."
        ),
    },
)

_lock = threading.RLock()
_bots = None
_delegation = threading.local()


def join_text(value, limit, label, required=False):
    """Normalizza un testo a riga singola con un limite esplicito."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{label} non valido.")
    cleaned = " ".join(value.split())
    if required and not cleaned:
        raise ValueError(f"{label} obbligatorio.")
    if len(cleaned) > limit:
        raise ValueError(f"{label} troppo lungo (massimo {limit} caratteri).")
    return cleaned


def multiline_text(value, limit, label):
    """Normalizza un testo multiriga, conservando gli a capo."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{label} non valido.")
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) > limit:
        raise ValueError(f"{label} troppo lungo (massimo {limit} caratteri).")
    return cleaned


def _now_iso():
    return datetime.now().replace(microsecond=0).isoformat()


def _bots_path():
    return runtime.CONFIG_FILE.with_name("bots.json")


def _read_file():
    try:
        raw = json.loads(_bots_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
        return []
    items = raw.get("bots") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    return items


def _persist_locked():
    runtime.save_json_file(
        _bots_path(), {"version": 1, "bots": list(_bots)}
    )


def reset_cache():
    """Svuota la cache in memoria (utile nei test e dopo un ripristino)."""
    global _bots
    with _lock:
        _bots = None


def _ensure_loaded_locked():
    global _bots
    if _bots is not None:
        return _bots
    loaded = []
    for item in _read_file():
        if not isinstance(item, dict):
            continue
        bot_id = item.get("id")
        if not isinstance(bot_id, str) or not BOT_ID_PATTERN.fullmatch(bot_id):
            continue
        try:
            loaded.append(validate_bot(item, existing=item))
        except ValueError:
            continue
    _bots = loaded[:MAX_BOTS]
    return _bots


def _visible(bot):
    """Un utente vede i propri bot e quelli condivisi del server."""
    user = personal_data.current_user()
    if not user:
        return True
    return (bot.get("owner") or "") in ("", user)


def _owned(bot):
    """Solo il proprietario (o il server) modifica un bot."""
    user = personal_data.current_user()
    if not user:
        return True
    return (bot.get("owner") or "") == user


def list_bots():
    with _lock:
        return [dict(bot) for bot in _ensure_loaded_locked() if _visible(bot)]


def get_bot(bot_id):
    if not isinstance(bot_id, str) or not BOT_ID_PATTERN.fullmatch(bot_id):
        return None
    with _lock:
        for bot in _ensure_loaded_locked():
            if bot["id"] == bot_id:
                return dict(bot)
    return None


def require_bot(bot_id):
    """Come get_bot, ma un identificativo sconosciuto è un errore esplicito."""
    if bot_id in (None, ""):
        return None
    bot = get_bot(bot_id)
    if bot is None:
        raise ValueError("Bot non trovato.")
    return bot


def validate_bot(data, existing=None):
    if not isinstance(data, dict):
        raise ValueError("Dati del bot non validi.")
    existing = existing if isinstance(existing, dict) else {}
    name = join_text(data.get("name"), MAX_NAME_LENGTH, "Nome del bot", required=True)
    emoji = (data.get("emoji") or "🤖")
    if not isinstance(emoji, str):
        raise ValueError("Icona del bot non valida.")
    emoji = emoji.strip()[:MAX_EMOJI_LENGTH] or "🤖"
    role = multiline_text(data.get("role"), MAX_ROLE_LENGTH, "Ruolo del bot")

    tools = data.get("tools")
    tools = tools if isinstance(tools, dict) else {}
    terminal = tools.get("terminal", False)
    app_tools = tools.get("app_tools", True)
    if not isinstance(terminal, bool) or not isinstance(app_tools, bool):
        raise ValueError("Permessi del bot non validi.")

    schedule = data.get("schedule")
    schedule = schedule if isinstance(schedule, dict) else {}
    enabled = schedule.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("Programmazione del bot non valida.")
    schedule_time = schedule.get("time") or "08:00"
    if not isinstance(schedule_time, str) or not TIME_PATTERN.fullmatch(schedule_time):
        raise ValueError("Orario del bot non valido: usa HH:MM.")
    days = schedule.get("days") or []
    if not isinstance(days, list):
        raise ValueError("Giorni del bot non validi.")
    clean_days = []
    for day in days:
        if not isinstance(day, int) or isinstance(day, bool) or not 0 <= day <= 6:
            raise ValueError("Giorni del bot non validi.")
        if day not in clean_days:
            clean_days.append(day)
    schedule_prompt = multiline_text(
        schedule.get("prompt"), MAX_SCHEDULE_PROMPT_LENGTH,
        "Richiesta programmata",
    )
    if enabled and not schedule_prompt:
        raise ValueError("Scrivi cosa deve fare il bot quando si avvia da solo.")

    webhook = data.get("notify_webhook") or ""
    if not isinstance(webhook, str) or len(webhook) > 500:
        raise ValueError("Webhook del bot non valido.")
    webhook = webhook.strip()
    if webhook:
        parts = urlsplit(webhook)
        if parts.scheme != "https" or not parts.netloc or parts.username or parts.password:
            raise ValueError(
                "Il webhook deve essere un indirizzo https:// senza credenziali."
            )

    memory = data.get("memory") or []
    if not isinstance(memory, list):
        raise ValueError("Memoria del bot non valida.")
    clean_memory = []
    for fact in memory:
        text = join_text(fact, MAX_MEMORY_LENGTH, "Voce di memoria")
        if text and text not in clean_memory:
            clean_memory.append(text)
    if len(clean_memory) > MAX_MEMORY_FACTS:
        raise ValueError(
            f"La memoria del bot può contenere al massimo {MAX_MEMORY_FACTS} voci."
        )

    runs = existing.get("runs")
    runs = runs if isinstance(runs, list) else []
    return {
        "id": existing.get("id") or uuid.uuid4().hex,
        "name": name,
        "emoji": emoji,
        "role": role,
        "tools": {"terminal": terminal, "app_tools": app_tools},
        "schedule": {
            "enabled": enabled,
            "time": schedule_time,
            "days": sorted(clean_days),
            "prompt": schedule_prompt,
            "last_run": schedule.get("last_run") or existing.get("schedule", {}).get("last_run"),
        },
        "memory": clean_memory,
        "notify_webhook": webhook,
        "runs": runs[-MAX_STORED_RUNS:],
        "owner": str(existing.get("owner") or data.get("owner") or personal_data.current_user())[:64],
        "created_at": existing.get("created_at") or _now_iso(),
        "updated_at": _now_iso(),
    }


def save_bot(data):
    """Crea o aggiorna un bot e restituisce l'elenco aggiornato."""
    if not isinstance(data, dict):
        raise ValueError("Dati del bot non validi.")
    with _lock:
        saved = _ensure_loaded_locked()
        bot_id = data.get("id")
        existing = None
        if bot_id not in (None, ""):
            if not isinstance(bot_id, str) or not BOT_ID_PATTERN.fullmatch(bot_id):
                raise ValueError("Identificativo del bot non valido.")
            existing = next((bot for bot in saved if bot["id"] == bot_id), None)
            if existing is None:
                raise ValueError("Bot non trovato.")
        if existing is not None and not _owned(existing):
            raise ValueError("Bot non trovato.")
        if existing is None and len(saved) >= MAX_BOTS:
            raise ValueError(f"Hai raggiunto il limite di {MAX_BOTS} bot.")
        bot = validate_bot(data, existing)
        if existing is None:
            saved.append(bot)
        else:
            index = saved.index(existing)
            saved[index] = bot
        _persist_locked()
        return [dict(item) for item in saved]


def delete_bot(bot_id):
    if not isinstance(bot_id, str) or not BOT_ID_PATTERN.fullmatch(bot_id):
        raise ValueError("Identificativo del bot non valido.")
    with _lock:
        saved = _ensure_loaded_locked()
        target = next((bot for bot in saved if bot["id"] == bot_id), None)
        if target is not None and not _owned(target):
            raise ValueError("Bot non trovato.")
        remaining = [bot for bot in saved if bot["id"] != bot_id]
        if len(remaining) == len(saved):
            raise ValueError("Bot non trovato.")
        saved[:] = remaining
        _persist_locked()
        return [dict(item) for item in saved]


def bot_prompt(bot):
    """Istruzioni aggiunte al prompt di sistema quando risponde un bot."""
    if not isinstance(bot, dict):
        return ""
    name = bot.get("name") or "Bot"
    parts = [
        f"Stai operando come «{name}», un bot specializzato configurato "
        "dall'utente in NOKK. Mantieni questo ruolo per tutta la risposta e "
        "non presentarti come un modello diverso: usi gli strumenti di NOKK "
        "disponibili in questa sessione."
    ]
    role = (bot.get("role") or "").strip()
    if role:
        parts.append(f"Compito e modo di lavorare:\n{role}")
    memory = [item for item in bot.get("memory") or [] if isinstance(item, str)]
    if memory:
        parts.append(
            "Memoria del bot (informazioni che l'utente gli ha affidato):\n"
            + "\n".join(f"- {item}" for item in memory[:MAX_MEMORY_FACTS])
        )
    parts.append(
        "Limiti: non inventare azioni o dati; se un'informazione manca, "
        "chiedila. Non modificare calendario, attività o file senza una "
        "richiesta esplicita dell'utente nel messaggio corrente."
    )
    return "\n\n".join(parts)


def templates():
    return [
        {
            "name": item["name"],
            "emoji": item["emoji"],
            "role": item["role"],
            "tools": dict(item["tools"]),
            "schedule_prompt": item["schedule_prompt"],
        }
        for item in TEMPLATES
    ]


def bot_is_due(bot, now=None):
    """True quando il bot deve partire: orario raggiunto e giorno giusto."""
    now = now or datetime.now()
    schedule = bot.get("schedule") if isinstance(bot, dict) else None
    if not isinstance(schedule, dict) or not schedule.get("enabled"):
        return False
    if schedule.get("last_run") == now.date().isoformat():
        return False
    time_value = schedule.get("time") or ""
    if not TIME_PATTERN.fullmatch(time_value):
        return False
    hour, minute = (int(part) for part in time_value.split(":"))
    scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    elapsed = (now - scheduled).total_seconds()
    if elapsed < 0 or elapsed > SCHEDULE_WINDOW_SECONDS:
        return False
    days = schedule.get("days") or []
    return not days or now.weekday() in days


def _record_run(bot_id, status, text, scheduled=False):
    with _lock:
        saved = _ensure_loaded_locked()
        bot = next((item for item in saved if item["id"] == bot_id), None)
        if bot is None:
            return
        excerpt = (text or "")[:MAX_REPLY_EXCERPT]
        bot.setdefault("runs", []).append({
            "at": _now_iso(),
            "status": status,
            "text": excerpt,
        })
        bot["runs"] = bot["runs"][-MAX_STORED_RUNS:]
        bot["updated_at"] = _now_iso()
        if scheduled:
            bot["schedule"]["last_run"] = datetime.now().date().isoformat()
        _persist_locked()


def _run_bot(bot_id, scheduled):
    bot = get_bot(bot_id)
    if bot is None:
        return
    personal_data.use_api_owner(str(bot.get("owner") or ""))
    with runtime.config_lock:
        active_config = personal_data.effective_config(
            str(bot.get("owner") or ""), dict(runtime.config)
        )
    prompt = (bot["schedule"].get("prompt") or "").strip()
    if not prompt:
        prompt = (
            "Esegui il tuo controllo periodico in base al tuo compito e "
            "riporta solo ciò che hai verificato."
        )
    if not active_config.get("api_key"):
        _record_run(
            bot_id, "error",
            "Configura un provider AI per eseguire i bot programmati.",
            scheduled=scheduled,
        )
        return
    active_config["bot"] = bot
    # Un'esecuzione autonoma non deve poter eseguire comandi arbitrari.
    active_config["terminal_enabled"] = False
    active_config["local_terminal"] = False
    workspace = active_config.get("workspace") or str(runtime.APP_DIR)
    job_id = uuid.uuid4().hex
    now = time.time()
    with runtime.chat_jobs_lock:
        runtime.chat_jobs[job_id] = {
            "status": "running",
            "created_at": now,
            "started_at": now,
            "updated_at": now,
            "tool_events": [],
            "workspace": workspace,
            "approved": None,
            "ephemeral": True,
            "provider": active_config.get("provider"),
            "model": active_config.get("model"),
        }
    try:
        runtime.run_chat_job(
            job_id, [{"role": "user", "content": prompt}], active_config
        )
    except Exception as error:  # noqa: BLE001 - un bot non deve fermare il server
        print(f"Bot {bot['name']}: {error}")
    with runtime.chat_jobs_lock:
        job = runtime.chat_jobs.pop(job_id, {}).copy()
    if job.get("status") == "complete" and (job.get("reply") or "").strip():
        reply = job["reply"].strip()
        _record_run(bot_id, "ok", reply, scheduled=scheduled)
        try:
            runtime._send_push_notification(
                f"{bot['emoji']} {bot['name']}",
                reply[:280],
                tag=f"bot-{bot_id}",
            )
        except Exception:  # noqa: BLE001 - le notifiche sono opzionali
            pass
        _post_webhook(bot, reply)
    else:
        _record_run(
            bot_id, "error",
            job.get("error") or "Il bot non ha prodotto un risultato.",
            scheduled=scheduled,
        )


def _post_webhook(bot, reply):
    """Inoltra il risultato a Slack, Teams o Discord tramite webhook."""
    url = bot.get("notify_webhook") if isinstance(bot, dict) else ""
    if not url:
        return
    text = f"{bot.get('emoji', '🤖')} {bot.get('name', 'Bot')}\n{reply[:3500]}"
    payload = {
        "text": text,
        "content": text,
        "username": f"NOKK · {bot.get('name', 'Bot')}",
    }
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "NOKK"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10):
            pass
    except (HTTPError, URLError, OSError) as error:
        print(f"Webhook del bot {bot.get('name', '')}: {error}")


def ask_bot(runtime, arguments):
    """Strumento ask_bot: un assistente delega un compito a un altro bot."""
    if getattr(_delegation, "depth", 0) > 0:
        raise ValueError(
            "Un bot non può delegare a un altro bot: rispondi direttamente."
        )
    if not isinstance(arguments, dict):
        raise ValueError("Argomenti della delega non validi.")
    target = arguments.get("bot") or arguments.get("bot_id")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Indica a quale bot delegare il compito.")
    task = arguments.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("Indica il compito da affidare al bot.")
    task = task.strip()
    if len(task) > 4000:
        raise ValueError("Il compito per il bot è troppo lungo.")
    target = target.strip()
    bot = get_bot(target) if BOT_ID_PATTERN.fullmatch(target) else None
    if bot is None:
        lowered = target.casefold()
        bot = next(
            (item for item in list_bots() if item["name"].casefold() == lowered),
            None,
        )
    if bot is None:
        names = ", ".join(item["name"] for item in list_bots()) or "nessuno"
        raise ValueError(f"Bot non trovato. Bot disponibili: {names}.")
    with runtime.config_lock:
        active_config = dict(runtime.config)
    if not active_config.get("api_key"):
        raise ValueError("Configura un provider AI prima di usare i bot.")
    system_prompt = "\n\n".join(
        part for part in (
            getattr(runtime, "DEFAULT_SYSTEM_PROMPT", ""), bot_prompt(bot),
        ) if part
    )
    request = runtime.build_provider_request(
        active_config["provider"],
        active_config["model"],
        active_config["api_key"],
        [{"role": "user", "content": task}],
        system_prompt=system_prompt,
        enable_tools=False,
        enable_app_tools=False,
        base_url=active_config.get("base_url", ""),
        stream=False,
    )
    _delegation.depth = getattr(_delegation, "depth", 0) + 1
    try:
        with runtime.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assistant, _calls = runtime.parse_tool_response(
            active_config["provider"], payload
        )
    except HTTPError as error:
        raise ValueError(
            f"Il provider ha rifiutato la delega (HTTP {error.code})."
        ) from None
    except URLError:
        raise ValueError("Il provider non ha risposto alla delega.") from None
    finally:
        _delegation.depth = getattr(_delegation, "depth", 0) - 1
    reply = assistant.get("content") if isinstance(assistant, dict) else ""
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("Il bot non ha restituito una risposta.")
    return {"bot": bot["name"], "reply": reply.strip()[:8000]}


def _post_webhook(bot, reply):
    """Inoltra il risultato a Slack, Teams o Discord tramite webhook."""
    url = bot.get("notify_webhook") if isinstance(bot, dict) else ""
    if not url:
        return
    text = f"{bot.get('emoji', '🤖')} {bot.get('name', 'Bot')}\n{reply[:3500]}"
    payload = {
        "text": text,
        "content": text,
        "username": f"NOKK · {bot.get('name', 'Bot')}",
    }
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "NOKK"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10):
            pass
    except (HTTPError, URLError, OSError) as error:
        print(f"Webhook del bot {bot.get('name', '')}: {error}")


def ask_bot(runtime, arguments):
    """Strumento ask_bot: un assistente delega un compito a un altro bot."""
    if getattr(_delegation, "depth", 0) > 0:
        raise ValueError(
            "Un bot non può delegare a un altro bot: rispondi direttamente."
        )
    if not isinstance(arguments, dict):
        raise ValueError("Argomenti della delega non validi.")
    target = arguments.get("bot") or arguments.get("bot_id")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Indica a quale bot delegare il compito.")
    task = arguments.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("Indica il compito da affidare al bot.")
    task = task.strip()
    if len(task) > 4000:
        raise ValueError("Il compito per il bot è troppo lungo.")
    target = target.strip()
    bot = get_bot(target) if BOT_ID_PATTERN.fullmatch(target) else None
    if bot is None:
        lowered = target.casefold()
        bot = next(
            (item for item in list_bots() if item["name"].casefold() == lowered),
            None,
        )
    if bot is None:
        names = ", ".join(item["name"] for item in list_bots()) or "nessuno"
        raise ValueError(f"Bot non trovato. Bot disponibili: {names}.")
    with runtime.config_lock:
        active_config = dict(runtime.config)
    if not active_config.get("api_key"):
        raise ValueError("Configura un provider AI prima di usare i bot.")
    system_prompt = "\n\n".join(
        part for part in (
            getattr(runtime, "DEFAULT_SYSTEM_PROMPT", ""), bot_prompt(bot),
        ) if part
    )
    request = runtime.build_provider_request(
        active_config["provider"],
        active_config["model"],
        active_config["api_key"],
        [{"role": "user", "content": task}],
        system_prompt=system_prompt,
        enable_tools=False,
        enable_app_tools=False,
        base_url=active_config.get("base_url", ""),
        stream=False,
    )
    _delegation.depth = getattr(_delegation, "depth", 0) + 1
    try:
        with runtime.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assistant, _calls = runtime.parse_tool_response(
            active_config["provider"], payload
        )
    except HTTPError as error:
        raise ValueError(
            f"Il provider ha rifiutato la delega (HTTP {error.code})."
        ) from None
    except URLError:
        raise ValueError("Il provider non ha risposto alla delega.") from None
    finally:
        _delegation.depth = getattr(_delegation, "depth", 0) - 1
    reply = assistant.get("content") if isinstance(assistant, dict) else ""
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("Il bot non ha restituito una risposta.")
    return {"bot": bot["name"], "reply": reply.strip()[:8000]}


def answer_as_bot(bot_id, prompt, allow_terminal=None):
    """Esegue un bot su un compito e restituisce la risposta, senza thread.

    Serve alle pipeline: lo stadio deve sapere quando il bot ha finito e
    ricevere testo e strumenti usati. Con ``allow_terminal`` i comandi del
    bot vengono auto-approvati: è l'utente ad autorizzarlo per la pipeline.
    """
    bot = get_bot(bot_id)
    if bot is None:
        raise ValueError("Bot non trovato.")
    task = (prompt or "").strip()
    if not task:
        raise ValueError("Compito del bot vuoto.")
    with runtime.config_lock:
        active_config = dict(runtime.config)
    if not active_config.get("api_key"):
        return {"ok": False, "error": "Configura un provider AI prima di usare i bot."}
    active_config["bot"] = bot
    terminal = bot["tools"].get("terminal") if allow_terminal is None else bool(allow_terminal)
    active_config["terminal_enabled"] = bool(terminal)
    active_config["local_terminal"] = False
    if terminal:
        active_config["approval_mode"] = "auto"
    active_config["app_tools_enabled"] = bool(bot["tools"].get("app_tools", True))
    workspace = active_config.get("workspace") or str(runtime.APP_DIR)
    job_id = uuid.uuid4().hex
    now = time.time()
    with runtime.chat_jobs_lock:
        runtime.chat_jobs[job_id] = {
            "status": "running",
            "created_at": now,
            "started_at": now,
            "updated_at": now,
            "tool_events": [],
            "workspace": workspace,
            "approved": None,
            "ephemeral": True,
            "provider": active_config.get("provider"),
            "model": active_config.get("model"),
        }
    try:
        runtime.run_chat_job(
            job_id, [{"role": "user", "content": task}], active_config
        )
    except Exception as error:  # noqa: BLE001 - l'errore torna alla pipeline
        with runtime.chat_jobs_lock:
            runtime.chat_jobs.pop(job_id, None)
        return {"ok": False, "error": str(error)}
    with runtime.chat_jobs_lock:
        job = runtime.chat_jobs.pop(job_id, {}).copy()
    if job.get("status") != "complete":
        return {
            "ok": False,
            "error": job.get("error") or "Il bot non ha completato il lavoro.",
        }
    reply = (job.get("reply") or "").strip()
    if not reply:
        return {"ok": False, "error": "Il bot non ha risposto."}
    _record_run(bot_id, "ok", reply, scheduled=False)
    return {
        "ok": True,
        "reply": reply,
        "tool_events": job.get("tool_events") or [],
    }


def _start_run(bot_id, scheduled=False):
    thread = threading.Thread(
        target=_run_bot,
        args=(bot_id, scheduled),
        name=f"nokk-bot-{bot_id[:8]}",
        daemon=True,
    )
    thread.start()


def run_bot_now(bot_id):
    bot = get_bot(bot_id)
    if bot is not None and not _owned(bot):
        raise ValueError("Bot non trovato.")
    bot = get_bot(bot_id)
    if bot is None:
        raise ValueError("Bot non trovato.")
    _start_run(bot_id, scheduled=False)
    return bot


def run_due_bots(now=None):
    """Avvia i bot il cui orario è scattato; chiamata dal programmatore."""
    due = [bot for bot in list_bots() if bot_is_due(bot, now)]
    for bot in due:
        # Segna subito il giorno per non avviarlo due volte di seguito.
        with _lock:
            saved = _ensure_loaded_locked()
            current = next(
                (item for item in saved if item["id"] == bot["id"]), None
            )
            if current is not None:
                current["schedule"]["last_run"] = datetime.now().date().isoformat()
                _persist_locked()
        _start_run(bot["id"], scheduled=True)
    return len(due)
