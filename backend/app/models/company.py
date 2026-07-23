"""Our internal shape for a company record. Identical to
candidate/src/models/company.py — ported, not imported, so backend/ can
evolve independently of the frozen take-home submission."""
from __future__ import annotations

from pydantic import BaseModel


class Address(BaseModel):
    street: str | None = None
    city: str | None = None
    region: str | None = None
    country: str | None = None
    postal_code: str | None = None


class CompanyRecord(BaseModel):
    domain: str
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    annual_revenue_usd: int | None = None
    founded_year: int | None = None
    address: Address | None = None
    linkedin_url: str | None = None
    confidence: float | None = None
    retrieved_at: str | None = None
