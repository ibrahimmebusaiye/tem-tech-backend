from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.services.dashboard_service import (
    get_admin_dashboard,
    get_customer_dashboard,
    get_engineer_dashboard,
    get_manager_dashboard,
    get_staff_dashboard,
    require_exact_dashboard_role,
    user_roles,
)
from app.services.super_admin_service import get_super_admin_overview

router = APIRouter(prefix="/dashboards", tags=["Role Dashboards"])

@router.get("/me")
def get_my_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    roles = user_roles(db, current_user.id)
    try:
        if "super_admin" in roles:
            require_exact_dashboard_role(db, current_user, "super_admin")
            return {"dashboard": "super_admin", "data": get_super_admin_overview(db)}
        if "admin" in roles:
            return {"dashboard": "admin", "data": get_admin_dashboard(db, current_user)}
        if "manager" in roles:
            return {"dashboard": "manager", "data": get_manager_dashboard(db, current_user)}
        if "staff" in roles:
            return {"dashboard": "staff", "data": get_staff_dashboard(db, current_user)}
        if "engineer" in roles:
            return {"dashboard": "engineer", "data": get_engineer_dashboard(db, current_user)}
        if "customer" in roles:
            return {"dashboard": "customer", "data": get_customer_dashboard(db, current_user)}
        raise PermissionError("No dashboard is assigned to this account.")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.get("/customer")
def customer_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return get_customer_dashboard(db, current_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.get("/engineer")
def engineer_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return get_engineer_dashboard(db, current_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.get("/staff")
def staff_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return get_staff_dashboard(db, current_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.get("/manager")
def manager_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return get_manager_dashboard(db, current_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

@router.get("/admin")
def admin_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return get_admin_dashboard(db, current_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
