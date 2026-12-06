import unittest

from push_service import generate_vapid, public_key_from_private


class PushTests(unittest.TestCase):
    def test_vapid_keys_are_consistent(self):
        public_key, private_pem = generate_vapid()
        self.assertGreater(len(public_key), 80)
        self.assertIn("PRIVATE KEY", private_pem)
        self.assertEqual(public_key_from_private(private_pem), public_key)

    def test_public_key_is_urlsafe(self):
        public_key, _ = generate_vapid()
        self.assertNotIn("+", public_key)
        self.assertNotIn("/", public_key)
        self.assertNotIn("=", public_key)


if __name__ == "__main__":
    unittest.main()
