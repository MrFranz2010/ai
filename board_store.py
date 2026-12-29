"""Archivio locale per il gestore di task a bacheche (stile Trello).

Salva bacheche, liste, card, membri, checklist, commenti e attività su un unico
file JSON (``boards.json``) accanto alla configurazione del server, con le stesse
convenzioni degli altri dati locali. Scritture atomiche tramite
``runtime.save_json_file``.
"""

import hashlib
import os
import secrets
import time
import uuid

runtime = None

_boards = []


def _now():
    return int(time.time())


def _clean_text(value, max_len=200, required=True, field="Valore"):
    if value is None:
        value = ""
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} obbligatorio.")
    if len(value) > max_len:
        raise ValueError(f"{field} troppo lungo (max {max_len}).")
    return value


def _hash_token(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _member_view(member):
    return {
        "id": member["id"],
        "name": member["name"],
        "role": member["role"],
        "joined_at": member["joined_at"],
    }


def _board_summary(board):
    return {
        "id": board["id"],
        "name": board["name"],
        "creator": board["creator"],
        "created_at": board["created_at"],
        "members": [_member_view(m) for m in board["members"]],
        "invite_code": board.get("invite_code"),
    }


def _normalize_checklist_item(item, item_id=None):
    if not isinstance(item, dict):
        raise ValueError("Voce checklist non valida.")
    if item_id is None:
        item_id = item.get("id")
    if item_id is None:
        item_id = uuid.uuid4().hex
    item_id = str(item_id).strip()
    if not item_id:
        raise ValueError("Identificativo voce non valido.")
    text = _clean_text(item.get("text", item.get("title")), max_len=200, field="Testo voce")
    done = item.get("done", False)
    if not isinstance(done, bool):
        raise ValueError("Stato voce non valido.")
    position = item.get("position", 0)
    try:
        position = int(position)
    except (TypeError, ValueError):
        position = 0
    return {"id": item_id, "text": text, "done": done, "position": position}


def _normalize_comment(item, comment_id=None, author=None):
    if not isinstance(item, dict):
        raise ValueError("Commento non valido.")
    if comment_id is None:
        comment_id = item.get("id")
    if comment_id is None:
        comment_id = uuid.uuid4().hex
    comment_id = str(comment_id).strip()
    if not comment_id:
        raise ValueError("Identificativo commento non valido.")
    text = _clean_text(item.get("text", item.get("content")), max_len=2000, field="Testo commento")
    author_name = author if author is not None else item.get("author")
    author_name = _clean_text(author_name, max_len=40, field="Autore")
    created_at = item.get("created_at")
    if created_at is None:
        created_at = _now()
    try:
        created_at = int(created_at)
    except (TypeError, ValueError):
        created_at = _now()
    return {"id": comment_id, "author": author_name, "text": text, "created_at": created_at}


def _normalize_attachment(item):
    if not isinstance(item, dict):
        raise ValueError("Allegato non valido.")
    att_id = item.get("id") or uuid.uuid4().hex
    att_id = str(att_id).strip()
    name = _clean_text(item.get("name", item.get("title", "allegato")), max_len=120, field="Nome allegato")
    url = item.get("url")
    if url is not None and not isinstance(url, str):
        url = str(url)
    if isinstance(url, str):
        url = url.strip() or None
    return {"id": att_id, "name": name, "url": url}


def _normalize_card(item, card_id=None):
    if not isinstance(item, dict):
        raise ValueError("Card non valida.")
    if card_id is None:
        card_id = item.get("id")
    if card_id is None:
        card_id = uuid.uuid4().hex
    card_id = str(card_id).strip()
    if not card_id:
        raise ValueError("Identificativo card non valido.")
    title = _clean_text(item.get("title"), max_len=200, field="Titolo card")
    description = item.get("description")
    if description is None:
        description = ""
    if not isinstance(description, str):
        description = str(description)
    description = description.strip()
    if len(description) > 5000:
        raise ValueError("Descrizione card troppo lunga.")
    list_id = item.get("list_id") or item.get("list")
    if list_id is not None:
        list_id = str(list_id).strip() or None
    position = item.get("position", 0)
    try:
        position = int(position)
    except (TypeError, ValueError):
        position = 0
    label = item.get("label") or item.get("tag")
    if label is not None:
        if not isinstance(label, str):
            label = str(label)
        label = label.strip() or None
    color = item.get("color")
    if color is not None:
        if not isinstance(color, str):
            color = str(color)
        color = color.strip() or None
    due = item.get("due") or item.get("due_date")
    if due is not None:
        if not isinstance(due, str):
            due = str(due)
        due = due.strip() or None
    assignee = item.get("assignee")
    if assignee is not None:
        if not isinstance(assignee, str):
            assignee = str(assignee)
        assignee = assignee.strip() or None
    done = item.get("done", False)
    if not isinstance(done, bool):
        try:
            done = bool(done)
        except Exception:
            done = False
    checklist_raw = item.get("checklist", [])
    if not isinstance(checklist_raw, list):
        raise ValueError("Checklist non valida.")
    checklist = []
    seen_ci = set()
    for ci in checklist_raw:
        norm = _normalize_checklist_item(ci)
        if norm["id"] in seen_ci:
            continue
        seen_ci.add(norm["id"])
        checklist.append(norm)
    comments_raw = item.get("comments", [])
    if not isinstance(comments_raw, list):
        raise ValueError("Commenti non validi.")
    comments = []
    seen_cm = set()
    for cm in comments_raw:
        norm = _normalize_comment(cm)
        if norm["id"] in seen_cm:
            continue
        seen_cm.add(norm["id"])
        comments.append(norm)
    attachments_raw = item.get("attachments", [])
    if not isinstance(attachments_raw, list):
        raise ValueError("Allegati non validi.")
    attachments = []
    seen_at = set()
    for at in attachments_raw:
        norm = _normalize_attachment(at)
        if norm["id"] in seen_at:
            continue
        seen_at.add(norm["id"])
        attachments.append(norm)
    created_at = item.get("created_at")
    if created_at is None:
        created_at = _now()
    try:
        created_at = int(created_at)
    except (TypeError, ValueError):
        created_at = _now()
    updated_at = item.get("updated_at")
    if updated_at is None:
        updated_at = created_at
    try:
        updated_at = int(updated_at)
    except (TypeError, ValueError):
        updated_at = created_at
    return {
        "id": card_id,
        "list_id": list_id,
        "title": title,
        "description": description,
        "position": position,
        "label": label,
        "color": color,
        "due": due,
        "assignee": assignee,
        "done": done,
        "checklist": checklist,
        "comments": comments,
        "attachments": attachments,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _normalize_list(item, list_id=None):
    if not isinstance(item, dict):
        raise ValueError("Lista non valida.")
    if list_id is None:
        list_id = item.get("id")
    if list_id is None:
        list_id = uuid.uuid4().hex
    list_id = str(list_id).strip()
    if not list_id:
        raise ValueError("Identificativo lista non valido.")
    name = _clean_text(item.get("name", item.get("title")), max_len=80, field="Nome lista")
    board_id = item.get("board_id") or item.get("board")
    if board_id is not None:
        board_id = str(board_id).strip() or None
    position = item.get("position", 0)
    try:
        position = int(position)
    except (TypeError, ValueError):
        position = 0
    created_at = item.get("created_at")
    if created_at is None:
        created_at = _now()
    try:
        created_at = int(created_at)
    except (TypeError, ValueError):
        created_at = _now()
    return {
        "id": list_id,
        "board_id": board_id,
        "name": name,
        "position": position,
        "created_at": created_at,
    }


def _normalize_member(item, member_id=None):
    if not isinstance(item, dict):
        raise ValueError("Membro non valido.")
    if member_id is None:
        member_id = item.get("id")
    if member_id is None:
        member_id = uuid.uuid4().hex
    member_id = str(member_id).strip()
    if not member_id:
        raise ValueError("Identificativo membro non valido.")
    name = _clean_text(item.get("name", item.get("username")), max_len=40, field="Nome membro")
    role = item.get("role", "member")
    if role not in ("admin", "member"):
        raise ValueError("Ruolo non valido.")
    token = item.get("token")
    token_hash = item.get("token_hash")
    if token_hash is None and token is not None:
        token_hash = _hash_token(str(token))
    if token_hash is None:
        token_hash = ""
    joined_at = item.get("joined_at")
    if joined_at is None:
        joined_at = _now()
    try:
        joined_at = int(joined_at)
    except (TypeError, ValueError):
        joined_at = _now()
    return {
        "id": member_id,
        "name": name,
        "role": role,
        "token_hash": token_hash,
        "joined_at": joined_at,
    }


def _normalize_board(item, board_id=None):
    if not isinstance(item, dict):
        raise ValueError("Bacheca non valida.")
    if board_id is None:
        board_id = item.get("id")
    if board_id is None:
        board_id = uuid.uuid4().hex
    board_id = str(board_id).strip()
    if not board_id:
        raise ValueError("Identificativo bacheca non valido.")
    name = _clean_text(item.get("name", item.get("title")), max_len=80, field="Nome bacheca")
    creator = _clean_text(item.get("creator", item.get("owner")), max_len=40, field="Creatore")
    invite_code = item.get("invite_code")
    if not isinstance(invite_code, str) or not invite_code.strip():
        invite_code = secrets.token_urlsafe(12)
    invite_code = invite_code.strip()
    members_raw = item.get("members", [])
    if not isinstance(members_raw, list):
        raise ValueError("Membri non validi.")
    members = []
    seen_m = set()
    for m in members_raw:
        norm = _normalize_member(m)
        if norm["id"] in seen_m:
            continue
        seen_m.add(norm["id"])
        members.append(norm)
    # Ensure creator is a member admin.
    if not any(m["name"].lower() == creator.lower() for m in members):
        token = secrets.token_urlsafe(24)
        members.append({
            "id": uuid.uuid4().hex,
            "name": creator,
            "role": "admin",
            "token_hash": _hash_token(token),
            "joined_at": _now(),
        })
    # at least one admin
    if not any(m["role"] == "admin" for m in members):
        members[0]["role"] = "admin"
    lists_raw = item.get("lists", [])
    if not isinstance(lists_raw, list):
        raise ValueError("Liste non valide.")
    lists = []
    seen_l = set()
    for ls in lists_raw:
        norm = _normalize_list(ls)
        norm["board_id"] = board_id
        if norm["id"] in seen_l:
            continue
        seen_l.add(norm["id"])
        lists.append(norm)
    cards_raw = item.get("cards", [])
    if not isinstance(cards_raw, list):
        raise ValueError("Card non valide.")
    cards = []
    seen_c = set()
    for cd in cards_raw:
        norm = _normalize_card(cd)
        norm["board_id"] = board_id
        if not norm["list_id"] or not any(l["id"] == norm["list_id"] for l in lists):
            # keep card but list_id may be None; skip if list missing? keep
            pass
        if norm["id"] in seen_c:
            continue
        seen_c.add(norm["id"])
        cards.append(norm)
    activity_raw = item.get("activity", [])
    if not isinstance(activity_raw, list):
        activity_raw = []
    activity = []
    for act in activity_raw[-200:]:
        if not isinstance(act, dict):
            continue
        activity.append({
            "id": str(act.get("id") or uuid.uuid4().hex),
            "board_id": board_id,
            "card_id": act.get("card_id"),
            "actor": str(act.get("actor") or ""),
            "action": str(act.get("action") or ""),
            "detail": str(act.get("detail") or ""),
            "created_at": int(act.get("created_at") or _now()),
        })
    created_at = item.get("created_at")
    if created_at is None:
        created_at = _now()
    try:
        created_at = int(created_at)
    except (TypeError, ValueError):
        created_at = _now()
    updated_at = item.get("updated_at")
    if updated_at is None:
        updated_at = created_at
    try:
        updated_at = int(updated_at)
    except (TypeError, ValueError):
        updated_at = created_at
    return {
        "id": board_id,
        "name": name,
        "creator": creator,
        "invite_code": invite_code,
        "members": members,
        "lists": lists,
        "cards": cards,
        "activity": activity,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def load_boards_file():
    path = runtime.BOARDS_FILE
    try:
        if os.name != "nt":
            os.chmod(path, 0o600)
        with path.open("r", encoding="utf-8") as boards_file:
            import json

            saved = json.load(boards_file)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Impossibile leggere le bacheche {path}: {error}") from error
    if not isinstance(saved, list):
        # allow wrapper {boards:[...]} or {items:[...]}
        if isinstance(saved, dict):
            for key in ("boards", "items", "data"):
                if isinstance(saved.get(key), list):
                    saved = saved[key]
                    break
    if not isinstance(saved, list):
        raise ValueError("Formato bacheche non valido.")
    cleaned = []
    seen = set()
    for item in saved:
        board = _normalize_board(item)
        if board["id"] in seen:
            continue
        seen.add(board["id"])
        cleaned.append(board)
    return cleaned


def save_boards_file(boards):
    boards = [_normalize_board(item) for item in boards]
    runtime.save_json_file(runtime.BOARDS_FILE, boards)


def load():
    global _boards
    try:
        loaded = load_boards_file()
    except (OSError, RuntimeError, ValueError):
        loaded = []
    _boards.clear()
    _boards.extend(loaded)


def _save():
    save_boards_file(_boards)


def _find_board(board_id):
    board_id = str(board_id).strip()
    for b in _boards:
        if b["id"] == board_id:
            return b
    return None


def _find_list(list_id):
    list_id = str(list_id).strip()
    for b in _boards:
        for ls in b["lists"]:
            if ls["id"] == list_id:
                return b, ls
    return None, None


def _find_card(card_id):
    card_id = str(card_id).strip()
    for b in _boards:
        for cd in b["cards"]:
            if cd["id"] == card_id:
                return b, cd
    return None, None


def _find_member(board, member_id=None, name=None, token=None):
    for m in board["members"]:
        if member_id is not None and m["id"] == str(member_id).strip():
            return m
        if name is not None and m["name"].lower() == str(name).strip().lower():
            return m
        if token is not None and m["token_hash"] and m["token_hash"] == _hash_token(token):
            return m
    return None


def _member_by_token(board, token):
    if not token:
        return None
    return _find_member(board, token=token)


def _is_admin(member):
    return bool(member) and member.get("role") == "admin"


def _log_activity(board, actor, action, detail, card_id=None):
    entry = {
        "id": uuid.uuid4().hex,
        "board_id": board["id"],
        "card_id": card_id,
        "actor": actor or "",
        "action": action,
        "detail": detail or "",
        "created_at": _now(),
    }
    board["activity"].append(entry)
    if len(board["activity"]) > 200:
        board["activity"] = board["activity"][-200:]
    board["updated_at"] = _now()


def _sanitize_board(board, include_invite=True):
    out = {
        "id": board["id"],
        "name": board["name"],
        "creator": board["creator"],
        "created_at": board["created_at"],
        "updated_at": board["updated_at"],
        "members": [_member_view(m) for m in board["members"]],
        "lists": [dict(ls) for ls in board["lists"]],
        "cards": [dict(cd) for cd in board["cards"]],
    }
    if include_invite:
        out["invite_code"] = board["invite_code"]
    # remove token_hash already not present
    for ls in out["lists"]:
        ls.pop("board_id", None)
    for cd in out["cards"]:
        cd.pop("board_id", None)
    return out


# ---------- Boards ----------

def list_boards():
    with runtime.config_lock:
        return [_board_summary(b) for b in _boards]


def get_board(board_id):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        return _sanitize_board(board)


def create_board(name, creator, token_override=None):
    name = _clean_text(name, max_len=80, field="Nome bacheca")
    creator = _clean_text(creator, max_len=40, field="Creatore")
    with runtime.config_lock:
        # unique board name? not required
        token = token_override or secrets.token_urlsafe(24)
        invite_code = secrets.token_urlsafe(12)
        board_id = uuid.uuid4().hex
        member = {
            "id": uuid.uuid4().hex,
            "name": creator,
            "role": "admin",
            "token_hash": _hash_token(token),
            "joined_at": _now(),
        }
        board = {
            "id": board_id,
            "name": name,
            "creator": creator,
            "invite_code": invite_code,
            "members": [member],
            "lists": [],
            "cards": [],
            "activity": [],
            "created_at": _now(),
            "updated_at": _now(),
        }
        board = _normalize_board(board)
        # preserve token hash (normalize may regenerate creator member? ensure token hash kept)
        # find creator member and set hash
        for m in board["members"]:
            if m["name"].lower() == creator.lower():
                m["token_hash"] = _hash_token(token)
        _boards.append(board)
        _log_activity(board, creator, "create_board", f"Ha creato la bacheca «{name}».")
        _save()
        return _sanitize_board(board), token, member["id"]


def update_board(board_id, name):
    name = _clean_text(name, max_len=80, field="Nome bacheca")
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        board["name"] = name
        board["updated_at"] = _now()
        _log_activity(board, None, "rename_board", f"Bacheca rinominata in «{name}».")
        _save()
        return _sanitize_board(board)


def delete_board(board_id):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return False
        _boards[:] = [b for b in _boards if b["id"] != board_id]
        _save()
        return True


def regenerate_invite_code(board_id):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        new_code = secrets.token_urlsafe(12)
        board["invite_code"] = new_code
        board["updated_at"] = _now()
        _log_activity(board, None, "regenerate_invite", "Codice invito rigenerato.")
        _save()
        return new_code


# ---------- Members ----------

def join_board(invite_code, name):
    invite_code = _clean_text(invite_code, max_len=64, field="Codice invito")
    name = _clean_text(name, max_len=40, field="Nome")
    with runtime.config_lock:
        board = None
        for b in _boards:
            if b["invite_code"] == invite_code:
                board = b
                break
        if board is None:
            return None, None, None
        # unique name
        if any(m["name"].lower() == name.lower() for m in board["members"]):
            raise ValueError("Nome già in uso in questa bacheca.")
        token = secrets.token_urlsafe(24)
        member = {
            "id": uuid.uuid4().hex,
            "name": name,
            "role": "member",
            "token_hash": _hash_token(token),
            "joined_at": _now(),
        }
        member = _normalize_member(member)
        member["token_hash"] = _hash_token(token)
        board["members"].append(member)
        board["updated_at"] = _now()
        _log_activity(board, name, "join", f"{name} è entrato nella bacheca.")
        _save()
        return _sanitize_board(board), member["id"], token


def list_members(board_id):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        return [_member_view(m) for m in board["members"]]


def update_member_role(board_id, member_id, role):
    if role not in ("admin", "member"):
        raise ValueError("Ruolo non valido.")
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        member = _find_member(board, member_id=member_id)
        if member is None:
            return False
        # prevent removing last admin
        if member["role"] == "admin" and role == "member":
            admins = [m for m in board["members"] if m["role"] == "admin"]
            if len(admins) <= 1:
                raise ValueError("Impossibile rimuovere l'ultimo amministratore.")
        member["role"] = role
        board["updated_at"] = _now()
        _log_activity(board, None, "change_role", f"Ruolo di {member['name']} cambiato in {role}.")
        _save()
        return True


def remove_member(board_id, member_id):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        member = _find_member(board, member_id=member_id)
        if member is None:
            return False
        admins = [m for m in board["members"] if m["role"] == "admin"]
        if member["role"] == "admin" and len(admins) <= 1:
            raise ValueError("Impossibile rimuovere l'ultimo amministratore.")
        board["members"] = [m for m in board["members"] if m["id"] != member["id"]]
        # unassign cards
        for cd in board["cards"]:
            if cd.get("assignee") == member["name"]:
                cd["assignee"] = None
        board["updated_at"] = _now()
        _log_activity(board, None, "remove_member", f"{member['name']} rimosso dalla bacheca.")
        _save()
        return True


# ---------- Lists ----------

def create_list(board_id, name):
    name = _clean_text(name, max_len=80, field="Nome lista")
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        position = len(board["lists"])
        ls = {
            "id": uuid.uuid4().hex,
            "board_id": board_id,
            "name": name,
            "position": position,
            "created_at": _now(),
        }
        ls = _normalize_list(ls)
        ls["board_id"] = board_id
        board["lists"].append(ls)
        board["updated_at"] = _now()
        _log_activity(board, None, "create_list", f"Lista «{name}» creata.")
        _save()
        return dict(ls)


def update_list(list_id, name=None, position=None):
    with runtime.config_lock:
        board, ls = _find_list(list_id)
        if board is None or ls is None:
            return None
        if name is not None:
            ls["name"] = _clean_text(name, max_len=80, field="Nome lista")
        if position is not None:
            try:
                ls["position"] = int(position)
            except (TypeError, ValueError):
                raise ValueError("Posizione non valida.")
        board["updated_at"] = _now()
        _log_activity(board, None, "update_list", f"Lista «{ls['name']}» aggiornata.")
        _save()
        return dict(ls)


def delete_list(list_id):
    with runtime.config_lock:
        board, ls = _find_list(list_id)
        if board is None or ls is None:
            return False
        board["lists"] = [l for l in board["lists"] if l["id"] != list_id]
        # delete cards in that list
        board["cards"] = [c for c in board["cards"] if c["list_id"] != list_id]
        board["updated_at"] = _now()
        _log_activity(board, None, "delete_list", f"Lista «{ls['name']}» eliminata.")
        _save()
        return True


def reorder_lists(board_id, ordered_ids):
    if not isinstance(ordered_ids, list):
        raise ValueError("Ordine liste non valido.")
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        id_set = {ls["id"] for ls in board["lists"]}
        if set(ordered_ids) != id_set:
            raise ValueError("Elenco liste incompleto o non valido.")
        pos = {lid: i for i, lid in enumerate(ordered_ids)}
        for ls in board["lists"]:
            ls["position"] = pos[ls["id"]]
        board["updated_at"] = _now()
        _log_activity(board, None, "reorder_lists", "Liste riordinate.")
        _save()
        return [dict(ls) for ls in sorted(board["lists"], key=lambda x: x["position"])]


# ---------- Cards ----------

def create_card(list_id, data):
    data = data or {}
    with runtime.config_lock:
        board, ls = _find_list(list_id)
        if board is None or ls is None:
            return None
        list_id = ls["id"]
        board_id = board["id"]
        title = _clean_text(data.get("title"), max_len=200, field="Titolo card")
        card = {
            "id": None,
            "list_id": list_id,
            "title": title,
            "description": data.get("description"),
            "position": data.get("position", len([c for c in board["cards"] if c["list_id"] == list_id])),
            "label": data.get("label", data.get("tag")),
            "color": data.get("color"),
            "due": data.get("due", data.get("due_date")),
            "assignee": data.get("assignee"),
            "done": data.get("done", False),
            "checklist": data.get("checklist", []),
            "comments": data.get("comments", []),
            "attachments": data.get("attachments", []),
            "created_at": None,
            "updated_at": None,
        }
        card = _normalize_card(card)
        card["list_id"] = list_id
        # ensure id
        if not card["id"]:
            card["id"] = uuid.uuid4().hex
        # board_id not stored in card but ok
        board["cards"].append(card)
        board["updated_at"] = _now()
        actor = data.get("_actor")
        _log_activity(board, actor, "create_card", f"Card «{title}» creata.", card_id=card["id"])
        _save()
        return dict(card)


def get_card(card_id):
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        out = dict(cd)
        out["board_id"] = board["id"]
        return out


def update_card(card_id, data, actor=None):
    data = data or {}
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        # merge
        merged = dict(cd)
        for key in ("title", "description", "label", "color", "due", "due_date", "assignee", "done", "checklist", "comments", "attachments"):
            if key in data:
                merged[key] = data[key]
        if "due_date" in data:
            merged["due"] = data["due_date"]
        # list move
        new_list_id = data.get("list_id", data.get("list"))
        if new_list_id is not None:
            new_list_id = str(new_list_id).strip()
            # validate list belongs to same board
            if not any(ls["id"] == new_list_id for ls in board["lists"]):
                raise ValueError("Lista di destinazione non valida.")
            merged["list_id"] = new_list_id
        if "position" in data:
            merged["position"] = data["position"]
        if "title" not in data and "description" not in data and "label" not in data and "color" not in data and "due" not in data and "due_date" not in data and "assignee" not in data and "done" not in data and "list_id" not in data and "list" not in data and "position" not in data and "checklist" not in data and "comments" not in data and "attachments" not in data:
            # nothing to update; still ok
            pass
        normalized = _normalize_card(merged)
        normalized["id"] = cd["id"]
        # preserve created_at
        normalized["created_at"] = cd["created_at"]
        normalized["updated_at"] = _now()
        # find index
        idx = next(i for i, c in enumerate(board["cards"]) if c["id"] == cd["id"])
        board["cards"][idx] = normalized
        board["updated_at"] = _now()
        act = "update_card"
        detail = f"Card «{normalized['title']}» aggiornata."
        if new_list_id is not None and new_list_id != cd["list_id"]:
            act = "move_card"
            # list names
            src_name = next((ls["name"] for ls in board["lists"] if ls["id"] == cd["list_id"]), cd["list_id"])
            dst_name = next((ls["name"] for ls in board["lists"] if ls["id"] == new_list_id), new_list_id)
            detail = f"Card «{normalized['title']}» spostata da «{src_name}» a «{dst_name}»."
        _log_activity(board, actor, act, detail, card_id=cd["id"])
        _save()
        return dict(normalized)


def delete_card(card_id, actor=None):
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return False
        board["cards"] = [c for c in board["cards"] if c["id"] != card_id]
        board["updated_at"] = _now()
        _log_activity(board, actor, "delete_card", f"Card «{cd['title']}» eliminata.", card_id=card_id)
        _save()
        return True


def move_card(card_id, list_id, position=None, actor=None):
    data = {"list_id": list_id}
    if position is not None:
        data["position"] = position
    return update_card(card_id, data, actor=actor)


def reorder_cards(list_id, ordered_ids, actor=None):
    if not isinstance(ordered_ids, list):
        raise ValueError("Ordine card non valido.")
    with runtime.config_lock:
        board, ls = _find_list(list_id)
        if board is None or ls is None:
            return None
        cards_in_list = [c for c in board["cards"] if c["list_id"] == list_id]
        id_set = {c["id"] for c in cards_in_list}
        if set(ordered_ids) != id_set:
            raise ValueError("Elenco card incompleto o non valido.")
        pos = {cid: i for i, cid in enumerate(ordered_ids)}
        for c in board["cards"]:
            if c["list_id"] == list_id:
                c["position"] = pos[c["id"]]
        board["updated_at"] = _now()
        _log_activity(board, actor, "reorder_cards", "Card riordinate.")
        _save()
        return [dict(c) for c in sorted(cards_in_list, key=lambda x: x["position"])]


# ---------- Checklist ----------

def add_checklist_item(card_id, text, actor=None):
    text = _clean_text(text, max_len=200, field="Testo voce")
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        item = _normalize_checklist_item({"text": text, "done": False, "position": len(cd["checklist"])})
        cd["checklist"].append(item)
        cd["updated_at"] = _now()
        board["updated_at"] = _now()
        _log_activity(board, actor, "add_checklist", f"Voce checklist aggiunta.", card_id=card_id)
        _save()
        return dict(item)


def update_checklist_item(card_id, item_id, text=None, done=None, actor=None):
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        item = None
        for ci in cd["checklist"]:
            if ci["id"] == str(item_id).strip():
                item = ci
                break
        if item is None:
            return False
        if text is not None:
            item["text"] = _clean_text(text, max_len=200, field="Testo voce")
        if done is not None:
            if not isinstance(done, bool):
                raise ValueError("Stato voce non valido.")
            item["done"] = done
        cd["updated_at"] = _now()
        board["updated_at"] = _now()
        _log_activity(board, actor, "update_checklist", f"Voce checklist aggiornata.", card_id=card_id)
        _save()
        return dict(item)


def delete_checklist_item(card_id, item_id, actor=None):
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return False
        before = len(cd["checklist"])
        cd["checklist"] = [ci for ci in cd["checklist"] if ci["id"] != str(item_id).strip()]
        if len(cd["checklist"]) == before:
            return False
        cd["updated_at"] = _now()
        board["updated_at"] = _now()
        _log_activity(board, actor, "delete_checklist", f"Voce checklist eliminata.", card_id=card_id)
        _save()
        return True


# ---------- Comments ----------

def add_comment(card_id, author, text, actor=None):
    author = _clean_text(author, max_len=40, field="Autore")
    text = _clean_text(text, max_len=2000, field="Testo commento")
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        comment = _normalize_comment({"author": author, "text": text, "created_at": _now()})
        cd["comments"].append(comment)
        cd["updated_at"] = _now()
        board["updated_at"] = _now()
        _log_activity(board, actor or author, "add_comment", f"Commento aggiunto.", card_id=card_id)
        _save()
        return dict(comment)


def delete_comment(card_id, comment_id, requester, is_admin, actor=None):
    with runtime.config_lock:
        board, cd = _find_card(card_id)
        if board is None or cd is None:
            return None
        comment = None
        for cm in cd["comments"]:
            if cm["id"] == str(comment_id).strip():
                comment = cm
                break
        if comment is None:
            return False
        if not is_admin and comment["author"].lower() != str(requester or "").lower():
            raise PermissionError("Non puoi eliminare questo commento.")
        cd["comments"] = [cm for cm in cd["comments"] if cm["id"] != comment["id"]]
        cd["updated_at"] = _now()
        board["updated_at"] = _now()
        _log_activity(board, actor or requester, "delete_comment", f"Commento eliminato.", card_id=card_id)
        _save()
        return True


# ---------- Search / filters ----------

def _today_str():
    import datetime
    return datetime.date.today().isoformat()


def search_cards(board_id, filters=None):
    filters = filters or {}
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        member = (filters.get("member") or filters.get("assignee") or "").strip().lower()
        label = (filters.get("label") or filters.get("tag") or "").strip().lower()
        due_filter = (filters.get("due") or "").strip().lower()
        q = (filters.get("q") or filters.get("text") or filters.get("query") or "").strip().lower()
        result = []
        for cd in board["cards"]:
            if member and str(cd.get("assignee") or "").lower() != member and member not in str(cd.get("assignee") or "").lower():
                # allow contains
                if member not in str(cd.get("assignee") or "").lower():
                    continue
            if label and str(cd.get("label") or "").lower() != label and label not in str(cd.get("label") or "").lower():
                if label not in str(cd.get("label") or "").lower():
                    continue
            if due_filter:
                due = str(cd.get("due") or "")
                if due_filter in ("today", "oggi"):
                    if due[:10] != _today_str():
                        continue
                elif due_filter in ("overdue", "ritardo", "in_ritardo"):
                    if not due or due[:10] >= _today_str():
                        continue
                elif due_filter in ("upcoming", "futuro"):
                    if not due or due[:10] <= _today_str():
                        continue
                else:
                    if due_filter not in due.lower():
                        continue
            if q:
                haystack = " ".join([
                    str(cd.get("title") or ""),
                    str(cd.get("description") or ""),
                    str(cd.get("label") or ""),
                    " ".join(c.get("text", "") for c in cd.get("comments", [])),
                    " ".join(ci.get("text", "") for ci in cd.get("checklist", [])),
                ]).lower()
                if q not in haystack:
                    continue
            out = dict(cd)
            out["board_id"] = board["id"]
            ls = next((l for l in board["lists"] if l["id"] == cd["list_id"]), None)
            out["list_name"] = ls["name"] if ls else None
            result.append(out)
        return result


def my_cards(board_id, member_name, view="todo"):
    view = (view or "todo").strip().lower()
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        member = _find_member(board, name=member_name)
        if member is None:
            return None
        today = _today_str()
        result = []
        for cd in board["cards"]:
            if str(cd.get("assignee") or "").lower() != str(member_name).strip().lower():
                continue
            if view in ("todo", "da_fare", "dafare"):
                if cd.get("done"):
                    continue
                result.append(cd)
            elif view in ("today", "oggi"):
                if cd.get("done"):
                    continue
                if str(cd.get("due") or "")[:10] != today:
                    continue
                result.append(cd)
            elif view in ("overdue", "ritardo", "in_ritardo"):
                if cd.get("done"):
                    continue
                due = str(cd.get("due") or "")[:10]
                if not due or due >= today:
                    continue
                result.append(cd)
            else:
                result.append(cd)
        out_list = []
        for cd in result:
            o = dict(cd)
            o["board_id"] = board["id"]
            ls = next((l for l in board["lists"] if l["id"] == cd["list_id"]), None)
            o["list_name"] = ls["name"] if ls else None
            out_list.append(o)
        return out_list


def get_activity(board_id, limit=50):
    with runtime.config_lock:
        board = _find_board(board_id)
        if board is None:
            return None
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 50
        limit = max(1, min(limit, 200))
        return list(reversed(board["activity"][-limit:]))


# ---------- helpers for routes ----------

def member_for_token(board, token):
    return _member_by_token(board, token)


def is_server_admin_token_presented(self, runtime):
    presented = self.headers.get("X-API-Key", "")
    if not presented:
        auth = self.headers.get("Authorization", "")
        scheme, _, value = auth.partition(" ")
        if scheme.lower() == "bearer" and value.strip().startswith("nokk_"):
            presented = value.strip()
    if not presented:
        return False
    with runtime.api_lock:
        snapshot = {"enabled": runtime.api_config["enabled"], "keys": [dict(k) for k in runtime.api_config["keys"]]}
    owner, record = runtime._resolve_api_key(snapshot, presented, runtime.CONFIG_FILE.parent, runtime.API_KEY_LOOKUP)
    return record is not None
