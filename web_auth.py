"""Accesso con password e sessione per l'interfaccia web di NOKK.

La password non viene mai salvata in chiaro: chi la imposta dalla pagina
Impostazioni produce un hash PBKDF2 in un file locale con permessi 0600.
La sessione è un cookie firmato (HMAC) con scadenza, derivato dall'hash:
cambiare la password invalida tutte le sessioni già aperte.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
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


class PasswordError(ValueError):
    """Password rifiutata, con un messaggio mostrabile all'utente."""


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
    """Password, sessioni e limiti dei tentativi per una singola istanza NOKK."""

    def __init__(self, state_file=None, username="nokk", env_password=""):
        self._state_file = state_file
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
        path = self._state_path()
        if path is None:
            return dict(self._memory_state)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _persist_state(self, data):
        """Salva lo stato; senza file (o se non è scrivibile) resta in memoria."""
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
                "Questa installazione non salva la password: usa NOKK_PASSWORD."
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
                f"Impossibile salvare la password: {error}"
            ) from None
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    @property
    def source(self):
        if self._env_password:
            return "env"
        return "config" if self._read_state().get("password_hash") else "none"

    @property
    def enabled(self):
        return self.source != "none"

    @property
    def editable(self):
        return self.source != "env"

    def verify(self, username, password):
        if not isinstance(username, str) or not hmac.compare_digest(
            username, self.username
        ):
            return False
        if not isinstance(password, str):
            return False
        if self._env_password:
            return hmac.compare_digest(password, self._env_password)
        stored = self._read_state().get("password_hash")
        return verify_password(password, stored)

    def _session_epoch(self):
        if self._epoch:
            return self._epoch
        stored = self._read_state().get("session_epoch")
        return stored if isinstance(stored, str) else ""

    def _session_key(self):
        seed = self._env_password or str(
            self._read_state().get("password_hash") or ""
        )
        material = f"nokk-session:{seed}:{self._session_epoch()}"
        return hashlib.sha256(material.encode("utf-8")).digest()

    def revoke_sessions(self):
        """Chiude tutte le sessioni aperte, su ogni dispositivo."""
        self._epoch = secrets.token_hex(16)
        state = self._read_state()
        state["session_epoch"] = self._epoch
        self._persist_state(state)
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

    def record_login(self, ip, platform, now=None):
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
            entries.insert(
                0,
                {"ip": address, "platform": label or UNKNOWN_PLATFORM, "at": moment},
            )
            state["logins"] = entries[:LOGIN_HISTORY_LIMIT]
            self._persist_state(state)

    def issue_session(self, now=None):
        if not self.enabled:
            return ""
        expiry = int((now if now is not None else time.time()) + SESSION_TTL)
        signature = hmac.new(
            self._session_key(), str(expiry).encode("ascii"), hashlib.sha256
        ).hexdigest()
        return f"{expiry}.{signature}"

    def session_valid(self, token, now=None):
        if not self.enabled or not isinstance(token, str) or not token:
            return False
        expiry_text, _, signature = token.partition(".")
        if not expiry_text.isdigit() or not signature:
            return False
        if int(expiry_text) < (now if now is not None else time.time()):
            return False
        expected = hmac.new(
            self._session_key(), expiry_text.encode("ascii"), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature, expected)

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

    def set_password(self, password):
        if not self.editable:
            raise PasswordError(
                "La password è impostata da NOKK_PASSWORD: "
                "cambiala nella variabile d'ambiente e riavvia NOKK."
            )
        digest = hash_password(password)
        state = self._read_state()
        state["password_hash"] = digest
        state["session_epoch"] = secrets.token_hex(16)
        self._epoch = state["session_epoch"]
        self._write_state(state)
        with self._lock:
            self._failures.clear()

    def clear_password(self):
        if not self.editable:
            raise PasswordError(
                "La password è impostata da NOKK_PASSWORD: "
                "rimuovi la variabile d'ambiente e riavvia NOKK."
            )
        path = self._state_path()
        if path is None:
            return
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            raise PasswordError(
                f"Impossibile rimuovere la password: {error}"
            ) from None
        with self._lock:
            self._failures.clear()
