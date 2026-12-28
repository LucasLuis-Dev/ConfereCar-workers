from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
import httpx


@dataclass(frozen=True)
class FipeQuote:
    """Normalized FIPE quote."""

    fipe_code: str
    reference_month: str
    reference_year: int
    price_brl: Decimal


@dataclass(frozen=True)
class FipeHistoryEntry:
    """Single historical monthly quote from Parallelum FIPE v2."""

    reference_month: str
    price_brl: Decimal


def _parse_brl_string(raw_value: str) -> Decimal:
    """Parse strings like 'R$ 28.950,00' into Decimal('28950.00')."""
    cleaned = re.sub(r"[^\d,]", "", raw_value).replace(",", ".")
    return Decimal(cleaned)


def _select_year_id(years: list[dict], reference_year: int) -> str:
    """Pick the best yearId matching reference_year (preferring gasoline/flex -1 or -5)."""
    target = str(reference_year)
    candidates = [
        str(y.get("code") or y.get("yearId") or "")
        for y in years
        if target in str(y.get("name", "")) or str(y.get("code") or y.get("yearId") or "").startswith(f"{target}-")
    ]
    candidates = [c for c in candidates if c]
    if not candidates:
        raise ValueError(f"FIPE year {reference_year} not found in available options")

    for preferred_suffix in ("-1", "-5", "-2", "-3"):
        for code in candidates:
            if code.endswith(preferred_suffix):
                return code
    return candidates[0]


class FipeClient:
    """Client for Parallelum FIPE REST API (v1 for codes, v2 for FIPE code + history)."""

    def __init__(
        self,
        base_url: str = "https://parallelum.com.br/fipe/api/v1",
        v2_base_url: str = "https://fipe.parallelum.com.br/api/v2",
        api_token: str | None = None,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._v2_base_url = v2_base_url.rstrip("/")
        self._api_token = api_token
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        if self._api_token:
            return {"X-Subscription-Token": self._api_token}
        return {}

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout, transport=self._transport, headers=self._headers())

    def fetch_car_quote(
        self,
        brand_code: str,
        model_code: str,
        year_code: str,
    ) -> FipeQuote:
        url = f"{self._base_url}/carros/marcas/{brand_code}/modelos/{model_code}/anos/{year_code}"
        with self._client() as client:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()

        return FipeQuote(
            fipe_code=str(data["CodigoFipe"]),
            reference_month=str(data.get("MesReferencia", "")).strip(),
            reference_year=int(data["AnoModelo"]),
            price_brl=_parse_brl_string(str(data["Valor"])),
        )

    def resolve_year_id(self, fipe_code: str, reference_year: int) -> str:
        url = f"{self._v2_base_url}/cars/{fipe_code}/years"
        with self._client() as client:
            response = client.get(url)
            response.raise_for_status()
            years = response.json()
        if not isinstance(years, list):
            raise ValueError(f"Unexpected FIPE v2 years payload for {fipe_code}")
        return _select_year_id(years, reference_year)

    def fetch_quote_by_fipe_code(self, fipe_code: str, reference_year: int) -> FipeQuote:
        year_id = self.resolve_year_id(fipe_code, reference_year)
        url = f"{self._v2_base_url}/cars/{fipe_code}/years/{year_id}"
        with self._client() as client:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()

        raw_price = data.get("price") or data.get("Valor")
        if not raw_price:
            raise ValueError(f"Missing price field in FIPE v2 response for {fipe_code}/{year_id}")

        return FipeQuote(
            fipe_code=str(data.get("codeFipe") or data.get("CodigoFipe") or fipe_code),
            reference_month=str(data.get("referenceMonth") or data.get("MesReferencia") or "").strip(),
            reference_year=int(data.get("modelYear") or data.get("AnoModelo") or reference_year),
            price_brl=_parse_brl_string(str(raw_price)),
        )

    def fetch_history_by_fipe_code(self, fipe_code: str, reference_year: int) -> list[FipeHistoryEntry]:
        """Fetch monthly history from FIPE v2, returning empty list gracefully if unavailable."""
        try:
            year_id = self.resolve_year_id(fipe_code, reference_year)
            url = f"{self._v2_base_url}/cars/{fipe_code}/years/{year_id}/history"
            with self._client() as client:
                response = client.get(url)
                if response.status_code >= 400:
                    return []
                data = response.json()
        except (httpx.HTTPError, ValueError):
            return []

        raw_history = data.get("priceHistory", []) if isinstance(data, dict) else []
        entries: list[FipeHistoryEntry] = []
        for item in raw_history:
            month = str(item.get("month", "")).strip()
            price_str = str(item.get("price", "")).strip()
            if not month or not price_str:
                continue
            try:
                entries.append(FipeHistoryEntry(reference_month=month, price_brl=_parse_brl_string(price_str)))
            except Exception:
                continue
        return entries
