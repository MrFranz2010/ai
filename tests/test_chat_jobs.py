import io
import json
import tempfile
import threading
import time
import unittest
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

import app
import request_state


def sample_config():
    config = app.default_config()
    config.update({
        "provider": "openai",
        "model": "gpt-4o-mini",
        "api_key": "sk-chiave-di-prova",
        "base_url": "",
        "terminal_enabled": False,
        "app_tools_enabled": False,
    })
    return config


class ChatJobFailureTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.old_config_file = app.CONFIG_FILE
        app.CONFIG_FILE = Path(self.directory.name) / "config.json"
        app._chat_jobs_loaded = False
        self.job_id = uuid.uuid4().hex
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
            app.chat_jobs[self.job_id] = {
                "status": "running",
                "created_at": time.time(),
                "updated_at": time.time(),
                "tool_events": [],
                "workspace": str(Path.cwd()),
                "approved": None,
            }
        self.config = sample_config()

    def tearDown(self):
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        app.CONFIG_FILE = self.old_config_file
        app._chat_jobs_loaded = False
        self.directory.cleanup()

    def run_job(self, error):
        with (
            patch("app.urlopen", side_effect=error),
            patch("app.time.sleep"),
        ):
            app.run_chat_job(
                self.job_id, [{"role": "user", "content": "ciao"}], self.config
            )
        with app.chat_jobs_lock:
            return dict(app.chat_jobs[self.job_id])

    def test_a_timed_out_provider_fails_the_job(self):
        job = self.run_job(TimeoutError("timed out"))
        self.assertEqual(job["status"], "failed")
        self.assertIn("non ha risposto in tempo", job["error"])

    def test_a_dropped_connection_fails_the_job(self):
        job = self.run_job(ConnectionResetError("remote closed"))
        self.assertEqual(job["status"], "failed")
        self.assertIn("Connessione al provider interrotta", job["error"])

    def test_a_transient_provider_error_is_retried(self):
        failure = app.HTTPError(
            "https://provider.example/chat", 503, "busy", {},
            io.BytesIO(b"busy"),
        )
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b"{}"
        with (
            patch("app.urlopen", side_effect=[failure, Response()]) as urlopen,
            patch("app.parse_tool_response", return_value=(
                {"role": "assistant", "content": "ok"}, [],
            )),
            patch("app.time.sleep"),
        ):
            app.run_chat_job(
                self.job_id, [{"role": "user", "content": "ciao"}], self.config
            )
        with app.chat_jobs_lock:
            job = dict(app.chat_jobs[self.job_id])
        self.assertEqual(urlopen.call_count, 2)
        self.assertEqual(job["status"], "complete")
        self.assertEqual(job["attempts"], 2)
        self.assertIn("503", job["last_error"])

    def test_an_authentication_error_is_not_retried(self):
        failure = app.HTTPError(
            "https://provider.example/chat", 401, "unauthorized", {},
            io.BytesIO(b"unauthorized"),
        )
        with (
            patch("app.urlopen", side_effect=[failure]) as urlopen,
            patch("app.time.sleep"),
        ):
            app.run_chat_job(
                self.job_id, [{"role": "user", "content": "ciao"}], self.config
            )
        with app.chat_jobs_lock:
            job = dict(app.chat_jobs[self.job_id])
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(job["status"], "failed")

    def test_an_unexpected_error_still_fails_the_job(self):
        job = self.run_job(RuntimeError("boom"))
        self.assertEqual(job["status"], "failed")
        self.assertIn("Errore inatteso", job["error"])

    def test_a_worker_that_dies_never_leaves_the_job_running(self):
        with patch("app.run_chat_job", side_effect=SystemExit("stop")):
            with self.assertRaises(SystemExit):
                app._run_chat_job_safely(self.job_id, [], self.config)
        with app.chat_jobs_lock:
            job = dict(app.chat_jobs[self.job_id])
        self.assertEqual(job["status"], "failed")
        self.assertIn("interrotta senza risposta", job["error"])


class StaleJobEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        base = Path(cls.directory.name)
        app.CONFIG_FILE = base / "config.json"
        app.WORKFLOWS_FILE = base / "workflows.json"
        app.PLANNER_FILE = base / "planner.json"
        app.TELEGRAM_FILE = base / "telegram.json"
        app.GOOGLE_CALENDAR_FILE = base / "google_calendar.json"
        app.API_FILE = base / "api.json"
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.AppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.directory.cleanup()

    def tearDown(self):
        with app.chat_jobs_lock:
            app.chat_jobs.clear()

    def make_job(self, age):
        job_id = uuid.uuid4().hex
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": time.time() - age,
                "updated_at": time.time() - age,
                "tool_events": [],
                "workspace": str(Path.cwd()),
                "approved": None,
            }
        return job_id

    def test_a_job_that_never_answers_is_reported_as_failed(self):
        job_id = self.make_job(app.CHAT_JOB_STALE_SECONDS + 10)
        with urlopen(f"{self.base_url}/api/jobs/{job_id}") as response:
            payload = json.loads(response.read())
        self.assertEqual(payload["status"], "failed")
        self.assertIn("minuti", payload["error"])

    def test_jobs_endpoint_lists_provider_duration_and_error(self):
        job_id = self.make_job(2)
        with app.chat_jobs_lock:
            app.chat_jobs[job_id].update({
                "status": "failed",
                "provider": "openai",
                "model": "gpt-test",
                "started_at": time.time() - 2,
                "finished_at": time.time(),
                "duration_seconds": 2.0,
                "attempts": 3,
                "error": "HTTP 503",
                "last_error": "HTTP 503",
            })
        with urlopen(f"{self.base_url}/api/jobs") as response:
            payload = json.loads(response.read())
        job = next(item for item in payload["jobs"] if item["id"] == job_id)
        self.assertEqual(job["provider"], "openai")
        self.assertEqual(job["model"], "gpt-test")
        self.assertEqual(job["duration_seconds"], 2.0)
        self.assertEqual(job["attempts"], 3)
        self.assertEqual(job["last_error"], "HTTP 503")

    def test_a_fresh_job_stays_running(self):
        job_id = self.make_job(1)
        with urlopen(f"{self.base_url}/api/jobs/{job_id}") as response:
            payload = json.loads(response.read())
        self.assertEqual(payload["status"], "running")

    def test_a_long_running_job_with_a_recent_heartbeat_stays_running(self):
        job_id = self.make_job(app.CHAT_JOB_STALE_SECONDS * 4)
        with app.chat_jobs_lock:
            app._touch_chat_job_locked(job_id)
        with urlopen(f"{self.base_url}/api/jobs/{job_id}") as response:
            payload = json.loads(response.read())
        self.assertEqual(payload["status"], "running")


class ChatJobAccountingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.old_config_file = app.CONFIG_FILE
        app.CONFIG_FILE = Path(self.directory.name) / "config.json"
        app._chat_jobs_loaded = False
        with app.chat_jobs_lock:
            app.chat_jobs.clear()

    def tearDown(self):
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        app.CONFIG_FILE = self.old_config_file
        app._chat_jobs_loaded = False
        self.directory.cleanup()

    def add_job(self, status, age=0):
        with app.chat_jobs_lock:
            app.chat_jobs[uuid.uuid4().hex] = {
                "status": status,
                "updated_at": time.time() - age,
            }

    def test_completed_jobs_do_not_block_new_requests(self):
        for _ in range(30):
            self.add_job("complete")
        with app.chat_jobs_lock:
            app._prune_chat_jobs_locked()
            self.assertEqual(app._active_chat_job_count_locked(), 0)

    def test_only_fresh_running_jobs_are_counted(self):
        for _ in range(4):
            self.add_job("running", age=1)
        self.add_job("awaiting_approval", age=1)
        with app.chat_jobs_lock:
            self.assertEqual(app._active_chat_job_count_locked(), 5)

    def test_stale_running_jobs_are_closed_and_ignored(self):
        self.add_job("running", age=app.CHAT_JOB_STALE_SECONDS + 10)
        with app.chat_jobs_lock:
            app._prune_chat_jobs_locked()
            job = next(iter(app.chat_jobs.values()))
            self.assertEqual(job["status"], "failed")
            self.assertEqual(app._active_chat_job_count_locked(), 0)

    def test_completed_metadata_survives_a_restart(self):
        job_id = uuid.uuid4().hex
        now = time.time()
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "complete",
                "created_at": now - 8,
                "started_at": now - 8,
                "finished_at": now,
                "updated_at": now,
                "duration_seconds": 8.0,
                "provider": "openai",
                "model": "gpt-test",
                "attempts": 2,
                "last_error": "HTTP 503",
            }
            app._save_chat_jobs_locked()
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        app._chat_jobs_loaded = False
        with app.chat_jobs_lock:
            app._ensure_chat_jobs_loaded_locked()
            restored = app.chat_jobs[job_id]
        self.assertEqual(restored["status"], "complete")
        self.assertEqual(restored["provider"], "openai")
        self.assertEqual(restored["model"], "gpt-test")
        self.assertEqual(restored["duration_seconds"], 8.0)
        self.assertEqual(restored["attempts"], 2)

    def test_internal_telegram_and_workflow_jobs_are_not_persisted(self):
        job_id = uuid.uuid4().hex
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": time.time(),
                "updated_at": time.time(),
                "ephemeral": True,
            }
            app._save_chat_jobs_locked()
        self.assertNotIn(job_id, {
            item.get("id") for item in app.load_chat_jobs()
        })
        listed = app.list_chat_jobs()
        self.assertNotIn(job_id, {item["id"] for item in listed})

    def test_storage_outage_does_not_break_job_updates(self):
        job_id = uuid.uuid4().hex
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            with patch(
                "app.save_chat_jobs",
                side_effect=Exception("storage non disponibile"),
            ):
                app._save_chat_jobs_locked()
        with app.chat_jobs_lock:
            self.assertEqual(app.chat_jobs[job_id]["status"], "running")

    def test_storage_outage_does_not_break_job_loading(self):
        with patch(
            "app.load_chat_jobs",
            side_effect=Exception("storage non disponibile"),
        ):
            app._chat_jobs_loaded = False
            with app.chat_jobs_lock:
                app._ensure_chat_jobs_loaded_locked()
        self.assertTrue(app._chat_jobs_loaded)

    def test_an_active_job_is_closed_after_a_restart(self):
        job_id = uuid.uuid4().hex
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": time.time(),
                "updated_at": time.time(),
                "provider": "openai",
                "model": "gpt-test",
            }
            app._save_chat_jobs_locked()
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        app._chat_jobs_loaded = False
        with app.chat_jobs_lock:
            app._ensure_chat_jobs_loaded_locked()
            restored = app.chat_jobs[job_id]
        self.assertEqual(restored["status"], "failed")
        self.assertIn("riavviato", restored["error"])
        self.assertIn("finished_at", restored)

    def test_a_heartbeat_keeps_a_long_running_job_alive(self):
        job_id = uuid.uuid4().hex
        old = time.time() - app.CHAT_JOB_STALE_SECONDS * 3
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": old,
                "updated_at": old,
            }
        with app.chat_jobs_lock:
            self.assertTrue(app._touch_chat_job_locked(job_id))
            app._prune_chat_jobs_locked()
            self.assertEqual(app.chat_jobs[job_id]["status"], "running")

    def test_the_heartbeat_thread_renews_a_long_running_job(self):
        job_id = uuid.uuid4().hex
        old = time.time() - app.CHAT_JOB_STALE_SECONDS * 3
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "running",
                "created_at": old,
                "updated_at": old,
            }
        with patch.object(app, "CHAT_JOB_HEARTBEAT_SECONDS", 0.01):
            stop = app._start_job_heartbeat(job_id)
            try:
                deadline = time.time() + 2
                while time.time() < deadline:
                    with app.chat_jobs_lock:
                        if app.chat_jobs[job_id]["updated_at"] > old + 1:
                            break
                    time.sleep(0.01)
                with app.chat_jobs_lock:
                    app._prune_chat_jobs_locked()
                    self.assertEqual(app.chat_jobs[job_id]["status"], "running")
            finally:
                stop.set()

    def test_a_finished_job_ignores_the_heartbeat(self):
        job_id = uuid.uuid4().hex
        old = time.time() - app.CHAT_JOB_STALE_SECONDS * 3
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "complete",
                "updated_at": old,
            }
        with app.chat_jobs_lock:
            self.assertFalse(app._touch_chat_job_locked(job_id))
            self.assertEqual(app.chat_jobs[job_id]["updated_at"], old)

    def test_finished_jobs_are_capped(self):
        for _ in range(app.MAX_STORED_CHAT_JOBS + 10):
            self.add_job("failed")
        with app.chat_jobs_lock:
            app._prune_chat_jobs_locked()
            self.assertEqual(len(app.chat_jobs), app.MAX_STORED_CHAT_JOBS)


class ChatJobOwnerTests(unittest.TestCase):
    """Due utenti non vedono gli identificativi e lo stato dei job altrui."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.old_config_file = app.CONFIG_FILE
        self.addCleanup(setattr, app, "CONFIG_FILE", self.old_config_file)
        app.CONFIG_FILE = Path(self.directory.name) / "config.json"
        app._chat_jobs_loaded = False
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        self.addCleanup(self._clear)

    def _clear(self):
        with app.chat_jobs_lock:
            app.chat_jobs.clear()
        app._chat_jobs_loaded = False

    def make_job(self, user):
        job_id = uuid.uuid4().hex
        now = time.time()
        with app.chat_jobs_lock:
            app.chat_jobs[job_id] = {
                "status": "complete",
                "created_at": now,
                "started_at": now,
                "finished_at": now,
                "updated_at": now,
                "user": user,
            }
        return job_id

    def list_for(self, user):
        token = request_state.bind(user)
        try:
            return [job["id"] for job in app.list_chat_jobs()]
        finally:
            request_state.unbind(token)

    def test_two_users_list_only_their_own_jobs(self):
        anna_job = self.make_job("anna")
        bruno_job = self.make_job("bruno")
        admin_job = self.make_job("")
        self.assertEqual(self.list_for("anna"), [anna_job])
        self.assertEqual(self.list_for("bruno"), [bruno_job])
        self.assertEqual(self.list_for(""), [admin_job])

    def test_the_owner_survives_a_restart(self):
        job_id = self.make_job("anna")
        with app.chat_jobs_lock:
            app._save_chat_jobs_locked()
            app.chat_jobs.clear()
        app._chat_jobs_loaded = False
        self.assertEqual(self.list_for("anna"), [job_id])
        self.assertEqual(self.list_for("bruno"), [])


if __name__ == "__main__":
    unittest.main()
