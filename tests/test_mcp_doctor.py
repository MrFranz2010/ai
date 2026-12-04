import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
import web_auth


FAKE_SERVER = r'''
import json
import sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    request_id = message.get("id")
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fake", "version": "1"},
        }
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        result = {"tools": [{
            "name": "echo",
            "description": "Ripete il testo.",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        }]}
    else:
        result = {}
    if request_id is not None:
        print(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}))
        sys.stdout.flush()
'''


class DoctorReportTests(unittest.TestCase):
    def test_the_report_covers_the_main_areas(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old_config_file = app.CONFIG_FILE
            old_config = dict(app.config)
            app.CONFIG_FILE = root / "config.json"
            with app.config_lock:
                app.config.update({
                    "provider": "openai",
                    "model": "gpt-4o-mini",
                    "api_key": "chiave-di-prova",
                    "workspace": str(root),
                    "terminal_enabled": False,
                    "mcp_servers": [],
                    "claude_plugins": [],
                    "plugin_sources": [],
                })
            try:
                report = app.build_doctor_report()
            finally:
                with app.config_lock:
                    app.config.clear()
                    app.config.update(old_config)
                app.CONFIG_FILE = old_config_file
        names = [check["name"] for check in report["checks"]]
        for expected in (
            "Versione", "Configurazione", "Provider AI", "Accesso",
            "Cartella di lavoro", "Server MCP", "Terminale", "Plugin", "Disco",
        ):
            self.assertIn(expected, names)
        provider = next(
            check for check in report["checks"] if check["name"] == "Provider AI"
        )
        self.assertEqual(provider["status"], "ok")
        self.assertIsInstance(report["errors"], int)
        self.assertIsInstance(report["warnings"], int)
        for check in report["checks"]:
            self.assertIn(check["status"], {"ok", "warning", "error"})

    def test_a_missing_provider_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            old_config_file = app.CONFIG_FILE
            old_config = dict(app.config)
            app.CONFIG_FILE = Path(directory) / "config.json"
            with app.config_lock:
                app.config.update({
                    "provider": None,
                    "model": None,
                    "api_key": None,
                    "workspace": directory,
                })
            try:
                report = app.build_doctor_report()
            finally:
                with app.config_lock:
                    app.config.clear()
                    app.config.update(old_config)
                app.CONFIG_FILE = old_config_file
        provider = next(
            check for check in report["checks"] if check["name"] == "Provider AI"
        )
        self.assertEqual(provider["status"], "warning")


class McpPanelRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.old_config_file = app.CONFIG_FILE
        cls.old_config = dict(app.config)
        cls.old_auth = app.AUTH
        app.CONFIG_FILE = cls.root / "config.json"
        with app.config_lock:
            app.config["mcp_servers"] = []
        app.AUTH = web_auth.AuthGate(state_file=None, username="nokk")
        cls.script = cls.root / "fake_mcp.py"
        cls.script.write_text(FAKE_SERVER, encoding="utf-8")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        with app.config_lock:
            app.config.clear()
            app.config.update(cls.old_config)
        app.CONFIG_FILE = cls.old_config_file
        app.AUTH = cls.old_auth
        cls.directory.cleanup()

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=30
        )
        payload = None
        headers = {}
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response, raw

    def test_add_list_test_and_remove_a_server(self):
        response, raw = self.request("POST", "/api/mcp", {
            "action": "add",
            "name": "prova",
            "command": sys.executable,
            "args": [str(self.script)],
            "env": "TOKEN=segreto\nALTRA=valore",
        })
        self.assertEqual(response.status, 200, raw)
        servers = json.loads(raw)["servers"]
        self.assertEqual([server["name"] for server in servers], ["prova"])
        self.assertEqual(servers[0]["env_keys"], ["ALTRA", "TOKEN"])
        self.assertNotIn("segreto", raw.decode("utf-8"))

        response, raw = self.request("GET", "/api/mcp")
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(len(json.loads(raw)["servers"]), 1)

        response, raw = self.request(
            "POST", "/api/mcp", {"action": "test", "name": "prova"}
        )
        self.assertEqual(response.status, 200, raw)
        result = json.loads(raw)
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["tools"], ["echo"])

        saved = json.loads(app.CONFIG_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["mcp_servers"][0]["name"], "prova")
        self.assertEqual(saved["mcp_servers"][0]["env"]["TOKEN"], "segreto")

        response, raw = self.request(
            "POST", "/api/mcp", {"action": "remove", "name": "prova"}
        )
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(json.loads(raw)["servers"], [])

    def test_a_duplicate_or_invalid_server_is_rejected(self):
        response, raw = self.request("POST", "/api/mcp", {
            "action": "add",
            "name": "bad name",
            "command": "echo",
        })
        self.assertEqual(response.status, 400, raw)
        response, raw = self.request("POST", "/api/mcp", {
            "action": "remove",
            "name": "manca",
        })
        self.assertEqual(response.status, 400, raw)

    def test_the_doctor_endpoint_reports_the_checks(self):
        response, raw = self.request("GET", "/api/doctor")
        self.assertEqual(response.status, 200, raw)
        report = json.loads(raw)
        names = [check["name"] for check in report["checks"]]
        self.assertIn("Versione", names)
        self.assertIn("Disco", names)


if __name__ == "__main__":
    unittest.main()
