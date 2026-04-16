from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Any


def _split_csv(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    candidate = value.strip()
    return candidate or None


def _path_prefix(value: str | None) -> str | None:
    if value is None:
        return None
    candidate = value.strip()
    if not candidate:
        return None
    return candidate if candidate.startswith("/") else f"/{candidate}"


@dataclass(frozen=True)
class SiteDefaults:
    host: str | None = None
    path_prefix: str | None = None
    lang: str | None = None
    country: str | None = None
    app_id: str | None = None
    wtbid: str | None = None
    allowed_hosts: tuple[str, ...] = ()

    @property
    def current_url(self) -> str | None:
        if not self.host:
            return None
        return f"https://{self.host}{_path_prefix(self.path_prefix) or ''}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "path_prefix": self.path_prefix,
            "lang": self.lang,
            "country": self.country,
            "app_id": self.app_id,
            "wtbid": self.wtbid,
            "allowed_hosts": list(self.allowed_hosts),
            "current_url": self.current_url,
        }


def build_default_config() -> SiteDefaults:
    return SiteDefaults(
        host=_env("WTB_HOST"),
        path_prefix=_path_prefix(_env("WTB_PATH_PREFIX")),
        lang=_env("WTB_LANG"),
        country=_env("WTB_COUNTRY"),
        app_id=_env("WTB_APP_ID"),
        wtbid=_env("WTB_WTBID") or _env("WTB_WIDGET_ID"),
        allowed_hosts=_split_csv(_env("WTB_ALLOWED_HOSTS")),
    )


DEFAULTS = build_default_config()

# Compatibility aliases for the contract tests and package consumers.
SiteConfig = SiteDefaults
DEFAULT_CONFIG = DEFAULTS


def default_config() -> SiteDefaults:
    return build_default_config()


def merge_defaults(*, base: SiteDefaults | None = None, **overrides: Any) -> SiteDefaults:
    base = base or build_default_config()
    valid = {k: v for k, v in overrides.items() if v is not None and hasattr(base, k)}
    if "path_prefix" in valid:
        valid["path_prefix"] = _path_prefix(valid["path_prefix"])
    if "allowed_hosts" in valid and not isinstance(valid["allowed_hosts"], tuple):
        valid["allowed_hosts"] = tuple(valid["allowed_hosts"])
    return replace(base, **valid)
