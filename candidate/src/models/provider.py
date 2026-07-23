"""Vendor response shape. Deliberately tolerant: unknown fields are captured (not dropped)
via extra="allow", which is what lets L3 raise a schema_drift signal instead of silently
losing new fields the provider starts sending. Every documented field is Optional because
the vendor's own docs are optimistic about what's always present."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from .company import Address


class ProviderResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    domain: str | None = None
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    # int | str: two domains in companies.csv (pennywise-retail.com,
    # goldleaf-capital.com) deterministically return this as a currency-
    # formatted string ("$34.5M") instead of an int. A strict int type makes
    # Pydantic reject the whole response as a parse error for an otherwise
    # perfectly good record — treat the type mismatch itself as a drift
    # signal in L3 instead (see validate.py).
    annual_revenue_usd: int | str | None = None
    founded_year: int | None = None
    address: Address | None = None
    linkedin_url: str | None = None
    confidence: float | None = None
    retrieved_at: str | None = None
    error: str | None = None             # e.g. {"error": "not_found"} or {"error": "missing_domain"}

    # Fields the vendor documents but this schema doesn't otherwise pin down land here
    # via extra="allow" and are inspected by L3 to raise the drift signal.
    def known_fields(self) -> set[str]:
        return set(self.__class__.model_fields.keys()) - {"error"}
