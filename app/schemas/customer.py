
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CustomerManagementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    email: EmailStr
    phone: str | None
    is_active: bool
    is_email_verified: bool
    created_at: datetime
    updated_at: datetime


class CustomerManagementUpdate(BaseModel):
    first_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    last_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    phone: str | None = Field(
        default=None,
        max_length=30,
    )
    is_active: bool | None = None


class CustomerStatisticsResponse(BaseModel):
    total_customers: int
    active_customers: int
    inactive_customers: int
    verified_customers: int
    unverified_customers: int
