from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class EngineerApplicationCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    business_name: str = Field(min_length=2, max_length=200)
    business_location: str = Field(min_length=2, max_length=255)
    repair_experience: str = Field(min_length=20, max_length=5000)


class EngineerApplicationResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    phone: str
    business_name: str
    business_location: str
    repair_experience: str
    status: str
    submitted_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EngineerApplicationEvidenceResponse(BaseModel):
    id: int
    evidence_type: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EngineerApplicationReviewCreate(BaseModel):
    notes: str | None = Field(default=None, max_length=5000)


class EngineerApplicationDecisionCreate(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    notes: str | None = Field(default=None, max_length=5000)


class EngineerApplicationReviewResponse(BaseModel):
    id: int
    application_id: int
    actor_id: int | None
    action: str
    notes: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EngineerApplicationReviewDetailResponse(EngineerApplicationResponse):
    user_id: int
    selfie_available: bool
    business_logo_available: bool
    evidence: list[EngineerApplicationEvidenceResponse]
    reviews: list[EngineerApplicationReviewResponse]


class EngineerApplicationDecisionResponse(BaseModel):
    id: int
    status: str
    decision_at: datetime | None
    decision_by: int | None

    model_config = ConfigDict(from_attributes=True)
class EngineerApplicationSuspendRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)
