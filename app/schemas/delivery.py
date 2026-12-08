from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DeliveryMethod = Literal["home_delivery", "park_to_park"]

PricingMethod = Literal[
    "distance_based",
    "fixed_rate",
    "manual_quote",
]


# ============================================================
# DISPATCH LOCATIONS
# ============================================================

class DispatchLocationCreate(BaseModel):
    code: str = Field(min_length=3, max_length=50)
    name: str = Field(min_length=2, max_length=150)
    address_line: str = Field(min_length=5, max_length=255)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: str = Field(default="Nigeria", max_length=100)

    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    is_default: bool = False

    @model_validator(mode="after")
    def validate_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError(
                "Latitude and longitude must be provided together."
            )
        return self


class DispatchLocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    address_line: str
    city: str
    state: str
    country: str
    latitude: Decimal | None
    longitude: Decimal | None
    is_default: bool
    is_active: bool


# ============================================================
# DELIVERY ZONES
# ============================================================

class DeliveryZoneCreate(BaseModel):
    code: str = Field(min_length=3, max_length=60)
    name: str = Field(min_length=2, max_length=150)

    delivery_method: DeliveryMethod
    default_pricing_method: PricingMethod = "distance_based"
    fixed_fee: Decimal | None = Field(default=None, ge=0)
    base_fee: Decimal | None = Field(default=None, ge=0)
    per_km_fee: Decimal | None = Field(default=None, ge=0)
    minimum_fee: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="NGN", min_length=3, max_length=3)

    country: str = Field(default="Nigeria", max_length=100)
    state: str = Field(min_length=2, max_length=100)
    lga: str | None = Field(default=None, max_length=100)
    city: str = Field(min_length=2, max_length=100)
    area: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=2000)


class DeliveryZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    delivery_method: DeliveryMethod | None = None
    default_pricing_method: PricingMethod | None = None

    country: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, min_length=2, max_length=100)
    lga: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    area: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=2000)

    is_active: bool | None = None

    fixed_fee: Decimal | None = Field(default=None, ge=0)
    base_fee: Decimal | None = Field(default=None, ge=0)
    per_km_fee: Decimal | None = Field(default=None, ge=0)
    minimum_fee: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class DeliveryZoneResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    delivery_method: str
    default_pricing_method: str
    country: str
    state: str
    lga: str | None
    city: str
    area: str | None
    notes: str | None
    is_active: bool
    fixed_fee: Decimal | None
    base_fee: Decimal | None
    per_km_fee: Decimal | None
    minimum_fee: Decimal | None
    currency: str

# ============================================================
# PICKUP POINTS
# ============================================================

class PickupPointCreate(BaseModel):
    code: str = Field(min_length=3, max_length=60)
    delivery_zone_id: int = Field(gt=0)

    name: str = Field(min_length=2, max_length=180)
    operator_name: str | None = Field(default=None, max_length=180)

    address_line: str = Field(min_length=5, max_length=255)
    area: str | None = Field(default=None, max_length=150)
    city: str = Field(min_length=2, max_length=100)
    lga: str | None = Field(default=None, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: str = Field(default="Nigeria", max_length=100)

    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    google_place_id: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def validate_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError(
                "Latitude and longitude must be provided together."
            )
        return self


class PickupPointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    operator_name: str | None = Field(default=None, max_length=180)

    address_line: str | None = Field(default=None, max_length=255)
    area: str | None = Field(default=None, max_length=150)
    city: str | None = Field(default=None, max_length=100)
    lga: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)

    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    google_place_id: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30)
    is_active: bool | None = None


class PickupPointApproval(BaseModel):
    approved: bool


class PickupPointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    delivery_zone_id: int
    name: str
    operator_name: str | None
    address_line: str
    area: str | None
    city: str
    lga: str | None
    state: str
    country: str
    latitude: Decimal | None
    longitude: Decimal | None
    google_place_id: str | None
    contact_phone: str | None
    is_approved: bool
    is_active: bool


class DeliveryAvailabilityRequest(BaseModel):
    """Customer-entered destination used to resolve configured coverage."""

    country: str = Field(default="Nigeria", min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    lga: str = Field(min_length=2, max_length=100)
    city: str = Field(min_length=2, max_length=100)
    area: str | None = Field(default=None, max_length=150)


class DeliveryAvailabilityResponse(BaseModel):
    available: bool = True
    zone: DeliveryZoneResponse
    pickup_points: list[PickupPointResponse] = Field(default_factory=list)



# ============================================================
# DELIVERY QUOTATIONS
# ============================================================


class DeliveryQuoteCreate(BaseModel):
    # Optional for compatibility only. The backend always determines
    # the actual delivery method from the matched delivery zone.
    delivery_method: DeliveryMethod | None = None

    recipient_name: str = Field(min_length=2, max_length=180)
    recipient_phone: str = Field(min_length=7, max_length=30)

    # Required by the backend only for home delivery.
    address_line: str | None = Field(
        default=None,
        max_length=255,
    )

    area: str | None = Field(default=None, max_length=150)

    # City and LGA are separate location values.
    city: str = Field(min_length=2, max_length=100)
    lga: str = Field(min_length=2, max_length=100)

    state: str = Field(min_length=2, max_length=100)
    country: str = Field(default="Nigeria", max_length=100)

    delivery_instructions: str | None = Field(
        default=None,
        max_length=2000,
    )

    destination_latitude: Decimal | None = Field(
        default=None,
        ge=-90,
        le=90,
    )

    destination_longitude: Decimal | None = Field(
        default=None,
        ge=-180,
        le=180,
    )

    pickup_point_id: int | None = Field(
        default=None,
        gt=0,
    )

    @model_validator(mode="after")
    def validate_destination_coordinates(self):
        if (
            self.destination_latitude is None
        ) != (
            self.destination_longitude is None
        ):
            raise ValueError(
                "Destination latitude and longitude must be provided together."
            )

        return self



class ManualDeliveryQuoteSet(BaseModel):
    delivery_fee: Decimal = Field(ge=0)
    expires_in_minutes: int = Field(default=30, ge=5, le=1440)
    internal_note: str | None = Field(default=None, max_length=2000)


class DeliveryQuoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quote_number: str
    customer_id: int

    dispatch_location_id: int
    dispatch_location_name: str
    dispatch_address_line: str
    dispatch_city: str
    dispatch_state: str

    delivery_zone_id: int | None
    pickup_point_id: int | None
    pickup_point_name: str | None
    pickup_point_address: str | None
    pickup_point_city: str | None
    pickup_point_state: str | None

    delivery_method: str
    pricing_method: str
    status: str

    recipient_name: str
    recipient_phone: str
    address_line: str
    area: str | None
    city: str
    lga: str | None
    state: str
    country: str
    delivery_instructions: str | None

    destination_latitude: Decimal | None
    destination_longitude: Decimal | None
    route_distance_km: Decimal | None

    delivery_fee: Decimal | None
    currency: str

    expires_at: datetime | None
    quoted_at: datetime | None
    reviewed_by_id: int | None
    reviewed_at: datetime | None
    internal_note: str | None

    created_at: datetime



class CustomerDeliveryQuoteResponse(DeliveryQuoteResponse):
    internal_note: str | None = Field(
        default=None,
        exclude=True,
    )
    reviewed_by_id: int | None = Field(
        default=None,
        exclude=True,
    )

# ============================================================
# DELIVERY CITIES
# ============================================================

class DeliveryCityCreate(BaseModel):
    country: str = Field(
        default="Nigeria",
        min_length=2,
        max_length=100,
    )
    state: str = Field(
        min_length=2,
        max_length=100,
    )
    lga: str = Field(
        min_length=2,
        max_length=100,
    )
    city: str = Field(
        min_length=2,
        max_length=100,
    )

    latitude: Decimal | None = Field(
        default=None,
        ge=-90,
        le=90,
    )
    longitude: Decimal | None = Field(
        default=None,
        ge=-180,
        le=180,
    )

    is_active: bool = True

    @model_validator(mode="after")
    def validate_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError(
                "Latitude and longitude must be provided together."
            )
        return self


class DeliveryCityUpdate(BaseModel):
    country: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    state: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    lga: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    city: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )

    latitude: Decimal | None = Field(
        default=None,
        ge=-90,
        le=90,
    )
    longitude: Decimal | None = Field(
        default=None,
        ge=-180,
        le=180,
    )

    is_active: bool | None = None


class DeliveryCityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    country: str
    state: str
    lga: str | None
    city: str
    latitude: Decimal | None
    longitude: Decimal | None
    is_active: bool
