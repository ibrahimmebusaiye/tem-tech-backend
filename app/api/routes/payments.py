import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    PAYMENT_MANAGE,
    PAYMENT_VIEW_ALL,
    PAYMENT_VIEW_OWN,
    TRANSACTION_VIEW_OWN,
)
from app.database.session import get_db
from app.models.payment import PaymentTransaction
from app.models.user import User
from app.schemas.payment import (
    PaymentInitializeRequest,
    PaymentInitializeResponse,
    PaymentRefundRequest,
    PaymentRefundResponse,
    PaymentResponse,
    PaymentVerificationResponse,
)
from app.services.payment_service import (
    PaymentConfigurationError,
    PaymentProviderError,
    apply_verified_payment,
    initialize_paystack_payment,
    persist_paystack_webhook,
    request_paystack_refund,
    verify_paystack_transaction,
    verify_webhook_signature,
)

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.post("/orders/{order_id}/paystack/initialize", response_model=PaymentInitializeResponse)
def initialize_payment_endpoint(
    order_id: int,
    payload: PaymentInitializeRequest,
    current_user: User = Depends(require_permission(PAYMENT_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    try:
        payment = initialize_paystack_payment(
            db,
            order_id=order_id,
            customer_id=current_user.id,
            email=current_user.email,
            idempotency_key=payload.idempotency_key,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PaymentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PaymentProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return PaymentInitializeResponse(
        payment_id=payment.id,
        reference=payment.provider_reference,
        authorization_url=payment.authorization_url,
        amount=payment.amount,
        currency=payment.currency,
        status=payment.status,
    )


@router.post("/verify/{reference}", response_model=PaymentVerificationResponse)
def verify_payment_endpoint(
    reference: str,
    current_user: User = Depends(require_permission(PAYMENT_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    payment = db.scalar(select(PaymentTransaction).where(PaymentTransaction.provider_reference == reference))
    if payment is None or payment.customer_id != current_user.id:
        raise HTTPException(status_code=404, detail="Payment not found.")
    try:
        verified = verify_paystack_transaction(reference)
        payment, order = apply_verified_payment(db, reference, verified)
    except PaymentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PaymentProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return PaymentVerificationResponse(
        reference=reference,
        payment_status=payment.status,
        order_status=order.status,
        message=(
            "Payment verified and order confirmed." if payment.status == "success" and order.status == "confirmed"
            else "Payment was received, but the order requires inventory review before fulfilment." if payment.status == "success"
            else "Payment is still pending with the provider." if payment.status == "pending"
            else "Payment was not completed. You may retry or contact support."
        ),
    )


@router.get("/my", response_model=list[PaymentResponse])
def list_my_payments(
    current_user: User = Depends(require_permission(PAYMENT_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(PaymentTransaction).where(PaymentTransaction.customer_id == current_user.id)
        .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc()).limit(100)
    ).all()


@router.get("/manage", response_model=list[PaymentResponse])
def list_all_payments(
    current_user: User = Depends(require_permission(PAYMENT_VIEW_ALL)),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(PaymentTransaction).order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc()).limit(200)
    ).all()


@router.post("/webhooks/paystack", status_code=status.HTTP_202_ACCEPTED)
async def paystack_webhook(
    request: Request,
    x_paystack_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    try:
        if not verify_webhook_signature(raw_body, x_paystack_signature):
            raise HTTPException(status_code=401, detail="Invalid webhook signature.")
        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise TypeError("Invalid webhook body")
    except PaymentConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Payment webhook is not configured.") from exc
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.") from exc
    created = persist_paystack_webhook(db, raw_body, payload)
    return {"accepted": True, "duplicate": not created}


@router.post("/manage/{reference}/reconcile", response_model=PaymentVerificationResponse)
def reconcile_payment_endpoint(reference: str, current_user: User = Depends(require_permission(PAYMENT_MANAGE)), db: Session = Depends(get_db)):
    try:
        verified = verify_paystack_transaction(reference)
        payment, order = apply_verified_payment(db, reference, verified)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (PaymentConfigurationError, PaymentProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return PaymentVerificationResponse(reference=reference, payment_status=payment.status, order_status=order.status, message="Payment reconciliation completed.")


@router.post("/manage/{payment_id}/refunds", response_model=PaymentRefundResponse, status_code=202)
def request_refund_endpoint(payment_id: int, payload: PaymentRefundRequest, current_user: User = Depends(require_permission(PAYMENT_MANAGE)), db: Session = Depends(get_db)):
    try:
        return request_paystack_refund(db, payment_id=payment_id, requested_by_id=current_user.id, amount=payload.amount, reason=payload.reason, idempotency_key=payload.idempotency_key)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PaymentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PaymentProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/transactions/my", response_model=list[PaymentResponse])
def get_my_transaction_history(
    current_user: User = Depends(require_permission(TRANSACTION_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(PaymentTransaction).where(PaymentTransaction.customer_id == current_user.id)
        .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc()).limit(100)
    ).all()
