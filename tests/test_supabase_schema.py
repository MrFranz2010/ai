import re
import unittest
from pathlib import Path

from supabase_store import STATE_FILES


class SupabaseSchemaTests(unittest.TestCase):
    def test_every_state_file_is_allowed_by_the_key_constraint(self):
        root = Path(__file__).resolve().parents[1]
        # The schema plus the newest migration that redefines the constraint:
        # older migrations are history and must not be rewritten.
        newest = sorted((root / "supabase" / "migrations").glob("*.sql"))[-1]
        for relative_path in (
            "supabase/schema.sql",
            str(newest.relative_to(root)),
        ):
            with self.subTest(path=relative_path):
                sql = (root / relative_path).read_text(encoding="utf-8")
                match = re.search(
                    r"app_state_key_check check \((.*?)\);", sql, re.DOTALL
                )
                self.assertIsNotNone(match)
                body = match.group(1)
                self.assertIn("user/[A-Za-z0-9_.-]+/", body)
                for name in STATE_FILES:
                    self.assertIn(name.replace(".", r"\."), body)


if __name__ == "__main__":
    unittest.main()
