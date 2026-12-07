"""Stato personale legato alla richiesta in corso.

Piano, procedure, Telegram, memorie, consumi, notifiche, chiavi API e hub non
sono più oggetti globali scambiati a ogni richiesta: ogni contesto (richiesta
web, thread di chat, giro dello scheduler) ha il proprio stato, caricato per
l'utente giusto e salvato appena cambia.
"""

import contextvars

import personal_data

runtime = None

_DOMAINS = {
    "planner": "load_planner_file",
    "workflows": "load_workflows_file",
    "usage": "load_usage_file",
    "push": "load_push_file",
    "telegram": "load_telegram_file",
    "api": "load_api_file",
    "calendar": "load_google_calendar_file",
    "hub": "load_hub_file",
}

_current = contextvars.ContextVar("nokk_state", default=None)


def _save(domain, value, username):
    if domain == "planner":
        if username:
            personal_data.save_planner(username, value)
        else:
            runtime.save_json_file(runtime.PLANNER_FILE, value)
    elif domain == "workflows":
        path = runtime.user_state.path("workflows.json", runtime.WORKFLOWS_FILE)
        runtime.save_json_file(path, value)
    elif domain == "usage":
        path = runtime.user_state.path("usage.json", runtime.USAGE_FILE)
        runtime.save_json_file(path, value)
    elif domain == "push":
        path = runtime.user_state.path("push.json", runtime.PUSH_FILE)
        runtime.save_json_file(path, value)
    elif domain == "telegram":
        runtime.save_telegram_file(value)
    elif domain == "api":
        runtime.save_api_file(value)
    elif domain == "calendar":
        runtime.save_google_calendar_file(value)
    elif domain == "hub":
        runtime.save_hub_file(value)


class State:
    """Dati di un utente, caricati solo quando servono."""

    def __init__(self, username):
        self.username = username or ""
        self.data = {}
        self.loaded = set()

    def get(self, domain):
        if domain not in self.loaded:
            previous = personal_data.current_user()
            personal_data.set_current_user(self.username)
            try:
                if domain == "planner" and self.username:
                    saved = personal_data.planner(self.username)
                    self.data[domain] = (
                        runtime.validate_planner(saved)
                        if saved
                        else runtime.default_planner()
                    )
                else:
                    self.data[domain] = getattr(runtime, _DOMAINS[domain])()
            finally:
                personal_data.set_current_user(previous)
            self.loaded.add(domain)
        return self.data[domain]

    def persist(self, domain):
        if domain not in self.loaded:
            return
        previous = personal_data.current_user()
        personal_data.set_current_user(self.username)
        try:
            _save(domain, self.data[domain], self.username)
        except OSError as error:
            print(f"Stato personale non salvato ({domain}): {error}")
        finally:
            personal_data.set_current_user(previous)


def bind(username):
    """Usa lo stato dell'utente per il blocco corrente; ritorna il precedente."""
    previous = (_current.get(), personal_data.current_user())
    personal_data.set_current_user(username or "")
    if username:
        _current.set(State(username))
    else:
        _current.set(None)
    return previous


def unbind(previous):
    _current.set(previous[0])
    personal_data.set_current_user(previous[1])


def _active():
    return _current.get()


def _target(name, default):
    state = _active()
    return state.get(name) if state is not None else default


def _changed(name, default):
    state = _active()
    if state is None:
        return None
    state.persist(name)
    return None


class StateDict:
    def __init__(self, name, initial):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_default", initial)

    def _value(self):
        return _target(self._name, self._default)

    def _touch(self):
        _changed(self._name, self._default)

    def __getitem__(self, key):
        return self._value()[key]

    def __setitem__(self, key, value):
        self._value()[key] = value
        self._touch()

    def __delitem__(self, key):
        del self._value()[key]
        self._touch()

    def __contains__(self, key):
        return key in self._value()

    def __iter__(self):
        return iter(self._value())

    def __len__(self):
        return len(self._value())

    def __bool__(self):
        return bool(self._value())

    def __eq__(self, other):
        return self._value() == other

    def __repr__(self):
        return repr(self._value())

    def get(self, key, default=None):
        return self._value().get(key, default)

    def update(self, *args, **kwargs):
        self._value().update(*args, **kwargs)
        self._touch()

    def clear(self):
        self._value().clear()
        self._touch()

    def setdefault(self, key, default=None):
        value = self._value().setdefault(key, default)
        self._touch()
        return value

    def pop(self, key, *default):
        value = self._value().pop(key, *default)
        self._touch()
        return value

    def copy(self):
        return self._value().copy()

    def keys(self):
        return self._value().keys()

    def values(self):
        return self._value().values()

    def items(self):
        return self._value().items()


class StateList:
    def __init__(self, name, initial):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_default", initial)

    def _value(self):
        return _target(self._name, self._default)

    def _touch(self):
        _changed(self._name, self._default)

    def __getitem__(self, index):
        return self._value()[index]

    def __setitem__(self, index, value):
        self._value()[index] = value
        self._touch()

    def __delitem__(self, index):
        del self._value()[index]
        self._touch()

    def __iter__(self):
        return iter(self._value())

    def __len__(self):
        return len(self._value())

    def __contains__(self, item):
        return item in self._value()

    def __eq__(self, other):
        return self._value() == other

    def __bool__(self):
        return bool(self._value())

    def __repr__(self):
        return repr(self._value())

    def append(self, item):
        self._value().append(item)
        self._touch()

    def extend(self, items):
        self._value().extend(items)
        self._touch()

    def insert(self, index, item):
        self._value().insert(index, item)
        self._touch()

    def pop(self, index=-1):
        value = self._value().pop(index)
        self._touch()
        return value

    def remove(self, item):
        self._value().remove(item)
        self._touch()

    def clear(self):
        self._value().clear()
        self._touch()

    def sort(self, *args, **kwargs):
        self._value().sort(*args, **kwargs)
        self._touch()

    def copy(self):
        return list(self._value())


def dict_state(name, initial):
    return StateDict(name, initial)


def list_state(name, initial):
    return StateList(name, initial)
