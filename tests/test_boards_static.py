import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError

import app


class BoardsStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        base = Path(cls.directory.name)
        app.CONFIG_FILE = base / "config.json"
        app.BOARDS_FILE = base / "boards.json"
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

    def _get(self, path):
        try:
            with urlopen(self.base_url + path) as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def test_boards_page_served(self):
        status, ctype, body = self._get("/boards")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"Bacheche", body)

    def test_boards_page_slash(self):
        status, ctype, _ = self._get("/boards/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)

    def test_boards_css(self):
        status, ctype, _ = self._get("/boards/style.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", ctype)

    def test_boards_js(self):
        status, ctype, _ = self._get("/boards/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", ctype)

    def test_no_path_traversal(self):
        for p in ("/boards/../app.py", "/boards/../../etc/passwd", "/boards/%2e%2e/app.py"):
            status, _, _ = self._get(p)
            self.assertNotEqual(status, 200, p)


if __name__ == "__main__":
    unittest.main()
