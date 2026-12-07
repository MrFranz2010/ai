import contextlib
import threading
import unittest
from unittest import mock

import app
import background_jobs
import personal_data
import telegram_service


class BackgroundUsersTests(unittest.TestCase):
    """Procedure, bot e Telegram girano per ogni utente con i suoi dati."""

    def setUp(self):
        self.original_user = personal_data.current_user()
        personal_data.set_current_user("")
        self.addCleanup(personal_data.set_current_user, self.original_user)

    def test_scheduler_visits_each_user_with_own_context(self):
        seen = []
        stop = threading.Event()

        def fake_pass():
            seen.append(personal_data.current_user())
            if len(seen) == 2:
                stop.set()

        with mock.patch.object(
            personal_data, "background_users", return_value=["anna", "bruno"]
        ), mock.patch.object(app.user_state, "scope"), mock.patch.object(
            app.planner_scope, "scope"
        ), mock.patch.object(
            background_jobs, "run_scheduled_pass", side_effect=fake_pass
        ):
            background_jobs.scheduler_loop(stop)

        self.assertEqual(seen, ["anna", "bruno"])
        self.assertEqual(personal_data.current_user(), "")

    def test_telegram_polls_each_user_with_own_token(self):
        tokens = []
        stop = threading.Event()

        original_token = app.telegram_config.get("token")
        self.addCleanup(
            lambda: app.telegram_config.update({"token": original_token})
        )

        @contextlib.contextmanager
        def fake_context(user):
            previous = personal_data.current_user()
            personal_data.set_current_user(user)
            app.telegram_config["token"] = f"{user}-token" if user else "server-token"
            try:
                yield self
            finally:
                personal_data.set_current_user(previous)

        def fake_api(token, method, parameters, timeout=15):
            tokens.append(token)
            if len(tokens) == 2:
                stop.set()
            return []

        with mock.patch.object(
            personal_data, "background_users", return_value=["anna", "bruno"]
                ), mock.patch.object(
            personal_data, "user_context", fake_context
        ), mock.patch.object(app, "telegram_api_call", side_effect=fake_api), \
                mock.patch.object(app, "publish_telegram_commands"):
            telegram_service._telegram_poll_loop(stop)

        self.assertEqual(tokens, ["anna-token", "bruno-token"])
        self.assertEqual(personal_data.current_user(), "")


if __name__ == "__main__":
    unittest.main()
