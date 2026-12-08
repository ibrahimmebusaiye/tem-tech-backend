from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import INVENTORY_COST_VIEW, INVENTORY_MANAGE
from app.database.session import get_db
from app.models.user import User
from app.schemas.inventory import (
    InventoryAdjustment,
    InventoryAdjustmentResponse,
    InventoryBatchResponse,
    InventoryMovementResponse,
    InventoryReceive,
    InventorySummaryResponse,
)
from app.services.inventory_service import (
    adjust_inventory_fifo,
    get_inventory_summary,
    list_inventory_batches,
    list_inventory_movements,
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
    batch = receive_inventory(
        db,
        product_id,
        payload,
        actor_user_id=current_user.id,
    )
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
    offset: int = 0,
    limit: int = 50,
    current_user: User = Depends(require_permission(INVENTORY_COST_VIEW)),
    db: Session = Depends(get_db),
):
    from app.services.product_service import get_product

    if get_product(db, product_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )
    if offset < 0 or limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="Invalid pagination values.")
    return list_inventory_batches(db, product_id, offset, limit)


@router.get(
    "/{product_id}/inventory/summary",
    response_model=InventorySummaryResponse,
)
def get_inventory_summary_endpoint(
    product_id: int,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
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
    response_model=InventoryAdjustmentResponse,
)
def adjust_inventory_endpoint(
    product_id: int,
    payload: InventoryAdjustment,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
):
    """Write off stock with a reason; actual sales must use the order/payment workflow."""
    try:
        result = adjust_inventory_fifo(
            db, product_id, payload.quantity, payload.reason,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return result


@router.get(
    "/{product_id}/inventory/movements",
    response_model=list[InventoryMovementResponse],
)
def get_inventory_movements_endpoint(
    product_id: int,
    offset: int = 0,
    limit: int = 50,
    current_user: User = Depends(require_permission(INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
):
    if offset < 0 or limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="Invalid pagination values.")
    from app.services.product_service import get_product
    if get_product(db, product_id) is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return list_inventory_movements(db, product_id, offset, limit)
