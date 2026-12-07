"""Accesso con utenti, permessi e sessione per l'interfaccia web di NOKK.

Esistono tre ruoli (amministratore, utente, ospite) e un elenco di permessi
assegnabili singolarmente a ogni account. L'amministratore ha sempre tutti i
permessi; gli altri ricevono quelli scelti, con i valori predefiniti del ruolo.

Le password non vengono mai salvate in chiaro: chi le imposta produce un hash
PBKDF2 nello stato locale (file 0600, oppure lo storage dell'hosting).
La sessione è un cookie firmato (HMAC) con scadenza e nome utente: la chiave
deriva dall'hash della password, quindi cambiarla invalida le sessioni di
quell'account. Un vecchio stato con una sola password viene letto come un
account amministratore, così un'installazione esistente continua a funzionare.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 200_000
SESSION_COOKIE = "nokk_session"
SESSION_TTL = 7 * 24 * 60 * 60
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 200
MAX_FAILURES = 6
FAILURE_WINDOW = 5 * 60
LOGIN_HISTORY_LIMIT = 15
UNKNOWN_PLATFORM = "Dispositivo sconosciuto"
MAX_USERS = 30
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,40}$")

ROLE_ADMIN = "admin"
ROLE_USER = "user"
ROLE_VISITOR = "visitor"
ROLES = (ROLE_ADMIN, ROLE_USER, ROLE_VISITOR)
ROLE_LABELS = {
    ROLE_ADMIN: "Amministratore",
    ROLE_USER: "Utente",
    ROLE_VISITOR: "Ospite",
}

# Ogni permesso copre un'area precisa dell'app. Il client mostra o nasconde le
# sezioni in base a questo elenco, il server rifiuta comunque le azioni.
PERMISSION_CATALOG = (
    {
        "key": "chat",
        "label": "Scrivere in chat",
        "description": "Inviare messaggi e usare gli strumenti di lettura dell'app.",
    },
    {
        "key": "planner",
        "label": "Piano e calendario",
        "description": "Attività, eventi del calendario e promemoria personali.",
    },
    {
        "key": "bots",
        "label": "Bot e pipeline",
        "description": "Creare, eseguire e gestire bot e pipeline.",
    },
    {
        "key": "memory",
        "label": "Memoria personale",
        "description": "Leggere e modificare i fatti che l'assistente ricorda.",
    },
    {
        "key": "settings",
        "label": "Preferenze personali",
        "description": "Personalità, voce, aspetto, notifiche, budget e compattazione.",
    },
    {
        "key": "connection",
        "label": "Connessione AI",
        "description": "Provider, modello, chiave API e provider di riserva.",
    },
    {
        "key": "tools",
        "label": "Terminale e strumenti",
        "description": "Terminale, cartella di lavoro, approvazione, codice del progetto.",
    },
    {
        "key": "plugins",
        "label": "Plugin e MCP",
        "description": "Store dei plugin di Claude Code e server MCP.",
    },
    {
        "key": "integrations",
        "label": "Integrazioni",
        "description": "Telegram, Google Calendar e chiavi dell'API HTTP.",
    },
    {
        "key": "updates",
        "label": "Aggiornamenti",
        "description": "Controllo versioni, aggiornamento, riavvio e diagnostica.",
    },
    {
        "key": "users",
        "label": "Gestione utenti",
        "description": "Creare, modificare ed eliminare account e permessi.",
    },
    {
        "key": "security",
        "label": "Sicurezza",
        "description": "Password, sessioni e registro degli accessi.",
    },
)
PERMISSIONS = tuple(item["key"] for item in PERMISSION_CATALOG)
PERMISSION_LABELS = {item["key"]: item["label"] for item in PERMISSION_CATALOG}
ROLE_PERMISSIONS = {
    ROLE_ADMIN: frozenset(PERMISSIONS),
    ROLE_USER: frozenset({"chat", "planner", "bots", "settings", "memory"}),
    ROLE_VISITOR: frozenset({"chat"}),
}


class PasswordError(ValueError):
    """Password rifiutata, con un messaggio mostrabile all'utente."""


class UserError(ValueError):
    """Operazione sugli account rifiutata."""


def _encode(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode(text):
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def describe_platform(user_agent):
    """Sistema e browser leggibili a partire dall'header User-Agent."""
    agent = user_agent if isinstance(user_agent, str) else ""
    agent = agent.lower()
    if not agent.strip():
        return UNKNOWN_PLATFORM
    if any(
        marker in agent
        for marker in ("curl/", "wget/", "python-requests", "httpie", "go-http-client")
    ):
        return "Script o strumento"
    if "android" in agent:
        system = "Android"
    elif "iphone" in agent:
        system = "iPhone"
    elif "ipad" in agent:
        system = "iPad"
    elif "windows" in agent:
        system = "Windows"
    elif "cros" in agent:
        system = "ChromeOS"
    elif "macintosh" in agent or "mac os x" in agent:
        system = "macOS"
    elif "linux" in agent:
        system = "Linux"
    else:
        system = ""
    if "edg/" in agent or "edga/" in agent or "edgios" in agent:
        browser = "Edge"
    elif "opr/" in agent or "opera" in agent:
        browser = "Opera"
    elif "firefox" in agent or "fxios" in agent:
        browser = "Firefox"
    elif "chrome" in agent or "crios" in agent:
        browser = "Chrome"
    elif "safari" in agent:
        browser = "Safari"
    else:
        browser = ""
    if system and browser:
        return f"{system} · {browser}"
    return system or browser or UNKNOWN_PLATFORM


def validate_password(password):
    if not isinstance(password, str):
        raise PasswordError("La password deve essere una stringa.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordError(
            f"La password deve avere almeno {MIN_PASSWORD_LENGTH} caratteri."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordError(
            f"La password non può superare {MAX_PASSWORD_LENGTH} caratteri."
        )
    if not password.strip():
        raise PasswordError("La password non può essere solo spazi.")
    return password


def validate_username(username):
    if not isinstance(username, str):
        raise UserError("Il nome utente deve essere testo.")
    username = username.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise UserError(
            "Il nome utente deve avere 1-40 caratteri tra lettere, numeri, "
            "punto, trattino e underscore."
        )
    return username


def normalize_permissions(values=None, role=ROLE_VISITOR):
    """Permessi validi e ordinati; un amministratore li ha sempre tutti."""
    if role == ROLE_ADMIN:
        return list(PERMISSIONS)
    if values is None:
        values = ROLE_PERMISSIONS.get(role, frozenset())
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise UserError("Elenco dei permessi non valido.")
    selected = {
        value for value in values if isinstance(value, str) and value in PERMISSIONS
    }
    return [key for key in PERMISSIONS if key in selected]


def hash_password(password):
    password = validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return "$".join(
        (
            PBKDF2_ALGORITHM,
            str(PBKDF2_ITERATIONS),
            _encode(salt),
            _encode(digest),
        )
    )


def verify_password(password, stored):
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    try:
        algorithm, iterations, salt, digest = stored.split("$", 3)
        if algorithm != PBKDF2_ALGORITHM:
            return False
        rounds = int(iterations)
        if rounds < 10_000 or rounds > 2_000_000:
            return False
        expected = _decode(digest)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _decode(salt), rounds
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


class AuthGate:
    """Utenti, permessi, sessioni e limiti dei tentativi per NOKK."""

    def __init__(
        self,
        state_file=None,
        username="nokk",
        env_password="",
        read_state=None,
        write_state=None,
    ):
        self._state_file = state_file
        self._reader = read_state
        self._writer = write_state
        self.username = username or "nokk"
        self._env_password = env_password if isinstance(env_password, str) else ""
        self._lock = threading.Lock()
        self._failures = {}
        self._memory_state = {}
        self._epoch = ""

    def _state_path(self):
        path = self._state_file() if callable(self._state_file) else self._state_file
        return Path(path) if path else None

    def _read_state(self):
        if callable(self._reader):
            try:
                data = self._reader()
            except Exception:  # noqa: BLE001 - lo storage remoto può fallire
                return {}
            return dict(data) if isinstance(data, dict) else {}
        path = self._state_path()
        if path is None:
            return dict(self._memory_state)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _persist_state(self, data):
        """Salva lo stato; senza storage (o se non è scrivibile) resta in memoria."""
        if callable(self._writer):
            try:
                self._writer(data)
            except Exception as error:  # noqa: BLE001
                raise PasswordError(
                    f"Impossibile salvare gli utenti: {error}"
                ) from None
            self._memory_state = dict(data)
            return
        path = self._state_path()
        if path is None:
            self._memory_state = dict(data)
            return
        try:
            self._write_state(data)
        except PasswordError:
            self._memory_state = dict(data)

    def _write_state(self, data):
        path = self._state_path()
        if path is None:
            raise PasswordError(
                "Questa installazione non salva gli utenti: usa lo storage del servizio."
            )
        payload = json.dumps(data).encode("utf-8")
        temporary = path.with_name(path.name + ".tmp")
        try:
            descriptor = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600
            )
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
            os.replace(temporary, path)
        except OSError as error:
            raise PasswordError(
                f"Impossibile salvare gli utenti: {error}"
            ) from None
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    # ------------------------------------------------------------------ utenti

    def _users_from_state(self, state):
        """Account validi, con migrazione del vecchio stato a password singola."""
        raw = state.get("users")
        users = []
        if isinstance(raw, list):
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                username = entry.get("username")
                password_hash = entry.get("password_hash")
                role = entry.get("role")
                if (
                    not isinstance(username, str)
                    or not USERNAME_PATTERN.fullmatch(username)
                    or not isinstance(password_hash, str)
                    or not password_hash
                    or role not in ROLES
                ):
                    continue
                try:
                    permissions = normalize_permissions(
                        entry.get("permissions"), role
                    )
                except UserError:
                    permissions = normalize_permissions(None, role)
                users.append(
                    {
                        "username": username,
                        "role": role,
                        "password_hash": password_hash,
                        "permissions": permissions,
                        "created_at": entry.get("created_at"),
                    }
                )
            if users:
                return users
        legacy = state.get("password_hash")
        if isinstance(legacy, str) and legacy:
            return [
                {
                    "username": self.username,
                    "role": ROLE_ADMIN,
                    "password_hash": legacy,
                    "permissions": list(PERMISSIONS),
                    "created_at": None,
                }
            ]
        return []

    def _env_user(self):
        if not self._env_password:
            return None
        return {
            "username": self.username,
            "role": ROLE_ADMIN,
            "password_hash": self._env_password,
            "permissions": list(PERMISSIONS),
            "created_at": None,
            "env": True,
        }

    def _find_user(self, username, state=None):
        if (
            self._env_password
            and isinstance(username, str)
            and hmac.compare_digest(username, self.username)
        ):
            return self._env_user()
        state = state if state is not None else self._read_state()
        for user in self._users_from_state(state):
            if hmac.compare_digest(user["username"], username or ""):
                return user
        return None

    @staticmethod
    def public_user(user):
        if not isinstance(user, dict):
            return None
        return {
            "username": user.get("username"),
            "role": user.get("role"),
            "permissions": list(
                user.get("permissions")
                if user.get("role") != ROLE_ADMIN
                else PERMISSIONS
            ),
            "created_at": user.get("created_at"),
            "env": bool(user.get("env")),
        }

    def list_users(self):
        users = []
        env_user = self._env_user()
        if env_user is not None:
            users.append(self.public_user(env_user))
        for user in self._users_from_state(self._read_state()):
            if env_user is not None and user["username"] == env_user["username"]:
                continue
            users.append(self.public_user(user))
        return users

    def get_user(self, username):
        return self.public_user(self._find_user(username))

    def permissions_for(self, username):
        user = self._find_user(username)
        if user is None:
            return frozenset()
        if user["role"] == ROLE_ADMIN:
            return frozenset(PERMISSIONS)
        return frozenset(user["permissions"])

    def _store_users(self, users):
        state = self._read_state()
        state["users"] = list(users)
        state.pop("password_hash", None)
        state["session_epoch"] = state.get("session_epoch") or secrets.token_hex(16)
        self._persist_state(state)
        return state

    def create_user(self, username, password, role=ROLE_USER, permissions=None):
        username = validate_username(username)
        if role not in ROLES:
            raise UserError("Ruolo non valido.")
        validate_password(password)
        with self._lock:
            state = self._read_state()
            users = self._users_from_state(state)
            if self._env_user() is not None and username == self.username:
                raise UserError("Questo nome utente è già usato dall'amministratore.")
            if any(user["username"] == username for user in users):
                raise UserError("Esiste già un utente con questo nome.")
            if len(users) >= MAX_USERS:
                raise UserError(f"Puoi creare al massimo {MAX_USERS} utenti.")
            users.append(
                {
                    "username": username,
                    "role": role,
                    "password_hash": hash_password(password),
                    "permissions": normalize_permissions(permissions, role),
                    "created_at": int(time.time()),
                }
            )
            self._store_users(users)
        return self.get_user(username)

    def update_user(self, username, role=None, permissions=None, password=None):
        with self._lock:
            state = self._read_state()
            users = self._users_from_state(state)
            target = next(
                (user for user in users if user["username"] == username), None
            )
            if target is None:
                raise UserError("Utente non trovato.")
            if role is not None:
                if role not in ROLES:
                    raise UserError("Ruolo non valido.")
                if (
                    target["role"] == ROLE_ADMIN
                    and role != ROLE_ADMIN
                    and sum(1 for user in users if user["role"] == ROLE_ADMIN) <= 1
                ):
                    raise UserError("Deve restare almeno un amministratore.")
                target["role"] = role
                if permissions is None:
                    target["permissions"] = normalize_permissions(None, role)
            if permissions is not None:
                target["permissions"] = normalize_permissions(
                    permissions, target["role"]
                )
            elif role is None:
                target["permissions"] = normalize_permissions(
                    target["permissions"], target["role"]
                )
            if password is not None:
                target["password_hash"] = hash_password(password)
            self._store_users(users)
            if password is not None:
                self._rotate_epoch()
        return self.get_user(username)

    def delete_user(self, username):
        with self._lock:
            state = self._read_state()
            users = self._users_from_state(state)
            target = next(
                (user for user in users if user["username"] == username), None
            )
            if target is None:
                raise UserError("Utente non trovato.")
            if (
                target["role"] == ROLE_ADMIN
                and sum(1 for user in users if user["role"] == ROLE_ADMIN) <= 1
            ):
                raise UserError("Deve restare almeno un amministratore.")
            users = [user for user in users if user["username"] != username]
            self._store_users(users)

    def _rotate_epoch(self):
        self._epoch = secrets.token_hex(16)
        state = self._read_state()
        state["session_epoch"] = self._epoch
        self._persist_state(state)

    @property
    def source(self):
        if self._env_password:
            return "env"
        if self._users_from_state(self._read_state()):
            return "config"
        return "none"

    @property
    def enabled(self):
        return self.source != "none"

    @property
    def editable(self):
        return self.source != "env"

    def verify(self, username, password):
        user = self._find_user(username)
        if user is None or not isinstance(password, str):
            return False
        if user.get("env"):
            return hmac.compare_digest(password, self._env_password)
        return verify_password(password, user["password_hash"])

    def authenticate(self, username, password):
        if not self.verify(username, password):
            return None
        return self.get_user(username)

    # ---------------------------------------------------------------- sessioni

    def _session_epoch(self):
        if self._epoch:
            return self._epoch
        stored = self._read_state().get("session_epoch")
        return stored if isinstance(stored, str) else ""

    def _session_key(self, user):
        seed = user.get("password_hash") or ""
        material = (
            f"nokk-session:{seed}:{self._session_epoch()}:{user['username']}"
        )
        return hashlib.sha256(material.encode("utf-8")).digest()

    def revoke_sessions(self):
        """Chiude tutte le sessioni aperte, su ogni dispositivo."""
        self._rotate_epoch()
        with self._lock:
            self._failures.clear()

    def login_history(self):
        """Gli ultimi accessi riusciti, dal più recente, uno per indirizzo."""
        entries = self._read_state().get("logins")
        if not isinstance(entries, list):
            return []
        return [dict(entry) for entry in entries if isinstance(entry, dict)][
            :LOGIN_HISTORY_LIMIT
        ]

    def record_login(self, ip, platform, now=None, username=None):
        """Annota un accesso riuscito, tenendo solo gli ultimi indirizzi."""
        address = (ip if isinstance(ip, str) else "").strip()[:64]
        address = "".join(character for character in address if character.isprintable())
        if not address:
            address = "sconosciuto"
        label = (platform if isinstance(platform, str) else "").strip()[:80]
        label = "".join(character for character in label if character.isprintable())
        moment = int(now if now is not None else time.time())
        with self._lock:
            state = self._read_state()
            entries = state.get("logins")
            entries = [entry for entry in entries if isinstance(entry, dict)] \
                if isinstance(entries, list) else []
            entries = [entry for entry in entries if entry.get("ip") != address]
            entry = {
                "ip": address,
                "platform": label or UNKNOWN_PLATFORM,
                "at": moment,
            }
            if isinstance(username, str) and username.strip():
                entry["username"] = username.strip()[:40]
            entries.insert(0, entry)
            state["logins"] = entries[:LOGIN_HISTORY_LIMIT]
            self._persist_state(state)

    def issue_session(self, username=None, now=None):
        if not self.enabled:
            return ""
        name = username if isinstance(username, str) and username else self.username
        user = self._find_user(name)
        if user is None:
            return ""
        expiry = int((now if now is not None else time.time()) + SESSION_TTL)
        label = _encode(name.encode("utf-8"))
        signature = hmac.new(
            self._session_key(user), f"{label}.{expiry}".encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        return f"{label}.{expiry}.{signature}"

    def session_user(self, token, now=None):
        """Nome utente della sessione, oppure None se il token non è valido."""
        if not self.enabled or not isinstance(token, str) or not token:
            return None
        label, _, rest = token.partition(".")
        expiry_text, _, signature = rest.partition(".")
        if not label or not expiry_text.isdigit() or not signature:
            return None
        if int(expiry_text) < (now if now is not None else time.time()):
            return None
        try:
            username = _decode(label).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
        user = self._find_user(username)
        if user is None:
            return None
        expected = hmac.new(
            self._session_key(user), f"{label}.{expiry_text}".encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        return username

    def session_profile(self, token, now=None):
        return self.get_user(self.session_user(token, now))

    def session_valid(self, token, now=None):
        return self.session_user(token, now) is not None

    def allow(self, identity):
        """True finché l'indirizzo non ha esaurito i tentativi falliti."""
        with self._lock:
            now = time.time()
            attempts = [
                moment
                for moment in self._failures.get(identity, [])
                if now - moment < FAILURE_WINDOW
            ]
            if attempts:
                self._failures[identity] = attempts
            else:
                self._failures.pop(identity, None)
            return len(attempts) < MAX_FAILURES

    def fail(self, identity):
        with self._lock:
            self._failures.setdefault(identity, []).append(time.time())

    def reset(self, identity):
        with self._lock:
            self._failures.pop(identity, None)

    def set_password(self, password, username=None):
        target = username if isinstance(username, str) and username else self.username
        if self._env_password and target == self.username:
            raise PasswordError(
                "La password dell'amministratore è impostata dall'ambiente: "
                "cambiala lì e riavvia NOKK."
            )
        digest = hash_password(password)
        with self._lock:
            state = self._read_state()
            users = self._users_from_state(state)
            user = next(
                (entry for entry in users if entry["username"] == target), None
            )
            if user is None:
                if users:
                    raise PasswordError("Utente non trovato.")
                users.append(
                    {
                        "username": target,
                        "role": ROLE_ADMIN,
                        "password_hash": digest,
                        "permissions": list(PERMISSIONS),
                        "created_at": int(time.time()),
                    }
                )
            else:
                user["password_hash"] = digest
            state["users"] = users
            state.pop("password_hash", None)
            state["session_epoch"] = secrets.token_hex(16)
            self._epoch = state["session_epoch"]
            try:
                self._persist_state(state)
            except PasswordError:
                raise
            self._failures.clear()

    def clear_password(self):
        if self._env_password:
            raise PasswordError(
                "La password dell'amministratore è impostata dall'ambiente: "
                "rimuovila lì e riavvia NOKK."
            )
        path = self._state_path()
        if callable(self._writer):
            state = self._read_state()
            state.pop("users", None)
            state.pop("password_hash", None)
            state["session_epoch"] = secrets.token_hex(16)
            self._epoch = state["session_epoch"]
            self._persist_state(state)
            with self._lock:
                self._failures.clear()
            return
        if path is None:
            self._memory_state = {}
            with self._lock:
                self._failures.clear()
            return
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            raise PasswordError(
                f"Impossibile rimuovere gli utenti: {error}"
            ) from None
        with self._lock:
            self._failures.clear()
