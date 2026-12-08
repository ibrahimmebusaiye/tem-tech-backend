from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RepairRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    device_type: str = Field(min_length=2, max_length=100)
    device_model: str = Field(min_length=2, max_length=150)
    issue_description: str = Field(min_length=10, max_length=5000)

class RepairRequestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern=r"^(reviewing|awaiting_device|in_repair|ready_for_collection|completed|cancelled)$")
    assigned_to_id: int | None = Field(default=None, gt=0)
    internal_notes: str | None = Field(default=None, max_length=5000)
    resolution_notes: str | None = Field(default=None, max_length=5000)

class RepairRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    reference: str
    user_id: int | None
    full_name: str
    email: str
    phone: str
    device_type: str
    device_model: str
    issue_description: str
    status: str
    assigned_to_id: int | None
    resolution_notes: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None

class RepairRequestManagementResponse(RepairRequestResponse):
    internal_notes: str | None = None
