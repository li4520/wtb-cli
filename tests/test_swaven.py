import unittest

from wtb_cli.models import LocationInput
from wtb_cli.swaven import SwavenClient, extract_product_lookup, normalize_availability_payload


def sample_payload() -> dict:
    return {
        "tooks": 82,
        "cache": False,
        "nbres": 2,
        "nbrefret": 2,
        "avgdst": 1.1,
        "mindst": 0.8,
        "maxdst": 1.5,
        "avgp": 24.49,
        "minp": 19.97,
        "maxp": 24.99,
        "dsid": "847_WEB",
        "lockdown": False,
        "loc": {
            "Latitude": 40.7537,
            "Longitude": -73.8892,
            "Address": "11372",
            "City": "",
            "ZipCode": "11372",
            "State": "NY",
            "Country": "US",
            "Source": "request",
            "RegionIsMetric": False,
            "CurrencySymbol": "$",
            "ISOCurrencySymbol": "USD",
            "PlaceType": "",
            "IsDefaultLocation": False,
        },
        "prd": {
            "id": "0035000979087",
            "ean": "0035000979087",
            "pid": "0035000979087_US",
            "pimgurl": "https://example.invalid/image.png",
            "pbr": "Example Brand",
            "pname": "Example Whitening Pen",
            "pname2": "EW Overnight Pen 3% HP AHW",
            "ppckg": "0.08 OZ",
            "pdescr": "Example description",
            "srcpid": "61039126",
            "range": "At Home Care",
            "productLine": "Example EW Overnight Pen At Home Care",
            "mpn": "61039126",
            "mappingIds": ["example-ew-overnight-pen-3-hp-ahw"],
            "rets": [847, 259],
        },
        "d": [
            {
                "pid": "0035000979087_US",
                "productId": "0035000979087",
                "ean": "0035000979087",
                "pname": "Example Whitening Pen",
                "ppckg": "0.08 OZ",
                "rpid": "B082YHNBMG",
                "rid": 265,
                "rcode": "265",
                "amz": True,
                "rname": "Amazon.com",
                "rcat": "MASS",
                "rlogo": "https://example.invalid/amazon.png",
                "rlogoid": "265_2048",
                "rurl": "http://www.amazon.com",
                "raff": True,
                "raffprgid": 123,
                "sid": "265_WEB",
                "stid": 2048,
                "sname": "Amazon",
                "scountry": "US",
                "sonline": True,
                "soffline": False,
                "surl": "https://www.amazon.com",
                "sgmapurl": None,
                "sdst": 0,
                "clkurl": "https://example.invalid/click",
                "carturl": "https://example.invalid/cart",
                "pr": 19.97,
                "currency": "USD",
                "av": True,
                "priority": True,
            },
            {
                "pid": "0035000979087_US",
                "productId": "0035000979087",
                "ean": "0035000979087",
                "pname": "Example Whitening Pen",
                "ppckg": "0.08 OZ",
                "rpid": None,
                "rid": 847,
                "rcode": "847",
                "amz": False,
                "rname": "Walgreens",
                "rcat": "DRUG",
                "rlogo": "https://example.invalid/walgreens.png",
                "rlogoid": "847",
                "rurl": "https://www.walgreens.com",
                "raff": True,
                "raffprgid": 12801,
                "sid": "847_zzw-223@627-sb6-r6k",
                "stid": 0,
                "sname": "Walgreens",
                "saddr": "7575 31st Ave",
                "szc": "11370",
                "scity": "East Elmhurst",
                "sstate": "NY",
                "scountry": "US",
                "sphonenumber": "(718) 446-0300",
                "sphoneintl": "+1 718-446-0300",
                "sonline": False,
                "soffline": True,
                "surl": None,
                "sgmapurl": "https://www.google.com/maps/search/Walgreens",
                "sdst": 0.8,
                "stz": "America/New_York",
                "sopen24": False,
                "sopeningt": 3,
                "sopeningschema": ["Mo 7:00-23:00"],
                "slat": 40.7603,
                "slng": -73.8915,
                "clkurl": None,
                "carturl": None,
                "pr": 24.99,
                "currency": "USD",
                "av": True,
                "priority": False,
                "sbrick": True,
            },
        ],
        "next2": "token123",
        "next": ["https://example.invalid/next"],
    }


class RecordingClient(SwavenClient):
    def __init__(self) -> None:
        super().__init__(timeout=1.0)
        self.urls: list[str] = []

    def _request_json(self, url: str) -> dict:
        self.urls.append(url)
        return {}


class SwavenNormalizationTests(unittest.TestCase):
    def test_normalize_payload_groups_online_and_store_rows(self) -> None:
        normalized = normalize_availability_payload(sample_payload())
        self.assertEqual(normalized["meta"]["summary"]["nbres"], 2)
        self.assertEqual(normalized["meta"]["location"]["zip_code"], "11372")
        self.assertEqual(normalized["meta"]["product"]["source_product_id"], "61039126")
        self.assertTrue(normalized["meta"]["pagination"]["has_more"])
        self.assertEqual(len(normalized["online"]), 1)
        self.assertEqual(len(normalized["in_store"]), 1)
        self.assertEqual(normalized["online"][0]["retailer"]["name"], "Amazon.com")
        self.assertEqual(normalized["in_store"][0]["store"]["name"], "Walgreens")
        self.assertEqual(normalized["in_store"][0]["distance_miles"], 0.8)
        self.assertFalse(normalized["online"][0]["retailer"]["trusted"])
        self.assertEqual(normalized["online"][0]["retailer"]["source"], "third_party")
        self.assertFalse(normalized["online"][0]["commerce"]["trusted"])
        self.assertEqual(normalized["online"][0]["commerce"]["source"], "third_party")
        self.assertFalse(normalized["meta"]["product"]["trusted"])
        self.assertEqual(normalized["meta"]["product"]["source"], "third_party")

    def test_normalize_payload_handles_empty_results(self) -> None:
        payload = sample_payload()
        payload["d"] = []
        payload["next"] = None
        payload["next2"] = None
        normalized = normalize_availability_payload(payload)
        self.assertEqual(normalized["online"], [])
        self.assertEqual(normalized["in_store"], [])
        self.assertFalse(normalized["meta"]["pagination"]["has_more"])

    def test_location_to_params(self) -> None:
        params = LocationInput(zip_code="10001", lat=40.75, lng=-73.99, country="US").to_params()
        self.assertEqual(params["zc"], "10001")
        self.assertEqual(params["lat"], 40.75)
        self.assertEqual(params["lng"], -73.99)

    def test_extract_product_lookup_uses_first_product_entry(self) -> None:
        payload = {
            "p": [
                {
                    "id": "0035000979087",
                    "ean": "0035000979087",
                    "pid": "0035000979087_US",
                    "srcpid": "61039126",
                    "mpn": "61039126",
                    "pname": "Example Whitening Pen",
                }
            ]
        }
        self.assertEqual(
            extract_product_lookup(payload),
            {
                "id": "0035000979087",
                "ean": "0035000979087",
                "pid": "0035000979087_US",
                "srcpid": "61039126",
                "mpn": "61039126",
                "name": "Example Whitening Pen",
            },
        )

    def test_normalize_payload_sanitizes_unsafe_urls(self) -> None:
        payload = sample_payload()
        payload["prd"]["pimgurl"] = "javascript:alert(1)"
        payload["d"][0]["clkurl"] = "javascript:alert(1)"
        payload["d"][0]["carturl"] = "http://127.0.0.1/cart"
        payload["d"][0]["rlogo"] = "file:///etc/passwd"
        payload["d"][0]["rurl"] = "http://localhost"
        payload["d"][1]["sgmapurl"] = "http://[::1]/maps"

        normalized = normalize_availability_payload(payload)
        self.assertNotIn("image_url", normalized["meta"]["product"])
        self.assertNotIn("click_url", normalized["online"][0]["commerce"])
        self.assertNotIn("cart_url", normalized["online"][0]["commerce"])
        self.assertNotIn("logo", normalized["online"][0]["retailer"])
        self.assertNotIn("url", normalized["online"][0]["retailer"])
        self.assertNotIn("maps_url", normalized["in_store"][0]["directions"])
        self.assertFalse(normalized["in_store"][0]["directions"]["trusted"])
        self.assertEqual(normalized["in_store"][0]["directions"]["source"], "third_party")

    def test_get_product_quotes_path_segments(self) -> None:
        client = RecordingClient()
        client.get_product(
            "../../admin",
            wtbid="6437c84ff941ab0e28ee8078",
            lang="en-us",
            country="US",
        )
        self.assertIn("/search/products/..%2F..%2Fadmin?", client.urls[0])

    def test_get_app_config_rejects_blank_host(self) -> None:
        client = RecordingClient()
        with self.assertRaises(ValueError):
            client.get_app_config("6411cc9403641a0e38e15115", "")

    def test_get_app_config_rejects_non_hex_app_id(self) -> None:
        client = RecordingClient()
        with self.assertRaises(ValueError):
            client.get_app_config("../../../admin", "example.invalid")

    def test_get_widget_config_rejects_non_hex_wtbid(self) -> None:
        client = RecordingClient()
        with self.assertRaises(ValueError):
            client.get_widget_config("../../../admin")


if __name__ == "__main__":
    unittest.main()
