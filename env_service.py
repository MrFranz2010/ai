"""Variabili d'ambiente gestite dall'interfaccia web.

I valori restano sul server: l'interfaccia riceve solo i nomi. Il file è
separato dalla configurazione perché alcune variabili vengono lette prima che
`config.json` esista, all'avvio del processo.
"""

import json
import os
import re
from pathlib import Path

NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
MAX_VARIABLES = 100
MAX_VALUE_LENGTH = 8192
RESERVED_NAMES = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "PWD", "OLDPWD", "TMPDIR",
    "TEMP", "TMP", "HOSTNAME", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV",
    "LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "AI_CONFIG_FILE",
    "NOKK_HOST", "NOKK_USERNAME", "NOKK_PASSWORD", "PORT",
    "APP_USERNAME", "APP_PASSWORD", "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY", "SUPABASE_KEY",
})


def default_env_file():
    """Lo stesso percorso di configurazione usato dall'app."""
    if os.environ.get("AI_CONFIG_FILE"):
        return Path(os.environ["AI_CONFIG_FILE"]).expanduser().with_name("env.json")
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        root = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return root / "assistente-ai" / "env.json"


def validate_name(name):
    if not isinstance(name, str):
        raise ValueError("Nome della variabile non valido.")
    name = name.strip()
    if not NAME_PATTERN.fullmatch(name):
        raise ValueError(
            "Usa solo lettere maiuscole, numeri e underscore, iniziando con una lettera."
        )
    if name in RESERVED_NAMES or name.startswith("SUPABASE_"):
        raise ValueError("Questa variabile è riservata al sistema e non si può modificare.")
    return name


def validate_value(value):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("Valore della variabile non valido.")
    if len(value) > MAX_VALUE_LENGTH:
        raise ValueError("Il valore supera gli 8192 caratteri.")
    if "\x00" in value:
        raise ValueError("Il valore contiene un carattere non ammesso.")
    return value


def validate_variables(values):
    if not isinstance(values, dict):
        raise ValueError("Elenco delle variabili non valido.")
    if len(values) > MAX_VARIABLES:
        raise ValueError("Puoi salvare al massimo 100 variabili.")
    clean = {}
    for raw_name, raw_value in values.items():
        name = validate_name(raw_name)
        value = validate_value(raw_value)
        if value.strip():
            clean[name] = value
    return clean


def values_from_document(saved):
    if isinstance(saved, dict) and isinstance(saved.get("variables"), dict):
        saved = saved["variables"]
    if not isinstance(saved, dict):
        return {}
    try:
        return validate_variables(saved)
    except ValueError:
        return {}


def load_env_file(path):
    try:
        with Path(path).open("r", encoding="utf-8") as env_file:
            saved = json.load(env_file)
    except (FileNotFoundError, OSError, ValueError):
        return {}
    return values_from_document(saved)


def document(values):
    return {"version": 1, "variables": dict(sorted(values.items()))}


def apply_environment(values, remove=()):
    for name in remove:
        os.environ.pop(name, None)
    for name, value in validate_variables(values).items():
        os.environ[name] = value


def public_snapshot(values):
    variables = [
        {"name": name, "configured": bool(value)}
        for name, value in sorted(values.items())
    ]
    return {"variables": variables, "count": len(variables)}


def update_value(values, name, value):
    """Aggiunge o aggiorna una variabile; un valore vuoto la rimuove."""
    name = validate_name(name)
    value = validate_value(value)
    updated = dict(values)
    if value.strip():
        updated[name] = value
    else:
        updated.pop(name, None)
    return validate_variables(updated)
