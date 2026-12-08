"""Safe defaults for local test collection; never used by application runtime."""
import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-32-bytes-minimum-length")
os.environ.setdefault("AUTH_RATE_LIMIT_ENABLED", "false")
