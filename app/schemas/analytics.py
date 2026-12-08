from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsEventIngest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    event_type: str = Field(pattern=r"^(page_view|product_view|search|add_to_cart|begin_checkout|click|session_start)$")
    path: str = Field(min_length=1, max_length=500)
    visitor_id: str | None = Field(default=None, min_length=16, max_length=100)
    session_id: str | None = Field(default=None, min_length=16, max_length=100)
    product_id: int | None = Field(default=None, gt=0)
    referrer: str | None = Field(default=None, max_length=1000)
    campaign_source: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    campaign_medium: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    campaign_name: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    metadata: dict = Field(default_factory=dict)

class AnalyticsOverview(BaseModel):
    days: int
    total_events: int
    unique_visitors: int
    page_views: int
    product_views: int
    add_to_cart: int
    checkout_starts: int
    paid_orders: int
    referral_sources: list[dict]


class AnalyticsEventBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[AnalyticsEventIngest] = Field(min_length=1, max_length=50)


class AnalyticsReportResponse(BaseModel):
    start_date: date
    end_date: date
    group_by: str
    total_events: int
    unique_visitors: int
    periods: list[dict]
    referral_sources: list[dict]
