"""Meteo corrente per una città."""

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen



runtime = None

def _weather_json(url, parameters):
    """One Open-Meteo call, retried once while the service is busy."""
    request = Request(
        f"{url}?{urlencode(parameters)}",
        headers={"User-Agent": runtime.WEATHER_USER_AGENT},
    )
    for attempt in (0, 1):
        try:
            with runtime.urlopen(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as error:
            status = error.code
            error.close()
            if attempt == 0 and status in runtime.WEATHER_RETRY_STATUSES:
                runtime.time.sleep(runtime.WEATHER_RETRY_SECONDS)
                continue
            if status == 429:
                raise RuntimeError(
                    "Il servizio meteo \u00e8 sovraccarico (HTTP 429). "
                    "Riprova tra qualche minuto."
                ) from None
            raise RuntimeError(
                f"Il servizio meteo ha rifiutato la richiesta (HTTP {status})."
            ) from None
        except URLError:
            raise RuntimeError("Impossibile raggiungere il servizio meteo.") from None
        except (OSError, TimeoutError):
            raise RuntimeError("Timeout del servizio meteo.") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise RuntimeError("Il servizio meteo ha risposto in modo non valido.") from None
    if not isinstance(payload, (dict, list)):
        raise RuntimeError("Il servizio meteo ha risposto in modo non valido.")
    return payload


def _weather_place(candidates):
    """Coordinates for the first name that resolves, backup service included."""
    for candidate in candidates:
        try:
            geo = runtime._weather_json(
                runtime.WEATHER_GEOCODE_URL,
                {"name": candidate, "count": 1, "language": "it", "format": "json"},
            )
        except RuntimeError:
            continue
        results = geo.get("results") if isinstance(geo, dict) else None
        if isinstance(results, list) and results:
            place = results[0]
            if runtime._is_weather_number(place.get("latitude")) and runtime._is_weather_number(
                place.get("longitude")
            ):
                return place
    for candidate in candidates:
        try:
            found = runtime._weather_json(
                runtime.WEATHER_BACKUP_GEOCODE_URL,
                {"q": candidate, "format": "json", "limit": 1, "accept-language": "it"},
            )
        except RuntimeError:
            continue
        if isinstance(found, list) and found and isinstance(found[0], dict):
            entry = found[0]
            try:
                latitude = float(entry.get("lat"))
                longitude = float(entry.get("lon"))
            except (TypeError, ValueError):
                continue
            return {
                "name": str(entry.get("name") or candidate),
                "country_code": str(entry.get("country_code") or "").upper(),
                "latitude": latitude,
                "longitude": longitude,
            }
    return None


def fetch_weather(city):
    """Current temperature and today's range for a city, cached briefly."""
    city = " ".join(str(city or "").split())
    if not city:
        raise RuntimeError("Indica la città per il meteo.")
    with runtime.weather_cache_lock:
        cached = dict(runtime.weather_cache)
    if (
        cached["city"] == city
        and cached["data"] is not None
        and runtime.time.time() - cached["fetched_at"] < runtime.WEATHER_CACHE_SECONDS
    ):
        return dict(cached["data"])
    candidates = [city]
    shortened = city.split(",")[0].strip()
    if shortened and shortened not in candidates:
        candidates.append(shortened)
    place = runtime._weather_place(candidates)
    if place is None:
        raise RuntimeError(f"Città non trovata: {city}.")
    try:
        data = runtime._open_meteo_weather(place, city)
    except RuntimeError as error:
        # A refused Open-Meteo call should not blank the card while a second
        # service can still answer.
        try:
            data = runtime._backup_weather(place, city)
        except RuntimeError:
            raise error
    with runtime.weather_cache_lock:
        runtime.weather_cache.update({
            "city": city, "fetched_at": runtime.time.time(), "data": dict(data),
        })
    return data
