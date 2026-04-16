import gzip
import io
import unittest
from urllib.error import HTTPError
from urllib.request import Request

from wtb_cli.http_utils import MAX_RESPONSE_BYTES, NoRedirectHandler, read_response_bytes


class FakeResponse:
    def __init__(self, body: bytes, encoding: str = "") -> None:
        self.headers = {"Content-Encoding": encoding}
        self._stream = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)


class HttpUtilsTests(unittest.TestCase):
    def test_redirects_are_rejected(self) -> None:
        handler = NoRedirectHandler()
        request = Request("https://example.com")

        with self.assertRaises(HTTPError):
            handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example")

    def test_read_response_bytes_returns_plain_body(self) -> None:
        response = FakeResponse(b"hello")
        self.assertEqual(read_response_bytes(response), b"hello")

    def test_read_response_bytes_rejects_plain_bodies_over_limit(self) -> None:
        response = FakeResponse(b"x" * (MAX_RESPONSE_BYTES + 1))
        with self.assertRaises(ValueError):
            read_response_bytes(response)

    def test_read_response_bytes_rejects_gzip_bodies_over_limit(self) -> None:
        compressed = gzip.compress(b"x" * (MAX_RESPONSE_BYTES + 1))
        response = FakeResponse(compressed, "gzip")
        with self.assertRaises(ValueError):
            read_response_bytes(response)


if __name__ == "__main__":
    unittest.main()
