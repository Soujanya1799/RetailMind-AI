"""Offline rule-based planner — core path when no LLM is available."""

from __future__ import annotations

import calendar
import re

from retailmind.sql.models import DateFilter, QueryPlan

_MONTHS = {
    m.lower(): i
    for i, m in enumerate(calendar.month_name)
    if m
} | {
    m.lower(): i
    for i, m in enumerate(calendar.month_abbr)
    if m
}

_COUNTRY_ALIASES = {
    "uk": "United Kingdom",
    "united kingdom": "United Kingdom",
    "britain": "United Kingdom",
    "france": "France",
    "germany": "Germany",
    "netherlands": "Netherlands",
    "eire": "EIRE",
    "ireland": "EIRE",
    "spain": "Spain",
    "belgium": "Belgium",
    "switzerland": "Switzerland",
    "portugal": "Portugal",
    "australia": "Australia",
    "norway": "Norway",
    "sweden": "Sweden",
    "finland": "Finland",
    "italy": "Italy",
    "japan": "Japan",
    "usa": "United States",
    "united states": "United States",
}


def _extract_limit(text: str, default: int = 10) -> int:
    m = re.search(r"\btop\s+(\d+)\b", text, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(\d+)\s+(?:products?|countries|customers|items)\b", text, re.I)
    if m:
        return int(m.group(1))
    return default


def _extract_country(text: str) -> str | None:
    lower = text.lower()
    # Prefer longer aliases first
    for alias in sorted(_COUNTRY_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", lower):
            return _COUNTRY_ALIASES[alias]
    return None


def _month_bounds(year: int, month: int) -> DateFilter:
    last = calendar.monthrange(year, month)[1]
    return DateFilter(start=f"{year}-{month:02d}-01", end=f"{year}-{month:02d}-{last:02d}")


def _extract_year_month(text: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    # e.g. November 2011, Nov 2011
    for m in re.finditer(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
        r"dec(?:ember)?)\s+(20\d{2})\b",
        text,
        re.I,
    ):
        key = m.group(1).lower()
        month_num = _MONTHS.get(key) or _MONTHS.get(key[:3])
        if month_num:
            found.append((int(m.group(2)), int(month_num)))
    # e.g. 2011-11
    for m in re.finditer(r"\b(20\d{2})-(\d{1,2})\b", text):
        found.append((int(m.group(1)), int(m.group(2))))
    return found


def _extract_date_range(text: str) -> DateFilter:
    months = _extract_year_month(text)
    if len(months) == 1:
        y, m = months[0]
        return _month_bounds(y, m)
    if len(months) >= 2:
        # first mentioned month as primary filter
        y, m = months[0]
        return _month_bounds(y, m)
    # ISO dates
    dates = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if len(dates) >= 2:
        return DateFilter(start=dates[0], end=dates[1])
    if len(dates) == 1:
        return DateFilter(start=dates[0], end=dates[0])
    return DateFilter()


def plan_from_question(question: str) -> QueryPlan:
    """Map a natural-language question to a structured QueryPlan without an LLM."""
    q = question.strip()
    lower = q.lower()
    limit = _extract_limit(lower)
    country = _extract_country(lower)
    date_filter = _extract_date_range(q)
    months = _extract_year_month(q)

    # Period comparison: Oct→Nov, October to November, vs, compared
    if (
        re.search(r"\b(why|change|changed|vs|versus|compar|drove|driver|difference)\b", lower)
        and len(months) >= 2
    ) or re.search(r"\b(oct(?:ober)?)\s*[→\->to]+\s*(nov(?:ember)?)", lower):
        if len(months) >= 2:
            (y1, m1), (y2, m2) = months[0], months[1]
        else:
            # default Oct→Nov 2011 from classic demo question
            y1, m1, y2, m2 = 2011, 10, 2011, 11
        return QueryPlan(
            intent="period_comparison",
            metric="sales",
            country=country,
            date=_month_bounds(y1, m1),
            compare_date=_month_bounds(y2, m2),
            limit=limit,
            notes="period comparison",
            confidence=0.9,
            source="rules",
        )

    if re.search(r"\b(inactive|dormant|churn|lapsed|haven'?t purchased|no purchase)\b", lower):
        as_of = None
        m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", q)
        if m:
            as_of = m.group(1)
        elif re.search(r"9\s*dec(?:ember)?\s*2011", lower):
            as_of = "2011-12-09"
        days = 90
        dm = re.search(r"(\d+)\s*day", lower)
        if dm:
            days = int(dm.group(1))
        return QueryPlan(
            intent="inactive_customers",
            metric="sales",
            limit=limit,
            as_of=as_of or "2011-12-09",
            inactive_days=days,
            confidence=0.92,
            source="rules",
        )

    if re.search(r"\b(forecast|predict|projection|next month)\b", lower):
        return QueryPlan(
            intent="forecast_sales",
            metric="sales",
            country=country,
            date=date_filter,
            confidence=0.85,
            source="rules",
        )

    if re.search(r"\b(anomal\w*|outlier|spike|unusual)\b", lower):
        return QueryPlan(
            intent="anomaly_sales",
            metric="sales",
            country=country,
            date=date_filter,
            confidence=0.85,
            source="rules",
        )

    if re.search(r"\b(eda|profil|missing value|data quality|exploratory|distribution)\b", lower):
        return QueryPlan(intent="eda_overview", confidence=0.9, source="rules")

    if re.search(r"\breturn|refund|credit note|cancell", lower):
        return QueryPlan(
            intent="returns_summary",
            country=country,
            date=date_filter,
            include_returns=True,
            confidence=0.88,
            source="rules",
        )

    if re.search(
        r"\b(top|best|rank|highest|leading)\b.*\b(products?|items?|skus?|stocks?)\b",
        lower,
    ) or re.search(
        r"\b(products?|items?|skus?)\b.*\b(top|best|rank|leading)\b",
        lower,
    ):
        return QueryPlan(
            intent="top_products",
            metric="sales",
            country=country,
            date=date_filter,
            limit=limit,
            confidence=0.9,
            source="rules",
        )

    if re.search(r"\b(top|best|rank|highest)\b.*\bcountr", lower) or re.search(
        r"\bcountr\w*\b.*\b(top|rank|sales|drove|driver)\b", lower
    ):
        return QueryPlan(
            intent="top_countries",
            metric="sales",
            date=date_filter,
            limit=limit,
            confidence=0.9,
            source="rules",
        )

    if re.search(r"\b(top|best|rank|highest|valuable)\b.*\bcustomers?\b", lower):
        return QueryPlan(
            intent="top_customers",
            metric="sales",
            country=country,
            date=date_filter,
            limit=limit,
            confidence=0.9,
            source="rules",
        )

    if re.search(r"\b(by month|monthly|trend|time series|over time)\b", lower):
        return QueryPlan(
            intent="sales_by_month",
            metric="sales",
            country=country,
            date=date_filter,
            confidence=0.88,
            source="rules",
        )

    if re.search(r"\b(how much|total sales|revenue|summary|kpi)\b", lower) or country:
        return QueryPlan(
            intent="sales_summary",
            metric="sales",
            country=country,
            date=date_filter,
            confidence=0.75 if country else 0.55,
            source="rules",
        )

    return QueryPlan(
        intent="sales_by_month",
        metric="sales",
        date=date_filter,
        notes="defaulted to monthly sales trend",
        confidence=0.35,
        source="rules",
    )


# Demo shortcuts matching the brief
SHORTCUTS: dict[str, QueryPlan] = {
    "oct_nov_2011": QueryPlan(
        intent="period_comparison",
        metric="sales",
        date=_month_bounds(2011, 10),
        compare_date=_month_bounds(2011, 11),
        limit=10,
        confidence=1.0,
        source="shortcut",
        notes="Why did sales change Oct→Nov 2011?",
    ),
    "inactive_asof": QueryPlan(
        intent="inactive_customers",
        as_of="2011-12-09",
        inactive_days=90,
        limit=10,
        confidence=1.0,
        source="shortcut",
        notes="Top inactive customers as of 9 Dec 2011",
    ),
    "top_france_nov_2011": QueryPlan(
        intent="top_products",
        metric="sales",
        country="France",
        date=_month_bounds(2011, 11),
        limit=5,
        confidence=1.0,
        source="shortcut",
        notes="Top 5 products in France in November 2011",
    ),
}
