from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    INVENTORY_MANAGE,
    ORDER_CANCEL,
    ORDER_CREATE,
    ORDER_UPDATE,
    ORDER_VIEW_ALL,
    ORDER_VIEW_OWN,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.cart import CartCheckoutRequest
from app.schemas.order import OrderCreate, OrderResponse, OrderStatusUpdate
from app.services.cart_service import get_cart_checkout_items
from app.services.order_service import (
    cancel_order,
    create_order,
    get_order,
    list_all_orders,
    list_customer_orders,
    transition_order_status,
)

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order_endpoint(
    payload: OrderCreate,
    current_user: User = Depends(require_permission(ORDER_CREATE)),
    db: Session = Depends(get_db),
):
    try:
        return create_order(
            db=db,
            customer_id=current_user.id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/my",
    response_model=list[OrderResponse],
)
def get_my_orders_endpoint(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_permission(ORDER_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    return list_customer_orders(
        db=db,
        customer_id=current_user.id,
        skip=skip,
        limit=limit,
    )


@router.get(
    "",
    response_model=list[OrderResponse],
)
def get_all_orders_endpoint(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_permission(ORDER_VIEW_ALL)),
    db: Session = Depends(get_db),
):
    return list_all_orders(db, skip=skip, limit=limit)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
)
def get_order_endpoint(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = get_order(db, order_id)

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    if order.customer_id != current_user.id:
        from app.services.permission_service import user_has_permission

        can_view_all = user_has_permission(
            db=db,
            user_id=current_user.id,
            permission_code=ORDER_VIEW_ALL,
        )

        if not can_view_all:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this order.",
            )

    return order


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_order_endpoint(
    order_id: int,
    current_user: User = Depends(require_permission(ORDER_CANCEL)),
    db: Session = Depends(get_db),
):
    try:
        order = cancel_order(
            db=db,
            order_id=order_id,
            customer_id=current_user.id,
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    return order


@router.post(
    "/{order_id}/manage-cancel",
    response_model=OrderResponse,
)
def admin_cancel_order_endpoint(
    order_id: int,
    current_user: User = Depends(require_permission(ORDER_UPDATE)),
    db: Session = Depends(get_db),
):
    try:
        order = cancel_order(
            db=db,
            order_id=order_id,
            customer_id=None,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    return order

@router.patch("/{order_id}/status", response_model=OrderResponse)
def update_order_status_endpoint(
    order_id: int,
    payload: OrderStatusUpdate,
    current_user: User = Depends(require_permission(ORDER_UPDATE)),
    db: Session = Depends(get_db),
):
    try:
        return transition_order_status(
            db, order_id, payload.status, current_user.id, payload.note
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{order_id}/resolve-payment-review", response_model=OrderResponse)
def resolve_payment_review_endpoint(
    order_id: int,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
):
    from app.services.payment_service import resolve_paid_order_inventory
    try:
        return resolve_paid_order_inventory(db, order_id, current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/checkout", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def checkout_from_cart(payload: CartCheckoutRequest, current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    try:
        cart_items = get_cart_checkout_items(db, current_user.id)
        data = OrderCreate(delivery_quote_id=payload.delivery_quote_id, items=cart_items, idempotency_key=payload.idempotency_key)
        return create_order(db, current_user.id, data, clear_cart_user_id=current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
