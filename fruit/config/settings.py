from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    DATABASE_URL: str
    ENVIRONMENT: str = "dev"

    # Day 8: which repository to use. "sqlite" (default) or "mysql"
    DB_BACKEND: str = "sqlite"
    DB_USER: str = ""
    DB_PASS: str = ""                      # on Cloud Run this comes from Secret Manager (--set-secrets)
    DB_NAME: str = ""
    INSTANCE_CONNECTION_NAME: str = ""     # set → connect through the Cloud Run socket /cloudsql/<name>
    DB_HOST: str = "127.0.0.1"             # used when INSTANCE_CONNECTION_NAME is empty (e.g. a local Auth Proxy)
    DB_PORT: int = 3306

    model_config = SettingsConfigDict(
        env_file=".env.dev",
        extra="ignore"
    )

settings = Settings()