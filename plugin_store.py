"""Store dei plugin di Claude Code per NOKK.

Legge i marketplace (una cartella o un repository con
``.claude-plugin/marketplace.json``), elenca i plugin disponibili e li
installa nella cartella ``plugins/`` accanto a NOKK copiando la cartella del
plugin. L'installazione non attiva nulla da sola: la cartella installata va
aggiunta a ``claude_plugins``, cosa che fa il server quando la richiesta
arriva dalla pagina Impostazioni.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

STORE_DIR = Path(__file__).resolve().parent / "plugins"
CACHE_DIR_NAME = ".marketplaces"
RECORDS_FILE = ".installed.json"
MAX_SOURCES = 10
MAX_SOURCE_LENGTH = 1000
CLONE_TIMEOUT_SECONDS = 90
MAX_MARKETPLACE_PLUGINS = 200
PLUGIN_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
MANIFEST_DIR = ".claude-plugin"
MANIFEST_FILE = "plugin.json"
MARKETPLACE_FILE = "marketplace.json"


class PluginStoreError(ValueError):
    """Errore dello store, con un messaggio mostrabile all'utente."""


def _clean_text(value, limit=300):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def normalize_source(value):
    """Normalizza una sorgente: URL http(s) senza credenziali o cartella locale."""
    if not isinstance(value, str) or not value.strip():
        raise PluginStoreError("Indica l'indirizzo del marketplace.")
    text = value.strip()
    if len(text) > MAX_SOURCE_LENGTH:
        raise PluginStoreError("L'indirizzo del marketplace è troppo lungo.")
    looks_local = text.startswith(("/", "./", "../", "~/"))
    parts = urlsplit(text)
    if looks_local or (not parts.scheme and not parts.netloc):
        path = Path(text).expanduser()
        if not path.is_absolute():
            raise PluginStoreError(
                "La cartella del marketplace deve avere un percorso assoluto."
            )
        if not path.is_dir():
            raise PluginStoreError(f"Cartella del marketplace non trovata: {text}")
        return str(path.resolve())
    if parts.scheme not in {"https", "http"} or not parts.netloc:
        raise PluginStoreError(
            "Usa un indirizzo https:// del marketplace o una cartella locale."
        )
    if parts.username or parts.password:
        raise PluginStoreError(
            "Non inserire credenziali nell'indirizzo del marketplace."
        )
    return text


def normalize_plugin_sources(value):
    """Valida e normalizza l'elenco delle sorgenti dei plugin."""
    if value is None or value == "":
        return []
    if not isinstance(value, list):
        raise PluginStoreError("Le sorgenti dei plugin devono essere una lista.")
    if len(value) > MAX_SOURCES:
        raise PluginStoreError(
            f"Puoi configurare al massimo {MAX_SOURCES} sorgenti di plugin."
        )
    sources = []
    for item in value:
        source = normalize_source(item)
        if source not in sources:
            sources.append(source)
    return sources


def safe_plugin_name(name):
    """Nome di plugin accettato anche come nome di cartella."""
    if not isinstance(name, str):
        raise PluginStoreError("Nome del plugin non valido.")
    text = name.strip()
    if not PLUGIN_NAME_PATTERN.fullmatch(text):
        raise PluginStoreError(
            "Il nome del plugin può contenere solo lettere, numeri, punti, "
            "trattini e underscore."
        )
    return text


def _store_root(root=None):
    return Path(root) if root is not None else STORE_DIR


def _cache_dir(root, source):
    digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:16]
    return root / CACHE_DIR_NAME / digest


def _run_git(args, error_prefix):
    try:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        raise PluginStoreError(
            "Git non è installato: impossibile scaricare il marketplace."
        ) from None
    except subprocess.TimeoutExpired:
        raise PluginStoreError(
            "Il download del marketplace ha impiegato troppo tempo."
        ) from None
    if result.returncode != 0:
        detail = _clean_text(result.stderr or result.stdout, 200)
        raise PluginStoreError(f"{error_prefix}: {detail or 'errore di git'}")


def _clone(url, target, ref=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    args = ["clone", "--depth", "1", "--quiet"]
    if ref:
        args.extend(["--branch", ref])
    args.extend([url, str(target)])
    _run_git(args, f"Impossibile scaricare {url}")


def _marketplace_root(source, root):
    """Cartella del marketplace, scaricandola se la sorgente è un URL."""
    if not source.startswith(("http://", "https://")):
        return Path(source)
    target = _cache_dir(root, source)
    if not target.is_dir():
        _clone(source, target)
    return target


def _read_marketplace(source, root):
    """Legge nome e plugin di un marketplace, senza scaricarlo due volte."""
    result = {
        "source": source,
        "name": "",
        "description": "",
        "plugins": [],
        "error": "",
    }
    try:
        market_root = _marketplace_root(source, root)
        path = market_root / MANIFEST_DIR / MARKETPLACE_FILE
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise PluginStoreError(
                f"Nessun {MANIFEST_DIR}/{MARKETPLACE_FILE} in questa sorgente."
            ) from None
        except (OSError, UnicodeDecodeError) as error:
            raise PluginStoreError(f"Marketplace illeggibile: {error}") from None
        try:
            data = json.loads(raw)
        except ValueError:
            raise PluginStoreError("Il file del marketplace non è JSON valido.") from None
        if not isinstance(data, dict):
            raise PluginStoreError("Il file del marketplace non è valido.")
        result["name"] = _clean_text(data.get("name"), 80)
        result["description"] = _clean_text(data.get("description"))
        entries = data.get("plugins")
        if not isinstance(entries, list):
            raise PluginStoreError("Il marketplace non elenca plugin.")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                name = safe_plugin_name(entry.get("name"))
            except PluginStoreError:
                continue
            if entry.get("source") is None:
                continue
            result["plugins"].append({
                "name": name,
                "description": _clean_text(entry.get("description")),
                "version": _clean_text(entry.get("version"), 40),
                "category": _clean_text(entry.get("category"), 40),
                "marketplace": result["name"] or source,
                "source": source,
            })
            if len(result["plugins"]) >= MAX_MARKETPLACE_PLUGINS:
                break
    except PluginStoreError as error:
        result["error"] = str(error)
    return result


def _read_records(root):
    """Da dove è stato installato ogni plugin dello store."""
    try:
        data = json.loads((root / RECORDS_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    plugins = data.get("plugins") if isinstance(data, dict) else None
    return plugins if isinstance(plugins, dict) else {}


def _write_records(root, records):
    if not records:
        try:
            (root / RECORDS_FILE).unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            raise PluginStoreError(
                f"Impossibile aggiornare lo store dei plugin: {error}"
            ) from None
        return
    root.mkdir(parents=True, exist_ok=True)
    path = root / RECORDS_FILE
    temporary = path.with_name(f"{RECORDS_FILE}.tmp")
    try:
        temporary.write_text(
            json.dumps({"plugins": records}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError as error:
        raise PluginStoreError(
            f"Impossibile aggiornare lo store dei plugin: {error}"
        ) from None


def _remember_install(root, name, source):
    records = _read_records(root)
    records[name] = {"source": source, "installed_at": int(time.time())}
    _write_records(root, records)


def _validate_plugin_dir(directory):
    if not (directory / MANIFEST_DIR / MANIFEST_FILE).is_file():
        raise PluginStoreError(
            f"La cartella non è un plugin: manca {MANIFEST_DIR}/{MANIFEST_FILE}."
        )


def _plugin_manifest(directory):
    try:
        raw = (directory / MANIFEST_DIR / MANIFEST_FILE).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _find_entry(source, name, root):
    marketplace = _read_marketplace(source, root)
    if marketplace["error"]:
        raise PluginStoreError(marketplace["error"])
    for entry in marketplace["plugins"]:
        if entry["name"] == name:
            return entry
    raise PluginStoreError(
        f"Il plugin {name} non è presente nel marketplace {marketplace['name'] or source}."
    )


def _marketplace_entries(source, root):
    market_root = _marketplace_root(source, root)
    try:
        data = json.loads(
            (market_root / MANIFEST_DIR / MARKETPLACE_FILE).read_text(encoding="utf-8")
        )
    except (OSError, UnicodeDecodeError, ValueError):
        return market_root, []
    entries = data.get("plugins") if isinstance(data, dict) else None
    return market_root, entries if isinstance(entries, list) else []


def _resolve_plugin_source(source, name, root):
    """Restituisce (cartella del plugin, cartella temporanea da rimuovere)."""
    market_root, entries = _marketplace_entries(source, root)
    entry = next(
        (
            item for item in entries
            if isinstance(item, dict) and item.get("name") == name
        ),
        None,
    )
    if entry is None:
        raise PluginStoreError(f"Plugin {name} non trovato nel marketplace.")
    origin = entry.get("source")
    if isinstance(origin, str):
        if origin.startswith(("http://", "https://")):
            return _clone_to_temp(origin, root, None)
        relative = (market_root / origin).expanduser().resolve()
        if relative != market_root and not relative.is_relative_to(market_root):
            raise PluginStoreError(
                "Il marketplace punta a una cartella fuori da sé stesso."
            )
        return relative, None
    if isinstance(origin, dict):
        kind = origin.get("source")
        if kind == "github":
            repo = origin.get("repo")
            if not isinstance(repo, str) or not repo.strip():
                raise PluginStoreError("Il plugin indica un repository GitHub vuoto.")
            url = f"https://github.com/{repo.strip().removesuffix('.git')}.git"
            return _clone_to_temp(url, root, origin.get("ref")), True
        if kind == "url":
            url = origin.get("url")
            if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                raise PluginStoreError("Il plugin indica un indirizzo non valido.")
            return _clone_to_temp(url, root, origin.get("ref")), True
        if kind == "git-subdir":
            url = origin.get("url")
            path = origin.get("path")
            if not isinstance(url, str) or not isinstance(path, str):
                raise PluginStoreError("Sorgente git-subdir incompleta.")
            cloned, temporary = _clone_to_temp(url, root, origin.get("ref"))
            subdirectory = (cloned / path).resolve()
            if not subdirectory.is_relative_to(cloned):
                raise PluginStoreError("Sorgente git-subdir non valida.")
            return subdirectory, temporary
        raise PluginStoreError(
            "Questo tipo di sorgente del plugin non è supportato dallo store "
            "di NOKK (sono supportate cartella, GitHub, URL git e git-subdir)."
        )
    raise PluginStoreError("Il marketplace non indica da dove scaricare il plugin.")


def _clone_to_temp(url, root, ref):
    """Scarica il repository in una cartella temporanea dello store."""
    root.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".download-", dir=root))
    target = temporary / "plugin"
    _clone(url, target, ref if isinstance(ref, str) and ref.strip() else None)
    return target, temporary


def install_plugin(source, name, root=None, replace=False):
    """Copia un plugin del marketplace in ``plugins/`` e ne restituisce il percorso."""
    root = _store_root(root)
    name = safe_plugin_name(name)
    if not isinstance(source, str) or not source.strip():
        raise PluginStoreError("Indica il marketplace del plugin.")
    source = source.strip()
    destination = root / name
    backup = None
    if destination.exists():
        if not replace:
            raise PluginStoreError(f"Il plugin {name} è già installato.")
        backup = destination.with_name(f".backup-{name}-{uuid.uuid4().hex[:8]}")
        try:
            destination.rename(backup)
        except OSError as error:
            raise PluginStoreError(
                f"Impossibile aggiornare il plugin {name}: {error}"
            ) from None
    plugin_dir, temporary = _resolve_plugin_source(source, name, root)
    try:
        _validate_plugin_dir(plugin_dir)
        root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            plugin_dir,
            destination,
            symlinks=True,
            ignore=shutil.ignore_patterns(".git"),
        )
        _validate_plugin_dir(destination)
    except PluginStoreError:
        shutil.rmtree(destination, ignore_errors=True)
        if backup is not None:
            backup.rename(destination)
        raise
    except OSError as error:
        shutil.rmtree(destination, ignore_errors=True)
        if backup is not None:
            backup.rename(destination)
        raise PluginStoreError(f"Impossibile installare il plugin: {error}") from None
    finally:
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)
    _remember_install(root, name, source)
    return str(destination)


def update_plugin(name, root=None):
    """Reinstalla un plugin dello store dall'ultima versione del marketplace."""
    root = _store_root(root)
    name = safe_plugin_name(name)
    record = _read_records(root).get(name)
    source = record.get("source") if isinstance(record, dict) else ""
    if not isinstance(source, str) or not source:
        raise PluginStoreError(
            f"Il plugin {name} non è stato installato dallo store: "
            "aggiornalo a mano dalla sua cartella."
        )
    return install_plugin(source, name, root=root, replace=True)


def installed_plugins(root=None):
    """Plugin installati dallo store, con nome, versione e descrizione."""
    root = _store_root(root)
    try:
        entries = sorted(child for child in root.iterdir() if child.is_dir())
    except OSError:
        return []
    installed = []
    for directory in entries:
        if directory.name.startswith("."):
            continue
        if not (directory / MANIFEST_DIR / MANIFEST_FILE).is_file():
            continue
        manifest = _plugin_manifest(directory)
        installed.append({
            "name": directory.name,
            "path": str(directory),
            "version": _clean_text(manifest.get("version"), 40),
            "description": _clean_text(manifest.get("description")),
        })
    return installed


def clear_cache(root=None):
    """Dimentica i marketplace scaricati, così il prossimo elenco li rilegge."""
    root = _store_root(root)
    shutil.rmtree(root / CACHE_DIR_NAME, ignore_errors=True)


def store_snapshot(sources, root=None, refresh=False):
    """Stato dello store: sorgenti, plugin disponibili e plugin installati."""
    root = _store_root(root)
    installed = installed_plugins(root)
    if refresh:
        clear_cache(root)
    try:
        clean_sources = normalize_plugin_sources(sources)
    except PluginStoreError as error:
        return {
            "store_dir": str(root),
            "sources": [],
            "marketplaces": [],
            "installed": installed,
            "update_count": 0,
            "error": str(error),
        }
    marketplaces = []
    latest = {}
    for source in clean_sources:
        marketplace = _read_marketplace(source, root)
        for plugin in marketplace["plugins"]:
            latest.setdefault(plugin["name"], plugin)
        marketplaces.append(marketplace)
    installed_names = {plugin["name"] for plugin in installed}
    installed_versions = {
        plugin["name"]: plugin["version"] for plugin in installed
    }
    records = _read_records(root)
    update_count = 0
    for item in installed:
        entry = latest.get(item["name"])
        source = records.get(item["name"])
        item["source"] = source.get("source", "") if isinstance(source, dict) else ""
        item["latest_version"] = entry["version"] if entry else ""
        item["update_available"] = bool(
            entry
            and entry["version"]
            and entry["version"] != item["version"]
        )
        if item["update_available"]:
            update_count += 1
    for marketplace in marketplaces:
        for plugin in marketplace["plugins"]:
            plugin["installed"] = plugin["name"] in installed_names
            plugin["update_available"] = bool(
                plugin["installed"]
                and plugin["version"]
                and plugin["version"] != installed_versions.get(
                    plugin["name"], plugin["version"]
                )
            )
    return {
        "store_dir": str(root),
        "sources": clean_sources,
        "marketplaces": marketplaces,
        "installed": installed,
        "update_count": update_count,
        "error": "",
    }


def uninstall_plugin(name, root=None):
    """Rimuove un plugin installato dallo store e ne restituisce il percorso."""
    root = _store_root(root)
    name = safe_plugin_name(name)
    destination = root / name
    if not destination.is_dir():
        raise PluginStoreError(f"Il plugin {name} non è installato.")
    if not (destination / MANIFEST_DIR / MANIFEST_FILE).is_file():
        raise PluginStoreError(
            f"La cartella {destination} non è un plugin installato dallo store."
        )
    try:
        shutil.rmtree(destination)
    except OSError as error:
        raise PluginStoreError(f"Impossibile rimuovere il plugin: {error}") from None
    records = _read_records(root)
    records.pop(name, None)
    _write_records(root, records)
    return str(destination)
