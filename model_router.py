"""Modelli a due livelli per NOKK: un modello leggero e gratuito per chiacchiere
e domande semplici, un modello pesante (che Franz paga) per i lavori veri.
Se manca la chiave del modello leggero, si usa il modello configurato."""

import os
import re

HEAVY_KEYWORDS = (
    "implementa", "refactor", "debug", "correggi", "test", "build",
    "deploy", "migra", "architettura", "pull request", "commit", "push",
    "analizza codice", "modifica", "scrivi codice", "crea file",
    "installa", "configura", "ottimizza",
)
LIGHT_KEYWORDS = (
    "ciao", "salve", "come stai", "che ore", "data", "meteo", "riassumi",
    "traduci", "spiega", "cos'e", "cos'è", "grazie", "ok", "si", "no",
)


def _env(name):
    return os.environ.get(name, "").strip()


def _config_value(active_config, key, env_name=None):
    if isinstance(active_config, dict) and active_config.get(key):
        return active_config.get(key)
    if env_name:
        return _env(env_name)
    return ""


def classify_request_tier(user_text, app_code_request=False):
    """Restituisce 'heavy', 'light' o 'normal' in base al testo della richiesta."""
    text = (user_text or "").lower().strip()
    if app_code_request:
        return "heavy"
    if not text:
        return "normal"
    if len(text) < 40 and any(word in text for word in LIGHT_KEYWORDS):
        return "light"
    if any(keyword in text for keyword in HEAVY_KEYWORDS):
        return "heavy"
    if len(text) < 80:
        return "light"
    return "normal"


def light_config(active_config):
    """Configurazione del modello leggero, se disponibile; None altrimenti."""
    provider = _config_value(active_config, "light_provider", "NOKK_LIGHT_PROVIDER")
    model = _config_value(active_config, "light_model", "NOKK_LIGHT_MODEL")
    if not provider or not model:
        # Default gratuito via OpenRouter se c'e una chiave OpenRouter.
        if _config_value(active_config, "openrouter_api_key", None) or _env("OPENROUTER_API_KEY"):
            provider = "openrouter"
            model = "openrouter/free"
        else:
            return None
    api_key = _config_value(active_config, "light_api_key", "NOKK_LIGHT_API_KEY")
    if not api_key and provider == "openrouter":
        api_key = _config_value(active_config, "openrouter_api_key", "OPENROUTER_API_KEY") or _config_value(
            active_config, "api_key" if active_config.get("provider") == "openrouter" else None, None
        )
    base_url = _config_value(active_config, "light_base_url", "NOKK_LIGHT_BASE_URL")
    if provider in ("ollama",) or (base_url and "localhost" in base_url):
        return {"provider": provider, "model": model, "api_key": api_key or "", "base_url": base_url}
    if not api_key:
        return None
    return {"provider": provider, "model": model, "api_key": api_key, "base_url": base_url}


def heavy_config(active_config):
    """Configurazione del modello pesante, se disponibile; None altrimenti."""
    provider = _config_value(active_config, "heavy_provider", "NOKK_HEAVY_PROVIDER")
    model = _config_value(active_config, "heavy_model", "NOKK_HEAVY_MODEL")
    if not provider or not model:
        # Default: DeepSeek se c'e una chiave DeepSeek.
        if _config_value(active_config, "deepseek_api_key", None) or _env("DEEPSEEK_API_KEY"):
            provider = "deepseek"
            model = _env("NOKK_HEAVY_MODEL") or "deepseek-chat"
        else:
            return None
    api_key = _config_value(active_config, "heavy_api_key", "NOKK_HEAVY_API_KEY")
    if not api_key and provider == "deepseek":
        api_key = _config_value(active_config, "deepseek_api_key", "DEEPSEEK_API_KEY")
    base_url = _config_value(active_config, "heavy_base_url", "NOKK_HEAVY_BASE_URL")
    if not api_key and provider not in ("ollama",):
        return None
    return {"provider": provider, "model": model, "api_key": api_key or "", "base_url": base_url}


def apply_tier(active_config, tier):
    """Applica il tier scelto alla config attiva, se disponibile; altrimenti
    restituisce la config invariata (compatibilita)."""
    if not isinstance(active_config, dict):
        return active_config
    if tier == "light":
        cfg = light_config(active_config)
    elif tier == "heavy":
        cfg = heavy_config(active_config)
    else:
        cfg = None
    if not cfg:
        return active_config
    updated = dict(active_config)
    updated.update(cfg)
    return updated