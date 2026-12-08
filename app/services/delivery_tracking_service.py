from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.delivery import DeliveryTrackingEvent, OrderDelivery
from app.models.order import Order
from app.services.audit_service import record_audit_event


def _tracking_payload(db: Session, order: Order, delivery: OrderDelivery, customer_visible_only: bool):
    statement = select(DeliveryTrackingEvent).where(DeliveryTrackingEvent.order_delivery_id == delivery.id)
    if customer_visible_only:
        statement = statement.where(DeliveryTrackingEvent.is_customer_visible.is_(True))
    events = db.scalars(statement.order_by(DeliveryTrackingEvent.created_at.asc(), DeliveryTrackingEvent.id.asc()).limit(200)).all()
    return {
        "order_number": order.order_number,
        "order_status": order.status,
        "delivery_status": delivery.status,
        "tracking_reference": delivery.tracking_reference,
        "delivery_method": delivery.delivery_method,
        "dispatched_at": delivery.dispatched_at,
        "delivered_at": delivery.delivered_at,
        "events": events,
    }


def get_public_tracking(db: Session, tracking_reference: str):
    row = db.execute(
        select(Order, OrderDelivery)
        .join(OrderDelivery, OrderDelivery.order_id == Order.id)
        .where(OrderDelivery.tracking_reference == tracking_reference)
    ).first()
    if row is None:
        return None
    order, delivery = row
    return _tracking_payload(db, order, delivery, True)


def get_order_tracking(db: Session, order_id: int, current_user_id: int, can_view_all: bool):
    row = db.execute(
        select(Order, OrderDelivery)
        .join(OrderDelivery, OrderDelivery.order_id == Order.id)
        .where(Order.id == order_id)
    ).first()
    if row is None:
        return None
    order, delivery = row
    if not can_view_all and order.customer_id != current_user_id:
        return None
    return _tracking_payload(db, order, delivery, not can_view_all)


def add_delivery_tracking_event(db: Session, order_id: int, actor_user_id: int, payload):
    row = db.execute(
        select(Order, OrderDelivery)
        .join(OrderDelivery, OrderDelivery.order_id == Order.id)
        .where(Order.id == order_id)
        .with_for_update(of=OrderDelivery)
    ).first()
    if row is None:
        raise LookupError("Order delivery not found.")
    order, delivery = row
    if not delivery.tracking_reference:
        raise ValueError("A tracking reference is created when the order is dispatched.")
    if delivery.status not in {"dispatched", "in_transit", "arrived_at_pickup_point", "failed"}:
        raise ValueError("Tracking updates are only allowed after dispatch.")
    if payload.status == "in_transit" and delivery.status == "arrived_at_pickup_point":
        raise ValueError("An order that has arrived at its pickup point cannot move back to in transit.")
    delivery.status = payload.status
    if payload.status == "returned":
        order.status = "returned"
    event = DeliveryTrackingEvent(
        order_delivery_id=delivery.id,
        status=payload.status,
        message=payload.message,
        location_label=payload.location_label,
        latitude=payload.latitude,
        longitude=payload.longitude,
        is_customer_visible=payload.is_customer_visible,
        created_by_id=actor_user_id,
    )
    db.add(event)
    record_audit_event(db, actor_user_id=actor_user_id, action="delivery.tracking_event_created", entity_type="order", entity_id=order.id, details={"status": payload.status, "customer_visible": payload.is_customer_visible})
    db.commit()
    return get_order_tracking(db, order_id, actor_user_id, True)
