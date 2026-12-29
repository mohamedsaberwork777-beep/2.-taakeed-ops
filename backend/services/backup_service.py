import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Dict

from backend.config import BACKUP_DIR
from backend.core.security import utc_iso
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService

class BackupService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def create_workspace_backup(self, actor: Dict[str, Any], workspace_id: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "backups.manage")
        conn = self.db.connect()
        ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws: raise AuthError("مساحة العمل غير موجودة", 404)
        tables = ["workspace_statuses", "workspace_custom_fields", "customers", "orders", "order_status_history", "order_notes", "whatsapp_templates", "saved_filters"]
        snapshot = {"schema_version": "001", "exported_at": utc_iso(), "workspace": dict(ws), "tables": {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} WHERE workspace_id = ?", (workspace_id,)).fetchall()] for t in tables}}
        raw = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
        checksum = hashlib.sha256(raw).hexdigest()
        bid = str(uuid.uuid4())
        path = BACKUP_DIR / f"ws_{workspace_id[:8]}_{bid[:8]}.json"
        path.write_bytes(raw)
        with self.db.transaction() as c:
            c.execute("INSERT INTO backups(id, org_id, workspace_id, scope, storage_path, size_bytes, sha256_checksum, created_by) VALUES (?, ?, ?, 'workspace', ?, ?, ?, ?)", (bid, actor["org_id"], workspace_id, str(path), len(raw), checksum, actor["id"]))
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "backup.create", "backup", bid, None, {"size_bytes": len(raw)})
        return {"id": bid, "workspace_id": workspace_id, "size_bytes": len(raw), "sha256_checksum": checksum, "orders_count": len(snapshot["tables"]["orders"])}

    def restore_workspace_backup(self, actor: Dict[str, Any], workspace_id: str, backup_id: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "backups.manage")
        b = self.db.connect().execute("SELECT * FROM backups WHERE id = ? AND workspace_id = ?", (backup_id, workspace_id)).fetchone()
        if not b: raise AuthError("النسخة الاحتياطية غير موجودة لهذه المساحة", 404)
        p = Path(b["storage_path"])
        if not p.exists(): raise AuthError("ملف النسخة الاحتياطية مفقود", 500)
        raw = p.read_bytes()
        if hashlib.sha256(raw).hexdigest() != b["sha256_checksum"]: raise AuthError("فشل التحقق من سلامة النسخة الاحتياطية (SHA-256 mismatch)", 500)
        snap = json.loads(raw.decode("utf-8"))
        restored_counts: Dict[str, int] = {}
        with self.db.transaction() as c:
            for t in ["order_notes", "order_status_history", "orders", "customers", "whatsapp_templates", "saved_filters", "workspace_custom_fields", "workspace_statuses"]:
                c.execute(f"DELETE FROM {t} WHERE workspace_id = ?", (workspace_id,))
            for t in ["workspace_statuses", "workspace_custom_fields", "customers", "orders", "order_status_history", "order_notes", "whatsapp_templates", "saved_filters"]:
                rows = snap["tables"].get(t, [])
                restored_counts[t] = len(rows)
                for r in rows:
                    cols = list(r.keys())
                    c.execute(f"INSERT INTO {t}({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [r[k] for k in cols])
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "backup.restore", "backup", backup_id, None, restored_counts)
        return {"restored": True, "backup_id": backup_id, "counts": restored_counts}
