import os
import secrets
from pathlib import Path
from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TAAKEED_DATA_DIR", str(BASE_DIR / "data")))
BACKUP_DIR = DATA_DIR / "backups"
EXPORT_DIR = DATA_DIR / "exports"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)

APP_ENV = os.environ.get("TAAKEED_ENV", "development").strip().lower()  # development | staging | production
DB_PATH = os.environ.get("TAAKEED_DB_PATH", str(DATA_DIR / "taakeed_ops.db"))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()  # Railway Postgres: ${{Postgres.DATABASE_URL}}

APP_SECRET_KEY = os.environ.get("TAAKEED_SECRET_KEY", "").strip()
_env_fernet = os.environ.get("TAAKEED_ENCRYPTION_KEY", "").strip()


def validate_fernet_key(raw_key: str) -> bytes:
    key_bytes = raw_key.encode("utf-8")
    try:
        Fernet(key_bytes)
    except Exception as exc:
        raise RuntimeError(
            "TAAKEED_ENCRYPTION_KEY is not a valid Fernet key. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        ) from exc
    return key_bytes


def validate_environment_config(app_env: str = APP_ENV, secret_key: str = APP_SECRET_KEY, fernet_key: str = _env_fernet, database_url: str = DATABASE_URL):
    if app_env in ("staging", "production"):
        if not secret_key or len(secret_key) < 32:
            raise RuntimeError("TAAKEED_SECRET_KEY must be set (>= 32 chars) in staging/production!")
        if not fernet_key:
            raise RuntimeError("TAAKEED_ENCRYPTION_KEY (valid Fernet key) must be set in staging/production!")
        validate_fernet_key(fernet_key)
        if not database_url or not database_url.startswith(("postgres://", "postgresql://")):
            raise RuntimeError(
                f"DATABASE_URL (PostgreSQL) is mandatory in {app_env} — silent fallback to SQLite is disabled! "
                "Set DATABASE_URL=${{Postgres.DATABASE_URL}} in Railway Variables."
            )


if APP_ENV in ("staging", "production"):
    validate_environment_config(APP_ENV, APP_SECRET_KEY, _env_fernet, DATABASE_URL)
    ENCRYPTION_KEY = validate_fernet_key(_env_fernet)
else:
    APP_SECRET_KEY = APP_SECRET_KEY or secrets.token_hex(32)
    ENCRYPTION_KEY = validate_fernet_key(_env_fernet) if _env_fernet else Fernet.generate_key()

# Optional Google OAuth 2.0 Credentials — NEVER blocks server startup if omitted
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
GOOGLE_OAUTH_REDIRECT_URI = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "").strip()

# PostgreSQL startup readiness retry settings (handles Railway cold DB boot)
DB_CONNECT_RETRIES = int(os.environ.get("TAAKEED_DB_CONNECT_RETRIES", "10"))
DB_CONNECT_RETRY_DELAY = float(os.environ.get("TAAKEED_DB_CONNECT_RETRY_DELAY", "2.0"))

ENFORCE_HTTPS = os.environ.get("TAAKEED_ENFORCE_HTTPS", "true" if APP_ENV in ("staging", "production") else "false").lower() == "true"
SESSION_TTL_HOURS = int(os.environ.get("TAAKEED_SESSION_TTL_HOURS", "12"))
MAX_FAILED_LOGINS = int(os.environ.get("TAAKEED_MAX_FAILED_LOGINS", "5"))
LOCKOUT_MINUTES = int(os.environ.get("TAAKEED_LOCKOUT_MINUTES", "15"))
RATE_LIMIT_REQUESTS = int(os.environ.get("TAAKEED_RATE_LIMIT_REQ", "180"))
RATE_LIMIT_WINDOW_SEC = int(os.environ.get("TAAKEED_RATE_LIMIT_WIN", "60"))
MAX_UPLOAD_BYTES = int(os.environ.get("TAAKEED_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024)))
ORDER_LOCK_TTL_SECONDS = int(os.environ.get("TAAKEED_ORDER_LOCK_TTL", "300"))
ALLOWED_UPLOAD_EXTS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}
