"""Home Assistant REST client used by the home_assistant tool."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(base_url, token, arguments):
    action = arguments.get("action")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if action == "list_entities":
        req = Request(f"{base_url}/api/states", headers=headers)
        try:
            with urlopen(req, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            raise ValueError(f"Home Assistant ha risposto {error.code}.") from error
        except (URLError, OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Home Assistant non raggiungibile: {error}") from error
        if not isinstance(payload, list):
            raise ValueError("Risposta di Home Assistant non valida.")
        entities = []
        for item in payload[:500]:
            if not isinstance(item, dict):
                continue
            attributes = item.get("attributes")
            name = (
                attributes.get("friendly_name")
                if isinstance(attributes, dict) else None
            ) or item.get("entity_id")
            entities.append({
                "entity_id": item.get("entity_id"),
                "state": item.get("state"),
                "name": name,
            })
        return {"ok": True, "count": len(entities), "entities": entities}
    if action == "call_service":
        domain = arguments.get("domain")
        service = arguments.get("service")
        if not isinstance(domain, str) or not re.fullmatch(r"[a-z_]{1,64}", domain):
            raise ValueError("Dominio Home Assistant non valido.")
        if not isinstance(service, str) or not re.fullmatch(r"[a-z_]{1,64}", service):
            raise ValueError("Servizio Home Assistant non valido.")
        service_data = arguments.get("service_data")
        payload = dict(service_data) if isinstance(service_data, dict) else {}
        entity_id = arguments.get("entity_id")
        if entity_id is not None:
            if not isinstance(entity_id, str) or not re.fullmatch(
                r"[a-z_]+\.[a-z0-9_]+", entity_id
            ):
                raise ValueError("Entità Home Assistant non valida.")
            payload["entity_id"] = entity_id
        req = Request(
            f"{base_url}/api/services/{domain}/{service}",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(req, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8") or "[]")
        except HTTPError as error:
            raise ValueError(f"Home Assistant ha risposto {error.code}.") from error
        except (URLError, OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Home Assistant non raggiungibile: {error}") from error
        return {"ok": True, "result": result}
    raise ValueError("Azione Home Assistant non valida.")
