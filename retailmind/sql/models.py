"""Structured query plan models — never raw SQL from the model."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Intent = Literal[
    "top_products",
    "top_countries",
    "top_customers",
    "sales_summary",
    "sales_by_month",
    "sales_by_country",
    "sales_by_product",
    "period_comparison",
    "inactive_customers",
    "returns_summary",
    "order_count",
    "eda_overview",
    "forecast_sales",
    "anomaly_sales",
    "unknown",
]

Metric = Literal["sales", "quantity", "orders", "customers", "avg_order_value"]


class DateFilter(BaseModel):
    start: str | None = None  # YYYY-MM-DD
    end: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _date_shape(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if len(v) < 10:
            raise ValueError("date must be YYYY-MM-DD")
        return v[:10]


class QueryPlan(BaseModel):
    """Validated analytical plan used to build parameterised SQL."""

    intent: Intent = "unknown"
    metric: Metric = "sales"
    country: str | None = None
    countries: list[str] = Field(default_factory=list)
    product_query: str | None = None
    date: DateFilter = Field(default_factory=DateFilter)
    compare_date: DateFilter | None = None
    limit: int = 10
    as_of: str | None = None
    inactive_days: int = 90
    include_returns: bool = False
    group_by: str | None = None
    notes: str = ""
    confidence: float = 0.5
    source: Literal["rules", "llm", "shortcut", "memory"] = "rules"

    @field_validator("limit")
    @classmethod
    def _limit_bounds(cls, v: int) -> int:
        return max(1, min(int(v), 100))

    @field_validator("inactive_days")
    @classmethod
    def _inactive_bounds(cls, v: int) -> int:
        return max(1, min(int(v), 3650))

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()
