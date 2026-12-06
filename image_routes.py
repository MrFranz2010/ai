"""Rotte di supporto per la configurazione del provider immagini."""

from config_service import normalize_base_url
from image_service import list_models


def test_image_provider(data, config, config_lock):
    """Elenca i modelli immagine disponibili, senza salvare la configurazione."""
    if not isinstance(data, dict):
        raise ValueError("Dati del provider immagini non validi.")
    base_url = data.get("base_url")
    api_key = data.get("api_key")
    if base_url is None or base_url == "":
        with config_lock:
            base_url = config.get("image_base_url", "")
    if not isinstance(base_url, str) or len(base_url) > 300:
        raise ValueError("Indirizzo API immagini non valido.")
    if base_url.strip():
        base_url = normalize_base_url(base_url)
    if api_key is None or api_key == "":
        with config_lock:
            api_key = config.get("image_api_key", "")
    if not isinstance(api_key, str) or len(api_key) > 4096:
        raise ValueError("Chiave API immagini non valida.")
    return list_models(base_url, api_key.strip())
