import json
import tempfile
import unittest
from pathlib import Path

import app
from claude_plugins import PluginError, load_claude_plugins, normalize_claude_plugins


SKILL = """---
name: pdf
description: Estrarre testo dai PDF.
---

# Istruzioni

Leggi il PDF e riassumi il contenuto.
"""


class ClaudePluginTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.plugin = self.root / "documenti"
        manifest = self.plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            json.dumps({
                "name": "documenti",
                "version": "1.0.0",
                "description": "Plugin per i PDF",
            }),
            encoding="utf-8",
        )
        skill = self.plugin / "skills" / "pdf"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(SKILL, encoding="utf-8")
        command = self.plugin / "commands" / "review"
        command.mkdir(parents=True)
        (command / "pr.md").write_text(
            "---\ndescription: Rivede una pull request.\n---\nControlla il diff.\n",
            encoding="utf-8",
        )
        agents = self.plugin / "agents"
        agents.mkdir()
        (agents / "helper.md").write_text(
            "---\nname: helper\ndescription: Agente di supporto.\n---\nAiuta.\n",
            encoding="utf-8",
        )
        (self.plugin / ".mcp.json").write_text(
            json.dumps({
                "mcpServers": {
                    "docs": {
                        "command": "npx",
                        "args": ["-y", "docs-server"],
                        "env": {"TOKEN": "segreto"},
                    }
                }
            }),
            encoding="utf-8",
        )

    def tearDown(self):
        self.directory.cleanup()

    def test_reads_skills_commands_agents_and_mcp_servers(self):
        catalog = load_claude_plugins([str(self.plugin)])
        self.assertTrue(catalog)
        self.assertEqual([plugin["name"] for plugin in catalog.plugins], ["documenti"])
        self.assertEqual(
            sorted(catalog.items),
            ["agent:helper", "command:review:pr", "skill:pdf"],
        )
        skill = catalog.read("skill:pdf")
        self.assertIn("Leggi il PDF", skill["content"])
        self.assertEqual(skill["description"], "Estrarre testo dai PDF.")
        self.assertEqual(skill["plugin"], "documenti")
        self.assertEqual(catalog.mcp_servers[0]["name"], "docs")
        self.assertEqual(catalog.mcp_servers[0]["args"], ["-y", "docs-server"])
        self.assertEqual(catalog.read("pdf")["id"], "skill:pdf")
        with self.assertRaises(PluginError):
            catalog.read("skill:inesistente")

    def test_a_marketplace_folder_lists_the_plugins_inside_it(self):
        catalog = load_claude_plugins([str(self.root)])
        self.assertEqual([plugin["name"] for plugin in catalog.plugins], ["documenti"])
        prompt = catalog.prompt()
        self.assertIn('skill "pdf"', prompt)
        self.assertIn("claude_plugin", prompt)
        self.assertIn("1 server MCP", prompt)

    def test_broken_plugins_do_not_block_the_others(self):
        broken = self.root / "rotto"
        broken.mkdir()
        catalog = load_claude_plugins([str(broken), str(self.plugin)])
        self.assertEqual(len(catalog.plugins), 1)
        self.assertIn("skill:pdf", catalog.items)
        self.assertEqual(load_claude_plugins([]).prompt(), "")
        self.assertIn("lista", load_claude_plugins("x").warnings[0])

    def test_normalization_rejects_relative_and_missing_paths(self):
        with self.assertRaises(PluginError):
            normalize_claude_plugins(["relativo"])
        with self.assertRaises(PluginError):
            normalize_claude_plugins([str(self.root / "manca")])
        with self.assertRaises(PluginError):
            normalize_claude_plugins("non-una-lista")
        self.assertEqual(normalize_claude_plugins(None), [])

    def test_the_config_keeps_the_plugin_folders(self):
        saved = app.validate_config(
            "openai",
            "gpt-4o-mini",
            "chiave-di-prova",
            claude_plugins=[str(self.plugin)],
        )
        self.assertEqual(saved["claude_plugins"], [str(self.plugin.resolve())])
        with self.assertRaises(ValueError):
            app.validate_config(
                "openai", "gpt-4o-mini", "chiave-di-prova",
                claude_plugins=["percorso-relativo"],
            )

    def test_the_assistant_tool_lists_and_reads_plugin_items(self):
        self.assertIn(
            "claude_plugin", {tool["name"] for tool in app.APP_TOOLS}
        )
        with app.config_lock:
            original = app.config.get("claude_plugins")
            app.config["claude_plugins"] = [str(self.plugin)]
        try:
            listing = app.execute_app_tool("claude_plugin", {"action": "list"})
            self.assertEqual(listing["plugins"][0]["name"], "documenti")
            self.assertIn(
                "skill:pdf", {item["id"] for item in listing["items"]}
            )
            content = app.execute_app_tool(
                "claude_plugin", {"action": "read", "name": "skill:pdf"}
            )
            self.assertIn("Leggi il PDF", content["content"])
            with self.assertRaises(ValueError):
                app.execute_app_tool(
                    "claude_plugin", {"action": "read", "name": "skill:nope"}
                )
            with self.assertRaises(ValueError):
                app.execute_app_tool("claude_plugin", {"action": "delete"})
        finally:
            with app.config_lock:
                app.config["claude_plugins"] = original


if __name__ == "__main__":
    unittest.main()
