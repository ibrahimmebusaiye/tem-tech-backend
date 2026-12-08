from datetime import datetime

from pydantic import BaseModel, ConfigDict


class UserSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    session_id: str
    created_at: datetime
    expires_at: datetime
    refresh_expires_at: datetime | None
    last_seen_at: datetime | None
