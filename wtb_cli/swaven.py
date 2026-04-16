from __future__ import annotations

import base64
import json
import re
from ipaddress import ip_address
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request

from .config import SiteDefaults
from .http_utils import open_no_redirect, read_response_bytes
from .models import LocationInput, compact_dict


BASE_URL = "https://wtb-api-hub.swaven.com"
_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_SWAVEN_ID_RE = re.compile(r"^[0-9a-f]{24}$", re.IGNORECASE)


@dataclass(frozen=True)
class SwavenResult:
    meta: dict[str, Any]
    online: list[dict[str, Any]]
    in_store: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "online": self.online,
            "in_store": self.in_store,
        }


class SwavenClient:
    def __init__(self, *, timeout: float = 20.0) -> None:
        self.timeout = timeout

    def _request_json(self, url: str) -> dict[str, Any]:
        request = Request(url, headers={"User-Agent": "wtb-cli/0.1.0"})
        with open_no_redirect(request, timeout=self.timeout) as response:
            body = read_response_bytes(response)
            return json.loads(body.decode("utf-8"))

    def get_app_config(self, app_id: str, host: str, *, allowed_hosts: tuple[str, ...] = ()) -> dict[str, Any]:
        app_id = _validate_swaven_identifier(app_id, "app-id")
        host = _validate_site_host(host, allowed_hosts=allowed_hosts)
        host_b64 = base64.b64encode(f"https://{host}".encode("utf-8")).decode("ascii")
        url = f"{BASE_URL}/cache/tag/v1/app/{quote(app_id, safe='')}?&h={host_b64}"
        return self._request_json(url)

    def get_widget_config(self, wtbid: str) -> dict[str, Any]:
        wtbid = _validate_swaven_identifier(wtbid, "wtbid")
        url = f"{BASE_URL}/cache/wtb/v2/api/conf/{quote(wtbid, safe='')}"
        return self._request_json(url)

    def get_product(
        self,
        product_code: str,
        *,
        wtbid: str,
        lang: str,
        country: str,
        idtype: str = "gtin",
        current_url: str | None = None,
        session_url: str | None = None,
        av: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "wtbid": _validate_swaven_identifier(wtbid, "wtbid"),
            "lang": lang,
            "av": "true" if av else "false",
            "country": country,
            "idtype": idtype,
        }
        if current_url:
            params["currentUrl"] = current_url
        if session_url:
            params["sessionUrl"] = session_url
        url = f"{BASE_URL}/wtb/v2/api/search/products/{quote(product_code, safe='')}?{urlencode(params)}"
        return self._request_json(url)

    def get_availability(
        self,
        product_code: str,
        *,
        wtbid: str,
        lang: str,
        country: str,
        location: LocationInput,
        current_url: str | None = None,
        session_url: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "wtbid": _validate_swaven_identifier(wtbid, "wtbid"),
            "lang": lang,
            "country": country,
            "nextEndpointV2": "true",
        }
        params.update(location.to_params())
        if current_url:
            params["currentUrl"] = current_url
        if session_url:
            params["sessionUrl"] = session_url
        url = f"{BASE_URL}/wtb/v2/api/search/availabilities/{quote(product_code, safe='')}?{urlencode(params)}"
        return self._request_json(url)

    def lookup(
        self,
        *,
        product_code: str,
        wtbid: str,
        lang: str,
        country: str,
        idtype: str,
        location: LocationInput,
        current_url: str | None = None,
        session_url: str | None = None,
    ) -> dict[str, Any]:
        product = self.get_product(
            product_code,
            wtbid=wtbid,
            lang=lang,
            country=country,
            idtype=idtype,
            current_url=current_url,
            session_url=session_url,
            av=False,
        )
        availability = self.get_availability(
            product_code,
            wtbid=wtbid,
            lang=lang,
            country=country,
            location=location,
            current_url=current_url,
            session_url=session_url,
        )
        normalized = normalize_availability_payload(availability)
        normalized["meta"]["product_lookup"] = extract_product_lookup(product)
        return normalized


def _action_score(action: dict[str, Any]) -> tuple[int, int, int, int]:
    name = str(action.get("name") or "").lower()
    widget = str(action.get("widget") or "").lower()
    container_id = action.get("containerId")
    return (
        1 if widget == "wtb_awe" else 0,
        1 if container_id in ("", None) else 0,
        1 if "product" in name else 0,
        1 if "where to buy" not in name and "landing page" not in name else 0,
    )


def resolve_wtbid_from_app_config(app_config: dict[str, Any]) -> str | None:
    actions = app_config.get("actions")
    if isinstance(actions, list):
        candidates: list[tuple[tuple[int, int, int, int], str]] = []
        for action in actions:
            if not isinstance(action, dict):
                continue
            wtbid = action.get("wtbid")
            if not wtbid:
                continue
            candidates.append((_action_score(action), str(wtbid)))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]
    return None


def extract_product_lookup(payload: dict[str, Any]) -> dict[str, Any]:
    product = None
    products = payload.get("p")
    if isinstance(products, list):
        for candidate in products:
            if isinstance(candidate, dict):
                product = candidate
                break
    if product is None and isinstance(payload.get("prd"), dict):
        product = payload["prd"]
    if product is None:
        product = payload
    return compact_dict(
        {
            "id": product.get("id"),
            "ean": product.get("ean"),
            "pid": product.get("pid"),
            "srcpid": product.get("srcpid"),
            "mpn": product.get("mpn"),
            "name": product.get("pname"),
        }
    )


def _third_party_marker() -> dict[str, Any]:
    return {"source": "third_party", "trusted": False}


def _validate_swaven_identifier(value: str, label: str) -> str:
    candidate = value.strip()
    if not _SWAVEN_ID_RE.fullmatch(candidate):
        raise ValueError(f"{label} must be a 24-character hexadecimal string")
    return candidate


def _normalized_host(host: str) -> str:
    return host.strip().lower().rstrip(".")


def _is_public_dns_hostname(host: str) -> bool:
    if host in {"localhost", ""}:
        return False
    try:
        ip_address(host.strip("[]"))
    except ValueError:
        labels = host.split(".")
        return len(labels) >= 2 and all(_HOST_LABEL_RE.fullmatch(label) for label in labels)
    return False


def _host_allowed(candidate: str, allowed_hosts: tuple[str, ...]) -> bool:
    for allowed in allowed_hosts:
        allowed = _normalized_host(allowed)
        if not allowed:
            continue
        if allowed.startswith("*.") and candidate.endswith(allowed[1:]):
            return True
        if allowed.startswith(".") and candidate.endswith(allowed):
            return True
        if candidate == allowed:
            return True
    return False


def _validate_site_host(host: str, *, allowed_hosts: tuple[str, ...] = ()) -> str:
    candidate = host.strip().lower().rstrip(".")
    if not candidate:
        raise ValueError("A host must be configured")
    if "://" in candidate or "/" in candidate or "?" in candidate or "#" in candidate or "@" in candidate:
        raise ValueError("Host must be a DNS hostname, not a URL or path")
    if not _is_public_dns_hostname(candidate):
        raise ValueError("Host must be a public DNS hostname")
    if allowed_hosts and not _host_allowed(candidate, allowed_hosts):
        raise ValueError("Configured host is not in the allowed host list")
    return candidate


def _safe_external_url(value: Any) -> str | None:
    if not value:
        return None
    url = str(value).strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    hostname = (parsed.hostname or "").strip().lower()
    if hostname in {"", "localhost"}:
        return None
    try:
        address = ip_address(hostname.strip("[]"))
    except ValueError:
        return url
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    ):
        return None
    return url


def _flags(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "online": bool(row.get("sonline")),
        "offline": bool(row.get("soffline")),
        "priority": bool(row.get("priority")),
        "promo": bool(row.get("pmo")),
        "amazon": bool(row.get("amz")),
        "affiliate": bool(row.get("raff")),
        "brick": bool(row.get("sbrick")),
        "drive": bool(row.get("sdrive")),
        "collect": bool(row.get("scollect")),
        "hd": bool(row.get("shd")),
        "hda": bool(row.get("shda")),
        "lockdown": bool(row.get("slockdown")),
        "dtc": bool(row.get("retisdtc")),
        "marketplace": bool(row.get("retismarketplace")),
    }


def _retailer_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return compact_dict(
        {
            "id": row.get("rid"),
            "code": row.get("rcode"),
            "name": row.get("rname"),
            "category": row.get("rcat"),
            "logo": _safe_external_url(row.get("rlogo")),
            "logo_id": row.get("rlogoid"),
            "url": _safe_external_url(row.get("rurl")),
            "amazon": row.get("amz"),
            "affiliate": row.get("raff"),
            "affiliate_program_id": row.get("raffprgid"),
            "priority": row.get("priority"),
            **_third_party_marker(),
        }
    )


def _store_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return compact_dict(
        {
            "id": row.get("sid"),
            "store_id": row.get("stid"),
            "name": row.get("sname"),
            "address": row.get("saddr"),
            "zip": row.get("szc"),
            "city": row.get("scity"),
            "state": row.get("sstate"),
            "country": row.get("scountry"),
            "phone": row.get("sphonenumber"),
            "phone_international": row.get("sphoneintl"),
            "latitude": row.get("slat"),
            "longitude": row.get("slng"),
            "time_zone": row.get("stz"),
            "hours_schema": row.get("sopeningschema"),
            "open_24": row.get("sopen24"),
            "open_type": row.get("sopeningt"),
            "maps_url": _safe_external_url(row.get("sgmapurl")),
            "url": _safe_external_url(row.get("surl")),
            **_third_party_marker(),
        }
    )


def _availability_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return compact_dict(
        {
            "available": row.get("av"),
            "price": row.get("pr"),
            "currency": row.get("currency"),
            "retailer_price": row.get("retcurrencypr"),
            "retailer_currency": row.get("retcurrency"),
            "reference_price": row.get("refpr"),
            "promo": row.get("pmo"),
            "promo_type": row.get("pmotype"),
            "promo_label": row.get("pmolbl"),
            "promo_percent": row.get("pmopct"),
            "promo_amount": row.get("pmoam"),
        }
    )


def _commerce_from_row(row: dict[str, Any]) -> dict[str, Any]:
    return compact_dict(
        {
            "click_url": _safe_external_url(row.get("clkurl")),
            "click_url_type": row.get("clkurlt"),
            "click_affiliate": row.get("clkurlaff"),
            "cart_url": _safe_external_url(row.get("carturl")),
            "product_url": _safe_external_url(row.get("surl")),
            "can_purchase": row.get("prok"),
            **_third_party_marker(),
        }
    )


def _row_to_entry(row: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "product": compact_dict(
            {
                "ean": row.get("ean"),
                "pid": row.get("pid"),
                "product_id": row.get("productId"),
                "name": row.get("pname"),
                "package": row.get("ppckg"),
                "rpid": row.get("rpid"),
                **_third_party_marker(),
            }
        ),
        "retailer": _retailer_from_row(row),
        "availability": _availability_from_row(row),
        "commerce": _commerce_from_row(row),
        "flags": _flags(row),
    }
    entry["store"] = _store_from_row(row)
    if not row.get("sonline"):
        entry["distance_miles"] = row.get("sdst")
        entry["directions"] = compact_dict(
            {
                "maps_url": _safe_external_url(row.get("sgmapurl")),
                **_third_party_marker(),
            }
        )
    return compact_dict(entry)


def normalize_availability_payload(payload: dict[str, Any]) -> dict[str, Any]:
    rows = payload.get("d") or []
    online: list[dict[str, Any]] = []
    in_store: list[dict[str, Any]] = []
    for row in rows:
        entry = _row_to_entry(row)
        if row.get("sonline"):
            online.append(entry)
        else:
            in_store.append(entry)

    summary = compact_dict(
        {
            "tooks": payload.get("tooks"),
            "cache": payload.get("cache"),
            "nbres": payload.get("nbres"),
            "nbrefret": payload.get("nbrefret"),
            "avgdst": payload.get("avgdst"),
            "mindst": payload.get("mindst"),
            "maxdst": payload.get("maxdst"),
            "avgp": payload.get("avgp"),
            "minp": payload.get("minp"),
            "maxp": payload.get("maxp"),
            "dsid": payload.get("dsid"),
            "lockdown": payload.get("lockdown"),
            "urate": payload.get("urate"),
            "usids": payload.get("usids"),
        }
    )
    location = compact_dict(
        {
            "latitude": (payload.get("loc") or {}).get("Latitude"),
            "longitude": (payload.get("loc") or {}).get("Longitude"),
            "address": (payload.get("loc") or {}).get("Address"),
            "city": (payload.get("loc") or {}).get("City"),
            "zip_code": (payload.get("loc") or {}).get("ZipCode"),
            "state": (payload.get("loc") or {}).get("State"),
            "country": (payload.get("loc") or {}).get("Country"),
            "source": (payload.get("loc") or {}).get("Source"),
            "region_is_metric": (payload.get("loc") or {}).get("RegionIsMetric"),
            "currency_symbol": (payload.get("loc") or {}).get("CurrencySymbol"),
            "currency_iso": (payload.get("loc") or {}).get("ISOCurrencySymbol"),
            "is_default_location": (payload.get("loc") or {}).get("IsDefaultLocation"),
            "place_type": (payload.get("loc") or {}).get("PlaceType"),
        }
    )
    product = compact_dict(
        {
            "id": (payload.get("prd") or {}).get("id"),
            "ean": (payload.get("prd") or {}).get("ean"),
            "pid": (payload.get("prd") or {}).get("pid"),
            "image_url": _safe_external_url((payload.get("prd") or {}).get("pimgurl")),
            "brand": (payload.get("prd") or {}).get("pbr"),
            "name": (payload.get("prd") or {}).get("pname"),
            "name_alt": (payload.get("prd") or {}).get("pname2"),
            "package": (payload.get("prd") or {}).get("ppckg"),
            "description": (payload.get("prd") or {}).get("pdescr"),
            "source_product_id": (payload.get("prd") or {}).get("srcpid"),
            "range": (payload.get("prd") or {}).get("range"),
            "product_line": (payload.get("prd") or {}).get("productLine"),
            "mpn": (payload.get("prd") or {}).get("mpn"),
            "mapping_ids": (payload.get("prd") or {}).get("mappingIds"),
            "retailer_ids": (payload.get("prd") or {}).get("rets"),
            **_third_party_marker(),
        }
    )
    pagination = compact_dict(
        {
            "has_more": bool(payload.get("next") or payload.get("next2")),
        }
    )

    meta = compact_dict(
        {
            "summary": summary,
            "location": location,
            "product": product,
            "pagination": pagination,
        }
    )
    return {
        "meta": meta,
        "online": online,
        "in_store": in_store,
    }


def normalize_availability_response(payload: dict[str, Any]) -> dict[str, Any]:
    return normalize_availability_payload(payload)


def normalize_results(payload: dict[str, Any]) -> dict[str, Any]:
    return normalize_availability_payload(payload)


def format_availability_response(payload: dict[str, Any]) -> dict[str, Any]:
    return normalize_availability_payload(payload)


def shape_results(payload: dict[str, Any]) -> dict[str, Any]:
    return normalize_availability_payload(payload)


def build_page_url(defaults: SiteDefaults) -> str | None:
    return defaults.current_url
