import json
import random
import time
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional

from backend.core.egypt_domain import auto_map_headers, map_status_to_code
from backend.core.security import decode_jwt, decrypt_secret, encrypt_secret, sanitize_text, sign_jwt, utc_iso, utc_now
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService
from backend.services.google_sheets_client import (
    GoogleApiError,
    build_oauth_authorize_url,
    exchange_code_for_tokens,
    fetch_sheet_rows,
    is_oauth_configured,
    list_spreadsheets,
    refresh_access_token,
)
from backend.services.order_service import OrderService


class SyncService:
    """Google Sheets Multi-Source Sync Engine + Mobile Offline Batch Sync.
    Root-Cause FK Integrity Guarantee:
      Every sync_logs row references sync_jobs(id); therefore sync_jobs is ALWAYS inserted
      and verified inside the same transaction BEFORE any sync_logs warning/error is written.
    """
    def __init__(self, db: Database, auth: AuthService, orders: OrderService):
        self.db = db
        self.auth = auth
        self.orders = orders

    # --- Google OAuth 2.0 Multi-Account Management ---
    def start_google_oauth(self, actor: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_org_permission(actor, "integrations.manage")
        state_tok, _, _ = sign_jwt({"purpose": "google_oauth", "org_id": actor["org_id"], "user_id": actor["id"]}, ttl_hours=1)
        if not is_oauth_configured():
            return {
                "configured": False,
                "authorize_url": None,
                "message": "أضف GOOGLE_OAUTH_CLIENT_ID و GOOGLE_OAUTH_CLIENT_SECRET و GOOGLE_OAUTH_REDIRECT_URI في إعدادات Secrets لتفعيل الربط الحي.",
            }
        return {"configured": True, "authorize_url": build_oauth_authorize_url(state_tok), "state": state_tok}

    def complete_google_oauth(self, code: str, state_token: str) -> Dict[str, Any]:
        payload = decode_jwt(state_token)
        if not payload or payload.get("purpose") != "google_oauth":
            raise AuthError("رمز حالة Google OAuth (state) غير صالح أو منتهي", 400)
        try:
            tokens = exchange_code_for_tokens(code)
        except GoogleApiError as ge:
            raise AuthError(str(ge), ge.status_code)

        cid = str(uuid.uuid4())
        enc = encrypt_secret(json.dumps(tokens, ensure_ascii=False))
        email = tokens.get("account_email") or "google-account"
        with self.db.transaction() as c:
            c.execute(
                """INSERT INTO google_connections(id, org_id, account_email, auth_mode, encrypted_credentials, status, created_by)
                   VALUES (?, ?, ?, 'oauth2', ?, 'connected', ?)""",
                (cid, payload["org_id"], sanitize_text(email, 160), enc, payload["user_id"]),
            )
            self.auth._audit(c, payload["org_id"], None, payload["user_id"], email, "google.oauth_connected", "google_connection", cid, None, {"account_email": email})
        return {"id": cid, "account_email": email, "status": "connected"}

    def list_google_connections(self, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
        self.auth.require_org_permission(actor, "integrations.manage")
        rows = self.db.connect().execute(
            "SELECT id, account_email, auth_mode, status, created_at, updated_at FROM google_connections WHERE org_id = ? ORDER BY created_at DESC",
            (actor["org_id"],),
        ).fetchall()
        return [dict(r) for r in rows]

    def _get_valid_access_token(self, conn_id: str, org_id: str) -> str:
        row = self.db.connect().execute(
            "SELECT * FROM google_connections WHERE id = ? AND org_id = ?", (conn_id, org_id)
        ).fetchone()
        if not row:
            raise AuthError("حساب Google غير موجود", 404)
        creds = json.loads(decrypt_secret(row["encrypted_credentials"]))
        obtained = int(creds.get("obtained_at", 0))
        expires_in = int(creds.get("expires_in", 3600))
        if creds.get("access_token") and (time.time() < obtained + expires_in - 120):
            return creds["access_token"]
        if not creds.get("refresh_token"):
            raise AuthError("انتهت صلاحية التوكن ولا يوجد refresh_token — أعد ربط حساب Google", 401)
        try:
            refreshed = refresh_access_token(creds["refresh_token"])
        except GoogleApiError as ge:
            raise AuthError(str(ge), ge.status_code)
        creds["access_token"] = refreshed["access_token"]
        creds["expires_in"] = refreshed.get("expires_in", 3600)
        creds["obtained_at"] = refreshed["obtained_at"]
        with self.db.transaction() as c:
            c.execute(
                "UPDATE google_connections SET encrypted_credentials = ?, updated_at = ? WHERE id = ?",
                (encrypt_secret(json.dumps(creds, ensure_ascii=False)), utc_iso(), conn_id),
            )
        return creds["access_token"]

    def list_remote_spreadsheets(self, actor: Dict[str, Any], google_connection_id: str) -> List[Dict[str, str]]:
        self.auth.require_org_permission(actor, "integrations.manage")
        token = self._get_valid_access_token(google_connection_id, actor["org_id"])
        try:
            return list_spreadsheets(token)
        except GoogleApiError as ge:
            raise AuthError(str(ge), ge.status_code)

    def pull_live_from_google_sheet(self, actor: Dict[str, Any], workspace_id: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "integrations.manage")
        sc = self.db.connect().execute("SELECT * FROM sheet_connections WHERE workspace_id = ?", (workspace_id,)).fetchone()
        if not sc or not sc["google_connection_id"]:
            raise AuthError("مساحة العمل غير مربوطة بحساب Google OAuth", 400)
        token = self._get_valid_access_token(sc["google_connection_id"], actor["org_id"])
        try:
            headers, rows = fetch_sheet_rows(token, sc["spreadsheet_id"], sc["sheet_name"])
        except GoogleApiError as ge:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE sheet_connections SET last_sync_status = 'error', last_error_message = ?, updated_at = ? WHERE id = ?",
                    (str(ge)[:400], utc_iso(), sc["id"]),
                )
            raise AuthError(str(ge), ge.status_code)
        return self.process_remote_pull_rows(actor, workspace_id, headers, rows)

    def create_google_connection(self, actor: Dict[str, Any], account_email: str, auth_mode: str, credentials_payload: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_org_permission(actor, "integrations.manage")
        cid = str(uuid.uuid4())
        enc = encrypt_secret(json.dumps(credentials_payload, ensure_ascii=False))
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO google_connections(id, org_id, account_email, auth_mode, encrypted_credentials, status, created_by) VALUES (?, ?, ?, ?, ?, 'connected', ?)",
                (cid, actor["org_id"], sanitize_text(account_email, 160), sanitize_text(auth_mode, 32), enc, actor["id"]),
            )
            self.auth._audit(c, actor["org_id"], None, actor["id"], actor["full_name"], "google.connect", "google_connection", cid, None, {"account_email": account_email, "auth_mode": auth_mode})
        return {"id": cid, "account_email": account_email, "auth_mode": auth_mode, "status": "connected"}

    def bind_sheet_to_workspace(self, actor: Dict[str, Any], workspace_id: str, spreadsheet_id: str, sheet_name: str, column_mapping: Dict[str, str], google_connection_id: Optional[str] = None, spreadsheet_name: str = "", sync_mode: str = "db_primary_bidirectional") -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "integrations.manage")
        now_s, sc_id = utc_iso(), str(uuid.uuid4())
        with self.db.transaction() as c:
            ex = c.execute("SELECT id FROM sheet_connections WHERE workspace_id = ?", (workspace_id,)).fetchone()
            if ex:
                sc_id = ex["id"]
                c.execute(
                    "UPDATE sheet_connections SET google_connection_id=?, spreadsheet_id=?, spreadsheet_name=?, sheet_name=?, sync_mode=?, column_mapping_json=?, last_sync_status='idle', updated_at=? WHERE id=?",
                    (google_connection_id, sanitize_text(spreadsheet_id, 180), sanitize_text(spreadsheet_name, 160), sanitize_text(sheet_name, 120), sync_mode, json.dumps(column_mapping, ensure_ascii=False), now_s, sc_id),
                )
            else:
                c.execute(
                    "INSERT INTO sheet_connections(id, workspace_id, google_connection_id, spreadsheet_id, spreadsheet_name, sheet_name, sync_mode, column_mapping_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (sc_id, workspace_id, google_connection_id, sanitize_text(spreadsheet_id, 180), sanitize_text(spreadsheet_name, 160), sanitize_text(sheet_name, 120), sync_mode, json.dumps(column_mapping, ensure_ascii=False)),
                )
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "sheet.bind", "sheet_connection", sc_id, None, {"spreadsheet_id": spreadsheet_id, "sheet_name": sheet_name})
        return {"id": sc_id, "workspace_id": workspace_id, "spreadsheet_id": spreadsheet_id, "sheet_name": sheet_name, "sync_mode": sync_mode}

    def get_sync_status(self, actor: Dict[str, Any], workspace_id: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.view")
        conn = self.db.connect()
        sc = conn.execute("SELECT * FROM sheet_connections WHERE workspace_id = ?", (workspace_id,)).fetchone()
        pending_q = conn.execute("SELECT COUNT(*) AS c FROM sync_queue WHERE workspace_id = ? AND status IN ('pending','failed')", (workspace_id,)).fetchone()["c"]
        open_conflicts = conn.execute("SELECT * FROM sync_conflicts WHERE workspace_id = ? AND status = 'open' ORDER BY created_at DESC", (workspace_id,)).fetchall()
        jobs = conn.execute("SELECT * FROM sync_jobs WHERE workspace_id = ? ORDER BY started_at DESC LIMIT 20", (workspace_id,)).fetchall()
        logs = conn.execute("SELECT * FROM sync_logs WHERE workspace_id = ? ORDER BY id DESC LIMIT 30", (workspace_id,)).fetchall()
        return {
            "connection": dict(sc) if sc else None,
            "pending_queue": pending_q,
            "open_conflicts": [{**dict(cf), "local_payload": json.loads(cf["local_payload_json"]), "remote_payload": json.loads(cf["remote_payload_json"])} for cf in open_conflicts],
            "recent_jobs": [dict(j) for j in jobs],
            "recent_logs": [dict(l) for l in logs],
        }

    def process_remote_pull_rows(self, actor: Dict[str, Any], workspace_id: str, remote_headers: List[str], remote_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "integrations.manage")
        now_s, job_id = utc_iso(), str(uuid.uuid4())
        inserted = updated = conflicts = 0
        drift_warning = ""

        with self.db.transaction() as c:
            sc = c.execute("SELECT * FROM sheet_connections WHERE workspace_id = ?", (workspace_id,)).fetchone()
            if not sc:
                raise AuthError("لا يوجد Google Sheet مربوط بمساحة العمل هذه", 400)
            mapping = json.loads(sc["column_mapping_json"] or "{}") or auto_map_headers(remote_headers)
            prev_headers = json.loads(sc["last_known_headers_json"] or "[]")

            # Parent row MUST be created before any child sync_logs row references sync_job_id (strict FK integrity)
            c.execute(
                "INSERT INTO sync_jobs(id, workspace_id, sheet_connection_id, direction, status) VALUES (?, ?, ?, 'pull', 'running')",
                (job_id, workspace_id, sc["id"]),
            )

            if prev_headers and set(prev_headers) != set(remote_headers):
                drift_warning = f"تم اكتشاف تغيير في أعمدة الشيت ({len(prev_headers)} -> {len(remote_headers)})"
                c.execute(
                    "INSERT INTO sync_logs(workspace_id, sync_job_id, level, message, details_json) VALUES (?, ?, 'warning', ?, ?)",
                    (workspace_id, job_id, drift_warning, json.dumps({"prev": prev_headers, "current": remote_headers}, ensure_ascii=False)),
                )

            wf = self.orders._workspace_workflow(c, workspace_id)
            for idx, r_raw in enumerate(remote_rows, start=2):
                mapped = {tgt: r_raw[src_h] for src_h, tgt in mapping.items() if tgt and src_h in r_raw}
                row_num = int(r_raw.get("_sheet_row", idx))
                mapped["sheet_row_number"] = row_num
                existing = c.execute("SELECT * FROM orders WHERE workspace_id = ? AND sheet_row_number = ?", (workspace_id, row_num)).fetchone()
                if not existing:
                    prep = self.orders._prepare_order_row(c, workspace_id, str(uuid.uuid4()), mapped, wf, "google_sheet", now_s)
                    self.orders._insert_prepared_order(c, prep)
                    inserted += 1
                else:
                    remote_status = map_status_to_code(mapped.get("status_code", ""))
                    if existing["version"] > 1 and remote_status != existing["status_code"] and remote_status != "new":
                        c.execute(
                            "INSERT INTO sync_conflicts(id, workspace_id, order_id, local_payload_json, remote_payload_json, status) VALUES (?, ?, ?, ?, ?, 'open')",
                            (str(uuid.uuid4()), workspace_id, existing["id"], json.dumps({"status_code": existing["status_code"], "notes": existing["notes"], "version": existing["version"]}, ensure_ascii=False), json.dumps({"status_code": remote_status, "notes": mapped.get("notes", ""), "sheet_row": row_num}, ensure_ascii=False)),
                        )
                        conflicts += 1
                    elif existing["version"] == 1 and remote_status != existing["status_code"]:
                        c.execute("UPDATE orders SET status_code = ?, updated_at = ? WHERE id = ?", (remote_status, now_s, existing["id"]))
                        updated += 1

            final_status = "warning" if (conflicts or drift_warning) else "ok"
            c.execute("UPDATE sync_jobs SET status=?, rows_processed=?, rows_inserted=?, rows_updated=?, conflicts_count=?, finished_at=? WHERE id=?", ("partial" if conflicts else "ok", len(remote_rows), inserted, updated, conflicts, now_s, job_id))
            c.execute("UPDATE sheet_connections SET last_known_headers_json=?, last_sync_at=?, last_sync_status=?, last_error_message=?, updated_at=? WHERE id=?", (json.dumps(remote_headers, ensure_ascii=False), now_s, final_status, drift_warning, now_s, sc["id"]))
            c.execute("INSERT INTO sync_logs(workspace_id, sync_job_id, level, message, details_json) VALUES (?, ?, 'info', ?, ?)", (workspace_id, job_id, "اكتملت عملية السحب من الشيت", json.dumps({"inserted": inserted, "updated": updated, "conflicts": conflicts}, ensure_ascii=False)))

        return {"job_id": job_id, "processed": len(remote_rows), "inserted": inserted, "updated": updated, "conflicts": conflicts, "drift_warning": drift_warning}

    def resolve_conflict(self, actor: Dict[str, Any], workspace_id: str, conflict_id: str, resolution: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "integrations.manage")
        if resolution not in ("keep_local", "accept_remote"):
            raise AuthError("خيار فض التعارض غير صالح", 400)
        now_s = utc_iso()
        with self.db.transaction() as c:
            cf = c.execute("SELECT * FROM sync_conflicts WHERE id = ? AND workspace_id = ? AND status = 'open'", (conflict_id, workspace_id)).fetchone()
            if not cf:
                raise AuthError("التعارض غير موجود أو تم حله مسبقًا", 404)
            if resolution == "accept_remote":
                rem = json.loads(cf["remote_payload_json"])
                c.execute("UPDATE orders SET status_code = ?, notes = ?, version = version + 1, updated_at = ? WHERE id = ? AND workspace_id = ?", (rem.get("status_code", "new"), rem.get("notes", ""), now_s, cf["order_id"], workspace_id))
            else:
                loc = json.loads(cf["local_payload_json"])
                c.execute("INSERT OR IGNORE INTO sync_queue(workspace_id, order_id, idempotency_key, operation, payload_json) VALUES (?, ?, ?, 'upsert_row', ?)", (workspace_id, cf["order_id"], f"resolve:{conflict_id}", json.dumps(loc, ensure_ascii=False)))
            st = "resolved_local" if resolution == "keep_local" else "resolved_remote"
            c.execute("UPDATE sync_conflicts SET status = ?, resolved_by = ?, resolved_at = ? WHERE id = ?", (st, actor["id"], now_s, conflict_id))
        return {"conflict_id": conflict_id, "status": st}

    def simulate_queue_backoff(self, actor: Dict[str, Any], workspace_id: str, queue_id: int, http_status: int = 429) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "integrations.manage")
        with self.db.transaction() as c:
            row = c.execute("SELECT retry_count FROM sync_queue WHERE id = ? AND workspace_id = ?", (queue_id, workspace_id)).fetchone()
            if not row:
                raise AuthError("عنصر الطابور غير موجود", 404)
            n = int(row["retry_count"]) + 1
            delay_sec = min((2 ** n) + random.uniform(0.05, 0.95), 64.0)
            next_at = utc_iso(utc_now() + timedelta(seconds=delay_sec))
            c.execute("UPDATE sync_queue SET status = 'failed', retry_count = ?, next_retry_at = ?, last_error = ?, updated_at = ? WHERE id = ?", (n, next_at, f"HTTP {http_status} rate_limit_backoff", utc_iso(), queue_id))
        return {"queue_id": queue_id, "retry_count": n, "backoff_seconds": round(delay_sec, 2), "next_retry_at": next_at}

    def process_offline_batch(self, actor: Dict[str, Any], workspace_id: str, mutations: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        applied, conflicts, failed = [], [], []
        for m in mutations:
            try:
                updated = self.orders.update_order(actor, workspace_id, m.get("order_id"), m.get("updates", {}), expected_version=m.get("expected_version"), source="android_offline_sync")
                applied.append({"mutation_id": m.get("mutation_id"), "order_id": m.get("order_id"), "new_version": updated["version"]})
            except AuthError as e:
                (conflicts if e.status_code == 409 else failed).append({"mutation_id": m.get("mutation_id"), "order_id": m.get("order_id"), "reason": str(e)})
        return {"applied": applied, "conflicts": conflicts, "failed": failed}
