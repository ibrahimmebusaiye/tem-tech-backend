
from fastapi import APIRouter, Depends

from app.api.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.auth import CustomerResponse


router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "/me",
    response_model=CustomerResponse,
)
def get_my_profile(
    current_user: User = Depends(get_current_user),
):
    """
    Return the profile of the authenticated customer.
    """
    return current_user
