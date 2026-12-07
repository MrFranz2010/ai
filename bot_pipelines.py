"""Pipeline tra bot: idee, sviluppo, revisione e report finale.

Una pipeline mette in fila tre bot già configurati:

1. il bot delle idee legge il repository e propone alcune possibilità;
2. l'utente sceglie quale sviluppare;
3. il bot sviluppatore lavora sulla scelta;
4. il bot revisore controlla il lavoro e scrive il report finale.

Lo stato vive sul server (``bot_pipelines.json``, la stessa astrazione di
``bots.json``) e resta consultabile dal pannello Bot e da Telegram.
"""

import json
import re

import personal_data
import threading
import uuid
from datetime import datetime

import bots

runtime = None

MAX_PIPELINES = 20
MAX_TOPIC_LENGTH = 400
MAX_CHOICE_LENGTH = 2000
MAX_STAGE_TEXT = 12000
MAX_REPORT_LENGTH = 16000
MAX_TELEGRAM_CHUNK = 3500
ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
NUMBERED_LINE = re.compile(r"^\s*(\d{1,2})[.)]\s+(.+)$")

STAGE_ORDER = ("ideas", "build", "review")
STAGE_LABELS = {
    "ideas": "Idee",
    "build": "Sviluppo",
    "review": "Revisione",
}
DONE_STATUS = {
    "ideas": "choosing",
    "build": "review_running",
    "review": "done",
}

_lock = threading.RLock()
_pipelines = None


def _now_iso():
    return datetime.now().replace(microsecond=0).isoformat()


def _path():
    return runtime.CONFIG_FILE.with_name("bot_pipelines.json")


def _read_file():
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, UnicodeDecodeError):
        return []
    items = raw.get("pipelines") if isinstance(raw, dict) else raw
    return items if isinstance(items, list) else []


def _persist_locked():
    runtime.save_json_file(_path(), {"version": 1, "pipelines": list(_pipelines)})


def reset_cache():
    global _pipelines
    with _lock:
        _pipelines = None


def _ensure_loaded_locked():
    global _pipelines
    if _pipelines is not None:
        return _pipelines
    loaded = []
    for item in _read_file():
        if not isinstance(item, dict):
            continue
        pipeline_id = item.get("id")
        if not isinstance(pipeline_id, str) or not ID_PATTERN.fullmatch(pipeline_id):
            continue
        loaded.append(_normalise(item))
    _pipelines = loaded[-MAX_PIPELINES:]
    return _pipelines


def _normalise(item):
    stages = item.get("stages") if isinstance(item.get("stages"), dict) else {}
    clean = {}
    for stage in STAGE_ORDER:
        value = stages.get(stage)
        clean[stage] = value[:MAX_STAGE_TEXT] if isinstance(value, str) else ""
    return {
        "id": item.get("id"),
        "owner": str(item.get("owner") or "")[:64],
        "topic": str(item.get("topic") or "")[:MAX_TOPIC_LENGTH],
        "bots": {
            "idea": str((item.get("bots") or {}).get("idea") or ""),
            "build": str((item.get("bots") or {}).get("build") or ""),
            "review": str((item.get("bots") or {}).get("review") or ""),
        },
        "names": {
            "idea": str((item.get("names") or {}).get("idea") or "Bot idee"),
            "build": str((item.get("names") or {}).get("build") or "Bot sviluppo"),
            "review": str((item.get("names") or {}).get("review") or "Bot revisione"),
        },
        "allow_terminal": bool(item.get("allow_terminal")),
        "status": str(item.get("status") or "ideas_running"),
        "choice": str(item.get("choice") or "")[:MAX_CHOICE_LENGTH],
        "stages": clean,
        "report": str(item.get("report") or "")[:MAX_REPORT_LENGTH],
        "error": str(item.get("error") or ""),
        "created_at": item.get("created_at") or _now_iso(),
        "updated_at": item.get("updated_at") or _now_iso(),
    }


def _visible(pipeline):
    """Un utente vede le proprie pipeline e quelle condivise del server."""
    user = personal_data.current_user()
    if not user:
        return True
    return (pipeline.get("owner") or "") in ("", user)


def list_pipelines():
    with _lock:
        return [
            dict(item)
            for item in _ensure_loaded_locked()
            if _visible(item)
        ]


def get_pipeline(pipeline_id):
    if not isinstance(pipeline_id, str) or not ID_PATTERN.fullmatch(pipeline_id):
        return None
    with _lock:
        for pipeline in _ensure_loaded_locked():
            if pipeline["id"] == pipeline_id:
                return dict(pipeline)
    return None


def _update(pipeline_id, **fields):
    with _lock:
        for pipeline in _ensure_loaded_locked():
            if pipeline["id"] == pipeline_id:
                pipeline.update(fields)
                pipeline["updated_at"] = _now_iso()
                _persist_locked()
                return dict(pipeline)
    return None


def _bot_or_error(bot_id, label):
    bot = bots.get_bot(bot_id)
    if bot is None:
        raise ValueError(f"{label}: scegli un bot esistente.")
    return bot


def create_pipeline(data):
    """Valida i tre bot scelti e avvia lo stadio delle idee."""
    if not isinstance(data, dict):
        raise ValueError("Dati della pipeline non validi.")
    topic = " ".join(str(data.get("topic") or "").split())
    if not topic:
        raise ValueError("Scrivi su cosa deve lavorare la pipeline.")
    if len(topic) > MAX_TOPIC_LENGTH:
        raise ValueError("L'argomento della pipeline è troppo lungo.")
    user = personal_data.current_user()
    idea = _bot_or_error(data.get("idea_bot"), "Bot delle idee")
    if user and (idea.get("owner") or "") not in ("", user):
        raise ValueError("Bot delle idee: scegli un bot esistente.")
    build = _bot_or_error(data.get("build_bot"), "Bot dello sviluppo")
    review = _bot_or_error(data.get("review_bot"), "Bot della revisione")
    if len({idea["id"], build["id"], review["id"]}) != 3:
        raise ValueError("Servono tre bot diversi: idee, sviluppo e revisione.")
    if data.get("allow_terminal") not in (True, False, None):
        raise ValueError("Permesso dei comandi non valido.")
    with _lock:
        saved = _ensure_loaded_locked()
        if len(saved) >= MAX_PIPELINES:
            raise ValueError(f"Hai raggiunto il limite di {MAX_PIPELINES} pipeline.")
        pipeline = {
            "id": uuid.uuid4().hex,
            "topic": topic,
            "bots": {
                "idea": idea["id"],
                "build": build["id"],
                "review": review["id"],
            },
            "names": {
                "idea": idea["name"],
                "build": build["name"],
                "review": review["name"],
            },
            "allow_terminal": bool(data.get("allow_terminal")),
            "status": "ideas_running",
            "choice": "",
            "stages": {"ideas": "", "build": "", "review": ""},
            "report": "",
            "error": "",
            "owner": personal_data.current_user()[:64],
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        saved.append(pipeline)
        _persist_locked()
    _start_stage(pipeline["id"], "ideas")
    return pipeline


def advance_pipeline(pipeline_id, choice):
    """Registra la scelta dell'utente e avvia lo sviluppo."""
    pipeline = get_pipeline(pipeline_id)
    if pipeline is None:
        raise ValueError("Pipeline non trovata.")
    if pipeline["status"] != "choosing":
        raise ValueError("La pipeline non è in attesa di una scelta.")
    selected = _resolve_choice(pipeline, choice)
    _update(pipeline_id, choice=selected, status="build_running")
    _start_stage(pipeline_id, "build")
    return get_pipeline(pipeline_id)


def _resolve_choice(pipeline, choice):
    text = str(choice or "").strip()
    if not text:
        raise ValueError("Indica quale idea sviluppare.")
    if len(text) > MAX_CHOICE_LENGTH:
        raise ValueError("La scelta è troppo lunga.")
    if text.isdigit():
        wanted = int(text)
        for line in (pipeline["stages"].get("ideas") or "").splitlines():
            match = NUMBERED_LINE.match(line)
            if match and int(match.group(1)) == wanted:
                return match.group(2).strip()
        raise ValueError(f"Non c'è un'idea numero {wanted}.")
    return text


def delete_pipeline(pipeline_id):
    if not isinstance(pipeline_id, str) or not ID_PATTERN.fullmatch(pipeline_id):
        raise ValueError("Identificativo della pipeline non valido.")
    with _lock:
        saved = _ensure_loaded_locked()
        target = next((item for item in saved if item["id"] == pipeline_id), None)
        if target is not None and not _visible(target):
            raise ValueError("Pipeline non trovata.")
        remaining = [item for item in saved if item["id"] != pipeline_id]
        if len(remaining) == len(saved):
            raise ValueError("Pipeline non trovata.")
        saved[:] = remaining
        _persist_locked()
    return list_pipelines()


def _stage_prompt(pipeline, stage):
    """Istruzioni per il bot di ogni stadio."""
    topic = pipeline["topic"]
    names = pipeline["names"]
    ideas = pipeline["stages"].get("ideas") or ""
    build = pipeline["stages"].get("build") or ""
    choice = pipeline["choice"]
    context = (
        "Lavori dentro NOKK, un assistente personale con chat, bot, planner e "
        "strumenti sul repository. Se ti servono dettagli usa gli strumenti "
        "NOKK disponibili (elenco e lettura dei file del repository)."
    )
    if stage == "ideas":
        return (
            f"{context}\n\n"
            f"Argomento scelto dall'utente: «{topic}».\n"
            "Studia cosa esiste già nel progetto prima di proporre: leggi i "
            "file utili con gli strumenti del repository. Poi proponi da 3 a 6 "
            "idee concrete e realizzabili in questo progetto, numerate, ognuna "
            "con: cosa aggiungere, perché serve, file o moduli coinvolti e "
            "difficoltà stimata (bassa/media/alta). Non modificare file e non "
            "proporre idee generiche già presenti."
        )
    if stage == "build":
        return (
            f"{context}\n\n"
            f"Argomento della pipeline: «{topic}».\n"
            f"Le idee proposte erano:\n{ideas[:6000]}\n\n"
            f"L'utente ha scelto: «{choice}».\n"
            "Sviluppa davvero questa scelta nel progetto: leggi il codice, "
            "applica modifiche piccole e coerenti con lo stile del repository, "
            "aggiorna i test quando serve e verifica con i comandi disponibili. "
            "Non eseguire commit e non fare push: li valuterà la revisione. "
            "Chiudi con: file toccati, comandi eseguiti, esito dei test e "
            "l'eventuale messaggio di commit proposto."
        )
    return (
        f"{context}\n\n"
        f"Argomento della pipeline: «{topic}».\n"
        f"Idea scelta dall'utente: «{choice}».\n"
        f"Lavoro dello sviluppatore:\n{build[:8000]}\n\n"
        "Fai la revisione: controlla le modifiche reali (git status/diff e "
        "lettura dei file), esegui i test o i controlli disponibili, cerca "
        "errori, regressioni e parti mancanti. Poi scrivi un report finale in "
        "italiano con: cosa è stato aggiunto, come funziona, file toccati, "
        "test eseguiti e risultato, rischi residui, e una riga finale "
        "«Commit: sì/no» con il motivo e il messaggio di commit consigliato. "
        "Se qualcosa non funziona, dillo chiaramente invece di approvarlo."
    )


def _start_stage(pipeline_id, stage):
    thread = threading.Thread(
        target=_run_stage,
        args=(pipeline_id, stage),
        name=f"nokk-pipeline-{pipeline_id[:8]}-{stage}",
        daemon=True,
    )
    thread.start()


def _run_stage(pipeline_id, stage):
    pipeline = get_pipeline(pipeline_id)
    if pipeline is None:
        return
    key = {"ideas": "idea", "build": "build", "review": "review"}[stage]
    bot_id = pipeline["bots"][key]
    allow_terminal = pipeline["allow_terminal"] and stage in ("build", "review")
    try:
        result = bots.answer_as_bot(
            bot_id,
            _stage_prompt(pipeline, stage),
            allow_terminal=allow_terminal,
        )
    except Exception as error:  # noqa: BLE001 - la pipeline non deve fermare il server
        _fail(pipeline_id, stage, str(error))
        return
    if not result.get("ok"):
        _fail(pipeline_id, stage, result.get("error") or "Il bot non ha risposto.")
        return
    reply = result.get("reply") or ""
    stages = dict(pipeline["stages"])
    stages[stage] = reply[:MAX_STAGE_TEXT]
    status = DONE_STATUS[stage]
    fields = {"stages": stages, "status": status, "error": ""}
    if stage == "review":
        fields["report"] = _compose_report({**pipeline, "stages": stages})
        fields["report"] = fields["report"][:MAX_REPORT_LENGTH]
    updated = _update(pipeline_id, **fields)
    if updated is None:
        return
    if stage == "ideas":
        _notify(
            f"💡 Idee pronte per «{pipeline['topic']}»\n\n"
            f"{reply}\n\nRispondi con /pipeline scegli <numero> oppure scegli "
            "dal pannello Bot."
        )
    elif stage == "build":
        _notify(
            f"🛠️ Sviluppo completato per «{pipeline['topic']}». "
            f"{pipeline['names']['review']} sta controllando il lavoro."
        )
        _start_stage(pipeline_id, "review")
    else:
        _notify(fields["report"])


def _fail(pipeline_id, stage, message):
    pipeline = _update(
        pipeline_id,
        status="error",
        error=f"{STAGE_LABELS[stage]}: {message}"[:1000],
    )
    if pipeline is not None:
        _notify(
            f"⚠️ Pipeline «{pipeline['topic']}» interrotta durante "
            f"{STAGE_LABELS[stage].lower()}: {message[:500]}"
        )


def _compose_report(pipeline):
    stages = pipeline["stages"]
    lines = [
        f"📋 Report finale · {pipeline['topic']}",
        "",
        f"Bot coinvolti: {pipeline['names']['idea']} → "
        f"{pipeline['names']['build']} → {pipeline['names']['review']}",
        f"Idea scelta: {pipeline['choice'] or '—'}",
        "",
        "Sviluppo",
        stages.get("build") or "Nessun dettaglio.",
        "",
        "Revisione",
        stages.get("review") or "Nessuna revisione.",
    ]
    return "\n".join(lines)


def _notify(text):
    """Manda un aggiornamento alle chat Telegram collegate e al telefono."""
    if not text:
        return
    chunks = [text[index:index + MAX_TELEGRAM_CHUNK]
              for index in range(0, len(text), MAX_TELEGRAM_CHUNK)]
    try:
        with runtime.telegram_lock:
            config = runtime.telegram_config.copy()
        token = config.get("token")
        chats = list(config.get("authorized_chats") or [])
        if token:
            for chat_id in chats:
                for chunk in chunks:
                    try:
                        runtime._send_telegram_message(token, chat_id, chunk)
                    except Exception:  # noqa: BLE001 - Telegram è opzionale
                        pass
    except Exception:  # noqa: BLE001 - niente Telegram configurato
        pass
    try:
        runtime._send_push_notification(
            "NOKK · pipeline", text[:280], tag="nokk-pipeline"
        )
    except Exception:  # noqa: BLE001 - le notifiche sono opzionali
        pass


def payload():
    return {
        "pipelines": list_pipelines(),
        "stage_labels": dict(STAGE_LABELS),
    }


# --- Telegram ---------------------------------------------------------------

IDEA_KEYWORDS = ("idea", "idee", "brainstorm", "ricerca", "ricercatore")
BUILD_KEYWORDS = ("svilupp", "dev", "code", "ingegner", "programm")
REVIEW_KEYWORDS = ("revision", "review", "test", "qualità", "qa", "verific")


def _matches(bot, keywords):
    haystack = f"{bot.get('name', '')} {bot.get('role', '')}".casefold()
    return any(word in haystack for word in keywords)


def default_bots():
    """Sceglie tre bot adatti, per il comando Telegram senza parametri."""
    available = bots.list_bots()
    if len(available) < 3:
        raise ValueError(
            "Servono almeno tre bot: uno per le idee, uno per lo sviluppo e "
            "uno per la revisione. Creali dal pannello Bot."
        )
    picked = []
    chosen_ids = set()
    for keywords in (IDEA_KEYWORDS, BUILD_KEYWORDS, REVIEW_KEYWORDS):
        found = next(
            (
                bot for bot in available
                if bot["id"] not in chosen_ids and _matches(bot, keywords)
            ),
            None,
        )
        if found is None:
            found = next((bot for bot in available if bot["id"] not in chosen_ids), None)
        picked.append(found)
        chosen_ids.add(found["id"])
    return picked


def _create_from_telegram(topic):
    idea, build, review = default_bots()
    pipeline = create_pipeline({
        "topic": topic,
        "idea_bot": idea["id"],
        "build_bot": build["id"],
        "review_bot": review["id"],
        "allow_terminal": False,
    })
    return (
        f"🧩 Pipeline avviata su «{pipeline['topic']}».\n"
        f"Idee: {pipeline['names']['idea']} · Sviluppo: "
        f"{pipeline['names']['build']} · Revisione: {pipeline['names']['review']}\n"
        "Ti mando le idee appena sono pronte."
    )


def _telegram_choose(number):
    pipeline = next(
        (item for item in list_pipelines() if item["status"] == "choosing"),
        None,
    )
    if pipeline is None:
        return "Nessuna pipeline è in attesa di una scelta."
    advance_pipeline(pipeline["id"], str(number))
    return (
        f"✅ Scelta registrata per «{pipeline['topic']}»: "
        f"{pipeline['choice'] or number}. Avvio lo sviluppo."
    )


def telegram_reply(text):
    """Risponde ai comandi /pipeline e /scegli, o None se non lo sono."""
    if not isinstance(text, str):
        return None
    parts = text.strip().split(maxsplit=2)
    if not parts:
        return None
    command = parts[0].split("@", 1)[0].casefold()
    if command == "/scegli":
        if len(parts) < 2 or not parts[1].isdigit():
            return "Scrivi /scegli <numero> con il numero dell'idea."
        return _telegram_choose(parts[1])
    if command != "/pipeline":
        return None
    if len(parts) == 1:
        return _telegram_status()
    action = parts[1].casefold()
    if action == "nuovo" or action == "nuova":
        topic = (parts[2] if len(parts) > 2 else "").strip()
        if not topic:
            return "Scrivi /pipeline nuovo <argomento>."
        try:
            return _create_from_telegram(topic)
        except ValueError as error:
            return f"⚠️ {error}"
    if action == "scegli":
        number = (parts[2] if len(parts) > 2 else "").strip()
        if not number.isdigit():
            return "Scrivi /pipeline scegli <numero>."
        return _telegram_choose(number)
    if action in {"report", "lista", "stato"}:
        return _telegram_status(only_report=action == "report")
    return (
        "Comandi pipeline:\n"
        "/pipeline nuovo <argomento>\n"
        "/pipeline scegli <numero>\n"
        "/pipeline report\n"
        "/pipeline"
    )


def _telegram_status(only_report=False):
    pipelines = list_pipelines()
    if not pipelines:
        return "Nessuna pipeline. Scrivi /pipeline nuovo <argomento>."
    latest = pipelines[-1]
    if only_report:
        return latest["report"] or "La pipeline non ha ancora un report."
    lines = [f"🧩 Pipeline · {len(pipelines)} salvate", ""]
    for pipeline in pipelines[-3:]:
        lines.append(
            f"• {pipeline['topic']} — {pipeline['status']}"
            + (f" — idea: {pipeline['choice'][:60]}" if pipeline["choice"] else "")
        )
    if latest["status"] == "choosing":
        lines.append("")
        lines.append("Rispondi con /pipeline scegli <numero>.")
    return "\n".join(lines)
