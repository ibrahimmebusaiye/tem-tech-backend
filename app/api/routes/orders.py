from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    ORDER_CANCEL,
    ORDER_CREATE,
    ORDER_VIEW_ALL,
    ORDER_VIEW_OWN,
    ORDER_UPDATE,
)
from app.database.session import get_db
from app.models.user import User
from app.schemas.order import OrderCreate, OrderResponse
from app.services.order_service import (
    cancel_order,
    create_order,
    get_order,
    list_all_orders,
    list_customer_orders,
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
    current_user: User = Depends(require_permission(ORDER_VIEW_OWN)),
    db: Session = Depends(get_db),
):
    return list_customer_orders(
        db=db,
        customer_id=current_user.id,
    )


@router.get(
    "",
    response_model=list[OrderResponse],
)
def get_all_orders_endpoint(
    current_user: User = Depends(require_permission(ORDER_VIEW_ALL)),
    db: Session = Depends(get_db),
):
    return list_all_orders(db)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
)
def get_order_endpoint(
    order_id: int,
    current_user: User = Depends(require_permission(ORDER_VIEW_OWN)),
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