from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.inventory_batch import InventoryBatch
from app.models.product import Product
from app.schemas.product import ProductCreate, ProductUpdate
from app.services.audit_service import record_audit_event


def list_products(
    db: Session,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[Product]:
    statement = select(Product).order_by(
        Product.created_at.desc(), Product.id.desc()
    )
    if not include_inactive:
        statement = statement.where(Product.is_active.is_(True))
    statement = statement.limit(limit).offset(offset)
    return list(db.scalars(statement).all())


def list_public_products(
    db: Session,
    *,
    limit: int = 24,
    offset: int = 0,
    search: str | None = None,
    category: str | None = None,
) -> list[Product]:
    statement = select(Product).where(Product.is_active.is_(True))

    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(Product.name.ilike(term), Product.sku.ilike(term),
                Product.description.ilike(term))
        )

    if category:
        statement = statement.where(Product.category.ilike(category.strip()))

    statement = statement.order_by(
        Product.created_at.desc(), Product.id.desc()
    ).limit(limit).offset(offset)

    return list(db.scalars(statement).all())


def get_product(db: Session, product_id: int) -> Product | None:
    return db.get(Product, product_id)


def create_product(db: Session, data: ProductCreate, actor_user_id: int | None = None) -> Product:
    sku = data.sku.strip()
    existing = db.scalar(select(Product.id).where(Product.sku == sku))
    if existing is not None:
        raise ValueError("A product with this SKU already exists.")

    product = Product(
        sku=sku,
        name=data.name.strip(),
        description=data.description,
        category=data.category.strip(),
        price=data.price,
        engineer_price=data.engineer_price,
        low_stock_threshold=data.low_stock_threshold,
        image_url=data.image_url,
    )

    try:
        db.add(product)
        db.flush()

        if data.initial_stock_quantity > 0:
            batch = InventoryBatch(
                product_id=product.id,
                quantity_received=data.initial_stock_quantity,
                quantity_remaining=data.initial_stock_quantity,
                unit_cost=data.initial_stock_unit_cost,
                supplier=data.initial_stock_supplier,
                reference=data.initial_stock_reference,
            )
            db.add(batch)
            db.flush()
            from app.models.inventory_movement import InventoryMovement
            db.add(InventoryMovement(
                product_id=product.id, inventory_batch_id=batch.id,
                actor_user_id=actor_user_id, movement_type="receipt",
                quantity_delta=data.initial_stock_quantity,
                unit_cost=data.initial_stock_unit_cost,
                reference=data.initial_stock_reference,
                note="Initial stock at product creation",
            ))

        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="product.created",
                entity_type="product",
                entity_id=product.id,
                details={
                    "sku": product.sku,
                    "initial_stock_quantity": data.initial_stock_quantity,
                    "initial_stock_unit_cost": (
                        str(data.initial_stock_unit_cost)
                        if data.initial_stock_unit_cost is not None else None
                    ),
                },
            )

        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise


def update_product(
    db: Session,
    product_id: int,
    data: ProductUpdate,
    actor_user_id: int | None = None,
) -> Product | None:
    product = db.get(Product, product_id)
    if product is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    if "sku" in changes and changes["sku"] is not None:
        sku = changes["sku"].strip()
        duplicate = db.scalar(
            select(Product.id).where(
                Product.sku == sku, Product.id != product_id
            )
        )
        if duplicate is not None:
            raise ValueError("A product with this SKU already exists.")
        changes["sku"] = sku

    for field in ("name", "category"):
        if field in changes and changes[field] is not None:
            changes[field] = changes[field].strip()

    effective_price = changes.get("price", product.price)
    effective_engineer_price = changes.get("engineer_price", product.engineer_price)
    if effective_engineer_price is not None and effective_engineer_price >= effective_price:
        raise ValueError("Engineer price must be lower than the standard customer price.")

    for field, value in changes.items():
        setattr(product, field, value)

    try:
        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="product.updated",
                entity_type="product",
                entity_id=product.id,
                details={"changed_fields": sorted(changes.keys())},
            )
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise


def deactivate_product(
    db: Session,
    product_id: int,
    actor_user_id: int | None = None,
) -> Product | None:
    product = db.get(Product, product_id)
    if product is None:
        return None

    product.is_active = False
    try:
        if actor_user_id is not None:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="product.deactivated",
                entity_type="product",
                entity_id=product.id,
                details={"sku": product.sku},
            )
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise
