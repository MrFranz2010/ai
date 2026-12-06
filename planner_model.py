"""Validazione di calendario, attività e procedure salvate."""

import datetime
import re

MAX_WORKFLOWS = 30
MAX_WORKFLOW_NAME_LENGTH = 80
MAX_WORKFLOW_PROMPT_LENGTH = 4000
MAX_WORKFLOW_RESULT_LENGTH = 2000
WORKFLOW_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
PLANNER_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
MAX_PLANNER_EVENTS = 500
MAX_PLANNER_TASKS = 1000
MAX_PLANNER_TITLE_LENGTH = 160
MAX_PLANNER_DESCRIPTION_LENGTH = 2000
CLOCK_TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

def _normalize_workflow_schedule(workflow):
    enabled = workflow.get("schedule_enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("Impostazione di programmazione non valida.")
    schedule_time = workflow.get("schedule_time", "07:00")
    if (
        not isinstance(schedule_time, str)
        or not CLOCK_TIME_PATTERN.fullmatch(schedule_time)
    ):
        raise ValueError("Orario della procedura non valido.")
    days_value = workflow.get("schedule_days", [])
    if not isinstance(days_value, list):
        raise ValueError("Giorni della settimana non validi.")
    days = []
    for day in days_value:
        if (
            not isinstance(day, int)
            or isinstance(day, bool)
            or not 0 <= day <= 6
        ):
            raise ValueError("Giorni della settimana non validi.")
        if day not in days:
            days.append(day)
    if enabled and not days:
        raise ValueError("Scegli almeno un giorno per la procedura programmata.")
    return enabled, schedule_time, sorted(days)


def _normalize_workflow_run(workflow):
    last_run = workflow.get("last_run")
    if last_run is not None and (
        not isinstance(last_run, str) or len(last_run) > 40
    ):
        raise ValueError("Data dell'ultima esecuzione non valida.")
    last_status = workflow.get("last_status")
    if last_status not in {None, "ok", "error"}:
        raise ValueError("Stato dell'ultima esecuzione non valido.")
    last_result = workflow.get("last_result")
    if last_result is not None and (
        not isinstance(last_result, str)
        or len(last_result) > MAX_WORKFLOW_RESULT_LENGTH
    ):
        raise ValueError("Risultato dell'ultima esecuzione non valido.")
    return last_run, last_status, last_result


def normalize_workflow_parameters(parameters):
    """Validate user-declared prompt parameters."""
    if parameters is None:
        return []
    if not isinstance(parameters, list) or len(parameters) > 10:
        raise ValueError("Puoi dichiarare al massimo 10 parametri.")
    clean = []
    seen = set()
    for item in parameters:
        if not isinstance(item, dict):
            raise ValueError("Parametro della procedura non valido.")
        name = item.get("name")
        description = item.get("description", "")
        default = item.get("default", "")
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]{0,30}", name
        ):
            raise ValueError(
                "Il nome di un parametro deve iniziare con una lettera e "
                "contenere solo lettere, numeri o underscore."
            )
        if name in seen:
            raise ValueError("I nomi dei parametri devono essere unici.")
        if not isinstance(description, str) or len(description) > 200:
            raise ValueError("La descrizione del parametro è troppo lunga.")
        if not isinstance(default, str) or len(default) > 500:
            raise ValueError("Il valore predefinito del parametro è troppo lungo.")
        seen.add(name)
        clean.append({
            "name": name,
            "description": description.strip(),
            "default": default,
        })
    return clean


def render_workflow_prompt(workflow, values=None):
    """Replace {{name}} placeholders with provided or default values."""
    text = str(workflow.get("prompt") or "")
    supplied = values if isinstance(values, dict) else {}
    for parameter in workflow.get("parameters") or []:
        name = parameter["name"]
        value = supplied.get(name, parameter.get("default", ""))
        if not isinstance(value, str):
            raise ValueError(f"Il parametro {name} deve essere testo.")
        if len(value) > 2000:
            raise ValueError(f"Il parametro {name} è troppo lungo.")
        text = text.replace("{{" + name + "}}", value)
    if re.search(r"\{\{[A-Za-z][A-Za-z0-9_]{0,30}\}\}", text):
        raise ValueError("La procedura usa un parametro non dichiarato.")
    return text


def validate_workflows(workflows):
    if not isinstance(workflows, list) or len(workflows) > MAX_WORKFLOWS:
        raise ValueError(f"Puoi salvare al massimo {MAX_WORKFLOWS} procedure.")
    validated = []
    seen_ids = set()
    for workflow in workflows:
        if not isinstance(workflow, dict):
            raise ValueError("Formato procedura non valido.")
        workflow_id = workflow.get("id")
        name = workflow.get("name")
        prompt = workflow.get("prompt")
        if not isinstance(workflow_id, str) or not WORKFLOW_ID_PATTERN.fullmatch(
            workflow_id
        ):
            raise ValueError("Identificativo procedura non valido.")
        if workflow_id in seen_ids:
            raise ValueError("Gli identificativi delle procedure devono essere unici.")
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name.strip()) > MAX_WORKFLOW_NAME_LENGTH
        ):
            raise ValueError(
                f"Il nome della procedura deve avere da 1 a "
                f"{MAX_WORKFLOW_NAME_LENGTH} caratteri."
            )
        if (
            not isinstance(prompt, str)
            or not prompt.strip()
            or len(prompt.strip()) > MAX_WORKFLOW_PROMPT_LENGTH
        ):
            raise ValueError(
                f"Le istruzioni devono avere da 1 a "
                f"{MAX_WORKFLOW_PROMPT_LENGTH} caratteri."
            )
        schedule_enabled, schedule_time, schedule_days = (
            _normalize_workflow_schedule(workflow)
        )
        last_run, last_status, last_result = _normalize_workflow_run(workflow)
        parameters = normalize_workflow_parameters(workflow.get("parameters"))
        seen_ids.add(workflow_id)
        validated.append({
            "id": workflow_id,
            "name": name.strip(),
            "prompt": prompt.strip(),
            "schedule_enabled": schedule_enabled,
            "schedule_time": schedule_time,
            "schedule_days": schedule_days,
            "parameters": parameters,
            "last_run": last_run,
            "last_status": last_status,
            "last_result": last_result,
        })
    return validated


def default_planner():
    return {"events": [], "tasks": []}


def _local_naive_datetime(value):
    if value.tzinfo is not None:
        return value.astimezone().replace(tzinfo=None)
    return value


def normalize_event_starts_at(value):
    """Accept the date formats models commonly produce and return the UI format."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Data e ora dell'evento non valide.")
    text = value.strip()
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    parsed = None
    try:
        parsed = _local_naive_datetime(datetime.datetime.fromisoformat(iso_text))
    except ValueError:
        pass
    if parsed is None:
        for date_format in (
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y %H.%M",
            "%d-%m-%Y %H:%M",
            "%d.%m.%Y %H:%M",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%d.%m.%Y",
        ):
            try:
                parsed = datetime.datetime.strptime(text, date_format)
                break
            except ValueError:
                continue
    if parsed is None:
        raise ValueError(
            "Data e ora dell'evento non valide. Usa il formato YYYY-MM-DDTHH:MM."
        )
    if len(text) in {10, 8} or (len(text) == 9 and text[2] in "/-."):
        parsed = parsed.replace(hour=9, minute=0)
    return parsed.replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


def normalize_remind_days_before(value):
    """Normalize how many days before the deadline a reminder is sent."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError("Anticipo del promemoria non valido.")
    if isinstance(value, str):
        if not value.strip().isdigit():
            raise ValueError("Anticipo del promemoria non valido.")
        value = int(value.strip())
    if not isinstance(value, int) or not 0 <= value <= 30:
        raise ValueError(
            "L'anticipo del promemoria deve essere tra 0 e 30 giorni."
        )
    return value


def normalize_due_date(value):
    """Normalize a due date, accepting ISO or common day-first formats."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValueError("Scadenza attività non valida.")
    text = value.strip()
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return _local_naive_datetime(
            datetime.datetime.fromisoformat(iso_text)
        ).date().isoformat()
    except ValueError:
        pass
    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue
    raise ValueError("Scadenza attività non valida. Usa il formato YYYY-MM-DD.")


RECURRENCE_FREQUENCIES = {"daily", "weekly", "monthly", "yearly"}


def normalize_recurrence(value):
    """Validate the optional recurrence rule of an event or task."""
    if value is None or value == "":
        return None
    if not isinstance(value, dict):
        raise ValueError("Regola di ricorrenza non valida.")
    frequency = value.get("frequency")
    if frequency not in RECURRENCE_FREQUENCIES:
        raise ValueError("Frequenza di ricorrenza non valida.")
    interval = value.get("interval", 1)
    if (
        not isinstance(interval, int)
        or isinstance(interval, bool)
        or not 1 <= interval <= 12
    ):
        raise ValueError("L'intervallo di ricorrenza deve stare tra 1 e 12.")
    weekdays = value.get("weekdays", [])
    if not isinstance(weekdays, list) or len(weekdays) > 7:
        raise ValueError("Giorni della ricorrenza non validi.")
    clean_weekdays = []
    for day in weekdays:
        if (
            not isinstance(day, int)
            or isinstance(day, bool)
            or not 0 <= day <= 6
            or day in clean_weekdays
        ):
            raise ValueError("Giorni della ricorrenza non validi.")
        clean_weekdays.append(day)
    until = normalize_due_date(value.get("until"))
    raw_exceptions = value.get("exceptions", [])
    if not isinstance(raw_exceptions, list) or len(raw_exceptions) > 50:
        raise ValueError("Eccezioni della ricorrenza non valide.")
    exceptions = []
    for item in raw_exceptions:
        date = normalize_due_date(item)
        if date and date not in exceptions:
            exceptions.append(date)
    return {
        "frequency": frequency,
        "interval": interval,
        "weekdays": sorted(clean_weekdays),
        "until": until,
        "exceptions": exceptions,
    }


def validate_planner(planner):
    if not isinstance(planner, dict) or set(planner) != {"events", "tasks"}:
        raise ValueError("Formato calendario e attività non valido.")
    validated = default_planner()
    limits = {"events": MAX_PLANNER_EVENTS, "tasks": MAX_PLANNER_TASKS}
    seen_ids = set()
    for kind, limit in limits.items():
        items = planner[kind]
        if not isinstance(items, list) or len(items) > limit:
            raise ValueError(f"Puoi salvare al massimo {limit} elementi.")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Formato elemento del calendario non valido.")
            item_id = item.get("id")
            title = item.get("title")
            if (
                not isinstance(item_id, str)
                or not PLANNER_ID_PATTERN.fullmatch(item_id)
                or item_id in seen_ids
            ):
                raise ValueError("Identificativo elemento non valido.")
            if (
                not isinstance(title, str)
                or not title.strip()
                or len(title.strip()) > MAX_PLANNER_TITLE_LENGTH
            ):
                raise ValueError(
                    f"Il titolo deve avere da 1 a {MAX_PLANNER_TITLE_LENGTH} caratteri."
                )
            clean_item = {"id": item_id, "title": title.strip()}
            if kind == "events":
                starts_at = normalize_event_starts_at(item.get("starts_at"))
                description = item.get("description", "")
                if (
                    not isinstance(description, str)
                    or len(description) > MAX_PLANNER_DESCRIPTION_LENGTH
                ):
                    raise ValueError("Descrizione evento non valida o troppo lunga.")
                clean_item.update({
                    "starts_at": starts_at,
                    "description": description.strip(),
                })
                if item.get("recurrence") is not None:
                    clean_item["recurrence"] = normalize_recurrence(
                        item.get("recurrence")
                    )
            else:
                due_date = normalize_due_date(item.get("due_date"))
                completed = item.get("completed")
                if not isinstance(completed, bool):
                    raise ValueError("Stato attività non valido.")
                starts_at = item.get("starts_at")
                clean_item.update({
                    "starts_at": (
                        normalize_event_starts_at(starts_at)
                        if isinstance(starts_at, str) and starts_at.strip()
                        else None
                    ),
                    "due_date": due_date,
                    "completed": completed,
                    "remind_days_before": normalize_remind_days_before(
                        item.get("remind_days_before")
                    ),
                })
                if item.get("recurrence") is not None:
                    clean_item["recurrence"] = normalize_recurrence(
                        item.get("recurrence")
                    )
            seen_ids.add(item_id)
            validated[kind].append(clean_item)
    return validated
