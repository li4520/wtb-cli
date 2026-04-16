from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def compact_dict(data: dict[str, Any]) -> dict[str, Any]:
    compacted: dict[str, Any] = {}
    for key, value in data.items():
        if value is None:
            continue
        if value == "":
            continue
        if value == []:
            continue
        if value == {}:
            continue
        compacted[key] = value
    return compacted


@dataclass(frozen=True)
class LocationInput:
    zip_code: str | None = None
    lat: float | None = None
    lng: float | None = None
    country: str = "US"
    city: str | None = None
    state: str | None = None
    address: str | None = None
    place_type: str | None = None

    def to_params(self) -> dict[str, Any]:
        params: dict[str, Any] = {"cc": self.country}
        if self.zip_code:
            params["zc"] = self.zip_code
        if self.lat is not None:
            params["lat"] = self.lat
        if self.lng is not None:
            params["lng"] = self.lng
        if self.address:
            params["addr"] = self.address
        if self.city:
            params["city"] = self.city
        if self.state:
            params["state"] = self.state
        if self.place_type:
            params["placetype"] = self.place_type
        return params


@dataclass(frozen=True)
class ParsedProductPage:
    buy_now_provider_id: str | None = None
    app_id: str | None = None
    product_id: str | None = None
    product_name: str | None = None
    eans: tuple[str, ...] = field(default_factory=tuple)
    buy_now_button: dict[str, str] | None = None
    page_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return compact_dict(
            {
                "buy_now_provider_id": self.buy_now_provider_id,
                "app_id": self.app_id,
                "product_id": self.product_id,
                "product_name": self.product_name,
                "eans": list(self.eans),
                "buy_now_button": self.buy_now_button,
                "page_url": self.page_url,
            }
        )
