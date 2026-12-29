import json
import secrets
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional, Set

from backend.config import LOCKOUT_MINUTES, MAX_FAILED_LOGINS
from backend.core.security import (
    PERMISSIONS_CATALOG, SYSTEM_ROLES, decode_jwt, hash_password, hash_token,
    sanitize_text, sign_jwt, utc_iso, utc_now, verify_password,
)
from backend.db.database import Database


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


class AuthService:
    def __init__(self, db: Database):
        self.db = db
        self.seed_permissions()

    def seed_permissions(self):
        with self.db.transaction() as conn:
            for code, desc, cat in PERMISSIONS_CATALOG:
                conn.execute("INSERT OR IGNORE INTO permissions(code, description_ar, category) VALUES (?, ?, ?)", (code, desc, cat))

    def bootstrap_organization(self, org_name: str, owner_email: str, owner_name: str, owner_password: str) -> Dict[str, Any]:
        org_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        pw_hash = hash_password(owner_password)
        with self.db.transaction() as conn:
            conn.execute("INSERT INTO organizations(id, name, slug) VALUES (?, ?, ?)", (org_id, sanitize_text(org_name, 120), f"org-{org_id[:8]}"))
            role_ids: Dict[str, str] = {}
            for code, (name_ar, name_en, perms) in SYSTEM_ROLES.items():
                rid = str(uuid.uuid4())
                role_ids[code] = rid
                conn.execute("INSERT INTO roles(id, org_id, code, name_ar, name_en, is_system) VALUES (?, ?, ?, ?, ?, 1)", (rid, org_id, code, name_ar, name_en))
                for p in perms:
                    conn.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_code) VALUES (?, ?)", (rid, p))
            conn.execute(
                "INSERT INTO users(id, org_id, email, full_name, password_hash, is_active, is_org_owner, shift) VALUES (?, ?, ?, ?, ?, 1, 1, 'morning')",
                (user_id, org_id, owner_email.strip().lower(), sanitize_text(owner_name, 120), pw_hash),
            )
            self._audit(conn, org_id, None, user_id, owner_name, "org.bootstrap", "organization", org_id, None, {"name": org_name})
        return {"org_id": org_id, "owner_id": user_id, "roles": role_ids}

    def login(self, email: str, password: str, ip: str = "", user_agent: str = "") -> Dict[str, Any]:
        email_clean = str(email or "").strip().lower()
        user = self.db.connect().execute("SELECT * FROM users WHERE email = ?", (email_clean,)).fetchone()
        now = utc_now()
        if not user:
            with self.db.transaction() as c:
                c.execute("INSERT INTO login_logs(email, success, ip_address, user_agent, reason) VALUES (?, 0, ?, ?, ?)", (email_clean, ip, user_agent[:200], "user_not_found"))
            raise AuthError("بيانات الدخول غير صحيحة", 401)
        if not user["is_active"]:
            with self.db.transaction() as c:
                c.execute("INSERT INTO login_logs(org_id, user_id, email, success, ip_address, user_agent, reason) VALUES (?, ?, ?, 0, ?, ?, ?)", (user["org_id"], user["id"], email_clean, ip, user_agent[:200], "account_disabled"))
            raise AuthError("هذا الحساب معطّل. تواصل مع مدير النظام.", 403)
        if user["locked_until"] and user["locked_until"] > utc_iso(now):
            raise AuthError("تم قفل الحساب مؤقتًا بسبب محاولات دخول متكررة خاطئة.", 423)
        if not verify_password(password, user["password_hash"]):
            fails = int(user["failed_login_attempts"] or 0) + 1
            locked_until = utc_iso(now + timedelta(minutes=LOCKOUT_MINUTES)) if fails >= MAX_FAILED_LOGINS else None
            with self.db.transaction() as c:
                c.execute("UPDATE users SET failed_login_attempts = ?, locked_until = ?, updated_at = ? WHERE id = ?", (fails, locked_until, utc_iso(now), user["id"]))
                c.execute("INSERT INTO login_logs(org_id, user_id, email, success, ip_address, user_agent, reason) VALUES (?, ?, ?, 0, ?, ?, ?)", (user["org_id"], user["id"], email_clean, ip, user_agent[:200], "invalid_password"))
            raise AuthError("بيانات الدخول غير صحيحة", 401)

        token, token_hash, exp = sign_jwt({"sub": user["id"], "org_id": user["org_id"], "is_owner": bool(user["is_org_owner"])})
        sess_id = str(uuid.uuid4())
        with self.db.transaction() as c:
            c.execute("UPDATE users SET failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?", (utc_iso(now), user["id"]))
            c.execute("INSERT INTO user_sessions(id, user_id, token_hash, ip_address, user_agent, expires_at) VALUES (?, ?, ?, ?, ?, ?)", (sess_id, user["id"], token_hash, ip, user_agent[:200], utc_iso(exp)))
            c.execute("INSERT INTO login_logs(org_id, user_id, email, success, ip_address, user_agent, reason) VALUES (?, ?, ?, 1, ?, ?, ?)", (user["org_id"], user["id"], email_clean, ip, user_agent[:200], "ok"))
        return {
            "access_token": token, "token_type": "Bearer", "expires_at": utc_iso(exp), "session_id": sess_id,
            "user": {"id": user["id"], "org_id": user["org_id"], "email": user["email"], "full_name": user["full_name"], "is_org_owner": bool(user["is_org_owner"]), "shift": user["shift"]},
        }

    def authenticate_token(self, token: str) -> Dict[str, Any]:
        if not token:
            raise AuthError("مطلوب تسجيل الدخول للوصول إلى هذا المورد", 401)
        if not decode_jwt(token):
            raise AuthError("الجلسة منتهية أو التوكن غير صالح", 401)
        sess = self.db.connect().execute(
            """SELECT s.id AS session_id, s.revoked_at, s.expires_at,
                      u.id, u.org_id, u.email, u.full_name, u.is_active, u.is_org_owner, u.shift
               FROM user_sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?""",
            (hash_token(token),),
        ).fetchone()
        if not sess or sess["revoked_at"] is not None:
            raise AuthError("تم إيقاف الجلسة. يرجى تسجيل الدخول مجددًا.", 401)
        if sess["expires_at"] < utc_iso():
            raise AuthError("انتهت صلاحية الجلسة", 401)
        if not sess["is_active"]:
            raise AuthError("الحساب معطّل", 403)
        return dict(sess)

    def logout(self, token: str):
        with self.db.transaction() as c:
            c.execute("UPDATE user_sessions SET revoked_at = ? WHERE token_hash = ?", (utc_iso(), hash_token(token)))

    def revoke_user_sessions(self, actor: Dict[str, Any], target_user_id: str):
        self.require_org_permission(actor, "employees.manage")
        with self.db.transaction() as c:
            c.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (utc_iso(), target_user_id))
            self._audit(c, actor["org_id"], None, actor["id"], actor["full_name"], "user.revoke_sessions", "user", target_user_id, None, {"revoked": True})

    def request_password_reset(self, email: str) -> Optional[str]:
        u = self.db.connect().execute("SELECT id FROM users WHERE email = ? AND is_active = 1", (str(email or "").strip().lower(),)).fetchone()
        if not u:
            return None
        raw_token = secrets.token_urlsafe(24)
        exp = utc_iso(utc_now() + timedelta(minutes=30))
        with self.db.transaction() as c:
            c.execute("UPDATE users SET reset_token_hash = ?, reset_token_expires_at = ? WHERE id = ?", (hash_token(raw_token), exp, u["id"]))
        return raw_token

    def complete_password_reset(self, email: str, reset_token: str, new_password: str):
        u = self.db.connect().execute("SELECT * FROM users WHERE email = ?", (str(email or "").strip().lower(),)).fetchone()
        if not u or not u["reset_token_hash"] or u["reset_token_hash"] != hash_token(reset_token):
            raise AuthError("رمز استعادة كلمة المرور غير صحيح", 400)
        if u["reset_token_expires_at"] < utc_iso():
            raise AuthError("انتهت صلاحية رمز استعادة كلمة المرور", 400)
        new_hash = hash_password(new_password)
        with self.db.transaction() as c:
            c.execute("UPDATE users SET password_hash = ?, reset_token_hash = NULL, reset_token_expires_at = NULL, failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?", (new_hash, utc_iso(), u["id"]))
            c.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (utc_iso(), u["id"]))

    def create_user(self, actor: Dict[str, Any], email: str, full_name: str, password: str, shift: str = "morning", workspace_assignments: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        self.require_org_permission(actor, "employees.manage")
        uid = str(uuid.uuid4())
        pw_hash = hash_password(password)
        email_clean = email.strip().lower()
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO users(id, org_id, email, full_name, password_hash, is_active, is_org_owner, shift) VALUES (?, ?, ?, ?, ?, 1, 0, ?)",
                (uid, actor["org_id"], email_clean, sanitize_text(full_name, 120), pw_hash, sanitize_text(shift, 32)),
            )
            for wa in (workspace_assignments or []):
                role = c.execute("SELECT id FROM roles WHERE org_id = ? AND code = ?", (actor["org_id"], wa.get("role_code", "agent"))).fetchone()
                if not role:
                    raise AuthError(f"الدور غير موجود: {wa.get('role_code')}", 400)
                c.execute(
                    "INSERT INTO workspace_memberships(id, workspace_id, user_id, role_id, custom_permissions_json) VALUES (?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), wa["workspace_id"], uid, role["id"], json.dumps(wa.get("custom_permissions", []))),
                )
            self._audit(c, actor["org_id"], None, actor["id"], actor["full_name"], "user.create", "user", uid, None, {"email": email_clean, "shift": shift})
        return {"id": uid, "email": email_clean, "full_name": full_name, "shift": shift}

    def set_user_active(self, actor: Dict[str, Any], target_user_id: str, is_active: bool):
        self.require_org_permission(actor, "employees.manage")
        with self.db.transaction() as c:
            c.execute("UPDATE users SET is_active = ?, updated_at = ? WHERE id = ? AND org_id = ?", (1 if is_active else 0, utc_iso(), target_user_id, actor["org_id"]))
            if not is_active:
                c.execute("UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (utc_iso(), target_user_id))
            self._audit(c, actor["org_id"], None, actor["id"], actor["full_name"], "user.status", "user", target_user_id, None, {"is_active": is_active})

    def create_custom_role(self, actor: Dict[str, Any], code: str, name_ar: str, name_en: str, permissions: List[str]) -> Dict[str, Any]:
        self.require_org_permission(actor, "employees.manage")
        rid = str(uuid.uuid4())
        with self.db.transaction() as c:
            c.execute("INSERT INTO roles(id, org_id, code, name_ar, name_en, is_system) VALUES (?, ?, ?, ?, ?, 0)", (rid, actor["org_id"], sanitize_text(code, 40), sanitize_text(name_ar, 80), sanitize_text(name_en, 80)))
            for p in permissions:
                c.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_code) VALUES (?, ?)", (rid, p))
        return {"id": rid, "code": code, "name_ar": name_ar, "permissions": permissions}

    def get_workspace_permissions(self, user: Dict[str, Any], workspace_id: str) -> Set[str]:
        conn = self.db.connect()
        ws = conn.execute("SELECT org_id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws or ws["org_id"] != user["org_id"]:
            return set()
        if user.get("is_org_owner"):
            return {p[0] for p in PERMISSIONS_CATALOG}
        mem = conn.execute("SELECT role_id, custom_permissions_json FROM workspace_memberships WHERE workspace_id = ? AND user_id = ?", (workspace_id, user["id"])).fetchone()
        if not mem:
            return set()
        perms = {r["permission_code"] for r in conn.execute("SELECT permission_code FROM role_permissions WHERE role_id = ?", (mem["role_id"],)).fetchall()}
        try:
            perms.update(json.loads(mem["custom_permissions_json"] or "[]"))
        except Exception:
            pass
        return perms

    def require_workspace_permission(self, user: Dict[str, Any], workspace_id: str, permission: str):
        if permission not in self.get_workspace_permissions(user, workspace_id):
            raise AuthError(f"غير مصرح لك بتنفيذ هذا الإجراء ({permission}) داخل مساحة العمل هذه", 403)

    def require_org_permission(self, user: Dict[str, Any], permission: str):
        if user.get("is_org_owner"):
            return
        rows = self.db.connect().execute(
            "SELECT DISTINCT rp.permission_code FROM workspace_memberships wm JOIN role_permissions rp ON rp.role_id = wm.role_id WHERE wm.user_id = ?",
            (user["id"],),
        ).fetchall()
        if permission not in {r["permission_code"] for r in rows}:
            raise AuthError(f"صلاحية غير كافية ({permission})", 403)

    def list_users(self, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
        self.require_org_permission(actor, "employees.view")
        conn = self.db.connect()
        users = conn.execute("SELECT id, email, full_name, is_active, is_org_owner, shift, created_at FROM users WHERE org_id = ? ORDER BY created_at ASC", (actor["org_id"],)).fetchall()
        out = []
        for u in users:
            mems = conn.execute(
                "SELECT wm.workspace_id, w.name AS workspace_name, r.code AS role_code, r.name_ar AS role_name FROM workspace_memberships wm JOIN workspaces w ON w.id = wm.workspace_id JOIN roles r ON r.id = wm.role_id WHERE wm.user_id = ?",
                (u["id"],),
            ).fetchall()
            out.append({**dict(u), "is_active": bool(u["is_active"]), "is_org_owner": bool(u["is_org_owner"]), "memberships": [dict(m) for m in mems]})
        return out

    def list_audit_logs(self, actor: Dict[str, Any], workspace_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        if workspace_id:
            self.require_workspace_permission(actor, workspace_id, "audit.view")
            rows = self.db.connect().execute("SELECT * FROM audit_logs WHERE workspace_id = ? ORDER BY id DESC LIMIT ?", (workspace_id, limit)).fetchall()
        else:
            self.require_org_permission(actor, "audit.view")
            rows = self.db.connect().execute("SELECT * FROM audit_logs WHERE org_id = ? ORDER BY id DESC LIMIT ?", (actor["org_id"], limit)).fetchall()
        return [dict(r) for r in rows]

    def _audit(self, conn, org_id, ws_id, user_id, user_name, action, entity_type, entity_id, old_val, new_val, source="web"):
        conn.execute(
            "INSERT INTO audit_logs(org_id, workspace_id, user_id, user_name, action, entity_type, entity_id, old_value_json, new_value_json, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (org_id, ws_id, user_id, user_name, action, entity_type, entity_id, json.dumps(old_val, ensure_ascii=False) if old_val is not None else None, json.dumps(new_val, ensure_ascii=False) if new_val is not None else None, source),
        )
