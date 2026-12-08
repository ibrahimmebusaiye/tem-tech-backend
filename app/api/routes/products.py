
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    INVENTORY_MANAGE,
    PRODUCT_CREATE,
    PRODUCT_DELETE,
    PRODUCT_PRICE_MANAGE,
    PRODUCT_UPDATE,
    PRODUCT_VIEW,
)
from app.core.roles import (
    ADMIN,
    ENGINEER,
    MANAGER,
    STAFF,
    SUPER_ADMIN,
)
from app.database.session import get_db
from app.models.engineer_application import EngineerApplication
from app.models.role import Role, UserRole
from app.models.user import User
from app.schemas.product import (
    ProductCreate,
    ProductManagementResponse,
    ProductResponse,
    ProductUpdate,
    PublicProductResponse,
)
from app.services.audit_service import record_audit_event
from app.services.permission_service import user_has_permission
from app.services.product_service import (
    create_product,
    deactivate_product,
    get_product,
    list_products,
    list_public_products,
    update_product,
)
from app.services.public_file_storage import (
    PublicFileValidationError,
    delete_product_image,
    store_product_image_upload,
)

router = APIRouter(prefix="/products", tags=["Products"])



@router.get("/public", response_model=list[PublicProductResponse])
def get_public_products(
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
):
    """Public active catalogue; excludes engineer pricing and internal fields."""
    return list_public_products(
        db,
        limit=limit,
        offset=offset,
        search=search,
        category=category,
    )


@router.get("/public/{product_id}", response_model=PublicProductResponse)
def get_public_product_detail(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = get_product(db, product_id)
    if product is None or not product.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )
    return product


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


@router.get("/manage", response_model=list[ProductManagementResponse])
def get_products_for_management(
    include_inactive: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(PRODUCT_UPDATE)),
    db: Session = Depends(get_db),
):
    products = list_products(db, include_inactive=include_inactive, limit=limit, offset=offset)
    return [
        ProductManagementResponse.model_validate(product)
        for product in products
    ]


@router.get("", response_model=list[ProductResponse])
def get_products(
    include_inactive: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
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
        limit=limit,
        offset=offset,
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
    response_model=ProductManagementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product_endpoint(
    payload: ProductCreate,
    current_user: User = Depends(require_permission(PRODUCT_CREATE)),
    db: Session = Depends(get_db),
):
    if payload.engineer_price is not None and not user_has_permission(db, current_user.id, PRODUCT_PRICE_MANAGE):
        raise HTTPException(status_code=403, detail="You are not allowed to set engineer pricing.")
    if payload.initial_stock_quantity > 0 and not user_has_permission(db, current_user.id, INVENTORY_MANAGE):
        raise HTTPException(status_code=403, detail="Inventory permission is required to record initial stock.")
    if payload.low_stock_threshold != 5 and not user_has_permission(db, current_user.id, INVENTORY_MANAGE):
        raise HTTPException(status_code=403, detail="Inventory permission is required to change the low-stock threshold.")
    try:
        product = create_product(db, payload, actor_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return ProductManagementResponse.model_validate(product)


@router.patch("/{product_id}", response_model=ProductManagementResponse)
def update_product_endpoint(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(require_permission(PRODUCT_UPDATE)),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if {"price", "engineer_price"}.intersection(changes) and not user_has_permission(db, current_user.id, PRODUCT_PRICE_MANAGE):
        raise HTTPException(status_code=403, detail="Product pricing changes require price-management permission.")
    if "low_stock_threshold" in changes and not user_has_permission(db, current_user.id, INVENTORY_MANAGE):
        raise HTTPException(status_code=403, detail="Inventory permission is required to change the low-stock threshold.")
    if changes.get("is_active") is False and not user_has_permission(
    		db, current_user.id, PRODUCT_DELETE
	):
    	raise HTTPException(
        	status_code=403,
        	detail="Only authorized administrators can deactivate products.",
    	)
    try:
        product = update_product(db, product_id, payload, actor_user_id=current_user.id)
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

    return ProductManagementResponse.model_validate(product)


@router.post(
    "/{product_id}/image",
    response_model=ProductManagementResponse,
)
async def upload_product_image_endpoint(
    product_id: int,
    image: UploadFile = File(...),
    current_user: User = Depends(require_permission(PRODUCT_UPDATE)),
    db: Session = Depends(get_db),
):
    product = get_product(db, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    try:
        new_image_url = await store_product_image_upload(image)
    except PublicFileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    old_image_url = product.image_url
    product.image_url = new_image_url

    try:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            action="product.image_uploaded",
            entity_type="product",
            entity_id=product.id,
            details={"storage_path": new_image_url},
        )
        db.commit()
        db.refresh(product)
    except Exception:  # noqa: BLE001 - rollback and remove uploaded file on any failure
        db.rollback()
        delete_product_image(new_image_url)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the product image.",
        )

    if old_image_url and old_image_url != new_image_url:
        delete_product_image(old_image_url)

    return ProductManagementResponse.model_validate(product)


@router.delete("/{product_id}", response_model=ProductManagementResponse)
def delete_product_endpoint(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_DELETE)),
    db: Session = Depends(get_db),
):
    product = deactivate_product(db, product_id, actor_user_id=current_user.id)

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return ProductManagementResponse.model_validate(product)
