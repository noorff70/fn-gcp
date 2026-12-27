# All of the app's configuration lives in this one class (like a Spring
# @ConfigurationProperties class). Other files do `from fruit.config.settings import settings`
# and read settings.DB_BACKEND, settings.DB_USER and so on. They never read .env.dev themselves.
#
# Where each value comes from, highest priority first:
#   1. A real environment variable   Cloud Run: --set-env-vars / --set-secrets
#                                    Docker:    ENV lines in the Dockerfile
#                                    PC:        $env:DB_BACKEND = "mysql"
#   2. The .env.dev file             your PC only (git, Docker and gcloud builds all ignore it)
#   3. The default written below     e.g. DB_BACKEND = "sqlite"
# Same code everywhere: only the values around it change.
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # The field name IS the variable name: DB_USER here is filled from the variable DB_USER.

    # No default, so it's required: the app won't start if it's missing everywhere.
    # It's the path of the SQLite file, and is only used when DB_BACKEND is "sqlite".
    DATABASE_URL: str
    ENVIRONMENT: str = "dev"

    # Day 8: which repository to use. "sqlite" (default) or "mysql"
    # get_service() in fruit/api/*.py checks this.
    DB_BACKEND: str = "sqlite"

    # The rest is only used when DB_BACKEND is "mysql" (read by repositories/mysql_db.py).
    DB_USER: str = ""
    DB_PASS: str = ""                      # on Cloud Run this comes from Secret Manager (--set-secrets)
    DB_NAME: str = ""
    INSTANCE_CONNECTION_NAME: str = ""     # set → connect through the Cloud Run socket /cloudsql/<name>
    DB_HOST: str = "127.0.0.1"             # used when INSTANCE_CONNECTION_NAME is empty (e.g. a local Auth Proxy)
    DB_PORT: int = 3306                    # variables are text; pydantic converts this one to an int

    model_config = SettingsConfigDict(
        # Looked up in the folder you START the app from, so run uvicorn from D:\dev\gcp.
        # If the file doesn't exist (as in the cloud), it's skipped without an error.
        env_file=".env.dev",
        # Ignore lines in .env.dev that don't match a field above, instead of failing.
        extra="ignore"
    )

# Runs once, at the first import: reads and checks all values. Every file then shares this
# object, so after changing a variable you must restart the app (on Cloud Run: a new revision).
settings = Settings()
