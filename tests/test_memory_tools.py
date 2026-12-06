import unittest
from unittest.mock import patch

import app


class MemoryToolTests(unittest.TestCase):
    def setUp(self):
        self.facts = ["Preferisco risposte brevi."]
        patcher = patch.object(app, "user_memory_loader", lambda: list(self.facts))
        patcher.start()
        self.addCleanup(patcher.stop)
        saver = patch.object(
            app, "user_memory_saver", lambda values: self.facts.clear() or self.facts.extend(values)
        )
        saver.start()
        self.addCleanup(saver.stop)

    def test_a_fact_is_saved_once(self):
        result = app.add_user_memory("  Studio fisica. ")
        self.assertFalse(result["already_saved"])
        self.assertIn("Studio fisica.", self.facts)
        duplicate = app.add_user_memory("studio fisica.")
        self.assertTrue(duplicate["already_saved"])
        self.assertEqual(len(self.facts), 2)

    def test_forget_removes_only_the_exact_fact(self):
        app.add_user_memory("Studio fisica.")
        app.forget_user_memory("Preferisco risposte brevi.")
        self.assertEqual(self.facts, ["Studio fisica."])
        with self.assertRaises(ValueError):
            app.forget_user_memory("Non esiste.")

    def test_empty_facts_are_refused(self):
        with self.assertRaises(ValueError):
            app.add_user_memory("   ")
        with self.assertRaises(ValueError):
            app.forget_user_memory("")


if __name__ == "__main__":
    unittest.main()
