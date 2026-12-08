import hashlib
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes.analytics import router as analytics_router
from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.cart import router as cart_router
from app.api.routes.contact import router as contact_router
from app.api.routes.customers import router as customers_router
from app.api.routes.dashboards import router as dashboards_router
from app.api.routes.delivery import router as delivery_router
from app.api.routes.engineer_applications import router as engineer_applications_router
from app.api.routes.enquiries import router as enquiries_router
from app.api.routes.finance import router as finance_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.orders import router as orders_router
from app.api.routes.payments import router as payments_router
from app.api.routes.products import router as products_router
from app.api.routes.repairs import router as repairs_router
from app.api.routes.reports import router as reports_router
from app.api.routes.staff import router as staff_router
from app.api.routes.super_admin import router as super_admin_router
from app.api.routes.super_admin import user_admin_router as super_admin_users_router
from app.api.routes.system_settings import router as system_settings_router
from app.api.routes.users import router as users_router
from app.core.config import settings
from app.database.session import SessionLocal
from app.services.public_file_storage import PUBLIC_UPLOAD_ROOT

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = None
    if settings.AUTH_RATE_LIMIT_ENABLED and settings.REDIS_URL is not None:
        redis_client = Redis.from_url(
            settings.REDIS_URL.get_secret_value(),
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            health_check_interval=30,
        )
        try:
            await redis_client.ping()
        except Exception:
            await redis_client.aclose()
            logger.exception("Required Redis rate-limit service is unavailable.")
            raise
        app.state.redis = redis_client

    yield

    if app.state.redis is not None:
        await app.state.redis.aclose()


docs_enabled = settings.ENABLE_API_DOCS and settings.APP_ENV in {"development", "test"}

app = FastAPI(
    title=settings.APP_NAME,
    description="Backend API for the TEM-TECH Communication online store.",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
)

if settings.TRUSTED_HOSTS:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.TRUSTED_HOSTS,
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)

app.mount(
    "/media",
    StaticFiles(directory=str(PUBLIC_UPLOAD_ROOT), check_dir=False),
    name="public-media",
)


AUTH_RATE_LIMITS = {
    "/api/v1/auth/login": {
        "ip": (settings.AUTH_LOGIN_IP_LIMIT_PER_MINUTE, 60),
        "account": (settings.AUTH_LOGIN_ACCOUNT_LIMIT, settings.AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS),
    },
    "/api/v1/auth/refresh": {
        "ip": (120, 60),
    },
    "/api/v1/auth/register": {
        "ip": (20, 3600),
        "account": (2, 3600),
    },
    "/api/v1/auth/verify-email/request": {
        "ip": (30, 900),
        "account": (3, 900),
    },
    "/api/v1/auth/verify-email/confirm": {
        "ip": (60, 900),
        "account": (10, 900),
    },
    "/api/v1/auth/password-reset/request": {
        "ip": (20, 3600),
        "account": (2, 3600),
    },
    "/api/v1/auth/password-reset/confirm": {
        "ip": (60, 900),
    },
    "/api/v1/auth/mfa/setup": {
        "ip": (10, 900),
        "account": (5, 900),
    },
    "/api/v1/auth/mfa/confirm": {
        "ip": (10, 900),
        "account": (5, 900),
    },
    "/api/v1/staff/activate": {
        "ip": (30, 900),
    },
}


@app.middleware("http")
async def shared_auth_rate_limit(request, call_next):
    rules = AUTH_RATE_LIMITS.get(request.url.path)
    if request.url.path.startswith("/api/v1/payments/orders/") and request.url.path.endswith("/paystack/initialize"):
        rules = {"ip": (settings.AUTH_PAYMENT_INIT_LIMIT_PER_MINUTE, 60)}
    if (
        not settings.AUTH_RATE_LIMIT_ENABLED
        or rules is None
        or request.method != "POST"
    ):
        return await call_next(request)

    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is None:
        if settings.AUTH_RATE_LIMIT_FAIL_CLOSED:
            return JSONResponse(
                status_code=503,
                content={"detail": "Authentication protection is temporarily unavailable."},
            )
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    account_hash = None

    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > 16384:
        return JSONResponse(
            status_code=413,
            content={"detail": "Authentication request is too large."},
        )

    if "account" in rules:
        try:
            raw_body = await request.body()

            async def replay_body():
                nonlocal raw_body
                body = raw_body
                raw_body = b""
                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }

            request._receive = replay_body
            payload = json.loads(await request.body())
            email = str(payload.get("email", "")).strip().lower()
            if email:
                account_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()
        except (ValueError, TypeError, AttributeError):
            account_hash = None
        if account_hash is None:
            authorization = request.headers.get("authorization", "")
            if authorization.lower().startswith("bearer "):
                try:
                    from app.services.token_service import decode_access_token
                    token_payload = decode_access_token(authorization.split(" ", 1)[1].strip())
                    account_hash = hashlib.sha256(f"user:{token_payload.get('sub', '')}".encode()).hexdigest()
                except Exception:  # noqa: BLE001 - invalid tokens must not break rate limiting
                    account_hash = None

    now_bucket = int(time.time())

    for dimension, (limit, window_seconds) in rules.items():
        if dimension == "account" and account_hash is None:
            continue

        identity = client_ip if dimension == "ip" else account_hash
        bucket = now_bucket // window_seconds
        key = f"temtech:auth-rate:{request.url.path}:{dimension}:{identity}:{bucket}"

        try:
            count = await redis_client.incr(key)
            if count == 1:
                await redis_client.expire(key, window_seconds + 2)
        except Exception:
            logger.exception("Authentication rate-limit storage failed.")
            if settings.AUTH_RATE_LIMIT_FAIL_CLOSED:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Authentication protection is temporarily unavailable."},
                )
            return await call_next(request)

        if count > limit:
            retry_after = await redis_client.ttl(key)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many authentication requests. Please try again later."},
                headers={"Retry-After": str(max(1, retry_after))},
            )

    return await call_next(request)


@app.middleware("http")
async def request_id_and_security_headers(request, call_next):
    supplied = request.headers.get("x-request-id", "")
    request_id = supplied if 8 <= len(supplied) <= 100 and all(c.isalnum() or c in "-_." for c in supplied) else uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.APP_ENV in {"staging", "production"}:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


for router in (
    auth_router,
    users_router,
    engineer_applications_router,
    staff_router,
    products_router,
    inventory_router,
    orders_router,
    delivery_router,
    customers_router,
    reports_router,
    enquiries_router,
    super_admin_router,
    super_admin_users_router,
    audit_router,
    system_settings_router,
    payments_router,
    analytics_router,
    repairs_router,
    notifications_router,
    finance_router,
    contact_router,
    dashboards_router,
    cart_router,
):
    app.include_router(router, prefix="/api/v1")


@app.get("/", tags=["Health"])
def root():
    return {
        "message": "TEM-TECH Communication API is running.",
        "status": "ok",
    }


@app.get("/health/live", tags=["Health"])
def liveness_check():
    # Liveness deliberately does not depend on PostgreSQL.
    return {"status": "alive", "service": "tem-tech-backend"}


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    # Readiness only succeeds when the application can reach its database.
    from fastapi import HTTPException, status

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        if settings.AUTH_RATE_LIMIT_ENABLED:
            redis_client = getattr(app.state, "redis", None)
            if redis_client is None:
                raise RuntimeError("Redis rate limiter is not initialized.")
            await redis_client.ping()
    except Exception as exc:
        logger.warning("Readiness check failed: database unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service is not ready.",
        ) from exc

    return {"status": "ready", "service": "tem-tech-backend"}


@app.get("/health", tags=["Health"])
async def health_check():
    return await readiness_check()
