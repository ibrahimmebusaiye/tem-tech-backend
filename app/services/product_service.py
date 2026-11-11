
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.schemas.product import ProductCreate, ProductUpdate


def list_products(
    db: Session,
    include_inactive: bool = False,
) -> list[Product]:
    statement = select(Product).order_by(
        Product.created_at.desc(),
        Product.id.desc(),
    )

    if not include_inactive:
        statement = statement.where(Product.is_active.is_(True))

    return list(db.scalars(statement).all())


def get_product(db: Session, product_id: int) -> Product | None:
    return db.get(Product, product_id)


def create_product(db: Session, data: ProductCreate) -> Product:
    sku = data.sku.strip()

    existing = db.scalar(
        select(Product.id).where(Product.sku == sku)
    )

    if existing is not None:
        raise ValueError("A product with this SKU already exists.")

    product = Product(
        sku=sku,
        name=data.name.strip(),
        description=data.description,
        category=data.category.strip(),
        price=data.price,
        engineer_price=data.engineer_price,
        image_url=data.image_url,
    )

    try:
        db.add(product)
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
) -> Product | None:
    product = db.get(Product, product_id)

    if product is None:
        return None

    changes = data.model_dump(exclude_unset=True)

    if "sku" in changes and changes["sku"] is not None:
        sku = changes["sku"].strip()

        duplicate = db.scalar(
            select(Product.id).where(
                Product.sku == sku,
                Product.id != product_id,
            )
        )

        if duplicate is not None:
            raise ValueError("A product with this SKU already exists.")

        changes["sku"] = sku

    for field in ("name", "category"):
        if field in changes and changes[field] is not None:
            changes[field] = changes[field].strip()

    for field, value in changes.items():
        setattr(product, field, value)

    try:
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise


def deactivate_product(db: Session, product_id: int) -> Product | None:
    product = db.get(Product, product_id)

    if product is None:
        return None

    product.is_active = False

    try:
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise
