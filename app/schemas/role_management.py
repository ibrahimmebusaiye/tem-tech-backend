from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.roles import ALL_ROLES


class UserRoleAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: list[str] = Field(min_length=1, max_length=2)

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str]) -> list[str]:
        normalized = sorted({role.strip().lower() for role in value})
        if len(normalized) != len(value):
            raise ValueError("Duplicate roles are not allowed.")
        if not set(normalized).issubset(set(ALL_ROLES)):
            raise ValueError("One or more requested roles are invalid.")
        privileged = {"staff", "manager", "admin", "super_admin"}
        if set(normalized) & privileged and len(normalized) != 1:
            raise ValueError("Privileged staff roles must be assigned individually.")
        if "engineer" in normalized and not set(normalized).issubset({"customer", "engineer"}):
            raise ValueError("Engineer accounts cannot simultaneously hold staff privileges.")
        if "customer" in normalized and not set(normalized).issubset({"customer", "engineer"}):
            raise ValueError("Customer role cannot be combined with staff privileges.")
        return normalized

class UserRoleAssignmentResponse(BaseModel):
    user_id: int
    roles: list[str]
    updated: bool
