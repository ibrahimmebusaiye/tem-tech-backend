from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "TEM-TECH Communication API"
    APP_ENV: str = "development"

    # Database configuration
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "temtech_db"
    DB_USER: str = "temtech_app"
    DB_PASSWORD: str

    # JWT authentication configuration
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Email delivery configuration
    RESEND_API_KEY: str
    EMAIL_FROM: str = "onboarding@resend.dev"

    # Frontend configuration
    FRONTEND_BASE_URL: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()