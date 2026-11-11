
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    PRODUCT_VIEW,
    PRODUCT_CREATE,
    PRODUCT_UPDATE,
    PRODUCT_DELETE,
)
from app.core.roles import (
    ENGINEER,
    STAFF,
    MANAGER,
    ADMIN,
    SUPER_ADMIN,
)
from app.database.session import get_db
from app.models.engineer_application import EngineerApplication
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.product import ProductCreate, ProductResponse, ProductUpdate
from app.services.product_service import (
    create_product,
    deactivate_product,
    get_product,
    list_products,
    update_product,
)


router = APIRouter(prefix="/products", tags=["Products"])

MANAGEMENT_ROLES = {STAFF, MANAGER, ADMIN, SUPER_ADMIN}


def get_user_role_names(db: Session, user: User) -> set[str]:
    return set(
        db.scalars(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id)
        ).all()
    )


def has_management_role(db: Session, user: User) -> bool:
    role_names = get_user_role_names(db, user)
    return bool(role_names.intersection(MANAGEMENT_ROLES))


def can_view_engineer_price(db: Session, user: User) -> bool:
    role_names = get_user_role_names(db, user)

    # Management accounts can view both customer and engineer prices.
    if role_names.intersection(MANAGEMENT_ROLES):
        return True

    # The user must have the engineer role.
    if ENGINEER not in role_names:
        return False

    # The engineer must also have an approved engineer application.
    approved_application = db.scalar(
        select(EngineerApplication.id)
        .where(
            EngineerApplication.user_id == user.id,
            EngineerApplication.status == "approved",
        )
        .limit(1)
    )

    return approved_application is not None


def serialize_product(
    product,
    reveal_engineer_price: bool,
) -> dict:
    result = ProductResponse.model_validate(product).model_dump()

    if not reveal_engineer_price:
        result["engineer_price"] = None

    return result


@router.get("", response_model=list[ProductResponse])
def get_products(
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    can_manage = can_view_engineer_price(db, current_user)
    is_management = has_management_role(db, current_user)

    # Only management accounts can list inactive products.
    if include_inactive and not is_management:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to view inactive products.",
        )

    products = list_products(
        db,
        include_inactive=include_inactive,
    )

    return [
        serialize_product(product, can_manage)
        for product in products
    ]


@router.get("/{product_id}", response_model=ProductResponse)
def get_product_detail(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    product = get_product(db, product_id)

    can_manage = can_view_engineer_price(db, current_user)
    is_management = has_management_role(db, current_user)

    # Inactive products are only visible to management accounts.
    if product is None or (
        not product.is_active and not is_management
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return serialize_product(product, can_manage)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product_endpoint(
    payload: ProductCreate,
    current_user: User = Depends(require_permission(PRODUCT_CREATE)),
    db: Session = Depends(get_db),
):
    try:
        product = create_product(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return serialize_product(product, True)


@router.patch("/{product_id}", response_model=ProductResponse)
def update_product_endpoint(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(require_permission(PRODUCT_UPDATE)),
    db: Session = Depends(get_db),
):
    try:
        product = update_product(db, product_id, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return serialize_product(product, True)


@router.delete("/{product_id}", response_model=ProductResponse)
def delete_product_endpoint(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_DELETE)),
    db: Session = Depends(get_db),
):
    product = deactivate_product(db, product_id)

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return serialize_product(product, True)
