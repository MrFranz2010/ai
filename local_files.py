"""Lettura sicura di file e note locali del PC (indice dei documenti).
Limitata alla cartella di lavoro e al repository, per non esporre segreti."""

import os
from pathlib import Path

MAX_ENTRIES = 300
MAX_FILE_CHARS = 20000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html",
    ".css", ".xml", ".yaml", ".yml", ".toml", ".ini", ".sql", ".sh", ".pdf",
}


def _allowed_roots(workspace):
    roots = []
    try:
        roots.append(Path(workspace).resolve())
    except Exception:
        pass
    try:
        roots.append(Path.cwd().resolve())
    except Exception:
        pass
    # Dedup.
    seen = set()
    out = []
    for root in roots:
        if root not in seen:
            seen.add(root)
            out.append(root)
    return out


def _resolve_path(path, workspace):
    if not isinstance(path, str) or not path.strip():
        raise ValueError("Percorso non valido.")
    path = path.strip()
    if len(path) > 500:
        raise ValueError("Percorso troppo lungo.")
    # Supporta percorsi relativi alla cartella di lavoro.
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = Path(workspace) / candidate
    try:
        resolved = candidate.resolve()
    except Exception as error:
        raise ValueError(f"Percorso non valido: {error}") from None
    for root in _allowed_roots(workspace):
        try:
            if resolved == root or root in resolved.parents:
                return resolved, root
        except Exception:
            continue
    raise ValueError("Il percorso deve restare dentro la cartella di lavoro.")


def list_local_files(directory="", workspace=None, max_entries=MAX_ENTRIES):
    """Elenca file e cartelle in una directory consentita."""
    workspace = workspace or os.getcwd()
    target, root = _resolve_path(directory or ".", workspace)
    if not target.is_dir():
        raise ValueError("Cartella non trovata.")
    entries = []
    try:
        for entry in sorted(target.iterdir(), key=lambda item: item.name.lower()):
            if len(entries) >= max_entries:
                break
            kind = "dir" if entry.is_dir() else "file"
            entries.append({"name": entry.name, "path": str(entry), "kind": kind})
    except OSError as error:
        raise ValueError(f"Impossibile leggere la cartella: {error}") from None
    return {"root": str(root), "directory": str(target), "entries": entries, "truncated": len(entries) >= max_entries}


def read_local_file(path, workspace=None, max_chars=MAX_FILE_CHARS):
    """Legge un file di testo locale consentito."""
    workspace = workspace or os.getcwd()
    target, root = _resolve_path(path, workspace)
    if not target.is_file():
        raise ValueError("File non trovato.")
    if target.suffix.lower() not in TEXT_EXTENSIONS:
        raise ValueError("Tipo di file non leggibile come testo.")
    try:
        size = target.stat().st_size
    except OSError as error:
        raise ValueError(f"Impossibile leggere il file: {error}") from None
    if size > 5 * 1024 * 1024:
        raise ValueError("File troppo grande da leggere.")
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise ValueError(f"Impossibile leggere il file: {error}") from None
    truncated = len(text) > max_chars
    return {"path": str(target), "text": text[:max_chars], "truncated": truncated, "chars": len(text)}


def build_local_index(workspace=None, max_files=500):
    """Crea un indice semplice dei file di testo nella cartella di lavoro."""
    workspace = workspace or os.getcwd()
    root = Path(workspace).resolve()
    index = []
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        # Salta cartelle nascoste e dipendenze.
        dirnames[:] = [d for d in dirnames if d not in {".git", ".venv", "node_modules", "__pycache__"} and not d.startswith(".")]
        for filename in filenames:
            if count >= max_files:
                break
            ext = Path(filename).suffix.lower()
            if ext not in TEXT_EXTENSIONS:
                continue
            full = Path(dirpath) / filename
            try:
                stat = full.stat()
            except OSError:
                continue
            index.append({"path": str(full), "name": filename, "size": stat.st_size, "ext": ext})
            count += 1
        if count >= max_files:
            break
    return {"root": str(root), "files": index, "count": len(index), "truncated": count >= max_files}