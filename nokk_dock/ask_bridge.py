"""Ponte con la finestra «Chiedi a NOKK» scritta in Rust (`dock-rs`).

La finestra Rust sa solo disegnare: rete, chiave API, cattura e cronologia
restano qui. Il dialogo è JSON Lines — una riga per messaggio — su stdin e
stdout del processo:

    Python -> Rust   {"type": "ask", "text": "…"}
                     {"type": "status", "text": "…"}
                     {"type": "partial", "text": "…"}
                     {"type": "reply", "text": "…"}
                     {"type": "error", "message": "…"}
                     {"type": "close"}
    Rust -> Python   {"type": "ready"}
                     {"type": "ask", "text": "…"}
                     {"type": "closed"}

Se il binario non c'è, non parte o muore subito, `try_open` restituisce
`None` e il dock apre il pannello Tk come sempre: il ponte è un'aggiunta, non
un requisito.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .artwork import cache_dir
from .client import NokkError

#: Quanto si aspetta il primo `ready` prima di considerare fallito l'avvio.
START_TIMEOUT = 8.0
#: Storico massimo passato all'API, come nel pannello Tk (6 scambi).
MAX_HISTORY_TURNS = 12


def _log(app, message, error=None):
    logger = getattr(app, "_log_ui_error", None)
    if logger is None:
        return
    try:
        logger(message, error)
    except Exception:  # noqa: BLE001 - un log non deve rompere il dock
        pass


def _ask_config(config):
    section = (config or {}).get("ask")
    return section if isinstance(section, dict) else {}


def backend_choice(config) -> str:
    """Quale finestra usare: «auto», «rust» o «tk»."""
    value = str(_ask_config(config).get("backend") or "auto").strip().lower()
    return value if value in ("auto", "rust", "tk") else "auto"


def binary_names():
    return ("dock-rs.exe", "dock-rs") if sys.platform.startswith("win") else ("dock-rs",)


def locate_binary(config=None, root=None) -> str | None:
    """Trova il binario: percorso in configurazione, poi `dock-rs/target`, poi PATH."""
    explicit = str(_ask_config(config).get("binary") or "").strip()
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return str(path)
        return None
    base = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    candidates: list[Path] = []
    for build in ("release", "debug"):
        for name in binary_names():
            candidates.append(base / "dock-rs" / "target" / build / name)
    for name in binary_names():
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def save_attachment(image, directory=None) -> Path | None:
    """Scrive l'allegato in cache: la finestra riceve un percorso, non base64."""
    if not isinstance(image, dict) or not image.get("data"):
        return None
    import base64
    import tempfile

    folder = Path(directory) if directory is not None else cache_dir() / "ask"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        suffix = ".png"
        name = str(image.get("name") or "")
        if "." in name:
            suffix = "." + name.rsplit(".", 1)[-1].lower()[:5]
        handle, path = tempfile.mkstemp(prefix="ask-", suffix=suffix, dir=folder)
        with os.fdopen(handle, "wb") as stream:
            stream.write(base64.b64decode(image["data"]))
        return Path(path)
    except Exception:  # noqa: BLE001 - senza allegato si apre lo stesso
        return None


class AskBridge:
    """Finestra Rust + spalla Python: una per richiesta aperta."""

    def __init__(self, app, process, image=None, image_path=None):
        self.app = app
        self.process = process
        self.image = image
        self.image_path = image_path
        self.history: list[dict] = []
        self.closed = False
        self.busy = False
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._reader = threading.Thread(
            target=self._read_loop, name="nokk-dock-ask-bridge", daemon=True
        )
        self._reader.start()

    # -------------------------------------------------------------- avvio
    @classmethod
    def try_open(cls, app, image=None, question=None, binary=None):
        """Apre la finestra Rust, oppure `None` se conviene restare su Tk."""
        choice = backend_choice(app.config)
        if choice == "tk":
            return None
        path = binary or locate_binary(app.config)
        if not path:
            if choice == "rust":
                _log(app, "Finestra Rust non trovata: uso il pannello Tk.")
            return None
        image_path = save_attachment(image)
        args = [path, "--bridge", "--question", question or ""]
        if image_path is not None:
            args += ["--image", str(image_path)]
        if os.environ.get("NOKK_DOCK_ASK_OPAQUE") == "1":
            args.append("--opaque")
        try:
            process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except OSError as error:
            _log(app, "Finestra Rust non avviata: uso il pannello Tk.", error)
            cls._remove(image_path)
            return None
        bridge = cls(app, process, image=image, image_path=image_path)
        bridge._wait_ready(START_TIMEOUT)
        if bridge.closed:
            # Il processo è morto prima di dire `ready`: si torna su Tk.
            bridge.close()
            _log(app, "Finestra Rust muta all'avvio: uso il pannello Tk.")
            return None
        app.panel_opened()
        return bridge

    @staticmethod
    def _remove(path):
        if path is None:
            return
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass

    def _wait_ready(self, timeout):
        """Aspetta il primo messaggio: `ready` (o la chiusura immediata)."""
        deadline = timeout
        if self._ready.wait(deadline):
            return True
        return False

    # ------------------------------------------------------------ messaggi
    def send(self, message) -> bool:
        """Manda un messaggio alla finestra; `False` se il processo è andato."""
        if self.closed:
            return False
        line = json.dumps(message, ensure_ascii=False)
        with self._lock:
            try:
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def _read_loop(self):
        stream = self.process.stdout
        if stream is None:
            self._teardown()
            return
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            kind = message.get("type")
            if kind == "ready":
                self._ready.set()
            elif kind == "ask":
                text = str(message.get("text") or "").strip()
                if text and not self.busy:
                    threading.Thread(
                        target=self._answer,
                        args=(text,),
                        name="nokk-dock-ask-reply",
                        daemon=True,
                    ).start()
            elif kind == "closed":
                self._teardown()
                return
        self._teardown()

    def _answer(self, text):
        """Fa la richiesta vera e rimanda il risultato alla finestra."""
        if not text and not self.image:
            self.send({"type": "error", "message": "Scrivi una domanda per NOKK."})
            return
        prompt = text or str((self.app.config.get("ask") or {}).get("prompt") or "")
        image = self.image
        self.image = None
        self.busy = True
        self.send({"type": "status", "text": "NOKK sta pensando…"})
        try:
            result = self.app.client.ask(
                prompt,
                image=image,
                history=self.history,
                on_status=self._on_partial,
            )
        except NokkError as error:
            self.busy = False
            self.send({"type": "error", "message": error.message})
            return
        except Exception as error:  # noqa: BLE001 - mostrato nella finestra
            self.busy = False
            self.send({"type": "error", "message": f"Errore imprevisto: {error}"})
            return
        reply = str((result or {}).get("reply") or "")
        self.history.append({"role": "user", "content": prompt})
        self.history.append({"role": "assistant", "content": reply})
        self.history = self.history[-MAX_HISTORY_TURNS:]
        self.busy = False
        self.send({"type": "reply", "text": reply})

    def _on_partial(self, partial, _status=None):
        text = str(partial or "")
        if not text:
            return
        self.send({"type": "partial", "text": text[-4000:]})

    # ------------------------------------------------------------ chiusura
    def _teardown(self):
        if self.closed:
            return
        self.closed = True
        self._ready.set()
        self._remove(self.image_path)
        self.image_path = None
        closer = getattr(self.app, "panel_closed", None)
        if closer is not None:
            try:
                closer()
            except Exception:  # noqa: BLE001 - la finestra si chiude comunque
                pass

    def close(self):
        """Chiude la finestra: la finestra esce, il processo viene raccolto."""
        if self.closed:
            return
        self.send({"type": "close"})
        self._teardown()
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()


__all__ = ["AskBridge", "backend_choice", "binary_names", "locate_binary", "save_attachment"]
