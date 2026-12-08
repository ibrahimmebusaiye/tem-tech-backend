
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import CUSTOMER_MANAGE, CUSTOMER_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.customer import (
    CustomerManagementResponse,
    CustomerManagementUpdate,
    CustomerStatisticsResponse,
)
from app.schemas.order import OrderResponse
from app.services.customer_service import (
    get_customer,
    get_customer_orders,
    get_customer_statistics,
    list_customers,
    update_customer,
)

router = APIRouter(
    prefix="/customers",
    tags=["Customer Management"],
)


@router.get("", response_model=list[CustomerManagementResponse])
def get_customer_list(
    search: str | None = Query(default=None, max_length=255),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(
        require_permission(CUSTOMER_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return list_customers(
        db,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/statistics",
    response_model=CustomerStatisticsResponse,
)
def get_customer_stats(
    current_user: User = Depends(
        require_permission(CUSTOMER_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return get_customer_statistics(db)


@router.get(
    "/{customer_id}/orders",
    response_model=list[OrderResponse],
)
def get_customer_order_history(
    customer_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(
        require_permission(CUSTOMER_VIEW)
    ),
    db: Session = Depends(get_db),
):
    orders = get_customer_orders(db, customer_id, skip=skip, limit=limit)

    if orders is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )

    return orders


@router.get(
    "/{customer_id}",
    response_model=CustomerManagementResponse,
)
def get_customer_profile(
    customer_id: int,
    current_user: User = Depends(
        require_permission(CUSTOMER_VIEW)
    ),
    db: Session = Depends(get_db),
):
    customer = get_customer(db, customer_id)

    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )

    return customer


@router.patch(
    "/{customer_id}",
    response_model=CustomerManagementResponse,
)
def update_customer_profile(
    customer_id: int,
    payload: CustomerManagementUpdate,
    current_user: User = Depends(
        require_permission(CUSTOMER_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        customer = update_customer(
            db,
            customer_id,
            payload,
            actor_user_id=current_user.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )

    return customer
