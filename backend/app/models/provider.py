"""Vendor response shape. Ported from candidate/src/models/provider.py —
see that file's docstring and candidate/docs/INVESTIGATION.md for why
extra="allow" and the int|str union on annual_revenue_usd both matter;
both are confirmed live-provider behaviors, not speculative tolerance."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from .company import Address


class ProviderResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    domain: str | None = None
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    annual_revenue_usd: int | str | None = None
    founded_year: int | None = None
    address: Address | None = None
    linkedin_url: str | None = None
    confidence: float | None = None
    retrieved_at: str | None = None
    error: str | None = None

    def known_fields(self) -> set[str]:
        return set(self.__class__.model_fields.keys()) - {"error"}
