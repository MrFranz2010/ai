"""Generazione immagini tramite endpoint compatibili con OpenAI."""

import base64
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_BASE_URL = "https://api.openai.com/v1"
XKIRO_BASE_URL = "https://api.xkiro.com/v1"
XKIRO_POLL_TIMEOUT = 300
MAX_IMAGE_BYTES = 12 * 1024 * 1024
SIZE_PATTERN = re.compile(r"^(auto|[1-9][0-9]{1,3}x[1-9][0-9]{1,3})$")


def generations_endpoint(base_url):
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if base.endswith("/images/generations"):
        return base
    return f"{base}/images/generations"


def is_xkiro(base_url):
    return "xkiro.com" in (base_url or "").strip().lower()


def job_endpoint(endpoint, job_id):
    return f"{endpoint.rstrip('/')}/{quote(str(job_id), safe='')}"


def models_endpoint(base_url):
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    suffix = "/images/generations"
    if base.endswith(suffix):
        base = base[: -len(suffix)]
    return f"{base}/models?modality=image"


def list_models(base_url, api_key):
    """Elenca i modelli immagine del provider, con la risposta esatta in errore."""
    headers = {"Accept": "application/json"}
    if isinstance(api_key, str) and api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = Request(models_endpoint(base_url), headers=headers, method="GET")
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        details = ""
        try:
            details = error.read().decode("utf-8", errors="replace")[:4000]
        except OSError:
            pass
        raise ValueError(
            f"Il provider immagini ha risposto {error.code}."
            + (f" Risposta esatta: {details}" if details else "")
        ) from None
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"Il provider immagini non è raggiungibile: {error}") from None
    except json.JSONDecodeError:
        raise ValueError("Il provider immagini ha restituito una risposta non valida.") from None
    items = result.get("data") if isinstance(result, dict) else None
    if not isinstance(items, list):
        raise ValueError("Il provider immagini non ha restituito un elenco di modelli.")
    models = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        models.append({
            "id": item["id"],
            "name": item.get("display_name") or item["id"],
        })
    return {"models": models, "count": len(models)}


def _catalog_lists_model(base_url, headers, model):
    """Controlla se Xkiro elenca ancora il modello che ha rifiutato."""
    try:
        request = Request(models_endpoint(base_url), headers=headers, method="GET")
        with urlopen(request, timeout=15) as response:
            catalog = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError):
        return False
    items = catalog.get("data") if isinstance(catalog, dict) else None
    return isinstance(items, list) and any(
        isinstance(item, dict) and item.get("id") == model for item in items
    )


def _poll_job(endpoint, job_id, headers):
    """Attende un job asincrono (Xkiro) e restituisce la risposta finale."""
    url = job_endpoint(endpoint, job_id)
    deadline = time.monotonic() + XKIRO_POLL_TIMEOUT
    wait = 2.0
    while time.monotonic() < deadline:
        time.sleep(wait)
        wait = min(wait * 1.5, 10.0)
        request = Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (URLError, TimeoutError, OSError) as error:
            raise ValueError(
                f"Il provider immagini non è raggiungibile durante l'attesa: {error}"
            ) from None
        except json.JSONDecodeError:
            raise ValueError(
                "Il provider immagini ha restituito una risposta non valida."
            ) from None
        status = result.get("status") if isinstance(result, dict) else None
        if status == "succeeded":
            return result
        if status in {"failed", "blocked"}:
            error = result.get("error")
            message = error.get("message") if isinstance(error, dict) else error
            if status == "blocked":
                message = message or "contenuto rifiutato dal provider"
                raise ValueError(f"Il provider ha bloccato la richiesta: {message}")
            raise ValueError(
                f"Generazione immagine fallita: {message or status}"
            )
    raise ValueError("La generazione dell'immagine ha impiegato troppo tempo.")


def _image_mime(content):
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", ".gif"
    if len(content) >= 12 and content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise ValueError("Il provider non ha restituito un'immagine valida.")


def _download(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Il provider ha restituito un indirizzo immagine non valido.")
    try:
        with urlopen(Request(url, headers={"Accept": "image/*"}), timeout=30) as response:
            content = response.read(MAX_IMAGE_BYTES + 1)
    except (HTTPError, URLError, OSError) as error:
        raise ValueError(f"Impossibile scaricare l'immagine: {error}") from error
    if len(content) > MAX_IMAGE_BYTES:
        raise ValueError("L'immagine restituita è troppo grande.")
    return content


def generate_image(base_url, api_key, model, prompt, size="1024x1024"):
    """Return (image bytes, mime type, extension) from an OpenAI-compatible API."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Descrivi l'immagine da generare.")
    prompt = prompt.strip()
    if len(prompt) > 4000:
        raise ValueError("La descrizione dell'immagine è troppo lunga.")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Configura il modello per generare le immagini.")
    if not isinstance(size, str) or not SIZE_PATTERN.fullmatch(size):
        raise ValueError("Dimensione immagine non valida.")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if isinstance(api_key, str) and api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    endpoint = generations_endpoint(base_url)
    payload = {
        "model": model.strip(),
        "prompt": prompt,
        "n": 1,
        "size": size,
    }
    if not is_xkiro(base_url):
        payload["response_format"] = "b64_json"
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        details = ""
        try:
            details = error.read().decode("utf-8", errors="replace")[:4000]
        except OSError:
            pass
        message = f"Il provider immagini ha risposto {error.code}."
        if details:
            message += f" Risposta esatta: {details}"
        if (
            error.code == 404
            and is_xkiro(base_url)
            and _catalog_lists_model(base_url, headers, model.strip())
        ):
            message += (
                " Xkiro elenca questo modello nel catalogo immagini, "
                "ma la generazione lo rifiuta con 404."
            )
        raise ValueError(message) from None
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError(f"Il provider immagini non è raggiungibile: {error}") from None
    except json.JSONDecodeError:
        raise ValueError("Il provider immagini ha restituito una risposta non valida.") from None
    if is_xkiro(base_url):
        if not isinstance(result, dict) or not result.get("id"):
            raise ValueError("Il provider immagini non ha restituito un job valido.")
        status = result.get("status")
        if status != "succeeded":
            result = _poll_job(endpoint, result["id"], headers)
    items = result.get("data") if isinstance(result, dict) else None
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        raise ValueError("Il provider immagini non ha restituito un'immagine.")
    item = items[0]
    encoded = item.get("b64_json")
    if isinstance(encoded, str) and encoded:
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise ValueError("L'immagine restituita non è decodificabile.") from None
        if len(content) > MAX_IMAGE_BYTES:
            raise ValueError("L'immagine restituita è troppo grande.")
    else:
        content = _download(item.get("url"))
    mime, extension = _image_mime(content)
    return content, mime, extension
