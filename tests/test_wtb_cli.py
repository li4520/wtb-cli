import json
import os
import pathlib
import unittest


FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def read_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def read_json(name: str) -> dict:
    return json.loads(read_text(name))


class FixtureTests(unittest.TestCase):
    def test_pdp_fixture_contains_primary_buy_now_metadata(self) -> None:
        html = read_text("pdp_fixture_variant.html")
        self.assertIn('data-ref="productStickyNav:btnBuyNow"', html)
        self.assertIn('data-eans="35000979087"', html)
        self.assertIn('data-product-id="61039126"', html)
        self.assertIn("Example Product", html)
        self.assertIn('content="mikmak"', html)
        self.assertIn("6411cc9403641a0e38e15115", html)

    def test_availability_fixture_has_online_and_in_store_rows(self) -> None:
        payload = read_json("swaven_availability_store.json")
        rows = payload["d"]
        self.assertGreater(payload["nbres"], 0)
        self.assertGreater(payload["nbrefret"], 0)
        self.assertTrue(any(row.get("sonline") for row in rows))
        self.assertTrue(any(row.get("soffline") for row in rows))
        self.assertTrue(any(row.get("clkurl") for row in rows if row.get("sonline")))
        self.assertTrue(any(row.get("sgmapurl") for row in rows if row.get("soffline")))

    def test_zero_result_fixture_is_empty(self) -> None:
        payload = read_json("swaven_availability_empty.json")
        self.assertEqual(payload["nbres"], 0)
        self.assertEqual(payload["nbrefret"], 0)
        self.assertEqual(payload["d"], [])


class LiveSmokeTests(unittest.TestCase):
    def test_live_smoke_scaffold_is_skipped_by_default(self) -> None:
        if os.environ.get("WTB_LIVE") != "1":
            self.skipTest("Live smoke disabled; set WTB_LIVE=1 to enable")

        import urllib.request
        import json

        url = "https://wtb-api-hub.swaven.com/cache/wtb/v2/api/conf/6437c84ff941ab0e28ee8078"
        with urllib.request.urlopen(url, timeout=15) as response:
            body = response.read().decode("utf-8")

        payload = json.loads(body)
        self.assertIsInstance(payload, dict)
