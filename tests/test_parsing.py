import unittest
from pathlib import Path

from wtb_cli.parsing import normalize_gtin, parse_pdp_html, split_eans


FIXTURES = Path(__file__).parent / "fixtures"


class ParsingTests(unittest.TestCase):
    def test_normalize_gtin(self) -> None:
        self.assertEqual(normalize_gtin("35000979087"), "0035000979087")
        self.assertEqual(normalize_gtin("0035000979087"), "0035000979087")
        self.assertEqual(normalize_gtin("00035000979087"), "00035000979087")
        self.assertEqual(normalize_gtin("12345678901234"), "12345678901234")
        with self.assertRaises(ValueError):
            normalize_gtin("abc")

    def test_split_eans(self) -> None:
        self.assertEqual(split_eans("35000979087, 0035000979087"), ("0035000979087", "0035000979087"))

    def test_parse_pdp_fixture(self) -> None:
        with open(FIXTURES / "pdp_fixture_basic.html", encoding="utf-8") as fh:
            html = fh.read()
        parsed = parse_pdp_html(html, page_url="https://example.invalid/products/example-product")
        self.assertEqual(parsed.buy_now_provider_id, "mikmak")
        self.assertEqual(parsed.app_id, "6411cc9403641a0e38e15115")
        self.assertEqual(parsed.product_id, "61039126")
        self.assertEqual(parsed.product_name, "Example Product")
        self.assertEqual(parsed.eans, ("0035000979087",))


if __name__ == "__main__":
    unittest.main()
