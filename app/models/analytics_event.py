from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base

JSON_DOCUMENT = JSON().with_variant(JSONB, "postgresql")

class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('page_view', 'product_view', 'search', 'add_to_cart', 'begin_checkout', 'click', 'session_start', 'order_created', 'order_paid', 'registration_completed', 'engineer_application_submitted')", name="ck_analytics_events_event_type"),
        UniqueConstraint("event_id", name="uq_analytics_events_event_id"),
        Index("ix_analytics_events_type_created", "event_type", "created_at"),
        Index("ix_analytics_events_visitor_created", "visitor_hash", "created_at"),
        Index("ix_analytics_events_product_created", "product_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    visitor_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    session_hash: Mapped[str | None] = mapped_column(String(64))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    referrer_domain: Mapped[str | None] = mapped_column(String(255))
    campaign_source: Mapped[str | None] = mapped_column(String(100))
    campaign_medium: Mapped[str | None] = mapped_column(String(100))
    campaign_name: Mapped[str | None] = mapped_column(String(100))
    metadata_json: Mapped[dict] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
