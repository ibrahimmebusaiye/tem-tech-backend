from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    PRODUCT_VIEW,
    PRODUCT_CREATE,
    PRODUCT_UPDATE,
    PRODUCT_DELETE,
)
from app.database.session import get_db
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


@router.get("", response_model=list[ProductResponse])
def get_products(
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    return list_products(db)


@router.get("/{product_id}", response_model=ProductResponse)
def get_product_detail(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    product = get_product(db, product_id)

    if product is None or not product.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return product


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
        return create_product(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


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

    return product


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

    return product