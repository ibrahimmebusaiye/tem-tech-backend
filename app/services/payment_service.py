import hashlib
import hmac
import html
import logging
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.order import Order, OrderItemBatchAllocation
from app.models.payment import PaymentTransaction, PaymentWebhookEvent
from app.models.product import Product
from app.models.user import User
from app.services.analytics_service import record_server_event
from app.services.audit_service import record_audit_event
from app.services.notification_service import create_notification, enqueue_email

logger = logging.getLogger(__name__)


class PaymentConfigurationError(RuntimeError):
    pass


class PaymentProviderError(RuntimeError):
    pass


def _paystack_secret() -> str:
    if not settings.PAYMENTS_ENABLED or settings.PAYSTACK_SECRET_KEY is None:
        raise PaymentConfigurationError("Online payments are not enabled or configured.")
    return settings.PAYSTACK_SECRET_KEY.get_secret_value()


def _amount_to_minor_units(amount: Decimal) -> int:
    return int((amount * Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def initialize_paystack_payment(
    db: Session,
    *,
    order_id: int,
    customer_id: int,
    email: str,
    idempotency_key: str,
) -> PaymentTransaction:
    secret = _paystack_secret()
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None or order.customer_id != customer_id:
        raise LookupError("Order not found.")
    if order.status != "pending" or order.payment_status not in {"unpaid", "failed"}:
        raise ValueError("This order is not eligible for a new payment attempt.")
    if order.total_amount <= 0:
        raise ValueError("Order amount must be greater than zero.")

    existing = db.scalar(select(PaymentTransaction).where(PaymentTransaction.idempotency_key == idempotency_key))
    if existing:
        if existing.order_id != order_id or existing.customer_id != customer_id:
            raise ValueError("Idempotency key has already been used for another payment.")
        if existing.authorization_url:
            return existing
        raise ValueError("This payment attempt requires reconciliation before another attempt can be created.")

    reference = f"TEM{uuid4().hex[:24].upper()}"
    payment = PaymentTransaction(
        order_id=order.id,
        customer_id=customer_id,
        provider="paystack",
        provider_reference=reference,
        idempotency_key=idempotency_key,
        amount=order.total_amount,
        currency="NGN",
        status="initialized",
    )
    db.add(payment)
    db.flush()
    payment_id = payment.id
    order_number = order.order_number
    amount = order.total_amount
    db.commit()  # Release the order lock before the external gateway request.

    payload = {
        "email": email,
        "amount": _amount_to_minor_units(amount),
        "currency": "NGN",
        "reference": reference,
        "metadata": {"order_id": order_id, "order_number": order_number, "payment_id": payment_id},
        "channels": ["card", "bank", "ussd", "bank_transfer", "mobile_money"],
    }
    if settings.PAYSTACK_CALLBACK_URL:
        payload["callback_url"] = settings.PAYSTACK_CALLBACK_URL
    try:
        with httpx.Client(timeout=settings.PAYSTACK_REQUEST_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.PAYSTACK_BASE_URL.rstrip('/')}/transaction/initialize",
                headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
                json=payload,
            )
        response.raise_for_status()
        result = response.json()
        data = result.get("data") or {}
        if not result.get("status") or not data.get("authorization_url") or data.get("reference") != reference:
            raise PaymentProviderError("Payment provider returned an invalid initialization response.")
    except Exception as exc:
        # A timeout may happen after Paystack accepted the request. Keep the
        # order blocked for a second attempt until an operator reconciles it.
        current = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == payment_id).with_for_update())
        if current is not None:
            current.status = "review"
            current.failure_reason = "Initialization outcome is uncertain; reconcile with Paystack before retrying."
            target_order = db.get(Order, order_id)
            if target_order is not None:
                target_order.payment_status = "pending"
            record_audit_event(db, actor_user_id=customer_id, action="payment.initialization_requires_reconciliation", entity_type="payment_transaction", entity_id=payment_id, details={"order_id": order_id, "reference": reference})
            db.commit()
        raise PaymentProviderError("Payment initialization outcome is uncertain. Please contact support before retrying.") from exc

    current = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == payment_id).with_for_update())
    target_order = db.get(Order, order_id)
    if current is None or target_order is None:
        db.rollback()
        raise PaymentProviderError("Payment initialization could not be saved.")
    current.authorization_url = data["authorization_url"]
    current.provider_response = {"access_code": data.get("access_code"), "reference": data.get("reference")}
    current.status = "pending"
    target_order.payment_status = "pending"
    record_audit_event(db, actor_user_id=customer_id, action="payment.initialized", entity_type="payment_transaction", entity_id=payment_id, details={"order_id": order_id, "reference": reference, "amount": str(amount)})
    db.commit()
    db.refresh(current)
    return current


def verify_paystack_transaction(reference: str) -> dict:
    secret = _paystack_secret()
    try:
        with httpx.Client(timeout=settings.PAYSTACK_REQUEST_TIMEOUT_SECONDS) as client:
            response = client.get(
                f"{settings.PAYSTACK_BASE_URL.rstrip('/')}/transaction/verify/{reference}",
                headers={"Authorization": f"Bearer {secret}"},
            )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise PaymentProviderError("Paystack transaction verification is temporarily unavailable.") from exc
    if not result.get("status") or not isinstance(result.get("data"), dict):
        raise PaymentProviderError("Paystack did not return a valid verification result.")
    return result["data"]


def verify_webhook_signature(raw_body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    secret = _paystack_secret().encode("utf-8")
    expected = hmac.new(secret, raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def persist_paystack_webhook(db: Session, raw_body: bytes, payload: dict) -> bool:
    event_key = hashlib.sha256(raw_body).hexdigest()
    event_type = str(payload.get("event") or "unknown")[:100]
    raw_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    transaction = raw_data.get("transaction") if isinstance(raw_data.get("transaction"), dict) else {}
    # Persist only fields needed for reconciliation; never store card authorization data.
    safe_payload = {
        "event": event_type,
        "data": {
            key: raw_data.get(key)
            for key in ("reference", "id", "status", "amount", "currency", "channel", "paid_at", "gateway_response", "failure_reason")
            if raw_data.get(key) is not None
        },
    }
    if transaction.get("reference") or transaction.get("id"):
        safe_payload["data"]["transaction"] = {key: transaction.get(key) for key in ("reference", "id") if transaction.get(key) is not None}
    elif isinstance(raw_data.get("transaction"), (str, int)):
        safe_payload["data"]["transaction"] = raw_data.get("transaction")
    existing = db.scalar(select(PaymentWebhookEvent.id).where(PaymentWebhookEvent.event_key == event_key))
    if existing:
        return False
    db.add(PaymentWebhookEvent(
        provider="paystack",
        event_key=event_key,
        event_type=event_type,
        payload=safe_payload,
        status="pending",
        next_attempt_at=datetime.now(UTC),
    ))
    try:
        db.commit()
        return True
    except Exception:
        db.rollback()
        # A concurrent delivery may have inserted the same event key.
        if db.scalar(select(PaymentWebhookEvent.id).where(PaymentWebhookEvent.event_key == event_key)):
            return False
        raise


def _commit_reserved_stock(db: Session, order: Order) -> bool:
    now = datetime.now(UTC)
    # Lock products in a deterministic order before their batches.
    for product_id in sorted({item.product_id for item in order.items}):
        product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
        if product is None or not product.is_active:
            return False
    all_reservations: list[InventoryReservation] = []
    for item in order.items:
        reservations = db.scalars(
            select(InventoryReservation)
            .where(InventoryReservation.order_item_id == item.id)
            .order_by(InventoryReservation.id)
            .with_for_update()
        ).all()
        valid = [r for r in reservations if r.status == "active" and r.expires_at > now]
        if sum(r.quantity for r in valid) != item.quantity:
            return False
        all_reservations.extend(valid)

    batch_ids = sorted({r.inventory_batch_id for r in all_reservations})
    batches = {
        batch.id: batch
        for batch in db.scalars(
            select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()
        ).all()
    }
    if len(batches) != len(batch_ids):
        return False
    for reservation in all_reservations:
        batch = batches[reservation.inventory_batch_id]
        if batch.quantity_remaining < reservation.quantity:
            return False

    costs_by_item: dict[int, Decimal] = {}
    for reservation in all_reservations:
        batch = batches[reservation.inventory_batch_id]
        batch.quantity_remaining -= reservation.quantity
        reservation.status = "committed"
        reservation.committed_at = now
        costs_by_item[reservation.order_item_id] = costs_by_item.get(reservation.order_item_id, Decimal("0.00")) + reservation.unit_cost * reservation.quantity
        db.add(OrderItemBatchAllocation(
            order_item_id=reservation.order_item_id,
            inventory_batch_id=reservation.inventory_batch_id,
            quantity=reservation.quantity,
            unit_cost=reservation.unit_cost,
            total_cost=reservation.unit_cost * reservation.quantity,
        ))
        from app.models.inventory_movement import InventoryMovement
        db.add(InventoryMovement(
            product_id=batch.product_id,
            inventory_batch_id=batch.id,
            order_id=order.id,
            movement_type="sale",
            quantity_delta=-reservation.quantity,
            unit_cost=reservation.unit_cost,
            reference=order.order_number,
            note="Verified online order stock commitment",
        ))

    total_cogs = Decimal("0.00")
    for item in order.items:
        item.cost_of_goods_sold = costs_by_item.get(item.id, Decimal("0.00"))
        item.gross_profit = item.revenue - item.cost_of_goods_sold
        total_cogs += item.cost_of_goods_sold
    order.cost_of_goods_sold = total_cogs
    order.gross_profit = order.revenue - total_cogs
    return True


def apply_verified_payment(db: Session, reference: str, verified: dict) -> tuple[PaymentTransaction, Order]:
    payment = db.scalar(
        select(PaymentTransaction).where(PaymentTransaction.provider_reference == reference).with_for_update()
    )
    if payment is None:
        raise LookupError("Payment reference not found.")
    order = db.scalar(
        select(Order).options(selectinload(Order.items), selectinload(Order.delivery))
        .where(Order.id == payment.order_id).with_for_update()
    )
    if order is None:
        raise LookupError("Associated order not found.")

    if payment.status in {"success", "partially_refunded", "refunded"}:
        return payment, order

    expected_amount = _amount_to_minor_units(payment.amount)
    received_amount = verified.get("amount")
    try:
        received_amount_minor = int(received_amount)
    except (TypeError, ValueError):
        received_amount_minor = -1
    provider_status = str(verified.get("status", "")).lower()
    if (
        verified.get("reference") != reference
        or received_amount_minor != expected_amount
        or str(verified.get("currency", "")).upper() != payment.currency
    ):
        payment.status = "review"
        payment.failure_reason = "Provider verification did not match the expected amount, currency or reference."
        record_audit_event(db, actor_user_id=None, actor_role="system", action="payment.verification_mismatch", entity_type="payment_transaction", entity_id=payment.id, details={"reference": reference})
        db.commit()
        raise ValueError("Payment verification details did not match this order. The payment has been flagged for review.")

    if provider_status != "success":
        if provider_status in {"failed", "abandoned", "reversed"}:
            payment.status = "abandoned" if provider_status == "abandoned" else "failed"
            payment.failure_reason = f"Paystack transaction status: {provider_status}."
            if order.payment_status not in {"paid", "partially_refunded", "refunded"}:
                order.payment_status = "failed"
            record_audit_event(db, actor_user_id=None, actor_role="system", action="payment.verification_not_successful", entity_type="payment_transaction", entity_id=payment.id, details={"reference": reference, "provider_status": provider_status})
        else:
            payment.status = "pending"
            if order.payment_status not in {"paid", "partially_refunded", "refunded"}:
                order.payment_status = "pending"
        db.commit()
        db.refresh(payment)
        db.refresh(order)
        return payment, order

    was_already_paid = order.payment_status in {"paid", "partially_refunded", "refunded"}
    payment.status = "success"
    payment.provider_transaction_id = str(verified.get("id") or "") or None
    payment.channel = str(verified.get("channel") or "")[:50] or None
    payment.provider_response = {"gateway_response": verified.get("gateway_response"), "paid_at": verified.get("paid_at"), "channel": verified.get("channel")}
    payment.verified_at = datetime.now(UTC)
    if not was_already_paid:
        order.payment_status = "paid"

    if was_already_paid:
        action = "payment.duplicate_successful_charge_review"
        payment.failure_reason = "A second successful charge was received for an already-paid order; review for refund."
    elif order.status in {"pending", "expired"}:
        if _commit_reserved_stock(db, order):
            order.status = "confirmed"
            if order.delivery is not None:
                order.delivery.status = "pending"
            action = "payment.verified_order_confirmed"
        else:
            order.status = "payment_review"
            action = "payment.verified_inventory_review_required"
    else:
        # A late payment for a cancelled or otherwise closed order must never
        # silently reopen fulfilment. It is held for inventory/refund review.
        order.status = "payment_review"
        action = "payment.verified_closed_order_review_required"

    record_audit_event(db, actor_user_id=None, actor_role="system", action=action, entity_type="order", entity_id=order.id, details={"payment_id": payment.id, "reference": reference, "order_status": order.status})
    if not was_already_paid:
        record_server_event(db, "order_paid", "/checkout/success", user_id=order.customer_id, order_id=order.id, metadata={"order_number": order.order_number})
        create_notification(
            db, order.customer_id, "payment_verified", "Payment received",
            (f"Payment for order {order.order_number} has been verified." if order.status == "confirmed" else f"Payment for order {order.order_number} has been verified. Our team is reviewing the order."),
            {"order_id": order.id, "order_number": order.order_number, "order_status": order.status},
        )
        customer = db.get(User, order.customer_id)
        if customer is not None:
            enqueue_email(
                db, customer.email,
                f"TEM-TECH payment confirmation — {order.order_number}",
                f"Your payment for order {order.order_number} has been verified. Current order status: {order.status}.",
                f"<p>Your payment for order <strong>{html.escape(order.order_number)}</strong> has been verified.</p><p>Current order status: {html.escape(order.status)}.</p>",
            )
    db.commit()
    db.refresh(payment)
    db.refresh(order)
    return payment, order


def resolve_paid_order_inventory(db: Session, order_id: int, actor_user_id: int) -> Order:
    order = db.scalar(
        select(Order).options(selectinload(Order.items), selectinload(Order.delivery))
        .where(Order.id == order_id).with_for_update()
    )
    if order is None:
        raise LookupError("Order not found.")
    if order.status != "payment_review" or order.payment_status != "paid":
        raise ValueError("Only paid orders awaiting inventory review can be resolved.")

    now = datetime.now(UTC)
    costs_by_item: dict[int, Decimal] = {}
    for item in sorted(order.items, key=lambda x: x.product_id):
        product = db.scalar(select(Product).where(Product.id == item.product_id).with_for_update())
        if product is None:
            raise ValueError(f"Product {item.product_id} no longer exists.")
        batches = db.scalars(
            select(InventoryBatch).where(
                InventoryBatch.product_id == item.product_id,
                InventoryBatch.quantity_remaining > 0,
            ).order_by(InventoryBatch.received_at, InventoryBatch.id).with_for_update()
        ).all()
        remaining = item.quantity
        for batch in batches:
            if remaining <= 0:
                break
            active_reserved = db.scalar(
                select(func.coalesce(func.sum(InventoryReservation.quantity), 0)).where(
                    InventoryReservation.inventory_batch_id == batch.id,
                    InventoryReservation.status == "active",
                    InventoryReservation.expires_at > now,
                )
            ) or 0
            available = batch.quantity_remaining - int(active_reserved)
            if available <= 0:
                continue
            allocated = min(available, remaining)
            batch.quantity_remaining -= allocated
            cost = batch.unit_cost * allocated
            costs_by_item[item.id] = costs_by_item.get(item.id, Decimal("0.00")) + cost
            db.add(OrderItemBatchAllocation(order_item_id=item.id, inventory_batch_id=batch.id, quantity=allocated, unit_cost=batch.unit_cost, total_cost=cost))
            from app.models.inventory_movement import InventoryMovement
            db.add(InventoryMovement(product_id=item.product_id, inventory_batch_id=batch.id, order_id=order.id, actor_user_id=actor_user_id, movement_type="sale", quantity_delta=-allocated, unit_cost=batch.unit_cost, reference=order.order_number, note="Paid order inventory review resolution"))
            remaining -= allocated
        if remaining:
            db.rollback()
            raise ValueError(f"Insufficient available stock to resolve product {item.product_id}; {remaining} units are still required.")

    total_cogs = Decimal("0.00")
    for item in order.items:
        item.cost_of_goods_sold = costs_by_item[item.id]
        item.gross_profit = item.revenue - item.cost_of_goods_sold
        total_cogs += item.cost_of_goods_sold
    order.cost_of_goods_sold = total_cogs
    order.gross_profit = order.revenue - total_cogs
    order.status = "confirmed"
    if order.delivery is not None:
        order.delivery.status = "pending"
    record_audit_event(db, actor_user_id=actor_user_id, action="order.payment_review_resolved", entity_type="order", entity_id=order.id, details={"cost_of_goods_sold": str(total_cogs)})
    db.commit()
    return order


def process_webhook_event(db: Session, event: PaymentWebhookEvent) -> None:
    payload = event.payload
    event_type = event.event_type
    data = payload.get("data") or {}
    reference = data.get("reference")
    if event_type in {"refund.processed", "refund.failed"}:
        if reconcile_refund_webhook(db, event_type, data):
            event.status = "processed"
        else:
            event.status = "ignored"
        event.next_attempt_at = None
        event.processed_at = datetime.now(UTC)
        db.commit()
        return
    if event_type not in {"charge.success", "charge.failed"} or not reference:
        event.status = "ignored"
        event.next_attempt_at = None
        event.processed_at = datetime.now(UTC)
        db.commit()
        return
    if event_type == "charge.failed":
        payment = db.scalar(select(PaymentTransaction).where(PaymentTransaction.provider_reference == reference).with_for_update())
        if payment is None:
            event.status = "dead_letter"
            event.last_error = "No local payment record exists for this provider reference."
            event.next_attempt_at = None
            event.processed_at = datetime.now(UTC)
            db.commit()
            return
        if payment.status not in {"success", "refunded", "partially_refunded"}:
            payment.status = "failed"
            payment.failure_reason = "Paystack reported a failed charge."
            order = db.get(Order, payment.order_id)
            if order and order.payment_status not in {"paid", "partially_refunded", "refunded"}:
                order.payment_status = "failed"
        event.status = "processed"
        event.next_attempt_at = None
        event.processed_at = datetime.now(UTC)
        db.commit()
        return
    verified = verify_paystack_transaction(reference)
    try:
        apply_verified_payment(db, reference, verified)
    except (ValueError, LookupError) as exc:
        event.status = "dead_letter"
        event.next_attempt_at = None
        event.last_error = str(exc)[:1000]
        event.processed_at = datetime.now(UTC)
        db.commit()
        return
    event.status = "processed"
    event.next_attempt_at = None
    event.processed_at = datetime.now(UTC)
    db.commit()


def process_pending_webhook_events(db: Session, limit: int = 25) -> int:
    now = datetime.now(UTC)
    due = (
        ((PaymentWebhookEvent.status == "pending") & (PaymentWebhookEvent.next_attempt_at.is_(None) | (PaymentWebhookEvent.next_attempt_at <= now)))
        | ((PaymentWebhookEvent.status == "failed") & (PaymentWebhookEvent.next_attempt_at <= now))
        | ((PaymentWebhookEvent.status == "processing") & (PaymentWebhookEvent.next_attempt_at <= now))
    )
    events = db.scalars(
        select(PaymentWebhookEvent).where(due)
        .order_by(PaymentWebhookEvent.id).limit(limit).with_for_update(skip_locked=True)
    ).all()
    event_ids = [event.id for event in events]
    lease_until = now + timedelta(minutes=10)
    for event in events:
        event.status = "processing"
        event.attempts += 1
        event.next_attempt_at = lease_until
    db.commit()  # Claim the whole batch atomically before another worker can see it.

    processed = 0
    for event_id in event_ids:
        event = db.get(PaymentWebhookEvent, event_id)
        if event is None:
            continue
        try:
            process_webhook_event(db, event)
            processed += 1
        except Exception as exc:
            db.rollback()
            current = db.get(PaymentWebhookEvent, event_id)
            if current is None:
                continue
            current.last_error = str(exc)[:1000]
            if current.attempts >= 8:
                current.status = "dead_letter"
                current.next_attempt_at = None
            else:
                current.status = "failed"
                current.next_attempt_at = datetime.now(UTC) + timedelta(seconds=min(3600, 2 ** current.attempts * 15))
            db.commit()
            logger.exception("Payment webhook processing failed for event %s", event_id)
    return processed


def request_paystack_refund(
    db: Session,
    *,
    payment_id: int,
    requested_by_id: int,
    amount: Decimal,
    reason: str,
    idempotency_key: str,
):
    from app.models.payment import PaymentRefund

    secret = _paystack_secret()
    payment = db.scalar(select(PaymentTransaction).where(PaymentTransaction.id == payment_id).with_for_update())
    if payment is None:
        raise LookupError("Payment not found.")
    existing = db.scalar(select(PaymentRefund).where(PaymentRefund.idempotency_key == idempotency_key))
    if existing:
        if existing.payment_id != payment_id:
            raise ValueError("Refund idempotency key has already been used.")
        return existing
    if payment.status not in {"success", "partially_refunded"}:
        raise ValueError("Only successful payments can be refunded.")
    if amount <= 0:
        raise ValueError("Refund amount must be greater than zero.")
    processed_total = db.scalar(select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(PaymentRefund.payment_id == payment_id, PaymentRefund.status.in_(["requested", "pending", "processed", "review"]))) or Decimal("0.00")
    if Decimal(processed_total) + amount > payment.amount:
        raise ValueError("Refund amount exceeds the unrefunded payment balance.")

    refund = PaymentRefund(
        payment_id=payment_id,
        requested_by_id=requested_by_id,
        idempotency_key=idempotency_key,
        amount=amount,
        reason=reason[:500],
        status="requested",
    )
    db.add(refund)
    db.commit()
    db.refresh(refund)

    try:
        with httpx.Client(timeout=settings.PAYSTACK_REQUEST_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.PAYSTACK_BASE_URL.rstrip('/')}/refund",
                headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
                json={
                    "transaction": payment.provider_transaction_id or payment.provider_reference,
                    "amount": _amount_to_minor_units(amount),
                    "currency": payment.currency,
                    "customer_note": reason[:500],
                    "merchant_note": f"TEM-TECH refund for order {payment.order_id}",
                },
            )
        response.raise_for_status()
        result = response.json()
        if not result.get("status"):
            raise PaymentProviderError("Paystack did not accept the refund request.")
        data = result.get("data") or {}
        refund.status = "pending"
        refund.provider_refund_id = str(data.get("id") or "") or None
        refund.provider_response = {"status": data.get("status"), "id": data.get("id")}
    except Exception as exc:
        # The provider may have accepted the request before a network failure.
        # Keep the record in review; never automatically submit a second refund.
        refund.status = "review"
        refund.provider_response = {"result": "unknown"}
        record_audit_event(db, actor_user_id=requested_by_id, action="payment.refund_requires_reconciliation", entity_type="payment_refund", entity_id=refund.id, details={"payment_id": payment_id})
        db.commit()
        raise PaymentProviderError("Refund submission outcome is uncertain. Reconcile this refund before retrying.") from exc

    record_audit_event(db, actor_user_id=requested_by_id, action="payment.refund_requested", entity_type="payment_refund", entity_id=refund.id, details={"payment_id": payment_id, "amount": str(amount), "status": refund.status})
    db.commit()
    db.refresh(refund)
    return refund


def reconcile_refund_webhook(db: Session, event_type: str, data: dict) -> bool:
    from app.models.payment import PaymentRefund

    transaction = data.get("transaction") or {}
    if not isinstance(transaction, dict):
        transaction = {"id": transaction} if transaction else {}
    reference = transaction.get("reference") or data.get("transaction_reference") or data.get("reference")
    payment_statement = select(PaymentTransaction)
    if reference:
        payment_statement = payment_statement.where(PaymentTransaction.provider_reference == reference)
    elif transaction.get("id"):
        payment_statement = payment_statement.where(PaymentTransaction.provider_transaction_id == str(transaction.get("id")))
    else:
        return False
    payment = db.scalar(payment_statement.with_for_update())
    if payment is None:
        return False
    refund_statement = select(PaymentRefund).where(PaymentRefund.payment_id == payment.id, PaymentRefund.status.in_(["pending", "review"]))
    if data.get("id") is not None:
        refund_statement = refund_statement.where(PaymentRefund.provider_refund_id == str(data.get("id")))
    refund = db.scalar(refund_statement.order_by(PaymentRefund.created_at.desc()).with_for_update())
    if refund is None and data.get("id") is None:
        candidates = db.scalars(select(PaymentRefund).where(PaymentRefund.payment_id == payment.id, PaymentRefund.status.in_(["pending", "review"])).order_by(PaymentRefund.created_at.desc()).with_for_update()).all()
        if len(candidates) == 1:
            refund = candidates[0]
    if refund is None:
        return False
    if event_type == "refund.processed":
        refund.status = "processed"
        refund.processed_at = datetime.now(UTC)
        refund.provider_response = {"event": event_type, "id": data.get("id")}
        db.flush()
        total_refunded = db.scalar(select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(PaymentRefund.payment_id == payment.id, PaymentRefund.status == "processed")) or Decimal("0.00")
        payment.status = "refunded" if Decimal(total_refunded) >= payment.amount else "partially_refunded"
        order = db.get(Order, payment.order_id)
        if order is not None:
            order_payments = db.scalars(select(PaymentTransaction).where(PaymentTransaction.order_id == order.id)).all()
            eligible_ids = [p.id for p in order_payments if p.status in {"success", "partially_refunded", "refunded"}]
            all_receipts = sum((p.amount for p in order_payments if p.status in {"success", "partially_refunded", "refunded"}), Decimal("0.00"))
            all_refunds = db.scalar(select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(PaymentRefund.payment_id.in_(eligible_ids), PaymentRefund.status == "processed")) if eligible_ids else Decimal("0.00")
            all_refunds = Decimal(all_refunds or "0.00")
            if all_refunds >= all_receipts > 0:
                order.payment_status = "refunded"
            elif all_refunds > 0:
                order.payment_status = "partially_refunded"
            else:
                order.payment_status = "paid"
    elif event_type == "refund.failed":
        refund.status = "failed"
        refund.provider_response = {"event": event_type, "failure_reason": data.get("failure_reason")}
    record_audit_event(db, actor_user_id=None, actor_role="system", action=f"payment.{event_type.replace('.', '_')}", entity_type="payment_refund", entity_id=refund.id, details={"payment_id": payment.id})
    db.commit()
    return True
