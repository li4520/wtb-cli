"""Where-to-buy CLI."""

from .config import SiteDefaults, DEFAULTS, build_default_config as _build_default_config

__all__ = [
    "__version__",
    "SiteConfig",
    "SITE_DEFAULTS",
    "build_default_config",
    "default_config",
    "load_default_config",
]

__version__ = "0.1.0"

SiteConfig = SiteDefaults
SITE_DEFAULTS = DEFAULTS


def build_default_config() -> SiteDefaults:
    return _build_default_config()


def load_default_config() -> SiteDefaults:
    return _build_default_config()


def default_config() -> SiteDefaults:
    return _build_default_config()
