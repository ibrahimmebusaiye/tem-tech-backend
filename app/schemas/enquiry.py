from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EnquiryCreate(BaseModel):
    subject: str = Field(
        min_length=3,
        max_length=200,
    )
    category: str = Field(
        min_length=2,
        max_length=80,
    )
    message: str = Field(
        min_length=1,
        max_length=5000,
    )


class EnquiryMessageCreate(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=5000,
    )


class EnquiryStatusUpdate(BaseModel):
    status: str = Field(
        min_length=1,
        max_length=40,
    )


class EnquiryAssignmentUpdate(BaseModel):
    assigned_to_id: int | None = Field(
        default=None,
        gt=0,
    )


class EnquiryMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    enquiry_id: int
    sender_id: int
    sender_type: str
    message: str
    created_at: datetime


class EnquiryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    assigned_to_id: int | None
    subject: str
    category: str
    status: str
    created_at: datetime
    updated_at: datetime


class EnquiryDetailResponse(EnquiryResponse):
    messages: list[EnquiryMessageResponse]


class EnquiryListResponse(BaseModel):
    items: list[EnquiryResponse]
    total: int
