import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from cryptography.fernet import Fernet

from backend.config import (
    ALLOWED_UPLOAD_EXTS, APP_SECRET_KEY, ENCRYPTION_KEY,
    MAX_UPLOAD_BYTES, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SEC, SESSION_TTL_HOURS,
)

PBKDF2_ITERATIONS = 260_000
_FERNET = Fernet(ENCRYPTION_KEY)

PERMISSIONS_CATALOG = [
    ("workspace.view", "عرض مساحة العمل", "workspace"),
    ("workspace.create", "إنشاء مساحة عمل جديدة", "workspace"),
    ("workspace.edit", "تعديل إعدادات مساحة العمل", "workspace"),
    ("workspace.archive", "أرشفة واستعادة مساحة العمل", "workspace"),
    ("workspace.delete", "حذف مساحة العمل", "workspace"),
    ("workspace.manage_all", "إدارة ومراقبة جميع المساحات", "workspace"),
    ("orders.view", "عرض الأوردرات", "orders"),
    ("orders.edit", "تعديل وتأكيد الأوردرات", "orders"),
    ("orders.delete", "حذف الأوردرات", "orders"),
    ("orders.bulk", "تنفيذ عمليات جماعية على الأوردرات", "orders"),
    ("orders.assign", "توزيع وإعادة توزيع الأوردرات", "orders"),
    ("orders.import", "استيراد ملفات أوردرات", "orders"),
    ("orders.export", "تصدير ملفات الأوردرات والشحن", "orders"),
    ("reports.view", "عرض تقارير المساحة", "reports"),
    ("reports.view_master", "عرض التقرير الإداري الإجمالي لكل المساحات", "reports"),
    ("reports.export", "تصدير التقارير Excel/CSV/PDF", "reports"),
    ("employees.view", "عرض بيانات وأداء الموظفين", "employees"),
    ("employees.manage", "إنشاء وتعديل وتعطيل الموظفين والصلاحيات", "employees"),
    ("integrations.manage", "إعداد ومزامنة Google Sheets", "integrations"),
    ("whatsapp.manage", "إدارة قوالب الواتساب", "whatsapp"),
    ("audit.view", "مشاهدة سجلات العمليات والتدقيق", "audit"),
    ("backups.manage", "إنشاء واستعادة النسخ الاحتياطية", "backups"),
]

SYSTEM_ROLES: Dict[str, Tuple[str, str, List[str]]] = {
    "owner": ("المالك", "Owner", [p[0] for p in PERMISSIONS_CATALOG]),
    "admin": ("مدير النظام", "Administrator", [p[0] for p in PERMISSIONS_CATALOG if p[0] != "workspace.delete"]),
    "supervisor": ("مشرف", "Supervisor", [
        "workspace.view", "workspace.edit", "orders.view", "orders.edit",
        "orders.bulk", "orders.assign", "orders.import", "orders.export",
        "reports.view", "reports.view_master", "reports.export",
        "employees.view", "integrations.manage", "whatsapp.manage", "audit.view",
    ]),
    "team_leader": ("قائد فريق", "Team Leader", [
        "workspace.view", "orders.view", "orders.edit", "orders.bulk",
        "orders.assign", "orders.export", "reports.view", "reports.export",
        "employees.view", "audit.view",
    ]),
    "agent": ("موظف تأكيد", "Confirmation Agent", ["workspace.view", "orders.view", "orders.edit", "reports.view"]),
    "viewer": ("مشاهد تقارير", "Reporting Viewer", ["workspace.view", "reports.view", "reports.export"]),
}

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

def utc_iso(dt: Optional[datetime] = None) -> str:
    return (dt or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")

def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("كلمة المرور يجب أن تكون 8 أحرف على الأقل")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"

def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters_s))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False

def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * ((4 - len(s) % 4) % 4))

def sign_jwt(payload: Dict[str, Any], ttl_hours: int = SESSION_TTL_HOURS) -> Tuple[str, str, datetime]:
    now = utc_now()
    exp = now + timedelta(hours=ttl_hours)
    jti = secrets.token_hex(16)
    header = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64u(json.dumps({**payload, "jti": jti, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}, separators=(",", ":")).encode())
    sig = _b64u(hmac.new(APP_SECRET_KEY.encode("utf-8"), f"{header}.{body}".encode("ascii"), hashlib.sha256).digest())
    token = f"{header}.{body}.{sig}"
    return token, hashlib.sha256(token.encode("utf-8")).hexdigest(), exp

def decode_jwt(token: str) -> Optional[Dict[str, Any]]:
    try:
        header_b, body_b, sig_b = token.split(".")
        expected_sig = _b64u(hmac.new(APP_SECRET_KEY.encode("utf-8"), f"{header_b}.{body_b}".encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b, expected_sig):
            return None
        payload = json.loads(_unb64u(body_b).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(utc_now().timestamp()):
            return None
        return payload
    except Exception:
        return None

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def encrypt_secret(plaintext: str) -> str:
    return _FERNET.encrypt(plaintext.encode("utf-8")).decode("utf-8")

def decrypt_secret(ciphertext: str) -> str:
    return _FERNET.decrypt(ciphertext.encode("utf-8")).decode("utf-8")

def sanitize_text(val: Any, max_len: int = 1000) -> str:
    s = str(val if val is not None else "").strip()
    s = re.sub(r"<\s*/?\s*script[^>]*>", "", s, flags=re.I)
    s = re.sub(r"javascript\s*:", "", s, flags=re.I)
    return html.escape(s, quote=False)[:max_len]

def safe_csv_cell(val: Any) -> str:
    s = str(val if val is not None else "")
    return ("'" + s) if (s and s[0] in ("=", "+", "-", "@", "\t", "\r")) else s

def validate_upload(filename: str, content_bytes: bytes) -> str:
    clean_name = Path(filename or "").name
    if not clean_name or ".." in filename or "/" in clean_name or "\\" in clean_name:
        raise ValueError("اسم الملف غير صالح")
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        raise ValueError(f"صيغة الملف غير مدعومة ({ext})")
    if not content_bytes:
        raise ValueError("الملف فارغ")
    if len(content_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("حجم الملف يتجاوز الحد المسموح به (15 ميجابايت)")
    return clean_name

class RateLimiter:
    def __init__(self, max_requests: int = RATE_LIMIT_REQUESTS, window_sec: int = RATE_LIMIT_WINDOW_SEC):
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit_override: Optional[int] = None) -> Tuple[bool, int]:
        now = time.monotonic()
        q = self._hits[key]
        cutoff = now - self.window_sec
        while q and q[0] < cutoff:
            q.popleft()
        lim = limit_override or self.max_requests
        if len(q) >= lim:
            return False, max(1, int(self.window_sec - (now - q[0])))
        q.append(now)
        return True, 0

    def reset(self):
        self._hits.clear()
