
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.users import router as users_router
from app.api.routes.engineer_applications import (
    router as engineer_applications_router,
)
from app.api.routes.staff import router as staff_router
from app.api.routes.products import router as products_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.orders import router as orders_router

from app.database.session import SessionLocal
from app.services.permission_service import seed_roles_and_permissions
from app.api.routes.delivery import router as delivery_router
from app.api.routes.customers import router as customers_router
from app.api.routes.reports import router as reports_router
from app.api.routes.enquiries import router as enquiries_router
from app.api.routes.super_admin import router as super_admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Seed roles and permissions after database migrations have been applied.
    db = SessionLocal()
    try:
        seed_roles_and_permissions(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    yield


app = FastAPI(
    title="TEM-TECH Communication API",
    description="Backend API for the TEM-TECH Communication online store.",
    version="0.1.0",
    lifespan=lifespan,
)


# Local development frontend origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    ],
    allow_headers=[
        "Content-Type",
        "Authorization",
    ],
)


# Register API routes.
app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(engineer_applications_router, prefix="/api/v1")
app.include_router(staff_router, prefix="/api/v1")
app.include_router(products_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(orders_router, prefix="/api/v1")
app.include_router(delivery_router, prefix="/api/v1")
app.include_router(customers_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(enquiries_router, prefix="/api/v1")
app.include_router(super_admin_router, prefix="/api/v1")

@app.get("/")
def root():
    return {
        "message": "TEM-TECH Communication API is running.",
        "status": "ok",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "tem-tech-backend",
    }
