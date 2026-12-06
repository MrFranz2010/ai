"""Rotte dei bot NOKK, condivise dai due rami web."""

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
