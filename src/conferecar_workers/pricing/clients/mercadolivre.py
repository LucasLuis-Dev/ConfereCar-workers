from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import httpx


@dataclass(frozen=True)
class MercadoLivreListing:
    """Normalized auto-part listing fetched from Mercado Livre."""

    item_id: str
    title: str
    brand: str | None
    price_brl: Decimal
    permalink: str


class MercadoLivreClient:
    """Client for the official Mercado Livre Brazil search API (MLB)."""

    def __init__(
        self,
        base_url: str = "https://api.mercadolibre.com",
        access_token: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._access_token = access_token
        self._timeout = timeout_seconds

    def search_parts(self, query: str, limit: int = 30) -> list[MercadoLivreListing]:
        headers: dict[str, str] = {}
        if self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"

        params = {
            "q": query,
            "condition": "new",
            "limit": min(limit, 50),
        }
        with httpx.Client(timeout=self._timeout) as client:
            response = client.get(
                f"{self._base_url}/sites/MLB/search",
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()

        listings: list[MercadoLivreListing] = []
        for raw in data.get("results", []):
            price = raw.get("price")
            if price is None:
                continue
            brand = None
            for attr in raw.get("attributes", []):
                if attr.get("id") == "BRAND":
                    brand = attr.get("value_name")
                    break
            listings.append(
                MercadoLivreListing(
                    item_id=str(raw["id"]),
                    title=str(raw.get("title", "")),
                    brand=brand,
                    price_brl=Decimal(str(price)),
                    permalink=str(raw.get("permalink", "")),
                )
            )
        return listings
