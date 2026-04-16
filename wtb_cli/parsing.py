from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

from .models import ParsedProductPage, compact_dict


_APP_ID_RE = re.compile(r"""appId\s*[:=]\s*["']([0-9a-f]{24})["']""", re.IGNORECASE)


def normalize_gtin(identifier: str) -> str:
    digits = re.sub(r"\D+", "", identifier or "")
    if not digits:
        raise ValueError("Product code must contain digits")
    if len(digits) == 11:
        return f"00{digits}"
    if len(digits) == 12:
        return f"0{digits}"
    if len(digits) in (13, 14):
        return digits
    if len(digits) > 14:
        raise ValueError("GTIN values must be 14 digits or fewer")
    raise ValueError(f"Unsupported GTIN length: {len(digits)}")


def split_eans(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    parts = [normalize_gtin(part) for part in re.split(r"[\s,;|]+", value) if part]
    return tuple(part for part in parts if part)


class _ProductPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.buy_now_provider_id: str | None = None
        self.buttons: list[dict[str, str]] = []
        self.scripts: list[str] = []
        self._script_buffer: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: (value or "") for key, value in attrs}
        if tag == "meta" and attr_map.get("name") == "buyNowProviderId":
            content = attr_map.get("content") or attr_map.get("value")
            if content:
                self.buy_now_provider_id = content.strip()
        if tag == "a":
            classes = attr_map.get("class", "")
            class_tokens = set(classes.split())
            if "swn-tag-wtb-btn" in class_tokens or "style-as-buynow" in class_tokens:
                button = compact_dict({k: v for k, v in attr_map.items() if k.startswith("data-") or k in {"class", "href"}})
                self.buttons.append({k: str(v) for k, v in button.items()})
        if tag == "script":
            self._in_script = True
            self._script_buffer = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_script:
            self._in_script = False
            script = "".join(self._script_buffer).strip()
            if script:
                self.scripts.append(script)
            self._script_buffer = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_buffer.append(data)


def _choose_primary_button(buttons: list[dict[str, str]]) -> dict[str, str] | None:
    if not buttons:
        return None

    def score(button: dict[str, str]) -> tuple[int, int, int, int]:
        return (
            1 if button.get("data-product-id") else 0,
            1 if button.get("data-eans") else 0,
            1 if button.get("data-product-name") else 0,
            len(button.get("data-product-name", "")),
        )

    return sorted(buttons, key=score, reverse=True)[0]


def parse_pdp_html(html_text: str, *, page_url: str | None = None) -> ParsedProductPage:
    parser = _ProductPageParser()
    parser.feed(html_text)
    parser.close()

    app_id = None
    for script in parser.scripts:
        match = _APP_ID_RE.search(script)
        if match:
            app_id = match.group(1)
            break

    primary_button = _choose_primary_button(parser.buttons)
    eans = split_eans(primary_button.get("data-eans")) if primary_button else ()
    product_id = None
    product_name = None
    if primary_button:
        product_id = primary_button.get("data-product-id") or None
        product_name = primary_button.get("data-product-name") or None

    return ParsedProductPage(
        buy_now_provider_id=parser.buy_now_provider_id,
        app_id=app_id,
        product_id=product_id,
        product_name=product_name,
        eans=eans,
        buy_now_button=primary_button,
        page_url=page_url,
    )


def extract_pdp_metadata(html_text: str, *, page_url: str | None = None) -> dict[str, Any]:
    return parse_pdp_html(html_text, page_url=page_url).to_dict()


def parse_pdp_page(html_text: str, *, page_url: str | None = None) -> dict[str, Any]:
    return parse_pdp_html(html_text, page_url=page_url)


def parse_buy_now_metadata(html_text: str, *, page_url: str | None = None) -> dict[str, Any]:
    return parse_pdp_html(html_text, page_url=page_url)


def parse_product_detail_page(html_text: str, *, page_url: str | None = None) -> dict[str, Any]:
    return parse_pdp_html(html_text, page_url=page_url)
