from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.error import URLError
from typing import Any, Callable, TextIO
from urllib.parse import urlparse
from urllib.request import Request

from .config import SiteDefaults, merge_defaults
from .http_utils import open_no_redirect, read_response_bytes
from .models import LocationInput
from .parsing import normalize_gtin, parse_pdp_html
from .swaven import SwavenClient, resolve_wtbid_from_app_config


_MAX_TIMEOUT_SECONDS = 120.0
_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_SWAVEN_ID_RE = re.compile(r"^[0-9a-f]{24}$", re.IGNORECASE)


def _fetch_url(url: str, timeout: float = 20.0) -> str:
    _validate_https_url(url)
    request = Request(
        url,
        headers={
            "User-Agent": "wtb-cli/0.1.0",
            "Accept": "*/*",
        },
    )
    with open_no_redirect(request, timeout=timeout) as response:
        body = read_response_bytes(response)
        return body.decode("utf-8", errors="replace")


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
    candidate = _normalized_host(host)
    if not candidate:
        raise ValueError("A host must be configured")
    if "://" in candidate or "/" in candidate or "?" in candidate or "#" in candidate or "@" in candidate:
        raise ValueError("Host must be a DNS hostname, not a URL or path")
    if not _is_public_dns_hostname(candidate):
        raise ValueError("Host must be a public DNS hostname")
    if allowed_hosts and not _host_allowed(candidate, allowed_hosts):
        raise ValueError("Configured host is not in the allowed host list")
    return candidate


def _validate_https_url(url: str, *, allowed_hosts: tuple[str, ...] = ()) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError("Only HTTPS product URLs are allowed")
    return _validate_site_host(host, allowed_hosts=allowed_hosts)


def _validate_swaven_identifier(value: str, label: str) -> str:
    candidate = value.strip()
    if not _SWAVEN_ID_RE.fullmatch(candidate):
        raise ValueError(f"{label} must be a 24-character hexadecimal string")
    return candidate


def _configured_allowed_hosts(defaults: SiteDefaults, args: argparse.Namespace) -> tuple[str, ...]:
    return tuple(defaults.allowed_hosts) + tuple(getattr(args, "allowed_host", None) or ())


def _safe_error_message(exc: Exception) -> str:
    if isinstance(exc, URLError):
        return "Request failed"
    return str(exc)


@dataclass
class CommandContext:
    defaults: SiteDefaults
    timeout: float = 20.0
    client: SwavenClient | None = None
    fetch_html: Callable[[str, float], str] = _fetch_url

    def get_client(self) -> SwavenClient:
        if self.client is None:
            self.client = SwavenClient(timeout=self.timeout)
        return self.client


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wtb", description="Where-to-buy CLI")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout in seconds (max 120)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    lookup = subparsers.add_parser("lookup", help="Lookup a product and where-to-buy availability")
    lookup.add_argument("--url", help="Product detail page URL")
    lookup.add_argument("--ean", help="Product EAN/UPC/GTIN")
    lookup.add_argument("--gtin", help="Product GTIN")
    lookup.add_argument("--zip", dest="zip_code", help="ZIP code for local availability")
    lookup.add_argument("--lat", type=float, help="Latitude")
    lookup.add_argument("--lng", type=float, help="Longitude")
    lookup.add_argument("--city")
    lookup.add_argument("--state")
    lookup.add_argument("--address")
    lookup.add_argument("--place-type", dest="place_type")
    lookup.add_argument("--country")
    lookup.add_argument("--host", help="Site hostname used when resolving app config")
    lookup.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Allowed product hostname; may be repeated and supports *.example.com",
    )
    lookup.add_argument("--app-id")
    lookup.add_argument("--wtbid")
    lookup.add_argument("--format", choices=("json", "text"), default="json")
    lookup.add_argument("--debug-raw", action="store_true")

    diag = subparsers.add_parser("diag", help="Diagnostic commands")
    diag_subparsers = diag.add_subparsers(dest="diag_command", required=True)
    diag_config = diag_subparsers.add_parser("config", help="Fetch and print widget config")
    diag_config.add_argument("--app-id")
    diag_config.add_argument("--host")
    diag_config.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Allowed config hostname; may be repeated and supports *.example.com",
    )
    diag_config.add_argument("--wtbid")
    diag_config.add_argument("--format", choices=("json", "text"), default="json")

    return parser


def _print_json(data: dict[str, Any], stdout: TextIO) -> None:
    json.dump(data, stdout, indent=2, sort_keys=False)
    stdout.write("\n")


def _print_json_error(exc: Exception, stderr: TextIO) -> None:
    payload = {
        "error": {
            "type": exc.__class__.__name__,
            "message": _safe_error_message(exc),
        }
    }
    json.dump(payload, stderr, indent=2, sort_keys=False)
    stderr.write("\n")


def _print_text_lookup(result: dict[str, Any], stdout: TextIO) -> None:
    meta = result.get("meta", {})
    product = meta.get("product", {})
    summary = meta.get("summary", {})
    stdout.write(f"Product: {product.get('name') or 'Unknown'}\n")
    stdout.write(f"GTIN: {product.get('id') or product.get('ean') or 'Unknown'}\n")
    stdout.write(f"Results: {summary.get('nbres', 0)}\n")
    stdout.write(f"Online: {len(result.get('online', []))}\n")
    stdout.write(f"In store: {len(result.get('in_store', []))}\n")


def _resolve_location(args: argparse.Namespace, *, country: str) -> LocationInput:
    return LocationInput(
        zip_code=args.zip_code,
        lat=args.lat,
        lng=args.lng,
        country=country,
        city=args.city,
        state=args.state,
        address=args.address,
        place_type=args.place_type,
    )


def _product_id_type(product_id: str) -> tuple[str, str]:
    digits = "".join(ch for ch in product_id if ch.isdigit())
    if digits and len(digits) == len(product_id):
        if len(digits) == 12:
            return product_id, "upc"
        if len(digits) in (13, 14):
            return product_id, "gtin"
        if len(digits) == 11:
            return normalize_gtin(product_id), "gtin"
    return product_id, "mpn"


def _resolve_product_input(args: argparse.Namespace, page: Any | None = None) -> tuple[str, str]:
    if page and getattr(page, "eans", None):
        return page.eans[0], "gtin"
    if page and getattr(page, "product_id", None):
        return _product_id_type(page.product_id)
    if args.gtin:
        return normalize_gtin(args.gtin), "gtin"
    if args.ean:
        return normalize_gtin(args.ean), "gtin"
    raise ValueError("either --ean, --gtin, or --url is required")


def _lookup_command(args: argparse.Namespace, ctx: CommandContext, stdout: TextIO) -> int:
    defaults = ctx.defaults
    allowed_hosts = _configured_allowed_hosts(defaults, args)
    url_host = _validate_https_url(args.url, allowed_hosts=allowed_hosts) if args.url else None
    wtbid = _validate_swaven_identifier(args.wtbid, "wtbid") if args.wtbid else defaults.wtbid
    app_id = _validate_swaven_identifier(args.app_id, "app-id") if args.app_id else defaults.app_id
    host = _validate_site_host(args.host, allowed_hosts=allowed_hosts) if args.host else (defaults.host or url_host)
    country = args.country or defaults.country or "US"
    overrides = {
        "app_id": app_id,
        "wtbid": wtbid,
        "host": host,
        "allowed_hosts": allowed_hosts,
        "country": country,
    }
    resolved_defaults = merge_defaults(base=defaults, **overrides)
    location = _resolve_location(args, country=country)
    session_url = resolved_defaults.current_url
    current_url = args.url or session_url

    page = None
    if args.url:
        html = ctx.fetch_html(args.url, ctx.timeout)
        page = parse_pdp_html(html, page_url=args.url)
        if not (page and (page.eans or page.product_id)):
            raise ValueError("Could not find a product code on the product page")
        if not app_id and page.app_id:
            app_id = _validate_swaven_identifier(page.app_id, "app-id")
            resolved_defaults = merge_defaults(base=resolved_defaults, app_id=app_id)

    if app_id and not wtbid:
        validated_app_id = _validate_swaven_identifier(app_id, "app-id")
        host_for_app_config = resolved_defaults.host
        if not host_for_app_config:
            raise ValueError("A host must be configured before resolving widget config from an app id")
        app_config = ctx.get_client().get_app_config(
            validated_app_id,
            _validate_site_host(host_for_app_config, allowed_hosts=resolved_defaults.allowed_hosts),
        )
        resolved_from_app = resolve_wtbid_from_app_config(app_config)
        if resolved_from_app:
            resolved_defaults = merge_defaults(base=resolved_defaults, wtbid=resolved_from_app)
            wtbid = resolved_from_app

    if not wtbid:
        raise ValueError(
            "wtbid must be configured with --wtbid, WTB_WTBID, WTB_WIDGET_ID, "
            "or resolved from --app-id plus a configured host"
        )

    product_code, product_id_type = _resolve_product_input(args, page)

    result = ctx.get_client().lookup(
        product_code=product_code,
        idtype=product_id_type,
        wtbid=wtbid,
        lang=resolved_defaults.lang or "en-us",
        country=location.country,
        location=location,
        current_url=current_url,
        session_url=session_url,
    )
    result["meta"]["config"] = {
        "app_id": app_id,
        "wtbid": wtbid,
        "lang": resolved_defaults.lang,
        "country": resolved_defaults.country or "US",
        "current_url": session_url,
    }
    if page:
        result["meta"]["page"] = page.to_dict()
    if args.debug_raw:
        result["meta"]["debug"] = {
            "location_params": location.to_params(),
        }

    if args.format == "text":
        _print_text_lookup(result, stdout)
    else:
        _print_json(result, stdout)
    return 0


def _diag_config_command(args: argparse.Namespace, ctx: CommandContext, stdout: TextIO) -> int:
    defaults = ctx.defaults
    allowed_hosts = _configured_allowed_hosts(defaults, args)
    app_id = _validate_swaven_identifier(args.app_id, "app-id") if args.app_id else defaults.app_id
    host = args.host or defaults.host
    if host:
        host = _validate_site_host(host, allowed_hosts=allowed_hosts)
    wtbid = _validate_swaven_identifier(args.wtbid, "wtbid") if args.wtbid else defaults.wtbid
    client = ctx.get_client()
    if not app_id:
        raise ValueError("app-id must be configured")
    app_id = _validate_swaven_identifier(app_id, "app-id")
    if not host:
        raise ValueError("host must be configured")
    app_payload = client.get_app_config(app_id, host)
    resolved_wtbid = wtbid or resolve_wtbid_from_app_config(app_payload)
    if not resolved_wtbid:
        raise ValueError("wtbid must be configured or resolvable from the app config")
    payload = {
        "defaults": defaults.to_dict(),
        "remote": {
            "app": app_payload,
            "widget": client.get_widget_config(resolved_wtbid),
        },
    }
    if args.format == "text":
        stdout.write(json.dumps(payload, indent=2, sort_keys=False))
        stdout.write("\n")
    else:
        _print_json(payload, stdout)
    return 0


def main(
    argv: list[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    client_factory: Callable[[float], SwavenClient] | None = None,
    fetch_html: Callable[[str, float], str] = _fetch_url,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)
    defaults = merge_defaults()
    timeout = min(max(getattr(args, "timeout", 20.0), 0.1), _MAX_TIMEOUT_SECONDS)
    client = client_factory(timeout) if client_factory else None
    ctx = CommandContext(defaults=defaults, timeout=timeout, client=client, fetch_html=fetch_html)
    try:
        if args.command == "lookup":
            return _lookup_command(args, ctx, stdout)
        if args.command == "diag" and args.diag_command == "config":
            return _diag_config_command(args, ctx, stdout)
        parser.error("unknown command")
    except Exception as exc:
        if getattr(args, "format", "text") == "json":
            _print_json_error(exc, stderr)
        else:
            stderr.write(f"error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
