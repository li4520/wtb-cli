import io
import json
import pathlib
import unittest
from unittest.mock import patch
from urllib.error import URLError

from wtb_cli.cli import main


FIXTURES = pathlib.Path(__file__).parent / "fixtures"
APP_ID = "6411cc9403641a0e38e15115"
WTBID = "6437c84ff941ab0e28ee8078"
SITE_HOST = "example.invalid"


def product_url(slug: str) -> str:
    return f"https://{SITE_HOST}/products/specialty/{slug}"


class FakeClient:
    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout
        self.lookup_calls = []

    def lookup(self, **kwargs):
        self.lookup_calls.append(kwargs)
        return {
            "meta": {
                "summary": {"nbres": 1},
                "location": {"zip_code": kwargs["location"].zip_code},
                "product": {"name": "Example Product"},
                "pagination": {"has_more": False},
            },
            "online": [
                {"retailer": {"name": "Walgreens"}, "availability": {"price": 24.99}}
            ],
            "in_store": [
                {
                    "retailer": {"name": "Walgreens"},
                    "store": {"name": "Walgreens", "address": "7575 31st Ave"},
                    "distance_miles": 0.8,
                }
            ],
        }

    def get_app_config(self, app_id: str, host: str):
        return {"app_id": app_id, "host": host}

    def get_widget_config(self, wtbid: str):
        return {"wtbid": wtbid}


def fake_fetch_html(url: str, timeout: float = 20.0) -> str:
    with open(FIXTURES / "pdp_fixture_basic.html", encoding="utf-8") as fh:
        return fh.read()


def fake_fetch_html_without_product(url: str, timeout: float = 20.0) -> str:
    return "<html><body><h1>No buy now metadata</h1></body></html>"


def fake_fetch_html_without_eans(url: str, timeout: float = 20.0) -> str:
    return """
        <html>
          <head><meta name="buyNowProviderId" content="mikmak"></head>
          <body>
            <a class="swn-tag-wtb-btn style-as-buynow"
               data-product-id="61039126"
               data-product-name="Example Product"
               href="https://example.invalid/products/specialty/example-product">
              Buy Now
            </a>
          </body>
        </html>
    """


def fake_fetch_html_with_upc(url: str, timeout: float = 20.0) -> str:
    return """
        <html>
          <head><meta name="buyNowProviderId" content="mikmak"></head>
          <body>
            <a class="swn-tag-wtb-btn style-as-buynow"
               data-product-id="123456789012"
               data-product-name="Example Product"
               href="https://example.invalid/products/specialty/example-product">
              Buy Now
            </a>
          </body>
        </html>
    """


class CliTests(unittest.TestCase):
    def test_lookup_json_output(self) -> None:
        client = FakeClient()
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                product_url("example-product"),
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: client,
            fetch_html=fake_fetch_html,
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr.getvalue(), "")
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["meta"]["config"]["app_id"], APP_ID)
        self.assertEqual(data["meta"]["config"]["wtbid"], WTBID)
        self.assertEqual(data["meta"]["page"]["product_id"], "61039126")
        self.assertEqual(client.lookup_calls[0]["product_code"], "0035000979087")
        self.assertEqual(client.lookup_calls[0]["idtype"], "gtin")
        self.assertEqual(client.lookup_calls[0]["current_url"], product_url("example-product"))
        self.assertEqual(data["online"][0]["retailer"]["name"], "Walgreens")
        self.assertEqual(data["in_store"][0]["store"]["address"], "7575 31st Ave")

    def test_lookup_uses_product_id_when_eans_are_missing(self) -> None:
        client = FakeClient()
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                product_url("example-product"),
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: client,
            fetch_html=fake_fetch_html_without_eans,
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(client.lookup_calls[0]["product_code"], "61039126")
        self.assertEqual(client.lookup_calls[0]["idtype"], "mpn")

    def test_lookup_uses_upc_idtype_for_twelve_digit_product_ids(self) -> None:
        client = FakeClient()
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                product_url("example-product"),
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: client,
            fetch_html=fake_fetch_html_with_upc,
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(client.lookup_calls[0]["product_code"], "123456789012")
        self.assertEqual(client.lookup_calls[0]["idtype"], "upc")

    def test_lookup_uses_configured_country_from_environment(self) -> None:
        client = FakeClient()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict("os.environ", {"WTB_COUNTRY": "FR"}, clear=False):
            exit_code = main(
                [
                    "lookup",
                    "--app-id",
                    APP_ID,
                    "--wtbid",
                    WTBID,
                    "--ean",
                    "35000979087",
                    "--zip",
                    "75001",
                    "--format",
                    "json",
                ],
                stdout=stdout,
                stderr=stderr,
                client_factory=lambda timeout: client,
            )
        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr.getvalue(), "")
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["meta"]["config"]["country"], "FR")
        self.assertEqual(client.lookup_calls[0]["country"], "FR")
        self.assertEqual(client.lookup_calls[0]["location"].country, "FR")

    def test_diag_config_json_output(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "diag",
                "config",
                "--app-id",
                APP_ID,
                "--host",
                SITE_HOST,
                "--wtbid",
                WTBID,
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: FakeClient(timeout),
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr.getvalue(), "")
        payload = json.loads(stdout.getvalue())
        self.assertIsNone(payload["defaults"]["host"])
        self.assertEqual(payload["remote"]["app"]["host"], SITE_HOST)
        self.assertEqual(payload["remote"]["widget"]["wtbid"], WTBID)

    def test_diag_config_rejects_invalid_host(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "diag",
                "config",
                "--app-id",
                APP_ID,
                "--host",
                "localhost",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: FakeClient(timeout),
        )
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["error"]["type"], "ValueError")
        self.assertIn("public DNS hostname", payload["error"]["message"])

    def test_diag_config_rejects_non_hex_app_id(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "diag",
                "config",
                "--app-id",
                "../../../admin",
                "--host",
                SITE_HOST,
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: FakeClient(timeout),
        )
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["error"]["type"], "ValueError")
        self.assertIn("24-character hexadecimal", payload["error"]["message"])

    def test_lookup_caps_timeout(self) -> None:
        seen_timeouts: list[float] = []

        def factory(timeout: float) -> FakeClient:
            seen_timeouts.append(timeout)
            return FakeClient(timeout)

        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "--timeout",
                "999999",
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                product_url("example-product"),
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=factory,
            fetch_html=fake_fetch_html,
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(seen_timeouts, [120.0])

    def test_json_errors_redact_network_details(self) -> None:
        class RaisingClient(FakeClient):
            def lookup(self, **kwargs):
                raise URLError("http://10.0.0.1/internal")

        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--ean",
                "35000979087",
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: RaisingClient(timeout),
        )
        self.assertEqual(exit_code, 1)
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["error"]["type"], "URLError")
        self.assertEqual(payload["error"]["message"], "Request failed")

    def test_lookup_json_error_output(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                product_url("missing"),
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: FakeClient(timeout),
            fetch_html=fake_fetch_html_without_product,
        )
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["error"]["type"], "ValueError")
        self.assertIn("Could not find a product code on the product page", payload["error"]["message"])

    def test_lookup_rejects_invalid_urls(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        exit_code = main(
            [
                "lookup",
                "--app-id",
                APP_ID,
                "--wtbid",
                WTBID,
                "--url",
                "file:///etc/hosts",
                "--zip",
                "10001",
                "--format",
                "json",
            ],
            stdout=stdout,
            stderr=stderr,
            client_factory=lambda timeout: FakeClient(timeout),
        )
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["error"]["type"], "ValueError")
        self.assertIn("HTTPS product URLs", payload["error"]["message"])


if __name__ == "__main__":
    unittest.main()
