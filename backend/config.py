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

APP_ENV = os.environ.get("TAAKEED_ENV", "development").lower()  # development | staging | production
DB_PATH = os.environ.get("TAAKEED_DB_PATH", str(DATA_DIR / "taakeed_ops.db"))
DATABASE_URL = os.environ.get("DATABASE_URL", "")  # postgresql://... on Render Staging/Production

# Fail fast in staging/production if mandatory secrets are missing
APP_SECRET_KEY = os.environ.get("TAAKEED_SECRET_KEY") or ""
_env_fernet = os.environ.get("TAAKEED_ENCRYPTION_KEY") or ""

if APP_ENV in ("staging", "production"):
    if not APP_SECRET_KEY or len(APP_SECRET_KEY) < 32:
        raise RuntimeError("TAAKEED_SECRET_KEY must be set (>= 32 chars) in staging/production via Render Secrets!")
    if not _env_fernet:
        raise RuntimeError("TAAKEED_ENCRYPTION_KEY (Fernet key) must be set in staging/production via Render Secrets!")
    ENCRYPTION_KEY = _env_fernet.encode("utf-8")
else:
    APP_SECRET_KEY = APP_SECRET_KEY or secrets.token_hex(32)
    ENCRYPTION_KEY = _env_fernet.encode("utf-8") if _env_fernet else Fernet.generate_key()

# Google OAuth 2.0 Credentials (injected via Render Secrets — NEVER committed!)
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
GOOGLE_OAUTH_REDIRECT_URI = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "")

ENFORCE_HTTPS = os.environ.get("TAAKEED_ENFORCE_HTTPS", "true" if APP_ENV in ("staging", "production") else "false").lower() == "true"
SESSION_TTL_HOURS = int(os.environ.get("TAAKEED_SESSION_TTL_HOURS", "12"))
MAX_FAILED_LOGINS = int(os.environ.get("TAAKEED_MAX_FAILED_LOGINS", "5"))
LOCKOUT_MINUTES = int(os.environ.get("TAAKEED_LOCKOUT_MINUTES", "15"))
RATE_LIMIT_REQUESTS = int(os.environ.get("TAAKEED_RATE_LIMIT_REQ", "180"))
RATE_LIMIT_WINDOW_SEC = int(os.environ.get("TAAKEED_RATE_LIMIT_WIN", "60"))
MAX_UPLOAD_BYTES = int(os.environ.get("TAAKEED_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024)))
ORDER_LOCK_TTL_SECONDS = int(os.environ.get("TAAKEED_ORDER_LOCK_TTL", "300"))
ALLOWED_UPLOAD_EXTS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}
