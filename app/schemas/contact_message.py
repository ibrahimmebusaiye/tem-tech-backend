from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ContactMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str | None = Field(default=None, min_length=7, max_length=30)
    subject: str = Field(min_length=3, max_length=180)
    message: str = Field(min_length=10, max_length=5000)

class ContactMessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(open|in_progress|resolved|closed)$")
    assigned_to_id: int | None = Field(default=None, gt=0)
    internal_notes: str | None = Field(default=None, max_length=5000)

class ContactMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reference: str
    name: str
    email: str
    phone: str | None
    subject: str
    message: str
    status: str
    assigned_to_id: int | None
    internal_notes: str | None
    created_at: datetime
    updated_at: datetime
