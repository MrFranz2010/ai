import http.client
import json
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

import app
import web_auth


class UserAccountTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.gate = web_auth.AuthGate(
            state_file=lambda: Path(self.directory.name) / "nokk-auth.json",
            username="nokk",
        )

    def tearDown(self):
        self.directory.cleanup()

    def test_a_legacy_password_becomes_the_admin_account(self):
        state_file = Path(self.directory.name) / "nokk-auth.json"
        state_file.write_text(
            json.dumps({"password_hash": web_auth.hash_password("password-lunga")}),
            encoding="utf-8",
        )
        self.assertTrue(self.gate.verify("nokk", "password-lunga"))
        users = self.gate.list_users()
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["role"], web_auth.ROLE_ADMIN)
        self.assertEqual(tuple(users[0]["permissions"]), web_auth.PERMISSIONS)

    def test_roles_get_their_default_permissions(self):
        self.gate.set_password("password-lunga")
        visitor = self.gate.create_user("ospite", "password-lunga", "visitor")
        user = self.gate.create_user("marta", "password-lunga", "user")
        self.assertEqual(visitor["permissions"], ["chat"])
        self.assertEqual(
            set(user["permissions"]),
            {"chat", "planner", "bots", "settings", "memory"},
        )
        self.assertEqual(
            self.gate.permissions_for("ospite"), frozenset({"chat"})
        )

    def test_permissions_can_be_chosen_one_by_one(self):
        self.gate.set_password("password-lunga")
        self.gate.create_user(
            "marta", "password-lunga", "user",
            ["chat", "settings", "tools", "not-a-permission"],
        )
        self.assertEqual(
            self.gate.permissions_for("marta"),
            frozenset({"chat", "settings", "tools"}),
        )
        self.gate.update_user("marta", permissions=["chat", "plugins"])
        self.assertEqual(
            self.gate.permissions_for("marta"), frozenset({"chat", "plugins"})
        )

    def test_an_admin_always_has_every_permission(self):
        self.gate.set_password("password-lunga")
        self.gate.create_user("boss", "password-lunga", "admin", ["chat"])
        self.assertEqual(
            self.gate.permissions_for("boss"), frozenset(web_auth.PERMISSIONS)
        )

    def test_sessions_are_bound_to_their_user(self):
        self.gate.set_password("password-lunga")
        self.gate.create_user("ospite", "password-lunga", "visitor")
        visitor_token = self.gate.issue_session("ospite")
        admin_token = self.gate.issue_session("nokk")
        self.assertEqual(self.gate.session_user(visitor_token), "ospite")
        self.assertEqual(self.gate.session_user(admin_token), "nokk")
        self.assertIsNone(self.gate.session_user(visitor_token + "x"))
        self.assertEqual(
            self.gate.session_profile(visitor_token)["username"], "ospite"
        )

    def test_changing_a_password_closes_the_open_sessions(self):
        self.gate.set_password("password-lunga")
        token = self.gate.issue_session()
        self.assertTrue(self.gate.session_valid(token))
        self.gate.update_user("nokk", password="nuova-password")
        self.assertFalse(self.gate.session_valid(token))
        self.assertTrue(self.gate.verify("nokk", "nuova-password"))

    def test_the_last_admin_cannot_be_deleted_or_demoted(self):
        self.gate.set_password("password-lunga")
        with self.assertRaises(web_auth.UserError):
            self.gate.update_user("nokk", role="visitor")
        with self.assertRaises(web_auth.UserError):
            self.gate.delete_user("nokk")
        self.gate.create_user("boss", "password-lunga", "admin")
        self.gate.delete_user("nokk")
        self.assertEqual(
            [user["username"] for user in self.gate.list_users()], ["boss"]
        )

    def test_duplicate_names_and_short_passwords_are_refused(self):
        self.gate.set_password("password-lunga")
        self.gate.create_user("marta", "password-lunga", "user")
        with self.assertRaises(web_auth.UserError):
            self.gate.create_user("marta", "password-lunga", "user")
        with self.assertRaises(web_auth.PasswordError):
            self.gate.create_user("luca", "corta", "user")
        with self.assertRaises(web_auth.UserError):
            self.gate.create_user("con spazio", "password-lunga", "user")

    def test_an_env_admin_can_still_manage_users(self):
        gate = web_auth.AuthGate(
            state_file=None, username="admin", env_password="x" * 20
        )
        self.assertFalse(gate.editable)
        self.assertTrue(gate.verify("admin", "x" * 20))
        self.assertFalse(gate.verify("admin", "password-lunga"))
        gate.create_user("ospite", "password-lunga", "visitor")
        self.assertEqual(gate.permissions_for("ospite"), frozenset({"chat"}))


class PermissionRouteTests(unittest.TestCase):
    ADMIN_PASSWORD = "password-admin"

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.old_config = app.CONFIG_FILE
        cls.old_auth = app.AUTH
        cls.old_config_state = dict(app.config)
        app.CONFIG_FILE = cls.root / "config.json"
        cls.gate = web_auth.AuthGate(
            state_file=lambda: cls.root / "nokk-auth.json", username="nokk"
        )
        cls.gate.set_password(cls.ADMIN_PASSWORD)
        cls.gate.create_user("marta", "password-marta", "user")
        cls.gate.create_user("ospite", "password-ospite", "visitor")
        app.AUTH = cls.gate
        app.config.clear()
        app.config.update(
            app.validate_config(
                "openai", "gpt-4o-mini", "test-key", workspace=str(app.APP_DIR)
            )
        )
        cls.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        app.AUTH = cls.old_auth
        app.CONFIG_FILE = cls.old_config
        app.config.clear()
        app.config.update(cls.old_config_state)
        cls.directory.cleanup()

    def request(self, method, path, body=None, cookie=""):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=10
        )
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response, raw

    def login(self, username, password):
        response, raw = self.request(
            "POST", "/api/login", {"username": username, "password": password}
        )
        self.assertEqual(response.status, 200, raw)
        return (response.getheader("Set-Cookie") or "").split(";", 1)[0]

    def test_the_session_reports_role_and_permissions(self):
        cookie = self.login("ospite", "password-ospite")
        response, raw = self.request("GET", "/api/session", cookie=cookie)
        payload = json.loads(raw)
        self.assertEqual(response.status, 200)
        self.assertEqual(payload["username"], "ospite")
        self.assertEqual(payload["role"], "visitor")
        self.assertEqual(payload["permissions"], ["chat"])
        self.assertIn("permission_catalog", payload)

    def test_a_visitor_cannot_read_or_manage_users(self):
        cookie = self.login("ospite", "password-ospite")
        response, raw = self.request("GET", "/api/users", cookie=cookie)
        self.assertEqual(response.status, 403)
        self.assertIn("permesso", json.loads(raw)["error"])
        response, _ = self.request(
            "POST", "/api/users",
            {"action": "create", "username": "x", "password": "password-x",
             "role": "admin"},
            cookie=cookie,
        )
        self.assertEqual(response.status, 403)

    def test_an_admin_creates_and_edits_users(self):
        cookie = self.login("nokk", self.ADMIN_PASSWORD)
        response, raw = self.request(
            "POST", "/api/users",
            {"action": "create", "username": "luca", "password": "password-luca",
             "role": "user", "permissions": ["chat", "settings"]},
            cookie=cookie,
        )
        self.assertEqual(response.status, 200, raw)
        payload = json.loads(raw)
        self.assertTrue(payload["ok"])
        self.assertIn("luca", [user["username"] for user in payload["users"]])
        response, raw = self.request(
            "POST", "/api/users",
            {"action": "update", "username": "luca",
             "permissions": ["chat", "plugins"]},
            cookie=cookie,
        )
        self.assertEqual(response.status, 200, raw)
        luca = next(
            user for user in json.loads(raw)["users"]
            if user["username"] == "luca"
        )
        self.assertIn("plugins", luca["permissions"])
        self.assertNotIn("settings", luca["permissions"])
        response, raw = self.request(
            "POST", "/api/users", {"action": "delete", "username": "luca"},
            cookie=cookie,
        )
        self.assertEqual(response.status, 200, raw)

    def test_planner_and_bots_follow_their_own_permissions(self):
        admin = self.login("nokk", self.ADMIN_PASSWORD)
        response, raw = self.request(
            "POST", "/api/users",
            {"action": "update", "username": "marta",
             "permissions": ["chat", "settings", "memory"]},
            cookie=admin,
        )
        self.assertEqual(response.status, 200, raw)
        cookie = self.login("marta", "password-marta")
        response, raw = self.request("GET", "/api/planner", cookie=cookie)
        self.assertEqual(response.status, 403, raw)
        response, raw = self.request("GET", "/api/bots", cookie=cookie)
        self.assertEqual(response.status, 403, raw)

        response, raw = self.request(
            "POST", "/api/users",
            {"action": "update", "username": "marta",
             "permissions": ["chat", "planner", "settings", "memory"]},
            cookie=admin,
        )
        self.assertEqual(response.status, 200, raw)
        response, raw = self.request("GET", "/api/planner", cookie=cookie)
        self.assertEqual(response.status, 200, raw)
        self.assertIn("tasks", json.loads(raw))
        response, raw = self.request("GET", "/api/bots", cookie=cookie)
        self.assertEqual(response.status, 403, raw)

    def test_a_restricted_user_saves_only_the_allowed_fields(self):
        cookie = self.login("marta", "password-marta")
        with app.config_lock:
            before = app.config.copy()
        response, raw = self.request(
            "POST", "/api/config",
            {
                "system_prompt": "Rispondi breve.",
                "terminal_enabled": True,
                "approval_mode": "auto",
                "workspace": "/tmp",
                "provider": "openai",
            },
            cookie=cookie,
        )
        self.assertEqual(response.status, 200, raw)
        payload = json.loads(raw)
        self.assertIn("terminal_enabled", payload["locked"])
        self.assertIn("provider", payload["locked"])
        with app.config_lock:
            saved = app.config.copy()
        # Il prompt è personale: cambia per Marta, non per il server.
        self.assertEqual(saved["system_prompt"], before["system_prompt"])
        self.assertEqual(
            app.personal_data.overlay("marta")["system_prompt"],
            "Rispondi breve.",
        )
        self.assertFalse(saved["terminal_enabled"])
        self.assertEqual(saved["approval_mode"], before["approval_mode"])
        # Un altro utente non vede il prompt di Marta.
        other = self.login("ospite", "password-ospite")
        response, raw = self.request("GET", "/api/config", cookie=other)
        self.assertEqual(response.status, 200, raw)
        self.assertNotEqual(
            json.loads(raw)["system_prompt"], "Rispondi breve."
        )
        response, raw = self.request("GET", "/api/config", cookie=cookie)
        self.assertEqual(json.loads(raw)["system_prompt"], "Rispondi breve.")

    def make_job(self, user, status="complete"):
        job_id = uuid.uuid4().hex
        now = time.time()
        job = {
            "status": status,
            "created_at": now,
            "started_at": now,
            "updated_at": now,
            "user": user,
            "workspace": str(app.APP_DIR),
        }
        if status == "complete":
            job["finished_at"] = now
            job["reply"] = f"risposta di {user}"
        if status == "awaiting_approval":
            job["action"] = {
                "id": "a" * 32, "command": "echo", "workspace": str(app.APP_DIR),
            }
            job["approval_event"] = threading.Event()
            job["approved"] = None
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = job
        self.addCleanup(self.drop_job, job_id)
        return job_id

    def drop_job(self, job_id):
        with app.chat_jobs_lock:
            app.chat_jobs.pop(job_id, None)

    def test_jobs_and_exports_answer_only_to_their_owner(self):
        marta = self.login("marta", "password-marta")
        ospite = self.login("ospite", "password-ospite")
        admin = self.login("nokk", self.ADMIN_PASSWORD)
        marta_job = self.make_job("marta")

        response, raw = self.request(
            "GET", f"/api/jobs/{marta_job}", cookie=ospite
        )
        self.assertEqual(response.status, 404, raw)
        response, raw = self.request(
            "GET", f"/api/jobs/{marta_job}", cookie=admin
        )
        self.assertEqual(response.status, 404, raw)
        response, raw = self.request(
            "GET", f"/api/jobs/{marta_job}", cookie=marta
        )
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(json.loads(raw)["reply"], "risposta di marta")

        waiting = self.make_job("marta", "awaiting_approval")
        approval = {"action_id": "a" * 32, "approved": True}
        response, raw = self.request(
            "POST", f"/api/jobs/{waiting}/approval", approval, cookie=ospite
        )
        self.assertEqual(response.status, 404, raw)
        with app.chat_jobs_lock:
            self.assertIsNone(app.chat_jobs[waiting]["approved"])
        response, raw = self.request(
            "POST", f"/api/jobs/{waiting}/approval", approval, cookie=marta
        )
        self.assertEqual(response.status, 200, raw)
        with app.chat_jobs_lock:
            self.assertTrue(app.chat_jobs[waiting]["approved"])

        running = self.make_job("marta", "running")
        response, raw = self.request(
            "POST", f"/api/jobs/{running}/cancel", {}, cookie=ospite
        )
        self.assertEqual(response.status, 404, raw)
        with app.chat_jobs_lock:
            self.assertEqual(app.chat_jobs[running]["status"], "running")
        response, raw = self.request(
            "POST", f"/api/jobs/{running}/cancel", {}, cookie=marta
        )
        self.assertEqual(response.status, 200, raw)
        with app.chat_jobs_lock:
            self.assertEqual(app.chat_jobs[running]["status"], "cancelled")

        token = app.request_state.bind("marta")
        try:
            artifact = app.store_export("nota.txt", b"segreta", "text/plain")
        finally:
            app.request_state.unbind(token)
        self.addCleanup(app.exports.pop, artifact["id"], None)
        response, raw = self.request("GET", artifact["url"], cookie=ospite)
        self.assertEqual(response.status, 404, raw)
        response, raw = self.request("GET", artifact["url"], cookie=marta)
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(raw, b"segreta")

    def test_workspace_and_terminal_belong_to_each_user(self):
        marta = self.login("marta", "password-marta")
        ospite = self.login("ospite", "password-ospite")
        response, raw = self.request("GET", "/api/config", cookie=marta)
        self.assertEqual(response.status, 200, raw)
        marta_config = json.loads(raw)
        response, raw = self.request("GET", "/api/config", cookie=ospite)
        self.assertEqual(response.status, 200, raw)
        ospite_config = json.loads(raw)
        self.assertNotEqual(marta_config["workspace"], ospite_config["workspace"])
        self.assertIn("marta", marta_config["workspace"])
        self.assertIn("ospite", ospite_config["workspace"])
        self.assertTrue(Path(marta_config["workspace"]).is_dir())
        self.assertTrue(Path(ospite_config["workspace"]).is_dir())

        admin = self.login("nokk", self.ADMIN_PASSWORD)
        response, raw = self.request(
            "POST", "/api/users",
            {"action": "update", "username": "marta",
             "permissions": ["chat", "settings", "memory", "tools"]},
            cookie=admin,
        )
        self.assertEqual(response.status, 200, raw)
        response, raw = self.request(
            "POST", "/api/config",
            {"terminal_enabled": True, "approval_mode": "auto"},
            cookie=marta,
        )
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(json.loads(raw)["locked"], [])
        response, raw = self.request("GET", "/api/config", cookie=marta)
        self.assertTrue(json.loads(raw)["terminal_enabled"])
        response, raw = self.request("GET", "/api/config", cookie=ospite)
        self.assertFalse(json.loads(raw)["terminal_enabled"])
        self.addCleanup(
            self.request, "POST", "/api/users",
            {"action": "update", "username": "marta",
             "permissions": ["chat", "settings", "memory"]},
            cookie=admin,
        )

    def test_planner_items_stay_with_their_user(self):
        admin = self.login("nokk", self.ADMIN_PASSWORD)
        for username, permissions in (
            ("marta", ["chat", "planner", "settings", "memory"]),
            ("ospite", ["chat", "planner"]),
        ):
            response, raw = self.request(
                "POST", "/api/users",
                {"action": "update", "username": username,
                 "permissions": permissions},
                cookie=admin,
            )
            self.assertEqual(response.status, 200, raw)
        self.addCleanup(
            self.request, "POST", "/api/users",
            {"action": "update", "username": "ospite", "permissions": ["chat"]},
            cookie=admin,
        )
        self.addCleanup(
            self.request, "POST", "/api/users",
            {"action": "update", "username": "marta",
             "permissions": ["chat", "settings", "memory"]},
            cookie=admin,
        )

        marta = self.login("marta", "password-marta")
        ospite = self.login("ospite", "password-ospite")
        response, raw = self.request(
            "POST", "/api/planner",
            {"kind": "task", "action": "save", "title": "Compito di Marta",
             "completed": False},
            cookie=marta,
        )
        self.assertEqual(response.status, 200, raw)
        response, raw = self.request("GET", "/api/planner", cookie=marta)
        self.assertIn(
            "Compito di Marta",
            [item["title"] for item in json.loads(raw)["tasks"]],
        )
        response, raw = self.request("GET", "/api/planner", cookie=ospite)
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(json.loads(raw)["tasks"], [])

    def test_compaction_endpoint_shortens_a_long_chat(self):
        cookie = self.login("ospite", "password-ospite")
        messages = []
        for index in range(40):
            role = "user" if index % 2 == 0 else "assistant"
            messages.append({
                "role": role,
                "content": f"Messaggio numero {index} " + ("dettaglio " * 120),
            })
        response, raw = self.request(
            "POST", "/api/chat/compact",
            {"messages": messages, "budget": 4000, "threshold": 50},
            cookie=cookie,
        )
        payload = json.loads(raw)
        self.assertEqual(response.status, 200, raw)
        self.assertTrue(payload["compacted"])
        self.assertGreater(payload["removed"], 0)
        self.assertLess(payload["tokens_after"], payload["tokens_before"])
        compacted = payload["messages"]
        self.assertEqual(compacted[0], messages[0])
        self.assertEqual(compacted[-1], messages[-1])


class CompactionTests(unittest.TestCase):
    def test_a_short_conversation_is_left_alone(self):
        messages = [
            {"role": "user", "content": "Ciao"},
            {"role": "assistant", "content": "Ciao!"},
        ]
        result = app.compact_chat_messages(messages, 8000)
        self.assertFalse(result["compacted"])
        self.assertEqual(result["messages"], messages)

    def test_the_first_request_and_the_recent_tail_survive(self):
        messages = [{"role": "user", "content": "Prima richiesta importante"}]
        for index in range(30):
            role = "assistant" if index % 2 == 0 else "user"
            messages.append({
                "role": role,
                "content": f"Turno {index} " + ("contenuto " * 100),
            })
        result = app.compact_chat_messages(
            messages, 3000, threshold_percent=60, keep_recent=6
        )
        self.assertTrue(result["compacted"])
        self.assertEqual(result["messages"][0], messages[0])
        self.assertEqual(result["messages"][-1], messages[-1])
        self.assertLessEqual(result["tokens_after"], 3000)
        summary = result["messages"][1]
        self.assertEqual(summary["role"], "assistant")
        self.assertIn("Riepilogo compatto", summary["content"])

    def test_force_compacts_even_below_the_threshold(self):
        messages = [{"role": "user", "content": "Prima"}]
        for index in range(12):
            messages.append({
                "role": "user" if index % 2 else "assistant",
                "content": f"Nota {index} con un po' di testo.",
            })
        result = app.compact_chat_messages(messages, 50000, force=True)
        self.assertTrue(result["compacted"])
        self.assertGreater(result["removed"], 0)

    def test_the_threshold_is_validated(self):
        with self.assertRaises(ValueError):
            app.validate_config(
                "openai", "gpt-4o-mini", "key", workspace=str(app.APP_DIR),
                auto_compact_threshold=10,
            )
        with self.assertRaises(ValueError):
            app.validate_config(
                "openai", "gpt-4o-mini", "key", workspace=str(app.APP_DIR),
                auto_compact="yes",
            )


if __name__ == "__main__":
    unittest.main()
