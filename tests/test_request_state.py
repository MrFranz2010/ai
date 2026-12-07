import json
import tempfile
import traceback
import threading
import unittest
from pathlib import Path
from unittest import mock

import app
import personal_data
import request_state


class RequestStateConcurrencyTests(unittest.TestCase):
    """Due richieste simultanee non si scambiano piano, Telegram e procedure."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.files = {
            "CONFIG_FILE": app.CONFIG_FILE,
            "PLANNER_FILE": app.PLANNER_FILE,
            "TELEGRAM_FILE": app.TELEGRAM_FILE,
            "WORKFLOWS_FILE": app.WORKFLOWS_FILE,
        }
        app.CONFIG_FILE = folder / "config.json"
        app.PLANNER_FILE = folder / "planner.json"
        app.TELEGRAM_FILE = folder / "telegram.json"
        app.WORKFLOWS_FILE = folder / "workflows.json"
        personal_data.reset_cache()
        self.addCleanup(personal_data.reset_cache)
        self.addCleanup(self._restore)
        self.addCleanup(personal_data.set_current_user, "")

    def _restore(self):
        for name, value in self.files.items():
            setattr(app, name, value)
        personal_data.reset_cache()

    def test_two_users_keep_their_own_state_at_the_same_time(self):
        barrier = threading.Barrier(2)
        results = {}
        errors = []

        def worker(name, token, item_id):
            state = request_state.bind(name)
            try:
                app.planner["events"] = [
                    {"id": item_id, "title": f"Evento di {name}"}
                ]
                app.telegram_config["token"] = token
                app.workflows.extend([{"id": f"wf-{name}"}])
                barrier.wait()
                results[name] = {
                    "user": personal_data.current_user(),
                    "events": app.planner["events"],
                    "token": app.telegram_config["token"],
                    "workflows": app.workflows.copy(),
                }
            except Exception as error:  # pragma: no cover - solo diagnostica
                errors.append(traceback.format_exc())
            finally:
                request_state.unbind(state)

        threads = [
            threading.Thread(target=worker, args=("anna", "anna-token", "1" * 32)),
            threading.Thread(target=worker, args=("bruno", "bruno-token", "2" * 32)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertEqual(results["anna"]["user"], "anna")
        self.assertEqual(results["anna"]["token"], "anna-token")
        self.assertEqual(
            [event["title"] for event in results["anna"]["events"]],
            ["Evento di anna"],
        )
        self.assertEqual(results["anna"]["workflows"], [{"id": "wf-anna"}])
        self.assertEqual(results["bruno"]["user"], "bruno")
        self.assertEqual(results["bruno"]["token"], "bruno-token")
        self.assertEqual(
            [event["title"] for event in results["bruno"]["events"]],
            ["Evento di bruno"],
        )
        self.assertEqual(results["bruno"]["workflows"], [{"id": "wf-bruno"}])
        self.assertEqual(personal_data.current_user(), "")

        base = Path(self.temp.name)
        personal_data.reset_cache()
        for name, token in (("anna", "anna-token"), ("bruno", "bruno-token")):
            planner = personal_data.planner(name)
            self.assertEqual(
                [event["title"] for event in planner["events"]],
                [f"Evento di {name}"],
            )
            if not hasattr(app, "user_state"):
                continue
            folder = base / "users" / name
            telegram = json.loads((folder / "telegram.json").read_text())
            workflows = json.loads((folder / "workflows.json").read_text())
            self.assertEqual(telegram["token"], token)
            self.assertEqual(workflows, [{"id": f"wf-{name}"}])


if __name__ == "__main__":
    unittest.main()
