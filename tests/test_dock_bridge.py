"""Ponte Rust: configurazione, ricerca del binario e messaggi JSON.

Niente finestre né processi veri: qui si verifica la logica pura del ponte,
cioè come si sceglie il binario, come l'allegato finisce in cache e quali
righe JSON vengono scritte alla finestra.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nokk_dock import settings
from nokk_dock.ask_bridge import (
    AskBridge,
    backend_choice,
    locate_binary,
    save_attachment,
)


class FakeClient:
    def __init__(self, reply="Ecco la risposta.", error=None):
        self.reply = reply
        self.error = error
        self.calls = []

    def ask(self, text, image=None, history=None, on_status=None):
        self.calls.append({"text": text, "image": image, "history": list(history or [])})
        if on_status is not None:
            on_status("Scrivo…", None)
        if self.error is not None:
            raise self.error
        return {"reply": self.reply}


class FakeApp:
    def __init__(self, config=None, client=None):
        self.config = config if config is not None else settings.default_config()
        self.client = client or FakeClient()
        self.opened = 0
        self.closed = 0
        self.logs = []

    def panel_opened(self):
        self.opened += 1

    def panel_closed(self):
        self.closed += 1

    def _log_ui_error(self, message, error=None):
        self.logs.append((message, error))


def make_bridge(app, image=None):
    """Ponte senza processo reale: solo i campi che servono ai messaggi."""
    bridge = AskBridge.__new__(AskBridge)
    bridge.app = app
    bridge.process = None
    bridge.image = image
    bridge.image_path = None
    bridge.history = []
    bridge.closed = False
    bridge.busy = False
    import threading

    bridge._lock = threading.Lock()
    bridge._ready = threading.Event()
    bridge.sent = []
    bridge.send = lambda message: bridge.sent.append(message) or True
    return bridge


class BackendTests(unittest.TestCase):
    def test_default_backend_is_auto(self):
        self.assertEqual(backend_choice(settings.default_config()), "auto")

    def test_known_backends_survive_validation(self):
        for value in ("auto", "rust", "tk"):
            config = dict(settings.default_config(), ask={"backend": value})
            self.assertEqual(settings.validate_config(config)["ask"]["backend"], value)

    def test_unknown_backend_is_rejected(self):
        config = dict(settings.default_config(), ask={"backend": "cobol"})
        with self.assertRaises(ValueError):
            settings.validate_config(config)

    def test_binary_path_is_kept(self):
        config = dict(settings.default_config(), ask={"binary": "/opt/nokk/dock-rs"})
        self.assertEqual(
            settings.validate_config(config)["ask"]["binary"], "/opt/nokk/dock-rs"
        )


class TryOpenTests(unittest.TestCase):
    def test_tk_backend_never_spawns_the_binary(self):
        app = FakeApp()
        app.config["ask"]["backend"] = "tk"
        self.assertIsNone(AskBridge.try_open(app, question="Ciao"))

    def test_missing_binary_falls_back_to_tk(self):
        app = FakeApp()
        app.config["ask"]["backend"] = "rust"
        app.config["ask"]["binary"] = "/nonexistent/dock-rs"
        self.assertIsNone(AskBridge.try_open(app, question="Ciao"))
        self.assertEqual(app.opened, 0)


class LocateBinaryTests(unittest.TestCase):
    def test_explicit_path_must_exist(self):
        with tempfile.TemporaryDirectory() as folder:
            config = dict(settings.default_config(), ask={"binary": f"{folder}/nope"})
            self.assertIsNone(locate_binary(config))
            binary = Path(folder) / "dock-rs"
            binary.write_bytes(b"\x7fELF")
            config["ask"]["binary"] = str(binary)
            self.assertEqual(locate_binary(config), str(binary))

    def test_binary_found_in_crate_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "dock-rs" / "target" / "release" / "dock-rs"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"\x7fELF")
            self.assertEqual(locate_binary(root=folder), str(binary))

    def test_missing_binary_returns_none(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(locate_binary(root=folder))


class AttachmentTests(unittest.TestCase):
    def test_attachment_is_written_as_a_real_png(self):
        data = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        image = {
            "data": base64.b64encode(data).decode("ascii"),
            "mime_type": "image/png",
            "name": "screenshot.png",
        }
        with tempfile.TemporaryDirectory() as folder:
            path = save_attachment(image, directory=folder)
            self.assertIsNotNone(path)
            self.assertEqual(Path(path).read_bytes(), data)
            self.assertEqual(Path(path).suffix, ".png")

    def test_missing_attachment_is_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(save_attachment(None, directory=folder))
            self.assertIsNone(save_attachment({}, directory=folder))


class MessageTests(unittest.TestCase):
    def test_answer_sends_status_you_then_reply(self):
        app = FakeApp()
        bridge = make_bridge(app)
        bridge._answer("Ciao NOKK")
        kinds = [message["type"] for message in bridge.sent]
        self.assertEqual(kinds, ["status", "partial", "reply"])
        self.assertEqual(bridge.sent[-1]["text"], "Ecco la risposta.")
        self.assertEqual(app.client.calls[0]["text"], "Ciao NOKK")
        self.assertEqual(
            bridge.history,
            [
                {"role": "user", "content": "Ciao NOKK"},
                {"role": "assistant", "content": "Ecco la risposta."},
            ],
        )

    def test_error_becomes_a_message_not_an_exception(self):
        from nokk_dock.client import NokkError

        app = FakeApp(client=FakeClient(error=NokkError("Chiave non valida.")))
        bridge = make_bridge(app)
        bridge._answer("Ciao")
        self.assertEqual(bridge.sent[-1]["type"], "error")
        self.assertEqual(bridge.sent[-1]["message"], "Chiave non valida.")
        self.assertFalse(bridge.busy)

    def test_empty_question_uses_the_configured_prompt_with_an_image(self):
        app = FakeApp()
        app.config["ask"]["prompt"] = "Guarda lo screenshot e dimmi cosa vedi."
        bridge = make_bridge(app, image={"data": "", "mime_type": "image/png"})
        bridge._answer("")
        self.assertEqual(
            app.client.calls[0]["text"], "Guarda lo screenshot e dimmi cosa vedi."
        )

    def test_history_is_trimmed(self):
        app = FakeApp()
        bridge = make_bridge(app)
        bridge.history = [{"role": "user", "content": f"vecchio {i}"} for i in range(20)]
        bridge._answer("Nuova domanda")
        self.assertLessEqual(len(bridge.history), 12)
        self.assertEqual(bridge.history[-2]["content"], "Nuova domanda")


class ProtocolTests(unittest.TestCase):
    def test_reader_handles_ask_ready_and_closed(self):
        app = FakeApp()
        stream = io.StringIO(
            json.dumps({"type": "ready"}) + "\n"
            + json.dumps({"type": "ask", "text": "Ciao"}) + "\n"
            + json.dumps({"type": "closed"}) + "\n"
        )
        bridge = make_bridge(app)
        bridge.process = type("Proc", (), {"stdout": stream})()
        bridge._read_loop()
        self.assertTrue(bridge._ready.is_set())
        self.assertTrue(bridge.closed)
        self.assertEqual(app.closed, 1)

    def test_garbage_lines_are_ignored(self):
        app = FakeApp()
        stream = io.StringIO("non json\n[]\n\n" + json.dumps({"type": "ready"}) + "\n")
        bridge = make_bridge(app)
        bridge.process = type("Proc", (), {"stdout": stream})()
        bridge._read_loop()
        self.assertTrue(bridge._ready.is_set())


if __name__ == "__main__":
    unittest.main()
