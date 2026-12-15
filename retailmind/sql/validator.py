"""Validate and normalise structured query plans."""

from __future__ import annotations

import re
from typing import Any

from retailmind.sql.models import DateFilter, QueryPlan

_SAFE_COUNTRY = re.compile(r"^[A-Za-z .'\-]{2,40}$")
_SAFE_PRODUCT = re.compile(r"^[\w\s\-.,'#/&()]{1,80}$")


def _clean_country(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if value.lower() in {"uk", "u.k.", "britain", "great britain"}:
        return "United Kingdom"
    if value.lower() in {"usa", "us", "u.s.", "u.s.a."}:
        return "United States"
    if value.lower() in {"eire", "republic of ireland"}:
        return "EIRE"
    if not _SAFE_COUNTRY.match(value):
        raise ValueError(f"Unsafe country filter: {value!r}")
    return value


def validate_plan(raw: dict[str, Any] | QueryPlan) -> QueryPlan:
    """Coerce arbitrary planner output into a safe QueryPlan."""
    if isinstance(raw, QueryPlan):
        plan = raw
    else:
        # Drop unknown keys silently via pydantic
        plan = QueryPlan.model_validate(raw)

    plan.country = _clean_country(plan.country)
    cleaned: list[str] = []
    for c in plan.countries:
        cc = _clean_country(c)
        if cc:
            cleaned.append(cc)
    plan.countries = cleaned

    if plan.product_query:
        pq = plan.product_query.strip()
        if not _SAFE_PRODUCT.match(pq):
            raise ValueError(f"Unsafe product filter: {pq!r}")
        plan.product_query = pq

    # Ensure date filters are objects
    if not isinstance(plan.date, DateFilter):
        plan.date = DateFilter.model_validate(plan.date or {})
    if plan.compare_date is not None and not isinstance(plan.compare_date, DateFilter):
        plan.compare_date = DateFilter.model_validate(plan.compare_date)

    if plan.intent == "unknown":
        plan.confidence = min(plan.confidence, 0.2)
    return plan
