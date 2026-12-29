import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import app
import board_store
import dock_store


class BoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        base = Path(cls.directory.name)
        app.CONFIG_FILE = base / "config.json"
        app.WORKFLOWS_FILE = base / "workflows.json"
        app.PLANNER_FILE = base / "planner.json"
        app.TELEGRAM_FILE = base / "telegram.json"
        app.GOOGLE_CALENDAR_FILE = base / "google_calendar.json"
        app.API_FILE = base / "api.json"
        app.DOCK_CALENDAR_FILE = base / "calendar_events.json"
        app.DOCK_TASKS_FILE = base / "tasks.json"
        app.BOARDS_FILE = base / "boards.json"
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.directory.cleanup()

    def setUp(self):
        for path in (
            app.CONFIG_FILE,
            app.WORKFLOWS_FILE,
            app.PLANNER_FILE,
            app.TELEGRAM_FILE,
            app.GOOGLE_CALENDAR_FILE,
            app.API_FILE,
            app.DOCK_CALENDAR_FILE,
            app.DOCK_TASKS_FILE,
            app.BOARDS_FILE,
        ):
            path.unlink(missing_ok=True)
        with app.config_lock:
            app.config.update(app.default_config())
            app.workflows.clear()
            app.planner.clear()
            app.planner.update(app.default_planner())
            dock_store._calendar_events[:] = []
            dock_store._tasks[:] = []
            board_store._boards[:] = []
        with app.api_lock:
            app.api_config.clear()
            app.api_config.update(app.default_api_config())
        app.api_rate_limiter.reset()

    def send(self, path, payload=None, key=None, token=None, method="POST", headers=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request_headers = {"Content-Type": "application/json"}
        if key is not None:
            request_headers["X-API-Key"] = key
        if token is not None:
            request_headers["X-Board-Token"] = token
        request_headers.update(headers or {})
        request = Request(
            f"{self.base_url}{path}",
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with urlopen(request) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None, dict(response.headers)
        except HTTPError as error:
            raw = error.read()
            return error.code, json.loads(raw) if raw else None, dict(error.headers)

    def enable_api(self):
        self.send("/api/api-keys", {"action": "set_enabled", "enabled": True})
        status, data, _ = self.send("/api/api-keys", {"action": "create", "name": "Test"})
        return data["key"]

    # --- creazione bacheca ---
    def test_create_board(self):
        status, data, _ = self.send("/api/v1/boards", {"name": "Casa", "creator": "Franz"}, method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(data["board"]["name"], "Casa")
        self.assertTrue(data["token"])
        self.assertTrue(data["invite_code"])
        # creator is admin member
        members = data["board"]["members"]
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0]["name"], "Franz")
        self.assertEqual(members[0]["role"], "admin")

    # --- invito con link / join ---
    def test_invite_join_and_roles(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "Scuola", "creator": "Franz"}, method="POST")
        self.assertEqual(status, 200)
        board_id = created["board"]["id"]
        admin_token = created["token"]
        invite_code = created["invite_code"]

        # second user joins
        status, joined, _ = self.send("/api/v1/boards/join", {"code": invite_code, "name": "Anna"}, method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(joined["board_id"], board_id)
        anna_token = joined["token"]
        self.assertTrue(anna_token)

        # Anna cannot rename board
        status, _, _ = self.send(f"/api/v1/boards/{board_id}", {"name": "X"}, token=anna_token, method="PATCH")
        self.assertEqual(status, 403)

        # Franz (admin) can
        status, data, _ = self.send(f"/api/v1/boards/{board_id}", {"name": "Scuola2"}, token=admin_token, method="PATCH")
        self.assertEqual(status, 200)
        self.assertEqual(data["board"]["name"], "Scuola2")

    # --- rigenerazione codice invito ---
    def test_regenerate_invite_code(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "NOKK", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        admin_token = created["token"]
        old_code = created["invite_code"]

        status, data, _ = self.send(f"/api/v1/boards/{board_id}/invite/regenerate", {}, token=admin_token, method="POST")
        self.assertEqual(status, 200)
        new_code = data["invite_code"]
        self.assertNotEqual(new_code, old_code)

        # old code no longer works
        status, _, _ = self.send("/api/v1/boards/join", {"code": old_code, "name": "Bob"}, method="POST")
        self.assertIn(status, (400, 404))
        # new code works
        status, joined, _ = self.send("/api/v1/boards/join", {"code": new_code, "name": "Bob"}, method="POST")
        self.assertEqual(status, 200)
        self.assertTrue(joined["token"])

    # --- liste create/rinomina/riordino/elimina ---
    def test_lists_crud(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        token = created["token"]

        status, d1, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Todo"}, token=token, method="POST")
        self.assertEqual(status, 200)
        l1 = d1["list"]["id"]
        status, d2, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Done"}, token=token, method="POST")
        l2 = d2["list"]["id"]

        # reorder
        status, rd, _ = self.send(f"/api/v1/boards/{board_id}/lists/reorder", {"order": [l2, l1]}, token=token, method="POST")
        self.assertEqual(status, 200)

        # rename by member? admin token is admin (creator). ok
        status, _, _ = self.send(f"/api/v1/lists/{l1}", {"name": "In corso"}, token=token, method="PATCH")
        self.assertEqual(status, 200)

        # delete list
        status, _, _ = self.send(f"/api/v1/lists/{l2}", method="DELETE", token=token)
        self.assertEqual(status, 200)

    # --- card create/modify/move/checklist/comments ---
    def test_cards_full(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        token = created["token"]

        status, l1d, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Todo"}, token=token, method="POST")
        l1 = l1d["list"]["id"]
        status, l2d, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Done"}, token=token, method="POST")
        l2 = l2d["list"]["id"]

        # create card
        status, cd, _ = self.send(f"/api/v1/lists/{l1}/cards", {"title": "Task1", "description": "desc", "label": "rosso", "due": "2026-12-30", "assignee": "Franz"}, token=token, method="POST")
        self.assertEqual(status, 200)
        card_id = cd["card"]["id"]

        # checklist
        status, ci, _ = self.send(f"/api/v1/cards/{card_id}/checklist", {"text": "step1"}, token=token, method="POST")
        self.assertEqual(status, 200)
        item_id = ci["item"]["id"]
        status, _, _ = self.send(f"/api/v1/cards/{card_id}/checklist/{item_id}", {"done": True}, token=token, method="PATCH")
        self.assertEqual(status, 200)

        # comment
        status, cm, _ = self.send(f"/api/v1/cards/{card_id}/comments", {"text": "ok"}, token=token, method="POST")
        self.assertEqual(status, 200)
        comment_id = cm["comment"]["id"]

        # move card to other list
        status, mv, _ = self.send(f"/api/v1/cards/{card_id}/move", {"list_id": l2, "position": 0}, token=token, method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(mv["card"]["list_id"], l2)

        # modify card
        status, up, _ = self.send(f"/api/v1/cards/{card_id}", {"title": "Task1b", "done": True}, token=token, method="PATCH")
        self.assertEqual(status, 200)
        self.assertEqual(up["card"]["title"], "Task1b")

        # delete comment
        status, _, _ = self.send(f"/api/v1/cards/{card_id}/comments/{comment_id}", method="DELETE", token=token)
        self.assertEqual(status, 200)

        # delete checklist item
        status, _, _ = self.send(f"/api/v1/cards/{card_id}/checklist/{item_id}", method="DELETE", token=token)
        self.assertEqual(status, 200)

        # delete card
        status, _, _ = self.send(f"/api/v1/cards/{card_id}", method="DELETE", token=token)
        self.assertEqual(status, 200)

    # --- search and filters ---
    def test_search_and_my_cards(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        token = created["token"]

        status, l1d, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Todo"}, token=token, method="POST")
        l1 = l1d["list"]["id"]

        self.send(f"/api/v1/lists/{l1}/cards", {"title": "Comprare pane", "label": "rosso", "due": "2026-12-29", "assignee": "Franz"}, token=token, method="POST")
        self.send(f"/api/v1/lists/{l1}/cards", {"title": "Studiare", "label": "blu", "due": "2027-01-10", "assignee": "Anna"}, token=token, method="POST")

        # search by text
        status, data, _ = self.send(f"/api/v1/boards/{board_id}/cards?q=pane", method="GET", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(len(data["cards"]), 1)

        # filter by label
        status, data, _ = self.send(f"/api/v1/boards/{board_id}/cards?label=blu", method="GET", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(len(data["cards"]), 1)

        # my-cards todo for Franz
        status, data, _ = self.send(f"/api/v1/boards/{board_id}/my-cards?member=Franz&view=todo", method="GET", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(len(data["cards"]), 1)

    # --- permissions denied ---
    def test_permission_denied_member(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        admin_token = created["token"]
        invite_code = created["invite_code"]

        status, joined, _ = self.send("/api/v1/boards/join", {"code": invite_code, "name": "Anna"}, method="POST")
        anna_token = joined["token"]

        # Anna cannot delete board
        status, _, _ = self.send(f"/api/v1/boards/{board_id}", method="DELETE", token=anna_token)
        self.assertEqual(status, 403)

        # Anna cannot create list
        status, _, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "X"}, token=anna_token, method="POST")
        self.assertEqual(status, 403)

        # Anna can create card
        status, l1d, _ = self.send(f"/api/v1/boards/{board_id}/lists", {"name": "Todo"}, token=admin_token, method="POST")
        l1 = l1d["list"]["id"]
        status, cd, _ = self.send(f"/api/v1/lists/{l1}/cards", {"title": "A"}, token=anna_token, method="POST")
        self.assertEqual(status, 200)

    # --- member removal and role change ---
    def test_member_management(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        admin_token = created["token"]
        invite_code = created["invite_code"]

        status, joined, _ = self.send("/api/v1/boards/join", {"code": invite_code, "name": "Anna"}, method="POST")
        anna_member_id = joined["member_id"]

        # promote Anna
        status, _, _ = self.send(f"/api/v1/boards/{board_id}/members/{anna_member_id}", {"role": "admin"}, token=admin_token, method="PATCH")
        self.assertEqual(status, 200)

        # remove Anna (now second admin) allowed? still Franz admin, ok
        status, _, _ = self.send(f"/api/v1/boards/{board_id}/members/{anna_member_id}", method="DELETE", token=admin_token)
        self.assertEqual(status, 200)

    # --- auth required ---
    def test_board_routes_need_auth(self):
        status, created, _ = self.send("/api/v1/boards", {"name": "B", "creator": "Franz"}, method="POST")
        board_id = created["board"]["id"]
        status, _, _ = self.send(f"/api/v1/boards/{board_id}", method="GET")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
