import re
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    category: str = Field(min_length=1, max_length=100)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    engineer_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    low_stock_threshold: int = Field(default=5, ge=0, le=1_000_000)
    image_url: str | None = Field(default=None, max_length=500)

    # Initial stock is written as an inventory batch, not as a mutable
    # quantity counter on the Product row.
    initial_stock_quantity: int = Field(default=0, ge=0, le=10_000_000)
    initial_stock_unit_cost: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    initial_stock_supplier: str | None = Field(default=None, max_length=200)
    initial_stock_reference: str | None = Field(default=None, max_length=100)

    @field_validator("sku", "name", "category")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if value.startswith("/media/products/"):
            if not re.fullmatch(r"/media/products/[A-Za-z0-9_-]+\.webp", value):
                raise ValueError("Invalid product media path.")
            return value
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("External image URLs must use HTTPS.")
        return value

    @model_validator(mode="after")
    def validate_initial_stock_cost(self):
        if self.engineer_price is not None and self.engineer_price >= self.price:
            raise ValueError("Engineer price must be lower than the standard customer price.")
        if self.initial_stock_quantity > 0 and self.initial_stock_unit_cost is None:
            raise ValueError(
                "Initial stock unit cost is required when initial stock is greater than zero."
            )
        if self.initial_stock_quantity == 0 and self.initial_stock_unit_cost is not None:
            raise ValueError(
                "Initial stock unit cost must be omitted when initial stock quantity is zero."
            )
        return self


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, min_length=1, max_length=100)
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    engineer_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    low_stock_threshold: int | None = Field(
        default=None, ge=0, le=1_000_000
    )
    image_url: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @field_validator("sku", "name", "category")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if value.startswith("/media/products/"):
            if not re.fullmatch(r"/media/products/[A-Za-z0-9_-]+\.webp", value):
                raise ValueError("Invalid product media path.")
            return value
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("External image URLs must use HTTPS.")
        return value


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    description: str | None
    category: str
    price: Decimal
    engineer_price: Decimal | None = None
    image_url: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductManagementResponse(ProductResponse):
    low_stock_threshold: int


class PublicProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    name: str
    description: str | None
    category: str
    price: Decimal
    image_url: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
