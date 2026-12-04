import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
import plugin_store
import web_auth


def build_marketplace(root, name="test-market", plugin="demo"):
    market = Path(root)
    manifest = market / ".claude-plugin" / "marketplace.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps({
            "name": name,
            "owner": {"name": "Test"},
            "plugins": [{
                "name": plugin,
                "source": f"./plugins/{plugin}",
                "description": "Plugin di prova",
                "version": "1.0.0",
            }],
        }),
        encoding="utf-8",
    )
    plugin_dir = market / "plugins" / plugin
    manifest = plugin_dir / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps({
            "name": plugin,
            "version": "1.0.0",
            "description": "Plugin di prova",
        }),
        encoding="utf-8",
    )
    skill = plugin_dir / "skills" / plugin
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Skill di prova.\n---\n\nFai una cosa.\n",
        encoding="utf-8",
    )
    return market


class PluginStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.market = build_marketplace(self.root / "market")
        self.store = self.root / "store"

    def tearDown(self):
        self.directory.cleanup()

    def test_sources_accept_urls_and_existing_folders(self):
        self.assertEqual(
            plugin_store.normalize_plugin_sources(["https://example.com/market"]),
            ["https://example.com/market"],
        )
        self.assertEqual(
            plugin_store.normalize_plugin_sources([str(self.market)]),
            [str(self.market.resolve())],
        )
        for value in (
            "percorso-relativo",
            str(self.root / "manca"),
            "https://utente:segreto@example.com/market",
            "ftp://example.com/market",
        ):
            with self.subTest(value=value):
                with self.assertRaises(plugin_store.PluginStoreError):
                    plugin_store.normalize_plugin_sources([value])
        with self.assertRaises(plugin_store.PluginStoreError):
            plugin_store.normalize_plugin_sources(
                [str(self.market)] * (plugin_store.MAX_SOURCES + 1)
            )

    def test_plugin_names_cannot_escape_the_store(self):
        for name in ("../fuori", "con spazio", "", ".nascosto", "a" * 90):
            with self.subTest(name=name):
                with self.assertRaises(plugin_store.PluginStoreError):
                    plugin_store.safe_plugin_name(name)

    def test_snapshot_lists_marketplace_plugins(self):
        snapshot = plugin_store.store_snapshot([str(self.market)], root=self.store)
        self.assertEqual(snapshot["sources"], [str(self.market.resolve())])
        marketplace = snapshot["marketplaces"][0]
        self.assertEqual(marketplace["name"], "test-market")
        self.assertEqual(marketplace["error"], "")
        self.assertEqual([item["name"] for item in marketplace["plugins"]], ["demo"])
        self.assertFalse(marketplace["plugins"][0]["installed"])
        self.assertEqual(snapshot["installed"], [])

    def test_a_broken_source_reports_an_error_without_breaking_the_store(self):
        broken = self.root / "senza-manifest"
        broken.mkdir()
        snapshot = plugin_store.store_snapshot([str(broken)], root=self.store)
        self.assertIn("marketplace.json", snapshot["marketplaces"][0]["error"])

    def test_install_and_uninstall_a_plugin(self):
        path = plugin_store.install_plugin(str(self.market), "demo", root=self.store)
        self.assertEqual(path, str(self.store / "demo"))
        self.assertTrue((Path(path) / ".claude-plugin" / "plugin.json").is_file())
        self.assertTrue((Path(path) / "skills" / "demo" / "SKILL.md").is_file())
        with self.assertRaises(plugin_store.PluginStoreError):
            plugin_store.install_plugin(str(self.market), "demo", root=self.store)
        installed = plugin_store.installed_plugins(root=self.store)
        self.assertEqual([item["name"] for item in installed], ["demo"])
        self.assertEqual(installed[0]["version"], "1.0.0")
        plugin_store.uninstall_plugin("demo", root=self.store)
        self.assertFalse((self.store / "demo").exists())
        self.assertEqual(plugin_store.installed_plugins(root=self.store), [])

    def bump_marketplace_version(self, version):
        manifest = self.market / ".claude-plugin" / "marketplace.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["plugins"][0]["version"] = version
        manifest.write_text(json.dumps(data), encoding="utf-8")
        plugin_manifest = (
            self.market / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
        )
        plugin = json.loads(plugin_manifest.read_text(encoding="utf-8"))
        plugin["version"] = version
        plugin_manifest.write_text(json.dumps(plugin), encoding="utf-8")
        return plugin_manifest

    def test_an_installed_plugin_reports_and_applies_updates(self):
        plugin_store.install_plugin(str(self.market), "demo", root=self.store)
        self.assertFalse(
            plugin_store.store_snapshot([str(self.market)], root=self.store)[
                "installed"
            ][0]["update_available"]
        )
        manifest = self.bump_marketplace_version("2.0.0")
        snapshot = plugin_store.store_snapshot([str(self.market)], root=self.store)
        self.assertEqual(snapshot["update_count"], 1)
        self.assertEqual(snapshot["installed"][0]["version"], "1.0.0")
        self.assertEqual(snapshot["installed"][0]["latest_version"], "2.0.0")
        self.assertTrue(snapshot["installed"][0]["update_available"])

        plugin_store.update_plugin("demo", root=self.store)
        installed = plugin_store.installed_plugins(root=self.store)[0]
        self.assertEqual(installed["version"], "2.0.0")
        self.assertEqual(
            json.loads(manifest.read_text(encoding="utf-8"))["version"], "2.0.0"
        )
        snapshot = plugin_store.store_snapshot([str(self.market)], root=self.store)
        self.assertEqual(snapshot["update_count"], 0)
        self.assertFalse(snapshot["installed"][0]["update_available"])

    def test_a_plugin_outside_the_store_cannot_be_updated(self):
        outside = self.root / "manuale" / ".claude-plugin" / "plugin.json"
        outside.parent.mkdir(parents=True)
        outside.write_text(json.dumps({"name": "manuale"}), encoding="utf-8")
        with self.assertRaises(plugin_store.PluginStoreError):
            plugin_store.update_plugin("sconosciuto", root=self.store)

    def test_unknown_and_unsupported_plugins_are_rejected(self):
        with self.assertRaises(plugin_store.PluginStoreError):
            plugin_store.install_plugin(str(self.market), "altro", root=self.store)
        manifest = self.market / ".claude-plugin" / "marketplace.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["plugins"].append({"name": "npm-plugin", "source": {"source": "npm", "package": "x"}})
        manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(plugin_store.PluginStoreError):
            plugin_store.install_plugin(str(self.market), "npm-plugin", root=self.store)
        self.assertEqual(plugin_store.installed_plugins(root=self.store), [])


class PluginStoreRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.old_config_file = app.CONFIG_FILE
        cls.old_config = dict(app.config)
        cls.old_store = plugin_store.STORE_DIR
        cls.old_auth = app.AUTH
        app.CONFIG_FILE = cls.root / "config.json"
        plugin_store.STORE_DIR = cls.root / "store"
        with app.config_lock:
            app.config["claude_plugins"] = []
            app.config["plugin_sources"] = []
        app.AUTH = web_auth.AuthGate(state_file=None, username="nokk")
        cls.market = build_marketplace(cls.root / "market")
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
        plugin_store.STORE_DIR = cls.old_store
        app.AUTH = cls.old_auth
        cls.directory.cleanup()

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=20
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

    def test_the_store_installs_and_removes_plugins(self):
        source = str(self.market)
        response, raw = self.request(
            "POST", "/api/plugins", {"action": "add_source", "source": source}
        )
        self.assertEqual(response.status, 200, raw)
        self.assertIn(str(self.market.resolve()), json.loads(raw)["sources"])

        response, raw = self.request("GET", "/api/plugins")
        self.assertEqual(response.status, 200, raw)
        snapshot = json.loads(raw)
        plugin = snapshot["marketplaces"][0]["plugins"][0]
        self.assertEqual(plugin["name"], "demo")
        self.assertFalse(plugin["installed"])

        response, raw = self.request(
            "POST", "/api/plugins",
            {"action": "install", "source": source, "name": "demo"},
        )
        self.assertEqual(response.status, 200, raw)
        snapshot = json.loads(raw)
        self.assertEqual([item["name"] for item in snapshot["installed"]], ["demo"])
        saved = json.loads(app.CONFIG_FILE.read_text(encoding="utf-8"))
        self.assertIn(str(plugin_store.STORE_DIR / "demo"), saved["claude_plugins"])

        manifest = self.market / ".claude-plugin" / "marketplace.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["plugins"][0]["version"] = "2.0.0"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        plugin_manifest = (
            self.market / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
        )
        plugin_data = json.loads(plugin_manifest.read_text(encoding="utf-8"))
        plugin_data["version"] = "2.0.0"
        plugin_manifest.write_text(json.dumps(plugin_data), encoding="utf-8")

        response, raw = self.request(
            "POST", "/api/plugins", {"action": "update", "name": "demo"}
        )
        self.assertEqual(response.status, 200, raw)
        updated = json.loads(raw)["installed"][0]
        self.assertEqual(updated["version"], "2.0.0")
        self.assertFalse(updated["update_available"])

        response, raw = self.request(
            "POST", "/api/plugins", {"action": "uninstall", "name": "demo"}
        )
        self.assertEqual(response.status, 200, raw)
        self.assertEqual(json.loads(raw)["installed"], [])
        saved = json.loads(app.CONFIG_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["claude_plugins"], [])

    def test_a_relative_source_is_rejected(self):
        response, raw = self.request(
            "POST", "/api/plugins",
            {"action": "add_source", "source": "marketplace-locale"},
        )
        self.assertEqual(response.status, 400)
        self.assertIn("assoluto", json.loads(raw)["error"])

    def test_an_unknown_action_is_rejected(self):
        response, raw = self.request(
            "POST", "/api/plugins", {"action": "explode"}
        )
        self.assertEqual(response.status, 400)
        self.assertIn("non valida", json.loads(raw)["error"])


if __name__ == "__main__":
    unittest.main()
