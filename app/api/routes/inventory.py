from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import INVENTORY_MANAGE, PRODUCT_VIEW
from app.database.session import get_db
from app.models.user import User
from app.schemas.inventory import (
    InventoryBatchResponse,
    InventoryDeduction,
    InventoryDeductionResponse,
    InventoryReceive,
    InventorySummaryResponse,
)
from app.services.inventory_service import (
    deduct_inventory_fifo,
    get_inventory_summary,
    list_inventory_batches,
    receive_inventory,
)

router = APIRouter(prefix="/products", tags=["Inventory"])


@router.post(
    "/{product_id}/inventory/batches",
    response_model=InventoryBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def receive_inventory_endpoint(
    product_id: int,
    payload: InventoryReceive,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
):
    try:
        batch = receive_inventory(db, product_id, payload)
    except Exception:
        raise

    if batch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return batch


@router.get(
    "/{product_id}/inventory/batches",
    response_model=list[InventoryBatchResponse],
)
def get_inventory_batches_endpoint(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    from app.services.product_service import get_product

    product = get_product(db, product_id)

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return list_inventory_batches(db, product_id)


@router.get(
    "/{product_id}/inventory/summary",
    response_model=InventorySummaryResponse,
)
def get_inventory_summary_endpoint(
    product_id: int,
    current_user: User = Depends(require_permission(PRODUCT_VIEW)),
    db: Session = Depends(get_db),
):
    summary = get_inventory_summary(db, product_id)

    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return summary


@router.post(
    "/{product_id}/inventory/deduct",
    response_model=InventoryDeductionResponse,
)
def deduct_inventory_endpoint(
    product_id: int,
    payload: InventoryDeduction,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
):
    try:
        result = deduct_inventory_fifo(
    		db,
    		product_id,
    		payload.quantity,
    		payload.sale_type,
	)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return result