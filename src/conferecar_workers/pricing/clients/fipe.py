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


def _parse_brl_string(raw_value: str) -> Decimal:
    """Parse strings like 'R$ 28.950,00' into Decimal('28950.00')."""
    cleaned = re.sub(r"[^\d,]", "", raw_value).replace(",", ".")
    return Decimal(cleaned)


class FipeClient:
    """Client for the public FIPE reference REST API."""

    def __init__(
        self,
        base_url: str = "https://parallelum.com.br/fipe/api/v1",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def fetch_car_quote(
        self,
        brand_code: str,
        model_code: str,
        year_code: str,
    ) -> FipeQuote:
        url = f"{self._base_url}/carros/marcas/{brand_code}/modelos/{model_code}/anos/{year_code}"
        with httpx.Client(timeout=self._timeout) as client:
            response = client.get(url)
            response.raise_for_status()
            data = response.json()

        return FipeQuote(
            fipe_code=str(data["CodigoFipe"]),
            reference_month=str(data.get("MesReferencia", "")).strip(),
            reference_year=int(data["AnoModelo"]),
            price_brl=_parse_brl_string(str(data["Valor"])),
        )
