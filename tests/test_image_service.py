import base64
import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from image_service import DEFAULT_BASE_URL, XKIRO_BASE_URL, generate_image, generations_endpoint

PNG = b"\x89PNG\r\n\x1a\n" + b"nokk"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self.payload


class ImageServiceTests(unittest.TestCase):
    def test_endpoint_accepts_base_or_full_path(self):
        self.assertEqual(
            generations_endpoint(""),
            f"{DEFAULT_BASE_URL}/images/generations",
        )
        self.assertEqual(
            generations_endpoint("https://example.test/v1/"),
            "https://example.test/v1/images/generations",
        )
        full = "https://example.test/v1/images/generations"
        self.assertEqual(generations_endpoint(full), full)

    def test_b64_image_is_decoded_and_request_is_openai_compatible(self):
        payload = json.dumps({
            "data": [{"b64_json": base64.b64encode(PNG).decode("ascii")}]
        }).encode("utf-8")
        with patch("image_service.urlopen", return_value=FakeResponse(payload)) as call:
            content, mime, extension = generate_image(
                "https://example.test/v1", "secret", "gpt-image-1",
                "Un gatto", "1024x1024",
            )
        self.assertEqual(content, PNG)
        self.assertEqual((mime, extension), ("image/png", ".png"))
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://example.test/v1/images/generations")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        body = json.loads(request.data)
        self.assertEqual(body["model"], "gpt-image-1")
        self.assertEqual(body["response_format"], "b64_json")

    def test_xkiro_job_is_polled_and_image_downloaded(self):
        job = json.dumps({
            "id": "job-123",
            "object": "image.generation.job",
            "status": "processing",
        }).encode("utf-8")
        processing = json.dumps({
            "id": "job-123",
            "status": "processing",
        }).encode("utf-8")
        succeeded = json.dumps({
            "id": "job-123",
            "status": "succeeded",
            "data": [{"url": "https://cdn.xkiro.com/images/test.png"}],
        }).encode("utf-8")
        with patch(
            "image_service.urlopen",
            side_effect=[FakeResponse(job), FakeResponse(processing), FakeResponse(succeeded), FakeResponse(PNG)],
        ) as call, patch("image_service.time.sleep") as sleep:
            content, mime, extension = generate_image(
                XKIRO_BASE_URL, "secret", "openai/gpt-image-2.5",
                "Un faro", "1024x1024",
            )
        self.assertEqual((content, mime, extension), (PNG, "image/png", ".png"))
        self.assertEqual(call.call_count, 4)
        post = call.call_args_list[0].args[0]
        self.assertEqual(post.full_url, f"{XKIRO_BASE_URL}/images/generations")
        self.assertEqual(post.get_header("Authorization"), "Bearer secret")
        body = json.loads(post.data)
        self.assertNotIn("response_format", body)
        self.assertEqual(body["model"], "openai/gpt-image-2.5")
        poll = call.call_args_list[1].args[0]
        self.assertEqual(poll.full_url, f"{XKIRO_BASE_URL}/images/generations/job-123")
        self.assertEqual(poll.get_header("Authorization"), "Bearer secret")
        self.assertEqual(sleep.call_count, 2)

    def test_xkiro_blocked_job_reports_reason(self):
        job = json.dumps({"id": "job-456", "status": "processing"}).encode("utf-8")
        blocked = json.dumps({
            "id": "job-456",
            "status": "blocked",
            "error": {"message": "contenuto non consentito"},
        }).encode("utf-8")
        with patch(
            "image_service.urlopen",
            side_effect=[FakeResponse(job), FakeResponse(blocked)],
        ), patch("image_service.time.sleep"):
            with self.assertRaisesRegex(ValueError, "contenuto non consentito"):
                generate_image(XKIRO_BASE_URL, "secret", "sensenova/sensenova-u1.5-lite", "test")

    def test_retired_xkiro_free_model_has_actionable_error(self):
        error = HTTPError(
            f"{XKIRO_BASE_URL}/images/generations",
            404,
            "Not Found",
            None,
            io.BytesIO(json.dumps({
                "error": {"message": "Model 'sensenova/sensenova-u1.5-lite' not found"},
            }).encode("utf-8")),
        )
        with patch("image_service.urlopen", side_effect=error):
            with self.assertRaisesRegex(ValueError, "non è più disponibile"):
                generate_image(
                    XKIRO_BASE_URL, "secret", "sensenova/sensenova-u1.5-lite",
                    "Un gatto",
                )

    def test_invalid_bytes_are_refused(self):
        payload = json.dumps({
            "data": [{"b64_json": base64.b64encode(b"not an image").decode("ascii")}]
        }).encode("utf-8")
        with patch("image_service.urlopen", return_value=FakeResponse(payload)):
            with self.assertRaises(ValueError):
                generate_image("", "", "model", "test")

    def test_missing_prompt_and_bad_size_are_refused(self):
        with self.assertRaises(ValueError):
            generate_image("", "", "model", " ")
        with self.assertRaises(ValueError):
            generate_image("", "", "model", "test", "huge")


if __name__ == "__main__":
    unittest.main()
