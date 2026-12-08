from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DeliveryTrackingEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(in_transit|arrived_at_pickup_point|failed|returned)$")
    message: str = Field(min_length=5, max_length=1000)
    location_label: str | None = Field(default=None, max_length=255)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=10, decimal_places=7)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=10, decimal_places=7)
    is_customer_visible: bool = True

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be supplied together.")
        return self

class DeliveryTrackingEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: str
    message: str | None
    location_label: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    created_at: datetime

class DeliveryTrackingResponse(BaseModel):
    order_number: str
    order_status: str
    delivery_status: str
    tracking_reference: str | None
    delivery_method: str
    dispatched_at: datetime | None
    delivered_at: datetime | None
    events: list[DeliveryTrackingEventResponse]
