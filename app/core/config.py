from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "TEM-TECH Communication API"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    DB_HOST: str = "localhost"
    DB_PORT: int = Field(default=5432, ge=1, le=65535)
    DB_NAME: str = "temtech_db"
    DB_USER: str = "temtech_app"
    DB_PASSWORD: SecretStr

    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=100)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=120)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60, le=86400)
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=60)
    DB_STATEMENT_TIMEOUT_MS: int = Field(default=15000, ge=1000, le=120000)
    DB_SSLMODE: str = "prefer"

    JWT_SECRET_KEY: SecretStr
    MFA_ENCRYPTION_KEY: SecretStr | None = None
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "temtech-api"
    JWT_AUDIENCE: str = "temtech-client"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=20, ge=5, le=120)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=30)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=120)
    REFRESH_COOKIE_NAME: str = "temtech_refresh"
    REFRESH_COOKIE_SECURE: bool = False
    REFRESH_COOKIE_SAMESITE: str = "lax"
    REFRESH_COOKIE_DOMAIN: str | None = None

    RESEND_API_KEY: SecretStr | None = None
    REDIS_URL: SecretStr | None = None
    AUTH_RATE_LIMIT_ENABLED: bool = False
    AUTH_RATE_LIMIT_FAIL_CLOSED: bool = True
    AUTH_LOGIN_IP_LIMIT_PER_MINUTE: int = Field(default=300, ge=30, le=10000)
    AUTH_LOGIN_ACCOUNT_LIMIT: int = Field(default=10, ge=3, le=100)
    AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS: int = Field(default=900, ge=60, le=86400)
    AUTH_PAYMENT_INIT_LIMIT_PER_MINUTE: int = Field(default=60, ge=10, le=1000)
    EMAIL_FROM: str = "onboarding@resend.dev"
    SUPPORT_EMAIL: str | None = None

    PAYMENTS_ENABLED: bool = False
    PAYSTACK_SECRET_KEY: SecretStr | None = None
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    PAYSTACK_CALLBACK_URL: str | None = None
    PAYSTACK_REQUEST_TIMEOUT_SECONDS: int = Field(default=10, ge=2, le=60)
    PRIVATE_UPLOAD_ROOT: str | None = None

    FRONTEND_BASE_URL: str = "http://localhost:3000"
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    TRUSTED_HOSTS: list[str] = ["localhost", "127.0.0.1", "testserver"]
    ENABLE_API_DOCS: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
        env_ignore_empty=True,
    )

    @field_validator("APP_ENV")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"development", "test", "staging", "production"}:
            raise ValueError("APP_ENV must be development, test, staging, or production.")
        return value

    @field_validator("REFRESH_COOKIE_SAMESITE")
    @classmethod
    def validate_refresh_cookie_samesite(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"lax", "strict", "none"}:
            raise ValueError("REFRESH_COOKIE_SAMESITE must be lax, strict or none.")
        return value

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def restrict_jwt_algorithm(cls, value: str) -> str:
        if value != "HS256":
            raise ValueError("Only HS256 is currently supported.")
        return value

    @model_validator(mode="after")
    def validate_security_configuration(self):
        secret = self.JWT_SECRET_KEY.get_secret_value()
        if len(secret.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes.")
        if self.MFA_ENCRYPTION_KEY is not None and len(self.MFA_ENCRYPTION_KEY.get_secret_value()) < 32:
            raise ValueError("MFA_ENCRYPTION_KEY must contain at least 32 characters.")

        if self.REFRESH_COOKIE_SAMESITE == "none" and not self.REFRESH_COOKIE_SECURE:
            raise ValueError("SameSite=None refresh cookies require Secure.")

        if self.DB_SSLMODE not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}:
            raise ValueError("DB_SSLMODE is invalid.")
        if self.PAYMENTS_ENABLED and self.PAYSTACK_SECRET_KEY is None:
            raise ValueError("PAYMENTS_ENABLED requires PAYSTACK_SECRET_KEY.")
        paystack_url = urlparse(self.PAYSTACK_BASE_URL)
        if paystack_url.scheme != "https" or paystack_url.hostname != "api.paystack.co":
            raise ValueError("PAYSTACK_BASE_URL must be https://api.paystack.co.")

        if self.APP_ENV in {"staging", "production"}:
            if self.MFA_ENCRYPTION_KEY is None or len(self.MFA_ENCRYPTION_KEY.get_secret_value()) < 32:
                raise ValueError("MFA_ENCRYPTION_KEY must be configured with at least 32 characters in staging/production.")
            if self.DB_SSLMODE not in {"require", "verify-ca", "verify-full"}:
                raise ValueError("Staging/production requires PostgreSQL SSL mode require or stronger.")
            if self.PAYSTACK_CALLBACK_URL and not self.PAYSTACK_CALLBACK_URL.startswith("https://"):
                raise ValueError("Staging/production PAYSTACK_CALLBACK_URL must use HTTPS.")
            if self.APP_ENV == "production" and self.PAYMENTS_ENABLED:
                paystack_secret = self.PAYSTACK_SECRET_KEY.get_secret_value() if self.PAYSTACK_SECRET_KEY else ""
                if not paystack_secret.startswith("sk_live_"):
                    raise ValueError("Production payments require a live Paystack secret key.")
            if not self.AUTH_RATE_LIMIT_ENABLED or self.REDIS_URL is None:
                raise ValueError(
                    "Staging/production requires AUTH_RATE_LIMIT_ENABLED=true and REDIS_URL."
                )
            if not self.AUTH_RATE_LIMIT_FAIL_CLOSED:
                raise ValueError("Staging/production authentication rate limiting must fail closed.")
            if self.RESEND_API_KEY is None:
                raise ValueError("Staging/production requires a Resend API key.")
            if self.EMAIL_FROM == "onboarding@resend.dev":
                raise ValueError("Staging/production must use a verified sender address.")
            if not self.REFRESH_COOKIE_SECURE:
                raise ValueError("Staging/production refresh cookies must be Secure.")
            if self.ENABLE_API_DOCS:
                raise ValueError("ENABLE_API_DOCS must be false in production.")
            if not self.CORS_ORIGINS:
                raise ValueError("At least one production CORS origin is required.")
            if set(self.TRUSTED_HOSTS).issubset(
                {"localhost", "127.0.0.1", "testserver"}
            ):
                raise ValueError("Staging/production TRUSTED_HOSTS must contain the deployed API hostname.")
            if "*" in self.TRUSTED_HOSTS:
                raise ValueError("Wildcard trusted hosts are forbidden in production.")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Wildcard CORS origins are forbidden in production.")
            if self.FRONTEND_BASE_URL.startswith("http://"):
                raise ValueError("Staging/production FRONTEND_BASE_URL must use HTTPS.")
            if any(origin.startswith("http://") for origin in self.CORS_ORIGINS):
                raise ValueError("Staging/production CORS origins must use HTTPS.")
        return self


settings = Settings()
