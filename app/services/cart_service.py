from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.cart import Cart, CartItem
from app.models.engineer_application import EngineerApplication
from app.models.inventory_batch import InventoryBatch
from app.models.inventory_reservation import InventoryReservation
from app.models.product import Product
from app.models.role import Role, UserRole
from app.models.user import User
from app.services.inventory_reservation_service import get_available_stock


def _is_approved_engineer(db: Session, user_id: int) -> bool:
    return db.scalar(
        select(EngineerApplication.id)
        .join(UserRole, UserRole.user_id == EngineerApplication.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(EngineerApplication.user_id == user_id, EngineerApplication.status == "approved", Role.name == "engineer")
        .limit(1)
    ) is not None


def _get_or_create_cart(db: Session, user_id: int, lock: bool = False) -> Cart:
    # Locking the user row serializes first-cart creation for concurrent requests.
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None or not user.is_active:
        raise PermissionError("An active account is required to use the cart.")
    statement = select(Cart).where(Cart.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    cart = db.scalar(statement)
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.flush()
    return cart


def get_cart(db: Session, user_id: int) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        return {"cart_id": None, "item_count": 0, "subtotal": Decimal("0.00"), "items": []}
    rows = db.execute(
        select(CartItem, Product)
        .join(Product, Product.id == CartItem.product_id)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.created_at, CartItem.id)
    ).all()
    product_ids = [product.id for _, product in rows]
    if not product_ids:
        return {"cart_id": cart.id, "item_count": 0, "subtotal": Decimal("0.00"), "items": []}
    is_engineer = _is_approved_engineer(db, user_id)
    now = datetime.now(UTC)
    physical_rows = db.execute(
        select(InventoryBatch.product_id, func.coalesce(func.sum(InventoryBatch.quantity_remaining), 0))
        .where(InventoryBatch.product_id.in_(product_ids))
        .group_by(InventoryBatch.product_id)
    ).all()
    reserved_rows = db.execute(
        select(InventoryBatch.product_id, func.coalesce(func.sum(InventoryReservation.quantity), 0))
        .join(InventoryReservation, InventoryReservation.inventory_batch_id == InventoryBatch.id)
        .where(InventoryBatch.product_id.in_(product_ids), InventoryReservation.status == "active", InventoryReservation.expires_at > now)
        .group_by(InventoryBatch.product_id)
    ).all()
    physical = {int(product_id): int(quantity) for product_id, quantity in physical_rows}
    reserved = {int(product_id): int(quantity) for product_id, quantity in reserved_rows}
    response_items = []
    subtotal = Decimal("0.00")
    item_count = 0
    for item, product in rows:
        available = max(0, physical.get(product.id, 0) - reserved.get(product.id, 0)) if product.is_active else 0
        price = (product.engineer_price or product.price) if is_engineer else product.price
        available_flag = product.is_active and item.quantity <= available
        line_total = price * item.quantity if product.is_active else None
        if product.is_active:
            subtotal += line_total
        item_count += item.quantity
        response_items.append({
            "id": item.id, "product_id": product.id, "sku": product.sku,
            "product_name": product.name, "image_url": product.image_url,
            "quantity": item.quantity, "available_quantity": available,
            "is_available": available_flag, "unit_price": price if product.is_active else None,
            "line_total": line_total, "price_type": "engineer" if is_engineer else "customer",
            "updated_at": item.updated_at,
        })
    return {"cart_id": cart.id, "item_count": item_count, "subtotal": subtotal, "items": response_items}


def add_cart_item(db: Session, user_id: int, product_id: int, quantity: int) -> dict:
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    try:
        cart = _get_or_create_cart(db, user_id, lock=True)
        product = db.scalar(select(Product).where(Product.id == product_id, Product.is_active.is_(True)).with_for_update())
        if product is None:
            raise LookupError("Product not found or inactive.")
        available = get_available_stock(db, product_id)
        existing = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id).with_for_update())
        if existing is None:
            line_count = db.scalar(select(func.count(CartItem.id)).where(CartItem.cart_id == cart.id)) or 0
            if line_count >= 50:
                raise ValueError("A cart can contain no more than 50 different products.")
        next_quantity = (existing.quantity if existing else 0) + quantity
        if next_quantity > available:
            raise ValueError(f"Only {available} unit(s) are currently available.")
        if existing:
            existing.quantity = next_quantity
        else:
            db.add(CartItem(cart_id=cart.id, product_id=product_id, quantity=quantity))
        db.commit()
        return get_cart(db, user_id)
    except Exception:
        db.rollback()
        raise


def update_cart_item(db: Session, user_id: int, product_id: int, quantity: int) -> dict:
    try:
        cart = _get_or_create_cart(db, user_id, lock=True)
        product = db.scalar(select(Product).where(Product.id == product_id, Product.is_active.is_(True)).with_for_update())
        item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id).with_for_update())
        if item is None:
            raise LookupError("Cart item not found.")
        if product is None:
            raise LookupError("Product not found or inactive.")
        available = get_available_stock(db, product_id)
        if quantity > available:
            raise ValueError(f"Only {available} unit(s) are currently available.")
        item.quantity = quantity
        db.commit()
        return get_cart(db, user_id)
    except Exception:
        db.rollback()
        raise


def remove_cart_item(db: Session, user_id: int, product_id: int) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
    if cart is None:
        return get_cart(db, user_id)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id))
    db.commit()
    return get_cart(db, user_id)


def get_cart_checkout_items(db: Session, user_id: int) -> list[dict]:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        raise ValueError("Your cart is empty.")
    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.product_id)).all()
    if not items:
        raise ValueError("Your cart is empty.")
    return [{"product_id": item.product_id, "quantity": item.quantity} for item in items]


def clear_cart_items_in_transaction(db: Session, user_id: int, expected_items: list[dict]) -> None:
    cart = _get_or_create_cart(db, user_id, lock=True)
    items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.product_id).with_for_update()).all()
    current = [{"product_id": item.product_id, "quantity": item.quantity} for item in items]
    expected = sorted(expected_items, key=lambda item: item["product_id"])
    if current != expected:
        raise ValueError("Your cart changed during checkout. Refresh your cart and try again.")
    for item in items:
        db.delete(item)
    db.flush()


def clear_cart(db: Session, user_id: int) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id).with_for_update())
    if cart is not None:
        db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        db.commit()
    return get_cart(db, user_id)
