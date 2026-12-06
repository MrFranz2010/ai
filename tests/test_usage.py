import unittest

from usage_service import add_to_day, estimate_usage, normalize_usage


class UsageTests(unittest.TestCase):
    def test_openai_usage_is_read(self):
        usage = normalize_usage("openai", {
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
        })
        self.assertEqual(usage, {"input": 10, "output": 4, "total": 14})

    def test_anthropic_and_google_usage_are_read(self):
        self.assertEqual(
            normalize_usage("anthropic", {"usage": {"input_tokens": 7, "output_tokens": 3}}),
            {"input": 7, "output": 3, "total": 10},
        )
        self.assertEqual(
            normalize_usage("google", {
                "usageMetadata": {
                    "promptTokenCount": 8,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 10,
                }
            }),
            {"input": 8, "output": 2, "total": 10},
        )

    def test_missing_usage_returns_none_and_estimation_is_available(self):
        self.assertIsNone(normalize_usage("openai", {"choices": []}))
        estimated = estimate_usage([{"role": "user", "content": "x" * 40}], "y" * 8)
        self.assertEqual(estimated, {"input": 10, "output": 2, "total": 12})

    def test_days_accumulate(self):
        days = add_to_day({}, "2026-12-06", {"input": 3, "output": 2, "total": 5})
        days = add_to_day(days, "2026-12-06", {"input": 1, "output": 1, "total": 2})
        self.assertEqual(days["2026-12-06"], {
            "input": 4, "output": 3, "total": 7, "requests": 2,
        })


if __name__ == "__main__":
    unittest.main()
