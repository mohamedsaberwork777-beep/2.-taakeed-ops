import base64
import json
import logging
import re
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from backend.config import APP_ENV, ENFORCE_HTTPS
from backend.core.security import RateLimiter, utc_iso
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService
from backend.services.backup_service import BackupService
from backend.services.order_service import OrderService, RealtimeBroker
from backend.services.report_service import ReportService
from backend.services.sync_service import SyncService
from backend.services.whatsapp_service import WhatsAppService
from backend.services.workspace_service import WorkspaceService

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Structured JSON Logger for Render / Cloud Logging
logger = logging.getLogger("taakeed_ops")
if not logger.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_h)
logger.setLevel(logging.INFO)


def log_event(level: str, event: str, **fields):
    rec = {"ts": utc_iso(), "level": level, "env": APP_ENV, "event": event, **fields}
    logger.info(json.dumps(rec, ensure_ascii=False, default=str))


class TaakeedApp:
    def __init__(self, db_path: Optional[str] = None, database_url: Optional[str] = None):
        self.db = Database(db_path=db_path, database_url=database_url)
        self.broker = RealtimeBroker()
        self.limiter = RateLimiter()
        self.auth = AuthService(self.db)
        self.workspaces = WorkspaceService(self.db, self.auth)
        self.orders = OrderService(self.db, self.auth, self.broker)
        self.reports = ReportService(self.db, self.auth)
        self.sync = SyncService(self.db, self.auth, self.orders)
        self.whatsapp = WhatsAppService(self.db, self.auth)
        self.backups = BackupService(self.db, self.auth)

    def dispatch(self, method: str, raw_path: str, headers: Dict[str, str], body_bytes: bytes = b"", client_ip: str = "127.0.0.1") -> Tuple[int, Dict[str, str], bytes]:
        t0 = time.perf_counter()
        sec_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self' https://fonts.googleapis.com https://fonts.gstatic.com; img-src 'self' data: https:; connect-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; script-src 'self' 'unsafe-inline';",
        }
        if ENFORCE_HTTPS:
            sec_headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            fwd_proto = (headers.get("X-Forwarded-Proto") or headers.get("x-forwarded-proto") or "").lower()
            if fwd_proto == "http" and not raw_path.startswith("/api/health"):
                return 426, {**sec_headers, "Content-Type": "application/json; charset=utf-8"}, json.dumps({"error": "HTTPS مطلوب للوصول إلى الخادم"}, ensure_ascii=False).encode("utf-8")

        ok_rl, retry_after = self.limiter.check(f"ip:{client_ip}")
        if not ok_rl:
            return 429, {**sec_headers, "Content-Type": "application/json; charset=utf-8", "Retry-After": str(retry_after)}, json.dumps({"error": "تم تجاوز الحد المسموح للطلبات."}, ensure_ascii=False).encode("utf-8")

        parsed = urlparse(raw_path)
        path = parsed.path.rstrip("/") or "/"
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if method == "GET" and path in ("/", "/index.html"):
            idx_file = FRONTEND_DIR / "index.html"
            if idx_file.exists():
                return 200, {**sec_headers, "Content-Type": "text/html; charset=utf-8"}, idx_file.read_bytes()

        if method == "GET" and path == "/api/health":
            try:
                db_h = self.db.health_check()
                return 200, {**sec_headers, "Content-Type": "application/json"}, json.dumps({"status": "ok", "env": APP_ENV, "ts": utc_iso(), "service": "taakeed-ops", "database": db_h}).encode()
            except Exception as exc:
                log_event("error", "health_check_failed", error=str(exc))
                return 503, {**sec_headers, "Content-Type": "application/json"}, json.dumps({"status": "error", "env": APP_ENV, "ts": utc_iso(), "service": "taakeed-ops", "database": {"connected": False, "engine": self.db.engine_name}}).encode()

        def parse_json() -> Dict[str, Any]:
            if not body_bytes:
                return {}
            try:
                return json.loads(body_bytes.decode("utf-8"))
            except Exception:
                raise AuthError("صيغة JSON غير صالحة", 400)

        def get_token() -> str:
            h = headers.get("Authorization") or headers.get("authorization") or ""
            return h[7:].strip() if h.startswith("Bearer ") else ""

        def json_resp(status: int, obj: Any):
            return status, {**sec_headers, "Content-Type": "application/json; charset=utf-8"}, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")

        try:
            # One-time Bootstrap endpoint: locks automatically once an organization already exists
            if method == "POST" and path == "/api/auth/bootstrap":
                existing_org = self.db.connect().execute("SELECT COUNT(*) AS c FROM organizations").fetchone()["c"]
                if int(existing_org) > 0:
                    raise AuthError("تمت تهيئة النظام مسبقًا. استخدم تسجيل الدخول.", 403)
                b = parse_json()
                return json_resp(201, self.auth.bootstrap_organization(b["org_name"], b["email"], b["full_name"], b["password"]))

            if method == "POST" and path == "/api/auth/login":
                b = parse_json()
                return json_resp(200, self.auth.login(b.get("email", ""), b.get("password", ""), client_ip, headers.get("User-Agent", "")))
            if method == "POST" and path == "/api/auth/password-reset/request":
                self.auth.request_password_reset(parse_json().get("email", ""))
                return json_resp(200, {"ok": True})
            if method == "POST" and path == "/api/auth/password-reset/complete":
                b = parse_json()
                self.auth.complete_password_reset(b.get("email", ""), b.get("reset_token", ""), b.get("new_password", ""))
                return json_resp(200, {"ok": True})

            # Google OAuth 2.0 Callback (verified via signed JWT state token)
            if method == "GET" and path == "/api/google/oauth/callback":
                if not qs.get("code") or not qs.get("state"):
                    raise AuthError("معلمات Google OAuth غير مكتملة", 400)
                return json_resp(200, self.sync.complete_google_oauth(qs["code"], qs["state"]))

            # --- Authenticated Endpoints ---
            actor = self.auth.authenticate_token(get_token())

            if method == "POST" and path == "/api/auth/logout":
                self.auth.logout(get_token()); return json_resp(200, {"ok": True})
            if method == "GET" and path == "/api/auth/me":
                return json_resp(200, {"user": actor})
            if method == "GET" and path == "/api/users":
                return json_resp(200, {"items": self.auth.list_users(actor)})
            if method == "POST" and path == "/api/users":
                b = parse_json()
                return json_resp(201, self.auth.create_user(actor, b["email"], b["full_name"], b["password"], b.get("shift", "morning"), b.get("workspaces")))
            m = re.match(r"^/api/users/([^/]+)/revoke-sessions$", path)
            if method == "POST" and m:
                self.auth.revoke_user_sessions(actor, m.group(1)); return json_resp(200, {"ok": True})
            m = re.match(r"^/api/users/([^/]+)/active$", path)
            if method == "PATCH" and m:
                self.auth.set_user_active(actor, m.group(1), bool(parse_json().get("is_active"))); return json_resp(200, {"ok": True})
            if method == "POST" and path == "/api/roles":
                b = parse_json(); return json_resp(201, self.auth.create_custom_role(actor, b["code"], b["name_ar"], b.get("name_en", b["code"]), b.get("permissions", [])))

            # Google OAuth & Multi-Account Connections
            if method == "POST" and path == "/api/google/oauth/start":
                return json_resp(200, self.sync.start_google_oauth(actor))
            if method == "GET" and path == "/api/google/connections":
                return json_resp(200, {"items": self.sync.list_google_connections(actor)})
            m = re.match(r"^/api/google/connections/([^/]+)/spreadsheets$", path)
            if method == "GET" and m:
                return json_resp(200, {"items": self.sync.list_remote_spreadsheets(actor, m.group(1))})

            # Executive & Audit
            if method == "GET" and path == "/api/manager/workspaces":
                return json_resp(200, self.workspaces.workspace_manager_overview(actor))
            if method == "GET" and path == "/api/reports/master":
                return json_resp(200, self.reports.executive_master_report(actor, qs))
            if method == "GET" and path == "/api/audit-logs":
                return json_resp(200, {"items": self.auth.list_audit_logs(actor, qs.get("workspace_id"), int(qs.get("limit", 100)))})

            # Workspaces
            if method == "GET" and path == "/api/workspaces":
                return json_resp(200, {"items": self.workspaces.list_workspaces(actor, qs.get("include_archived") == "1", qs.get("q", ""), qs.get("sort", "pinned"))})
            if method == "POST" and path == "/api/workspaces":
                b = parse_json()
                return json_resp(201, self.workspaces.create_workspace(actor, b.get("name", ""), b.get("description", ""), b.get("color", "#0F6B54"), b.get("icon", "briefcase"), b.get("badge_url", ""), b.get("data_source_type", "google_sheet"), b.get("workflow_settings"), b.get("members"), b.get("clone_from_workspace_id")))
            if method == "POST" and path == "/api/workspaces/import-preview":
                b = parse_json(); return json_resp(200, self.workspaces.preview_import_file(b["filename"], base64.b64decode(b["content_base64"]), b.get("column_mapping")))

            m = re.match(r"^/api/workspaces/([^/]+)$", path)
            if m:
                if method == "PATCH": return json_resp(200, self.workspaces.update_workspace(actor, m.group(1), parse_json()))
                if method == "DELETE": self.workspaces.delete_workspace(actor, m.group(1), parse_json().get("confirm_name", "")); return json_resp(200, {"deleted": True})
            m = re.match(r"^/api/workspaces/([^/]+)/statuses$", path)
            if m:
                if method == "GET": return json_resp(200, {"items": self.orders.list_statuses(actor, m.group(1))})
                if method == "POST": return json_resp(201, self.orders.upsert_status(actor, m.group(1), parse_json()))
            m = re.match(r"^/api/workspaces/([^/]+)/orders$", path)
            if m:
                if method == "GET": return json_resp(200, self.orders.list_orders(actor, m.group(1), qs))
                if method == "POST": return json_resp(201, self.orders.create_order(actor, m.group(1), parse_json()))
            m = re.match(r"^/api/workspaces/([^/]+)/orders/bulk$", path)
            if m and method == "POST":
                b = parse_json(); return json_resp(200, self.orders.bulk_action(actor, m.group(1), b.get("order_ids", []), b.get("action", ""), b.get("value")))
            m = re.match(r"^/api/workspaces/([^/]+)/orders/auto-distribute$", path)
            if m and method == "POST":
                return json_resp(200, self.orders.auto_distribute_orders(actor, m.group(1), parse_json().get("shift")))
            m = re.match(r"^/api/workspaces/([^/]+)/orders/import$", path)
            if m and method == "POST":
                b = parse_json(); return json_resp(200, self.orders.import_orders_file(actor, m.group(1), b["filename"], base64.b64decode(b["content_base64"]), b.get("column_mapping", {}), b.get("skip_duplicates", True)))
            m = re.match(r"^/api/workspaces/([^/]+)/orders/export$", path)
            if m and method == "GET":
                fname, mime, content = self.orders.export_orders(actor, m.group(1), qs.get("format", "csv"), qs.get("only_confirmed") == "1")
                return 200, {**sec_headers, "Content-Type": mime, "Content-Disposition": f'attachment; filename="{fname}"'}, content
            m = re.match(r"^/api/workspaces/([^/]+)/orders/([^/]+)$", path)
            if m:
                wid, oid = m.group(1), m.group(2)
                if method == "GET": return json_resp(200, self.orders.get_order(actor, wid, oid))
                if method == "PATCH": b = parse_json(); return json_resp(200, self.orders.update_order(actor, wid, oid, b, expected_version=b.get("expected_version")))
                if method == "DELETE": self.orders.delete_order(actor, wid, oid); return json_resp(200, {"deleted": True})
            m = re.match(r"^/api/workspaces/([^/]+)/orders/([^/]+)/lock$", path)
            if m:
                if method == "POST": return json_resp(200, self.orders.acquire_lock(actor, m.group(1), m.group(2)))
                if method == "DELETE": self.orders.release_lock(actor, m.group(1), m.group(2)); return json_resp(200, {"unlocked": True})
            m = re.match(r"^/api/workspaces/([^/]+)/orders/([^/]+)/call$", path)
            if m and method == "POST": return json_resp(200, self.orders.log_call_attempt(actor, m.group(1), m.group(2), parse_json().get("outcome", "dialed")))
            m = re.match(r"^/api/workspaces/([^/]+)/orders/([^/]+)/whatsapp$", path)
            if m and method == "POST":
                b = parse_json(); return json_resp(200, self.whatsapp.prepare_message(actor, m.group(1), m.group(2), b.get("template_id"), b.get("status_trigger", "confirm"), b.get("app_target", "business_clone")))
            m = re.match(r"^/api/workspaces/([^/]+)/reports$", path)
            if m and method == "GET": return json_resp(200, self.reports.workspace_report(actor, m.group(1), qs))
            m = re.match(r"^/api/workspaces/([^/]+)/reports/drilldown$", path)
            if m and method == "GET": return json_resp(200, {"items": self.reports.drilldown_orders(actor, m.group(1), qs.get("metric", "all"), qs)})
            m = re.match(r"^/api/workspaces/([^/]+)/reports/export$", path)
            if m and method == "GET":
                fname, mime, content = self.reports.export_report(actor, m.group(1), qs.get("format", "pdf"))
                return 200, {**sec_headers, "Content-Type": mime, "Content-Disposition": f'attachment; filename="{fname}"'}, content
            m = re.match(r"^/api/workspaces/([^/]+)/sync$", path)
            if m and method == "GET": return json_resp(200, self.sync.get_sync_status(actor, m.group(1)))
            m = re.match(r"^/api/workspaces/([^/]+)/sync/sheet$", path)
            if m and method == "POST":
                b = parse_json(); return json_resp(200, self.sync.bind_sheet_to_workspace(actor, m.group(1), b["spreadsheet_id"], b.get("sheet_name", "Sheet1"), b.get("column_mapping", {}), b.get("google_connection_id"), b.get("spreadsheet_name", "")))
            m = re.match(r"^/api/workspaces/([^/]+)/sync/pull$", path)
            if m and method == "POST": return json_resp(200, self.sync.pull_live_from_google_sheet(actor, m.group(1)))
            m = re.match(r"^/api/workspaces/([^/]+)/sync/conflicts/([^/]+)/resolve$", path)
            if m and method == "POST": return json_resp(200, self.sync.resolve_conflict(actor, m.group(1), m.group(2), parse_json().get("resolution", "")))
            m = re.match(r"^/api/workspaces/([^/]+)/sync/offline-batch$", path)
            if m and method == "POST": return json_resp(200, self.sync.process_offline_batch(actor, m.group(1), parse_json().get("mutations", [])))
            m = re.match(r"^/api/workspaces/([^/]+)/whatsapp/templates$", path)
            if m:
                if method == "GET": return json_resp(200, {"items": self.whatsapp.list_templates(actor, m.group(1))})
                if method == "POST": return json_resp(201, self.whatsapp.save_template(actor, m.group(1), parse_json()))
            m = re.match(r"^/api/workspaces/([^/]+)/backups$", path)
            if m and method == "POST": return json_resp(201, self.backups.create_workspace_backup(actor, m.group(1)))
            m = re.match(r"^/api/workspaces/([^/]+)/backups/([^/]+)/restore$", path)
            if m and method == "POST": return json_resp(200, self.backups.restore_workspace_backup(actor, m.group(1), m.group(2)))
            return json_resp(404, {"error": f"المسار غير موجود: {method} {path}"})
        except AuthError as ae:
            return json_resp(ae.status_code, {"error": str(ae)})
        except ValueError as ve:
            return json_resp(400, {"error": str(ve)})
        except KeyError as ke:
            return json_resp(400, {"error": f"حقل مطلوب مفقود: {ke}"})
        except Exception:
            log_event("error", "unhandled_exception", method=method, path=path, trace=traceback.format_exc()[-500:])
            return json_resp(500, {"error": "حدث خطأ داخلي في الخادم"})
        finally:
            if APP_ENV in ("staging", "production"):
                log_event("info", "http_request", method=method, path=path, ip=client_ip, duration_ms=round((time.perf_counter() - t0) * 1000, 2))


def create_server(host: str = "0.0.0.0", port: int = 8080, app: Optional[TaakeedApp] = None) -> ThreadingHTTPServer:
    taakeed = app or TaakeedApp()
    class Handler(BaseHTTPRequestHandler):
        def _handle(self):
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length) if length > 0 else b""
            status, rh, rb = taakeed.dispatch(self.command, self.path, dict(self.headers), body, self.client_address[0])
            self.send_response(status)
            for k, v in rh.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(rb)))
            self.end_headers()
            self.wfile.write(rb)
        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _handle
        def log_message(self, fmt, *args):
            pass
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "8080"))
    log_event("info", "server_start", port=port, env=APP_ENV)
    create_server("0.0.0.0", port).serve_forever()
