from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DashboardCompanyResponse(BaseModel):
    currency: str
    plan_code: str


class DashboardPeriodResponse(BaseModel):
    start: datetime | None
    end: datetime | None
    comparison_start: datetime | None
    comparison_end: datetime | None


class DashboardKPIResponse(BaseModel):
    key: str
    state: str = "UNAVAILABLE"
    value: float | int | None
    previous_value: float | int | None = None
    absolute_change: float | int | None = None
    change_percent: float | None = None
    currency: str | None = None
    available: bool
    metric: dict[str, Any] | None = None


class DashboardPriorityResponse(BaseModel):
    id: str
    type: str
    title: str
    explanation: str
    severity: str
    source_capability: str
    evidence: dict[str, Any]
    suggested_action: str
    action_route: str | None = None


class DashboardConnectionsResponse(BaseModel):
    total: int
    ready: int
    analyzing: int
    preparing_data: int
    training_ai: int
    attention_required: int
    failed: int


class DashboardActivityResponse(BaseModel):
    kind: str
    title: str
    occurred_at: datetime


class DashboardTrendPointResponse(BaseModel):
    period: str
    revenue: float
    orders: int
    change_percent: float | None = None
    customers: int | None = None
    conversion_rate: float | None = None


class DashboardTrendResponse(BaseModel):
    points: list[DashboardTrendPointResponse] = Field(default_factory=list)


class DashboardSplitItemResponse(BaseModel):
    label: str
    revenue: float
    orders: int
    share: float


class DashboardSplitResponse(BaseModel):
    available: bool = False
    reason: str | None = None
    items: list[DashboardSplitItemResponse] = Field(default_factory=list)


class DashboardConversionResponse(BaseModel):
    available: bool = False
    reason: str | None = None
    value: float | None = None
    type: str | None = None
    basis: str | None = None
    label: str | None = None


class DashboardSectorResponse(BaseModel):
    sector_code: str
    name_fr: str
    name_en: str
    retail_metrics: bool = True
    enabled_modules: list[str] = Field(default_factory=list)
    company_sector_code: str | None = None
    source_scope: str | None = None
    source_detected: bool = False


class DashboardSourceScopeResponse(BaseModel):
    mode: str
    code: str | None = None
    is_consolidated: bool = False
    label_fr: str | None = None
    label_en: str | None = None
    source_type: str | None = None
    source_id: str | None = None
    source_name: str | None = None
    dataset_ids: list[str] = Field(default_factory=list)


class TenantDashboardResponse(BaseModel):
    status: str
    generated_at: datetime
    company: DashboardCompanyResponse
    period: DashboardPeriodResponse
    capabilities: list[str]
    kpis: list[DashboardKPIResponse]
    visible_kpis: list[dict[str, Any]] = Field(default_factory=list)
    kpi_library: list[dict[str, Any]] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    presets_available: list[dict[str, Any]] = Field(default_factory=list)
    data_date_span: dict[str, str | None] = Field(default_factory=dict)
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    data_freshness: dict[str, Any] = Field(default_factory=dict)
    priorities: list[DashboardPriorityResponse]
    trend: DashboardTrendResponse = Field(default_factory=DashboardTrendResponse)
    category_split: DashboardSplitResponse = Field(default_factory=DashboardSplitResponse)
    regional_split: DashboardSplitResponse = Field(default_factory=DashboardSplitResponse)
    conversion: DashboardConversionResponse = Field(default_factory=DashboardConversionResponse)
    connections: DashboardConnectionsResponse
    recent_activity: list[DashboardActivityResponse]
    sector: DashboardSectorResponse | None = None
    source_scope: DashboardSourceScopeResponse | None = None
    source_profiles: list[dict[str, Any]] = Field(default_factory=list)
    source_module_bridge: dict[str, Any] = Field(default_factory=dict)
    company_sector_profile: dict[str, Any] | None = None