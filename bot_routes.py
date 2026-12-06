"""Rotte dei bot NOKK, condivise dai due rami web."""

import bot_pipelines
from bots import (
    delete_bot, list_bots, run_bot_now, save_bot, templates,
)


def bots_payload():
    return {"bots": list_bots(), "templates": templates()}


def handle_bots(handler, data):
    """Esegue un'azione sui bot e restituisce sempre l'elenco aggiornato."""
    action = data.get("action") or "save"
    if action == "save":
        saved = save_bot(data.get("bot"))
    elif action == "delete":
        saved = delete_bot(data.get("id"))
    elif action == "run":
        run_bot_now(data.get("id"))
        saved = list_bots()
    else:
        raise ValueError("Azione bot non supportata.")
    handler._send_json(200, {
        "ok": True,
        "bots": saved,
        "templates": templates(),
    })


def handle_bot_pipelines(handler, data):
    """Crea, avanza o elimina una pipeline tra bot."""
    action = data.get("action") or "create"
    if action == "create":
        bot_pipelines.create_pipeline(data)
    elif action == "choose":
        bot_pipelines.advance_pipeline(data.get("id"), data.get("choice"))
    elif action == "delete":
        bot_pipelines.delete_pipeline(data.get("id"))
    else:
        raise ValueError("Azione pipeline non supportata.")
    handler._send_json(200, {"ok": True, **bot_pipelines.payload()})
