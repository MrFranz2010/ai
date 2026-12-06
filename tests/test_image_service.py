import base64
import json
import unittest
from unittest.mock import patch

from image_service import DEFAULT_BASE_URL, generate_image, generations_endpoint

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
