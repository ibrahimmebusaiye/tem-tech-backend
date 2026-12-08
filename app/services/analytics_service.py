import hashlib
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse, urlsplit
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.analytics_event import AnalyticsEvent
from app.models.product import Product

PUBLIC_EVENT_TYPES = {"page_view", "product_view", "search", "add_to_cart", "begin_checkout", "click", "session_start"}


def _hash_identifier(value: str | None) -> str | None:
    if not value:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _referrer_domain(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    return parsed.hostname[:255].lower()


def _prepare_public_event(db: Session, payload) -> AnalyticsEvent:
    if payload.event_type not in PUBLIC_EVENT_TYPES:
        raise ValueError("Unsupported public analytics event.")
    parsed_path = urlsplit(payload.path)
    if not payload.path.startswith("/") or parsed_path.scheme or parsed_path.netloc or "\\" in parsed_path.path or any(part == ".." for part in parsed_path.path.split("/")):
        raise ValueError("Invalid analytics path.")
    normalized_path = parsed_path.path[:500]
    allowed_metadata_keys = {"category", "button_id", "result_count", "item_count", "device_type", "section", "sort_by"}
    if set(payload.metadata) - allowed_metadata_keys:
        raise ValueError("Analytics metadata contains unsupported fields.")
    if len(str(payload.metadata).encode("utf-8")) > 1000:
        raise ValueError("Analytics metadata is too large.")
    for key, value in payload.metadata.items():
        if key in {"result_count", "item_count"}:
            if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 1_000_000:
                raise ValueError("Analytics count metadata must be a non-negative integer.")
        elif not isinstance(value, str) or len(value) > 100 or not value.replace(" ", "").replace("-", "").replace("_", "").replace(".", "").isalnum():
            raise ValueError("Analytics text metadata must be a short non-identifying label.")
    if payload.event_type in {"product_view", "add_to_cart"} and payload.product_id is None:
        raise ValueError("Product events require a product_id.")
    return AnalyticsEvent(
        event_id=payload.event_id,
        event_type=payload.event_type,
        path=normalized_path,
        visitor_hash=_hash_identifier(payload.visitor_id),
        session_hash=_hash_identifier(payload.session_id),
        product_id=payload.product_id,
        referrer_domain=_referrer_domain(payload.referrer),
        campaign_source=payload.campaign_source,
        campaign_medium=payload.campaign_medium,
        campaign_name=payload.campaign_name,
        metadata_json=payload.metadata,
    )


def ingest_public_events(db: Session, payloads: list) -> dict:
    if not payloads or len(payloads) > 50:
        raise ValueError("An analytics batch must contain between 1 and 50 events.")
    prepared = []
    seen = set()
    for payload in payloads:
        if payload.event_id in seen:
            continue
        seen.add(payload.event_id)
        prepared.append(_prepare_public_event(db, payload))
    product_ids = {event.product_id for event in prepared if event.product_id is not None}
    if product_ids:
        active_ids = set(db.scalars(select(Product.id).where(Product.id.in_(product_ids), Product.is_active.is_(True))).all())
        if active_ids != product_ids:
            raise ValueError("Analytics product_id must reference an active product.")
    existing_ids = set(db.scalars(select(AnalyticsEvent.event_id).where(AnalyticsEvent.event_id.in_([event.event_id for event in prepared]))).all())
    new_events = [event for event in prepared if event.event_id not in existing_ids]
    if not new_events:
        return {"accepted": len(payloads), "created": 0, "duplicates": len(payloads)}
    db.add_all(new_events)
    try:
        db.commit()
    except Exception:
        db.rollback()
        # A concurrent request may have inserted an overlapping event ID.
        existing_after = set(db.scalars(select(AnalyticsEvent.event_id).where(AnalyticsEvent.event_id.in_([event.event_id for event in prepared]))).all())
        if existing_after.issuperset(seen):
            return {"accepted": len(payloads), "created": 0, "duplicates": len(payloads)}
        raise
    duplicates = len(payloads) - len(new_events)
    return {"accepted": len(payloads), "created": len(new_events), "duplicates": duplicates}


def ingest_public_event(db: Session, payload) -> bool:
    result = ingest_public_events(db, [payload])
    return result["created"] == 1


def record_server_event(db: Session, event_type: str, path: str, *, user_id: int | None = None, product_id: int | None = None, order_id: int | None = None, metadata: dict | None = None) -> None:
    db.add(AnalyticsEvent(
        event_id=uuid4().hex,
        event_type=event_type,
        path=path[:500],
        user_id=user_id,
        product_id=product_id,
        order_id=order_id,
        metadata_json=metadata or {},
    ))


def get_analytics_overview(db: Session, days: int = 30) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    total_events = db.scalar(select(func.count(AnalyticsEvent.id)).where(AnalyticsEvent.created_at >= since)) or 0
    unique_visitors = db.scalar(select(func.count(func.distinct(AnalyticsEvent.visitor_hash))).where(AnalyticsEvent.created_at >= since, AnalyticsEvent.visitor_hash.is_not(None))) or 0
    def count_type(name: str) -> int:
        return int(db.scalar(select(func.count(AnalyticsEvent.id)).where(AnalyticsEvent.created_at >= since, AnalyticsEvent.event_type == name)) or 0)
    paid_orders = db.scalar(select(func.count(func.distinct(AnalyticsEvent.order_id))).where(AnalyticsEvent.created_at >= since, AnalyticsEvent.event_type == "order_paid", AnalyticsEvent.order_id.is_not(None))) or 0
    referrals = db.execute(
        select(AnalyticsEvent.referrer_domain, func.count(AnalyticsEvent.id))
        .where(AnalyticsEvent.created_at >= since, AnalyticsEvent.referrer_domain.is_not(None))
        .group_by(AnalyticsEvent.referrer_domain)
        .order_by(func.count(AnalyticsEvent.id).desc())
        .limit(10)
    ).all()
    return {
        "days": days,
        "total_events": int(total_events),
        "unique_visitors": int(unique_visitors),
        "page_views": count_type("page_view"),
        "product_views": count_type("product_view"),
        "add_to_cart": count_type("add_to_cart"),
        "checkout_starts": count_type("begin_checkout"),
        "paid_orders": int(paid_orders),
        "referral_sources": [{"domain": domain, "events": int(count)} for domain, count in referrals],
    }



def get_analytics_report(db: Session, start_date, end_date, group_by: str = "day") -> dict:
    from datetime import datetime, time, timedelta
    if group_by not in {"day", "week", "month"}:
        raise ValueError("Invalid analytics grouping.")
    start_at = datetime.combine(start_date, time.min, tzinfo=UTC)
    end_at = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=UTC)
    bucket = func.date_trunc(group_by, AnalyticsEvent.created_at)
    event_rows = db.execute(
        select(bucket.label("period"), AnalyticsEvent.event_type, func.count(AnalyticsEvent.id))
        .where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at)
        .group_by(bucket, AnalyticsEvent.event_type)
        .order_by(bucket)
    ).all()
    visitor_rows = db.execute(
        select(bucket.label("period"), func.count(func.distinct(AnalyticsEvent.visitor_hash)))
        .where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at, AnalyticsEvent.visitor_hash.is_not(None))
        .group_by(bucket)
        .order_by(bucket)
    ).all()
    paid_rows = db.execute(
        select(bucket.label("period"), func.count(func.distinct(AnalyticsEvent.order_id)))
        .where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at, AnalyticsEvent.event_type == "order_paid", AnalyticsEvent.order_id.is_not(None))
        .group_by(bucket)
        .order_by(bucket)
    ).all()
    periods = {}
    for period, event_type, count in event_rows:
        key = period.date().isoformat()
        periods.setdefault(key, {"period": key, "events": {}, "unique_visitors": 0, "paid_orders": 0})
        periods[key]["events"][event_type] = int(count)
    for period, count in visitor_rows:
        key = period.date().isoformat()
        periods.setdefault(key, {"period": key, "events": {}, "unique_visitors": 0, "paid_orders": 0})
        periods[key]["unique_visitors"] = int(count)
    for period, count in paid_rows:
        key = period.date().isoformat()
        periods.setdefault(key, {"period": key, "events": {}, "unique_visitors": 0, "paid_orders": 0})
        periods[key]["paid_orders"] = int(count)
    total_events = db.scalar(select(func.count(AnalyticsEvent.id)).where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at)) or 0
    unique_visitors = db.scalar(select(func.count(func.distinct(AnalyticsEvent.visitor_hash))).where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at, AnalyticsEvent.visitor_hash.is_not(None))) or 0
    referrals = db.execute(select(AnalyticsEvent.referrer_domain, func.count(AnalyticsEvent.id)).where(AnalyticsEvent.created_at >= start_at, AnalyticsEvent.created_at < end_at, AnalyticsEvent.referrer_domain.is_not(None)).group_by(AnalyticsEvent.referrer_domain).order_by(func.count(AnalyticsEvent.id).desc()).limit(10)).all()
    return {
        "start_date": start_date,
        "end_date": end_date,
        "group_by": group_by,
        "total_events": int(total_events),
        "unique_visitors": int(unique_visitors),
        "periods": list(periods.values()),
        "referral_sources": [{"domain": domain, "events": int(count)} for domain, count in referrals],
    }
