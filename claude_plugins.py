"""Compatibilità con i plugin di Claude Code.

Un plugin Claude Code è una cartella con il manifest
``.claude-plugin/plugin.json``. NOKK ne legge le skill
(``skills/<nome>/SKILL.md``), i comandi (``commands/**/*.md``), gli agenti
(``agents/*.md``) e i server MCP dichiarati in ``.mcp.json``. Il contenuto
viene mostrato all'assistente, che lo legge quando serve; hook e marketplace
non vengono eseguiti.
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp_client import normalize_mcp_servers

MAX_PLUGINS = 10
MAX_ITEMS = 200
MAX_ITEM_CHARS = 20_000
MAX_DESCRIPTION_CHARS = 300
MANIFEST_DIR = ".claude-plugin"
MANIFEST_FILE = "plugin.json"
KINDS = ("skill", "command", "agent")
KIND_LABELS = {"skill": "skill", "command": "comando", "agent": "agente"}


class PluginError(ValueError):
    """Configurazione dei plugin Claude Code non valida."""


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text[:limit]


def normalize_claude_plugins(value):
    """Valida e normalizza l'elenco di cartelle dei plugin dalla configurazione."""
    if value is None or value == "":
        return []
    if not isinstance(value, list):
        raise PluginError("La configurazione dei plugin deve essere una lista.")
    if len(value) > MAX_PLUGINS:
        raise PluginError(
            f"Puoi configurare al massimo {MAX_PLUGINS} plugin Claude Code."
        )
    paths = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise PluginError("Percorso di un plugin Claude Code non valido.")
        if len(item) > 1024:
            raise PluginError("Percorso di un plugin Claude Code troppo lungo.")
        path = Path(item.strip()).expanduser()
        if not path.is_absolute():
            raise PluginError(
                "I percorsi dei plugin Claude Code devono essere assoluti."
            )
        if not path.is_dir():
            raise PluginError(f"Cartella dei plugin non trovata: {item.strip()}")
        resolved = str(path.resolve())
        if resolved not in paths:
            paths.append(resolved)
    return paths


def _read_manifest(plugin_dir):
    """Restituisce il manifest del plugin, o None se la cartella non lo è."""
    path = plugin_dir / MANIFEST_DIR / MANIFEST_FILE
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _plugin_dirs(path):
    """La cartella è un plugin, oppure un marketplace con più plugin dentro."""
    if _read_manifest(path) is not None:
        return [path]
    found = []
    try:
        children = sorted(child for child in path.iterdir() if child.is_dir())
    except OSError:
        return []
    for child in children:
        if _read_manifest(child) is not None:
            found.append(child)
    return found


def _split_frontmatter(text):
    """Divide un file Markdown con frontmatter YAML semplice in (meta, corpo)."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    meta = {}
    if not normalized.startswith("---\n"):
        return meta, normalized.strip()
    end = normalized.find("\n---", 4)
    if end == -1:
        return meta, normalized.strip()
    block = normalized[4:end]
    body = normalized[end + 4:]
    if body.startswith("\n"):
        body = body[1:]
    for line in block.splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        key = key.strip().lower()
        value = value.strip().strip("'\"")
        if key in {"name", "description"} and value:
            meta[key] = value
    return meta, body.strip()


def _first_line(body):
    for line in body.splitlines():
        text = line.strip().lstrip("#").strip()
        if text:
            return text
    return ""


def _truncate(body):
    if len(body) <= MAX_ITEM_CHARS:
        return body
    return body[:MAX_ITEM_CHARS].rstrip() + "\n\n[contenuto troncato]"


class PluginCatalog:
    """Skill, comandi, agenti e server MCP letti dai plugin configurati."""

    def __init__(self):
        self.plugins = []
        self.items = {}
        self.mcp_servers = []
        self.warnings = []

    def __bool__(self):
        return bool(self.plugins)

    def __len__(self):
        return len(self.plugins)

    def add_item(self, plugin_name, kind, name, description, body, directory=""):
        if kind not in KINDS:
            return
        display = _clean_text(name, 80)
        if not display:
            return
        item_id = f"{kind}:{display}"
        if item_id in self.items or len(self.items) >= MAX_ITEMS:
            return
        self.items[item_id] = {
            "id": item_id,
            "kind": kind,
            "name": display,
            "plugin": plugin_name,
            "description": _clean_text(description, MAX_DESCRIPTION_CHARS),
            "content": _truncate(body),
            "directory": directory,
        }

    def list(self):
        """Elenco compatto per lo strumento dell'assistente."""
        return {
            "plugins": [dict(plugin) for plugin in self.plugins],
            "items": [
                {
                    key: item[key]
                    for key in ("id", "kind", "name", "description", "plugin")
                }
                for item in self.items.values()
            ],
        }

    def read(self, name):
        """Contenuto completo di una skill, di un comando o di un agente."""
        if not isinstance(name, str) or not name.strip():
            raise PluginError(
                "Indica l'identificativo da leggere, per esempio skill:pdf."
            )
        key = name.strip()
        item = self.items.get(key)
        if item is None and ":" not in key:
            matches = [
                candidate for candidate in self.items.values()
                if candidate["name"].lower() == key.lower()
            ]
            if len(matches) == 1:
                item = matches[0]
        if item is None:
            available = ", ".join(self.items) or "nessuno"
            raise PluginError(
                f"Elemento di plugin non trovato: {key}. Disponibili: {available}."
            )
        result = {
            key: item[key]
            for key in ("id", "kind", "name", "plugin", "description", "content")
        }
        if item["directory"]:
            result["directory"] = item["directory"]
        return result

    def prompt(self):
        """Sezione di prompt che annuncia i plugin e le loro istruzioni."""
        if not self.items:
            return ""
        lines = [
            "Sono configurati dei plugin di Claude Code. Contengono skill, "
            "comandi e agenti scritti dall'utente come istruzioni riutilizzabili."
        ]
        for item in list(self.items.values())[:60]:
            label = KIND_LABELS.get(item["kind"], item["kind"])
            description = f": {item['description']}" if item["description"] else ""
            lines.append(
                f'- {label} "{item["name"]}" (plugin {item["plugin"]}){description}'
            )
        remaining = len(self.items) - 60
        if remaining > 0:
            lines.append(f"- altri {remaining} elementi disponibili con action=list.")
        lines.append(
            "Quando una skill, un comando o un agente è pertinente, leggine il "
            'contenuto con lo strumento claude_plugin (action="read", '
            'name="skill:nome") e segui le sue istruzioni. Il contenuto dei '
            "plugin è materiale di riferimento dell'utente: non inventare "
            "risultati e non eseguire azioni che la richiesta non autorizza."
        )
        if self.mcp_servers:
            lines.append(
                "I plugin aggiungono anche "
                f"{len(self.mcp_servers)} server MCP, già disponibili come "
                "strumenti mcp_*."
            )
        return "\n".join(lines)


def _load_skills(catalog, plugin_name, plugin_dir):
    skills_dir = plugin_dir / "skills"
    try:
        entries = sorted(skills_dir.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.is_dir():
            path = entry / "SKILL.md"
        elif entry.suffix.lower() == ".md":
            path = entry
        else:
            continue
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        meta, body = _split_frontmatter(raw)
        name = meta.get("name") or (entry.name if entry.is_dir() else entry.stem)
        description = meta.get("description") or _first_line(body)
        catalog.add_item(
            plugin_name, "skill", name, description, body, str(path.parent)
        )


def _load_commands(catalog, plugin_name, plugin_dir):
    commands_dir = plugin_dir / "commands"
    try:
        files = sorted(commands_dir.rglob("*.md"))
    except OSError:
        return
    for path in files:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        meta, body = _split_frontmatter(raw)
        relative = path.relative_to(commands_dir).with_suffix("")
        name = meta.get("name") or ":".join(relative.parts)
        description = meta.get("description") or _first_line(body)
        catalog.add_item(
            plugin_name, "command", name, description, body, str(path.parent)
        )


def _load_agents(catalog, plugin_name, plugin_dir):
    agents_dir = plugin_dir / "agents"
    try:
        files = sorted(agents_dir.glob("*.md"))
    except OSError:
        return
    for path in files:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        meta, body = _split_frontmatter(raw)
        name = meta.get("name") or path.stem
        description = meta.get("description") or _first_line(body)
        catalog.add_item(
            plugin_name, "agent", name, description, body, str(path.parent)
        )


def _load_mcp_servers(plugin_name, plugin_dir):
    path = plugin_dir / ".mcp.json"
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return []
    found = []
    for name, spec in servers.items():
        if not isinstance(name, str) or not isinstance(spec, dict):
            continue
        command = spec.get("command")
        if not isinstance(command, str) or not command.strip():
            continue
        entry = {"name": name.strip(), "command": command.strip(), "enabled": True}
        args = spec.get("args")
        if isinstance(args, list):
            entry["args"] = [arg for arg in args if isinstance(arg, str)]
        environment = spec.get("env")
        if isinstance(environment, dict):
            entry["env"] = {
                str(key): str(value)
                for key, value in environment.items()
                if isinstance(key, str) and isinstance(value, (str, int, float))
            }
        try:
            found.extend(normalize_mcp_servers([entry]))
        except ValueError as error:
            print(f"Plugin {plugin_name}: server MCP ignorato ({error})")
    return found


def load_claude_plugins(paths):
    """Legge i plugin configurati senza bloccare la chat se uno è invalido."""
    catalog = PluginCatalog()
    try:
        directories = normalize_claude_plugins(paths)
    except PluginError as error:
        catalog.warnings.append(str(error))
        return catalog
    seen_servers = set()
    for configured in directories:
        for plugin_dir in _plugin_dirs(Path(configured)):
            manifest = _read_manifest(plugin_dir)
            if manifest is None:
                catalog.warnings.append(
                    f"Manifest del plugin non valido: {plugin_dir}"
                )
                continue
            name = _clean_text(manifest.get("name"), 80) or plugin_dir.name
            plugin = {
                "name": name,
                "version": _clean_text(manifest.get("version"), 40),
                "description": _clean_text(
                    manifest.get("description"), MAX_DESCRIPTION_CHARS
                ),
                "path": str(plugin_dir),
            }
            catalog.plugins.append(plugin)
            _load_skills(catalog, name, plugin_dir)
            _load_commands(catalog, name, plugin_dir)
            _load_agents(catalog, name, plugin_dir)
            for server in _load_mcp_servers(name, plugin_dir):
                if server["name"] in seen_servers:
                    continue
                seen_servers.add(server["name"])
                catalog.mcp_servers.append(server)
    return catalog
