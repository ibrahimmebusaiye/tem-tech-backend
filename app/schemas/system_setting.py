from pydantic import BaseModel, ConfigDict, Field


class InventoryReservationSettingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minutes: int = Field(ge=1, le=1440)


class InventoryReservationSettingResponse(BaseModel):
    minutes: int
