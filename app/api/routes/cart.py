from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import ORDER_CREATE
from app.database.session import get_db
from app.models.user import User
from app.schemas.cart import CartItemAdd, CartItemUpdate, CartResponse
from app.services.cart_service import (
    add_cart_item,
    clear_cart,
    get_cart,
    remove_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/cart", tags=["Shopping Cart"])

@router.get("", response_model=CartResponse)
def read_cart(current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    return get_cart(db, current_user.id)

@router.post("/items", response_model=CartResponse, status_code=status.HTTP_200_OK)
def add_item(payload: CartItemAdd, current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    try:
        return add_cart_item(db, current_user.id, payload.product_id, payload.quantity)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.patch("/items/{product_id}", response_model=CartResponse)
def update_item(product_id: int, payload: CartItemUpdate, current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    try:
        return update_cart_item(db, current_user.id, product_id, payload.quantity)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

@router.delete("/items/{product_id}", response_model=CartResponse)
def delete_item(product_id: int, current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    return remove_cart_item(db, current_user.id, product_id)

@router.delete("", response_model=CartResponse)
def delete_cart(current_user: User = Depends(require_permission(ORDER_CREATE)), db: Session = Depends(get_db)):
    return clear_cart(db, current_user.id)
