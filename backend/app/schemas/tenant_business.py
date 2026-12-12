from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AnalyticsPeriodResponse(BaseModel):
    key: str
    start: datetime | None
    end: datetime | None
    comparison_start: datetime | None
    comparison_end: datetime | None
    date_filter_available: bool
    granularity: str


class SalesSummaryResponse(BaseModel):
    revenue: float
    orders: int
    average_order_value: float
    rows_considered: int
    previous_revenue: float | None
    previous_orders: int | None
    revenue_change_percent: float | None
    orders_change_percent: float | None


class SalesTrendPointResponse(BaseModel):
    change_percent: float | None = None
    period: str
    revenue: float
    orders: int
    customers: int | None = None
    conversion_rate: float | None = None


class SalesTrendResponse(BaseModel):
    granularity: str
    points: list[SalesTrendPointResponse]


class SalesForecastPointResponse(BaseModel):
    period: str
    value: float
    orders_volume: float | None = None
    lower_bound: float | None = None
    upper_bound: float | None = None


class SalesForecastResponse(BaseModel):
    granularity: str
    method: str | None = None
    horizon: int | None = None
    forecasted_total: float
    forecasted_orders: float | None = None
    lower_bound: float | None = None
    upper_bound: float | None = None
    historical_context: str | None = None
    points: list[SalesForecastPointResponse]


class TenantSalesResponse(BaseModel):
    status: str
    available: bool
    currency: str
    capabilities: list[str]
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    data_freshness: dict[str, Any] = Field(default_factory=dict)
    source_context: dict[str, Any] = Field(default_factory=dict)
    period: AnalyticsPeriodResponse
    summary: SalesSummaryResponse | None
    trend: SalesTrendResponse
    strongest_period: SalesTrendPointResponse | None
    weakest_period: SalesTrendPointResponse | None
    forecast: SalesForecastResponse | None
    forecast_unavailable_reason: str | None = None


class CustomerSummaryResponse(BaseModel):
    total_customers: int
    active_customers: int | None
    new_customers: int | None
    previous_new_customers: int | None
    repeat_customers: int
    returning_customers: int
    purchase_frequency: float
    average_customer_value: float | None


class CustomerGroupResponse(BaseModel):
    label: str
    count: int


class CustomerListItemResponse(BaseModel):
    customer_id: str
    orders: int
    total_value: float
    first_purchase: datetime | None
    last_purchase: datetime | None
    status: str | None
    segment: str | None
    segment_status: str
    segment_reason: str
    segment_source: str | None
    segment_model_version: str | None
    segment_confidence: float | None
    segment_evaluated_at: datetime | None
    risk: str | None
    risk_status: str
    risk_score: float | None
    risk_reason: str
    risk_source: str | None
    risk_model_version: str | None
    risk_evaluated_at: datetime | None


class PaginationResponse(BaseModel):
    page: int
    page_size: int
    total: int
    pages: int


class TenantCustomersResponse(BaseModel):
    status: str
    available: bool
    currency: str
    capabilities: list[str]
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    data_freshness: dict[str, Any] = Field(default_factory=dict)
    source_context: dict[str, Any] = Field(default_factory=dict)
    summary: CustomerSummaryResponse | None
    segments: list[CustomerGroupResponse]
    risks: list[CustomerGroupResponse]
    items: list[CustomerListItemResponse]
    pagination: PaginationResponse
