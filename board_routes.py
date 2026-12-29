"""Rotte HTTP per il gestore di task a bacheche (stile Trello).

Questo modulo non è leaf: può importare altri moduli del server.
"""

import re
from urllib.parse import parse_qs, urlsplit

import board_store


def _path(self):
    return self.path.split("?", 1)[0]


def _send(self, status, payload):
    self._send_json(status, payload)


def _board_token_from_request(self, data=None):
    token = self.headers.get("X-Board-Token") or self.headers.get("X-Member-Token")
    if token:
        return token.strip()
    auth = self.headers.get("Authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer":
        v = value.strip()
        if v and not v.startswith("nokk_"):
            return v
    query = parse_qs(urlsplit(self.path).query)
    for key in ("token", "member_token", "board_token"):
        if query.get(key):
            return query[key][0].strip()
    if isinstance(data, dict):
        for key in ("token", "member_token", "board_token"):
            if isinstance(data.get(key), str) and data[key].strip():
                return data[key].strip()
    return None


def _is_server_admin(self, runtime):
    return board_store.is_server_admin_token_presented(self, runtime)


def _auth_board(self, runtime, board, data=None):
    """Ritorna (ok, actor_name, is_admin, member) o (False, None, False, None)."""
    if board is None:
        return False, None, False, None
    if _is_server_admin(self, runtime):
        return True, "admin", True, None
    token = _board_token_from_request(self, data)
    member = board_store.member_for_token(board, token) if token else None
    if member is not None:
        return True, member["name"], member.get("role") == "admin", member
    return False, None, False, None


def _need_auth(self):
    self._send_json(401, {"error": "Accesso non autorizzato: serve una chiave API o un gettone bacheca."})


def _not_found(self, msg="Risorsa non trovata."):
    self._send_json(404, {"error": msg})


def _bad(self, msg):
    self._send_json(400, {"error": msg})


def _forbidden(self, msg="Permesso negato."):
    self._send_json(403, {"error": msg})


# ---------- public create/join ----------

def create_board(self, runtime, data):
    data = data or {}
    try:
        name = data.get("name")
        creator = data.get("creator") or data.get("creator_name") or data.get("owner")
        if not creator:
            # if API key valid, use owner? default
            if _is_server_admin(self, runtime):
                creator = "admin"
            else:
                creator = "Creatore"
        board, token, member_id = board_store.create_board(name, creator)
        self._send_json(200, {
            "message": "Bacheca creata.",
            "board": board,
            "token": token,
            "member_id": member_id,
            "invite_code": board.get("invite_code"),
        })
    except ValueError as error:
        self._send_json(400, {"error": str(error)})
    except RuntimeError as error:
        self._send_json(502, {"error": str(error)})
    except Exception as error:  # noqa: BLE001
        self.log_error("Bacheca non creata: %r", error)
        self._send_json(500, {"error": "Errore interno del server. Riprova."})


def join_board(self, runtime, data):
    data = data or {}
    try:
        code = data.get("code") or data.get("invite_code") or data.get("invite")
        name = data.get("name") or data.get("username") or data.get("nickname")
        board, member_id, token = board_store.join_board(code, name)
        if board is None:
            self._send_json(404, {"error": "Codice invito non valido."})
            return
        self._send_json(200, {
            "message": "Accesso alla bacheca riuscito.",
            "board_id": board["id"],
            "board": board,
            "member_id": member_id,
            "token": token,
        })
    except ValueError as error:
        self._send_json(400, {"error": str(error)})
    except RuntimeError as error:
        self._send_json(502, {"error": str(error)})
    except Exception as error:  # noqa: BLE001
        self.log_error("Ingresso bacheca non riuscito: %r", error)
        self._send_json(500, {"error": "Errore interno del server. Riprova."})


# ---------- GET ----------

def handle_get(self, runtime):
    path = _path(self)
    # list all boards (admin only)
    if path == "/api/v1/boards":
        if not _is_server_admin(self, runtime):
            # allow? no
            self._send_json(401, {"error": "Serve una chiave API per elencare le bacheche."})
            return True
        try:
            boards = board_store.list_boards()
            self._send_json(200, {"boards": boards})
        except Exception as error:  # noqa: BLE001
            self.log_error("Elenco bacheche non riuscito: %r", error)
            self._send_json(500, {"error": "Errore interno del server."})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)", path)
    if m:
        board_id = m.group(1)
        board = board_store.get_board(board_id)
        if board is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, board_store._find_board(board_id) if False else None, None)
        # need actual board object; get_board returns sanitized copy; auth needs stored board
        stored = board_store._find_board(board_id)
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        # hide invite code from non-admin
        if not is_admin and "invite_code" in board:
            board.pop("invite_code", None)
        self._send_json(200, {"board": board})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)/members", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        members = board_store.list_members(board_id)
        self._send_json(200, {"members": members if members is not None else []})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)/lists", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        board = board_store.get_board(board_id)
        lists = board["lists"] if board else []
        self._send_json(200, {"lists": lists})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)/cards", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        query = parse_qs(urlsplit(self.path).query)
        filters = {
            "member": (query.get("member") or query.get("assignee") or [None])[0],
            "label": (query.get("label") or query.get("tag") or [None])[0],
            "due": (query.get("due") or [None])[0],
            "q": (query.get("q") or query.get("text") or query.get("query") or [None])[0],
        }
        # remove None
        filters = {k: v for k, v in filters.items() if v is not None}
        cards = board_store.search_cards(board_id, filters)
        if cards is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        self._send_json(200, {"cards": cards})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)/my-cards", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        query = parse_qs(urlsplit(self.path).query)
        view = (query.get("view") or query.get("filter") or ["todo"])[0]
        member_name = (query.get("member") or query.get("name") or [None])[0]
        # resolve from token if not provided
        if not member_name:
            token = _board_token_from_request(self, None)
            mem = board_store.member_for_token(stored, token) if token else None
            if mem:
                member_name = mem["name"]
        if not member_name:
            _bad(self, "Specificare il membro (parametro member) o un gettone valido.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        # allow admin to query any member; member token can query itself
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            token = _board_token_from_request(self, None)
            mem = board_store.member_for_token(stored, token) if token else None
            if mem and mem["name"].lower() != str(member_name).strip().lower():
                _forbidden(self, "Puoi vedere solo le tue card.")
                return True
        cards = board_store.my_cards(board_id, member_name, view)
        if cards is None:
            _not_found(self, "Bacheca o membro non trovato.")
            return True
        self._send_json(200, {"cards": cards, "view": view, "member": member_name})
        return True

    m = re.fullmatch(r"/api/v1/boards/([^/]+)/activity", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        query = parse_qs(urlsplit(self.path).query)
        limit = (query.get("limit") or [50])[0]
        activity = board_store.get_activity(board_id, limit)
        self._send_json(200, {"activity": activity if activity is not None else []})
        return True

    # invite code (admin only) - GET returns code
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/invite", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            _forbidden(self, "Solo un amministratore può vedere il codice invito.")
            return True
        board = board_store.get_board(board_id)
        self._send_json(200, {"invite_code": stored["invite_code"]})
        return True

    # lists/{id}
    m = re.fullmatch(r"/api/v1/lists/([^/]+)", path)
    if m:
        list_id = m.group(1)
        stored_board, ls = board_store._find_list(list_id)
        if stored_board is None or ls is None:
            _not_found(self, "Lista non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return True
        self._send_json(200, {"list": dict(ls)})
        return True

    # cards/{id}
    m = re.fullmatch(r"/api/v1/cards/([^/]+)", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return True
        out = dict(cd)
        out["board_id"] = stored_board["id"]
        ls = next((l for l in stored_board["lists"] if l["id"] == cd["list_id"]), None)
        out["list_name"] = ls["name"] if ls else None
        self._send_json(200, {"card": out})
        return True

    m = re.fullmatch(r"/api/v1/cards/([^/]+)/comments", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return True
        self._send_json(200, {"comments": [dict(c) for c in cd["comments"]]})
        return True

    m = re.fullmatch(r"/api/v1/cards/([^/]+)/checklist", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return True
        self._send_json(200, {"checklist": [dict(c) for c in cd["checklist"]]})
        return True

    return False


# ---------- POST ----------

def handle_post(self, runtime, data):
    path = _path(self)
    data = data or {}

    # create list in board
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/lists", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            _forbidden(self, "Solo un amministratore può creare liste.")
            return True
        try:
            ls = board_store.create_list(board_id, data.get("name") or data.get("title"))
            if ls is None:
                _not_found(self, "Bacheca non trovata.")
                return True
            self._send_json(200, {"message": "Lista creata.", "list": ls})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # reorder lists
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/lists/reorder", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            _forbidden(self, "Solo un amministratore può riordinare le liste.")
            return True
        try:
            ordered = data.get("order") or data.get("ids") or data.get("lists")
            res = board_store.reorder_lists(board_id, ordered)
            if res is None:
                _not_found(self, "Bacheca non trovata.")
                return True
            self._send_json(200, {"lists": res})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # create card in list
    m = re.fullmatch(r"/api/v1/lists/([^/]+)/cards", path)
    if m:
        list_id = m.group(1)
        stored_board, ls = board_store._find_list(list_id)
        if stored_board is None or ls is None:
            _not_found(self, "Lista non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return True
        # members can create cards; admins too
        try:
            card_data = dict(data)
            card_data["_actor"] = actor
            card = board_store.create_card(list_id, card_data)
            if card is None:
                _not_found(self, "Lista non trovata.")
                return True
            self._send_json(200, {"message": "Card creata.", "card": card, "id": card["id"]})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except RuntimeError as error:
            self._send_json(502, {"error": str(error)})
        return True

    # reorder cards in list
    m = re.fullmatch(r"/api/v1/lists/([^/]+)/cards/reorder", path)
    if m:
        list_id = m.group(1)
        stored_board, ls = board_store._find_list(list_id)
        if stored_board is None or ls is None:
            _not_found(self, "Lista non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return True
        try:
            ordered = data.get("order") or data.get("ids") or data.get("cards")
            res = board_store.reorder_cards(list_id, ordered, actor=actor)
            if res is None:
                _not_found(self, "Lista non trovata.")
                return True
            self._send_json(200, {"cards": res})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # move card
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/move", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return True
        try:
            list_id = data.get("list_id") or data.get("list")
            position = data.get("position")
            card = board_store.move_card(card_id, list_id, position, actor=actor)
            if card is None:
                _not_found(self, "Card non trovata.")
                return True
            self._send_json(200, {"message": "Card spostata.", "card": card})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # add comment
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/comments", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return True
        author = data.get("author")
        if not author:
            author = actor if actor and actor != "admin" else (member["name"] if member else "Anonimo")
        try:
            comment = board_store.add_comment(card_id, author, data.get("text") or data.get("content"), actor=actor)
            if comment is None:
                _not_found(self, "Card non trovata.")
                return True
            self._send_json(200, {"message": "Commento aggiunto.", "comment": comment})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # add checklist item
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/checklist", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return True
        try:
            item = board_store.add_checklist_item(card_id, data.get("text") or data.get("title"), actor=actor)
            if item is None:
                _not_found(self, "Card non trovata.")
                return True
            self._send_json(200, {"message": "Voce aggiunta.", "item": item})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    # regenerate invite code
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/invite/regenerate", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            _forbidden(self, "Solo un amministratore può rigenerare il codice invito.")
            return True
        code = board_store.regenerate_invite_code(board_id)
        if code is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        self._send_json(200, {"message": "Codice invito rigenerato.", "invite_code": code})
        return True

    # change role via POST alternative
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/members/([^/]+)/role", path)
    if m:
        board_id = m.group(1)
        member_id = m.group(2)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return True
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return True
        if not is_admin:
            _forbidden(self, "Solo un amministratore può cambiare i ruoli.")
            return True
        try:
            role = data.get("role")
            res = board_store.update_member_role(board_id, member_id, role)
            if res is None:
                _not_found(self, "Membro non trovato.")
                return True
            if res is False:
                _not_found(self, "Membro non trovato.")
                return True
            self._send_json(200, {"message": "Ruolo aggiornato.", "ok": True})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return True

    return False


# ---------- PATCH ----------

def patch(self, runtime):
    self._api_cors = True
    path = _path(self)
    # read json body
    try:
        data = self._read_json()
        if not isinstance(data, dict):
            raise ValueError("Il corpo della richiesta deve essere un oggetto JSON.")
    except ValueError as error:
        self._send_json(400, {"error": str(error)})
        return
    except Exception as error:  # noqa: BLE001
        self.log_error("Lettura corpo non riuscita: %r", error)
        self._send_json(400, {"error": "Corpo richiesta non valido."})
        return

    # board rename
    m = re.fullmatch(r"/api/v1/boards/([^/]+)", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return
        if not is_admin:
            _forbidden(self, "Solo un amministratore può rinominare la bacheca.")
            return
        try:
            board = board_store.update_board(board_id, data.get("name") or data.get("title"))
            if board is None:
                _not_found(self, "Bacheca non trovata.")
                return
            self._send_json(200, {"message": "Bacheca aggiornata.", "board": board})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return

    # list update
    m = re.fullmatch(r"/api/v1/lists/([^/]+)", path)
    if m:
        list_id = m.group(1)
        stored_board, ls = board_store._find_list(list_id)
        if stored_board is None or ls is None:
            _not_found(self, "Lista non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return
        if not is_admin and ("name" in data or "title" in data):
            _forbidden(self, "Solo un amministratore può rinominare le liste.")
            return
        # members can reorder? reorder is admin; but position update by admin only
        if ("position" in data) and not is_admin:
            _forbidden(self, "Solo un amministratore può riordinare le liste.")
            return
        try:
            ls_updated = board_store.update_list(list_id, name=data.get("name", data.get("title")), position=data.get("position"))
            if ls_updated is None:
                _not_found(self, "Lista non trovata.")
                return
            self._send_json(200, {"message": "Lista aggiornata.", "list": ls_updated})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return

    # card update / move
    m = re.fullmatch(r"/api/v1/cards/([^/]+)", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return
        try:
            card = board_store.update_card(card_id, data, actor=actor)
            if card is None:
                _not_found(self, "Card non trovata.")
                return
            self._send_json(200, {"message": "Card aggiornata.", "card": card})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except PermissionError as error:
            self._send_json(403, {"error": str(error)})
        return

    # member role change
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/members/([^/]+)", path)
    if m:
        board_id = m.group(1)
        member_id = m.group(2)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, data)
        if not ok:
            _need_auth(self)
            return
        if not is_admin:
            _forbidden(self, "Solo un amministratore può cambiare i ruoli.")
            return
        try:
            role = data.get("role")
            res = board_store.update_member_role(board_id, member_id, role)
            if res is None:
                _not_found(self, "Membro non trovato.")
                return
            if res is False:
                _not_found(self, "Membro non trovato.")
                return
            self._send_json(200, {"message": "Ruolo aggiornato.", "ok": True})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return

    # checklist item update
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/checklist/([^/]+)", path)
    if m:
        card_id = m.group(1)
        item_id = m.group(2)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, data)
        if not ok:
            _need_auth(self)
            return
        try:
            item = board_store.update_checklist_item(card_id, item_id, text=data.get("text"), done=data.get("done"), actor=actor)
            if item is None:
                _not_found(self, "Card non trovata.")
                return
            if item is False:
                _not_found(self, "Voce non trovata.")
                return
            self._send_json(200, {"message": "Voce aggiornata.", "item": item})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return

    # if no match
    self._send_json(404, {"error": "Endpoint non trovato."})


# ---------- DELETE ----------

def delete(self, runtime):
    self._api_cors = True
    path = _path(self)

    # board delete
    m = re.fullmatch(r"/api/v1/boards/([^/]+)", path)
    if m:
        board_id = m.group(1)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return
        if not is_admin:
            _forbidden(self, "Solo un amministratore può eliminare la bacheca.")
            return
        if board_store.delete_board(board_id):
            self._send_json(200, {"ok": True, "message": "Bacheca eliminata."})
        else:
            _not_found(self, "Bacheca non trovata.")
        return

    # list delete
    m = re.fullmatch(r"/api/v1/lists/([^/]+)", path)
    if m:
        list_id = m.group(1)
        stored_board, ls = board_store._find_list(list_id)
        if stored_board is None or ls is None:
            _not_found(self, "Lista non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return
        if not is_admin:
            _forbidden(self, "Solo un amministratore può eliminare le liste.")
            return
        if board_store.delete_list(list_id):
            self._send_json(200, {"ok": True, "message": "Lista eliminata."})
        else:
            _not_found(self, "Lista non trovata.")
        return

    # card delete
    m = re.fullmatch(r"/api/v1/cards/([^/]+)", path)
    if m:
        card_id = m.group(1)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return
        # members can delete own? allow any member/admin
        if board_store.delete_card(card_id, actor=actor):
            self._send_json(200, {"ok": True, "message": "Card eliminata."})
        else:
            _not_found(self, "Card non trovata.")
        return

    # member remove
    m = re.fullmatch(r"/api/v1/boards/([^/]+)/members/([^/]+)", path)
    if m:
        board_id = m.group(1)
        member_id = m.group(2)
        stored = board_store._find_board(board_id)
        if stored is None:
            _not_found(self, "Bacheca non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored, None)
        if not ok:
            _need_auth(self)
            return
        if not is_admin:
            _forbidden(self, "Solo un amministratore può rimuovere membri.")
            return
        try:
            res = board_store.remove_member(board_id, member_id)
            if res is None:
                _not_found(self, "Membro non trovato.")
                return
            if res is False:
                _not_found(self, "Membro non trovato.")
                return
            self._send_json(200, {"ok": True, "message": "Membro rimosso."})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        return

    # comment delete
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/comments/([^/]+)", path)
    if m:
        card_id = m.group(1)
        comment_id = m.group(2)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return
        token = _board_token_from_request(self, None)
        mem = board_store.member_for_token(stored_board, token) if token else None
        requester = mem["name"] if mem else (actor if actor != "admin" else None)
        # server admin can delete any
        if _is_server_admin(self, runtime):
            is_admin = True
            requester = requester or "admin"
        try:
            res = board_store.delete_comment(card_id, comment_id, requester, is_admin)
            if res is None:
                _not_found(self, "Card non trovata.")
                return
            if res is False:
                _not_found(self, "Commento non trovato.")
                return
            self._send_json(200, {"ok": True, "message": "Commento eliminato."})
        except PermissionError as error:
            self._send_json(403, {"error": str(error)})
        return

    # checklist item delete
    m = re.fullmatch(r"/api/v1/cards/([^/]+)/checklist/([^/]+)", path)
    if m:
        card_id = m.group(1)
        item_id = m.group(2)
        stored_board, cd = board_store._find_card(card_id)
        if stored_board is None or cd is None:
            _not_found(self, "Card non trovata.")
            return
        ok, actor, is_admin, member = _auth_board(self, runtime, stored_board, None)
        if not ok:
            _need_auth(self)
            return
        if board_store.delete_checklist_item(card_id, item_id, actor=actor):
            self._send_json(200, {"ok": True, "message": "Voce eliminata."})
        else:
            _not_found(self, "Voce non trovata.")
        return

    self._send_json(404, {"error": "Endpoint non trovato."})
