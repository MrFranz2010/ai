"""Protezione sui comandi del terminale: rileva i comandi distruttivi e,
quando la protezione e attiva, chiede un secondo parere a un agente separato
prima di eseguirli. La protezione si puo disattivare da configurazione."""

import json
import re
import subprocess
import threading


# Comandi o pattern considerati pericolosi: cancellazione ricorsiva, formattazione
# dischi, push forzati, reset distruttivi, operazioni SQL distruttive, ecc.
DANGEROUS_PATTERNS = (
    re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f", re.IGNORECASE),
    re.compile(r"\brm\s+-[a-zA-Z]*f[a-zA-Z]*r", re.IGNORECASE),
    re.compile(r"\bdel\s+/[sS]", re.IGNORECASE),
    re.compile(r"\brmdir\s+/[sS]", re.IGNORECASE),
    re.compile(r"\bformat\b", re.IGNORECASE),
    re.compile(r"\bdd\s+if=", re.IGNORECASE),
    re.compile(r"\bmkfs\b", re.IGNORECASE),
    re.compile(r"\bshred\b", re.IGNORECASE),
    re.compile(r"\bgit\s+push\s+.*--force", re.IGNORECASE),
    re.compile(r"\bgit\s+push\s+-f\b", re.IGNORECASE),
    re.compile(r"\bgit\s+reset\s+--hard", re.IGNORECASE),
    re.compile(r"\bgit\s+clean\s+-[a-zA-Z]*f", re.IGNORECASE),
    re.compile(r"\bDROP\s+(TABLE|DATABASE|SCHEMA)\b", re.IGNORECASE),
    re.compile(r"\bTRUNCATE\s+TABLE\b", re.IGNORECASE),
    re.compile(r"\bDELETE\s+FROM\b[^;]*\bWHERE\b\s*1\s*=\s*1", re.IGNORECASE),
    re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:", re.IGNORECASE),
    re.compile(r"\bchmod\s+-R\s+777\s+/", re.IGNORECASE),
    re.compile(r"\bchown\s+-R\b.*\s+/\s*$", re.IGNORECASE),
)


def is_dangerous_command(command):
    """True se il comando contiene un pattern pericoloso noto."""
    if not isinstance(command, str) or not command.strip():
        return False
    for pattern in DANGEROUS_PATTERNS:
        if pattern.search(command):
            return True
    return False


def protection_enabled(active_config):
    """Legge il flag di protezione dalla config o dall'ambiente (default: attiva)."""
    import os
    if isinstance(active_config, dict) and "command_protection" in active_config:
        return bool(active_config.get("command_protection"))
    raw = os.environ.get("NOKK_COMMAND_PROTECTION", "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    if raw in {"1", "true", "yes", "on"}:
        return True
    return True


def command_requires_approval(command, approval_mode, protection=True):
    """Un comando richiede approvazione se la protezione e attiva e il comando
    e pericoloso, oppure se la modalita non e automatica per tutto."""
    if approval_mode == "auto" and not (protection and is_dangerous_command(command)):
        return False
    if approval_mode == "auto_readonly":
        return True
    if approval_mode == "manual":
        return True
    return protection and is_dangerous_command(command)


def review_command_with_agent(runtime, active_config, command, context=""):
    """Chiede un secondo parere a un agente separato (il modello configurato)
    su un comando pericoloso. Ritorna (approved, reason). In caso di errore o
    risposta non interpretabile, blocca per sicurezza."""
    if not isinstance(command, str) or not command.strip():
        return False, "Comando vuoto o non valido."
    provider = active_config.get("provider") if isinstance(active_config, dict) else None
    model = active_config.get("model") if isinstance(active_config, dict) else None
    api_key = active_config.get("api_key") if isinstance(active_config, dict) else None
    if not provider or not model:
        return False, "Nessun modello disponibile per il secondo parere."
    system = (
        "Sei un revisore di sicurezza indipendente. Valuta se il comando "
        "terminali proposto e sicuro da eseguire nel contesto dato. Rispondi "
        "SOLO con un oggetto JSON: {\"approved\": true/false, \"reason\": \"...\"}. "
        "Blocca se il comando puo cancellare dati, esporre segreti, rompere il "
        "sistema o uscire dal progetto senza necessita."
    )
    user = (
        f"Contesto: {context or 'nessuno'}\n"
        f"Comando: {command}\n"
        "Approvi l'esecuzione?"
    )
    messages = [{"role": "user", "content": user}]
    try:
        request = runtime.build_provider_request(
            provider,
            model,
            api_key or "",
            messages,
            system_prompt=system,
            enable_tools=False,
            enable_app_tools=False,
            base_url=(active_config.get("base_url") if isinstance(active_config, dict) else "") or "",
            merge_system_prompt=False,
            stream=False,
            extra_tools=[],
            exclude_tools=(),
            reasoning_effort=None,
        )
        response = runtime._open_provider_response(request, None)
        if response is None:
            return False, "Il revisore non ha risposto."
        with response:
            result = json.loads(response.read().decode("utf-8"))
        assistant_message, _ = runtime.parse_tool_response(provider, result)
        content = assistant_message.get("content", "") if isinstance(assistant_message, dict) else ""
    except Exception as error:  # noqa: BLE001
        return False, f"Secondo parere non disponibile: {error}"
    text = str(content or "").strip()
    # Estrai JSON anche se avvolto in markdown.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        text = match.group(0)
    try:
        data = json.loads(text)
    except (ValueError, json.JSONDecodeError):
        return False, "Risposta del revisore non interpretabile: blocco per sicurezza."
    approved = bool(data.get("approved"))
    reason = str(data.get("reason") or "").strip() or ("approvato" if approved else "bloccato")
    return approved, reason