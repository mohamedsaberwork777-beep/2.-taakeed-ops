import csv
import io
import json
import uuid
from typing import Any, Dict, List, Optional

import openpyxl

from backend.core.egypt_domain import (
    DEFAULT_WORKSPACE_STATUSES, auto_map_headers, map_status_to_code,
    normalize_egypt_phone, normalize_governorate, parse_num, validate_order_fields,
)
from backend.core.security import sanitize_text, utc_iso, validate_upload
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService

DEFAULT_WA_TEMPLATES = [
    ("تأكيد الطلب المبدئي", "confirm", "أهلاً {title}{name}\nنؤكد مع حضرتك تفاصيل الطلب:\n- العرض: {offer}\n- الكمية: {qty}\n- الإجمالي: {cost} ج.م\n- العنوان: {gov} - {address}\nهل نؤكد الطلب للشحن؟", 1),
    ("متابعة عدم الرد", "no_answer", "أهلاً {title}{name}\nحاولنا التواصل مع حضرتك لتأكيد طلبك ({offer} - {cost} ج.م) ولم نتمكن من الوصول.\nبرجاء تأكيد الطلب والعنوان لسرعة الشحن.", 1),
    ("تأكيد الشحن النهائي", "confirmed", "أهلاً {title}{name}\nتم تأكيد طلب حضرتك بنجاح ({offer} - {cost} ج.م).\nسيتواصل معك مندوب الشحن قبل التسليم.", 0),
]

class WorkspaceService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def list_workspaces(self, actor: Dict[str, Any], include_archived: bool = False, search: str = "", sort_by: str = "pinned") -> List[Dict[str, Any]]:
        conn = self.db.connect()
        if actor.get("is_org_owner"):
            ws_rows = conn.execute("SELECT * FROM workspaces WHERE org_id = ? AND (? = 1 OR is_archived = 0)", (actor["org_id"], 1 if include_archived else 0)).fetchall()
        else:
            ws_rows = conn.execute(
                "SELECT w.* FROM workspaces w JOIN workspace_memberships wm ON wm.workspace_id = w.id WHERE w.org_id = ? AND wm.user_id = ? AND (? = 1 OR w.is_archived = 0)",
                (actor["org_id"], actor["id"], 1 if include_archived else 0),
            ).fetchall()

        results = []
        q = search.strip().lower()
        for w in ws_rows:
            if q and q not in w["name"].lower() and q not in (w["description"] or "").lower():
                continue
            wid = w["id"]
            stats = conn.execute(
                """SELECT COUNT(*) AS total_orders,
                     SUM(CASE WHEN status_code IN ('confirmed','delivered') THEN 1 ELSE 0 END) AS confirmed_orders,
                     SUM(CASE WHEN status_code NOT IN ('duplicate','delayed') THEN 1 ELSE 0 END) AS net_base,
                     SUM(CASE WHEN status_code = 'new' THEN 1 ELSE 0 END) AS pending_orders,
                     COALESCE(SUM(CASE WHEN status_code IN ('confirmed','delivered') THEN order_value ELSE 0 END), 0) AS confirmed_value
                   FROM orders WHERE workspace_id = ?""",
                (wid,),
            ).fetchone()
            emp_cnt = conn.execute("SELECT COUNT(*) AS c FROM workspace_memberships WHERE workspace_id = ?", (wid,)).fetchone()["c"]
            sc = conn.execute("SELECT spreadsheet_id, spreadsheet_name, sheet_name, last_sync_at, last_sync_status, last_error_message FROM sheet_connections WHERE workspace_id = ?", (wid,)).fetchone()
            total = int(stats["total_orders"] or 0)
            conf = int(stats["confirmed_orders"] or 0)
            net = int(stats["net_base"] or 0)
            results.append({
                "id": wid, "name": w["name"], "description": w["description"], "color": w["color"],
                "icon": w["icon"], "badge_url": w["badge_url"], "data_source_type": w["data_source_type"],
                "is_pinned": bool(w["is_pinned"]), "is_archived": bool(w["is_archived"]),
                "total_orders": total, "confirmed_orders": conf, "pending_orders": int(stats["pending_orders"] or 0),
                "confirmation_rate": round((conf * 100.0) / net, 1) if net > 0 else 0.0,
                "confirmed_value": float(stats["confirmed_value"] or 0), "employees_count": emp_cnt,
                "sync_status": sc["last_sync_status"] if sc else "not_connected",
                "connection_status": "connected" if sc else "manual_only",
                "sheet_name": sc["sheet_name"] if sc else "", "last_sync_at": sc["last_sync_at"] if sc else None,
                "last_error": sc["last_error_message"] if sc else "",
                "last_activity_at": w["last_activity_at"] or w["updated_at"], "updated_at": w["updated_at"],
                "workflow_settings": json.loads(w["workflow_settings_json"] or "{}"),
            })
        if sort_by == "orders":
            results.sort(key=lambda x: (-int(x["is_pinned"]), -x["total_orders"]))
        elif sort_by == "rate":
            results.sort(key=lambda x: (-int(x["is_pinned"]), -x["confirmation_rate"]))
        else:
            results.sort(key=lambda x: int(x["is_pinned"]), reverse=True)
        return results

    def create_workspace(self, actor: Dict[str, Any], name: str, description: str = "", color: str = "#0F6B54", icon: str = "briefcase", badge_url: str = "", data_source_type: str = "google_sheet", workflow_settings: Optional[Dict[str, Any]] = None, member_assignments: Optional[List[Dict[str, str]]] = None, clone_from_workspace_id: Optional[str] = None) -> Dict[str, Any]:
        self.auth.require_org_permission(actor, "workspace.create")
        if not str(name or "").strip():
            raise AuthError("اسم مساحة العمل مطلوب", 400)
        wid = str(uuid.uuid4())
        wf = {"dup_window_days": 5, "default_box_price": 999, "auto_wa_on_noans": True, "lock_ttl_seconds": 300, "sla_delay_minutes": 120}
        if workflow_settings:
            wf.update(workflow_settings)
        with self.db.transaction() as c:
            if clone_from_workspace_id:
                self.auth.require_workspace_permission(actor, clone_from_workspace_id, "workspace.view")
                src = c.execute("SELECT * FROM workspaces WHERE id = ?", (clone_from_workspace_id,)).fetchone()
                if src:
                    wf = json.loads(src["workflow_settings_json"] or "{}")
            c.execute(
                "INSERT INTO workspaces(id, org_id, name, description, color, icon, badge_url, data_source_type, workflow_settings_json, last_activity_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (wid, actor["org_id"], sanitize_text(name, 120), sanitize_text(description, 400), sanitize_text(color, 20), sanitize_text(icon, 40), sanitize_text(badge_url, 250), sanitize_text(data_source_type, 32), json.dumps(wf, ensure_ascii=False), utc_iso(), actor["id"]),
            )
            if clone_from_workspace_id:
                for st in c.execute("SELECT * FROM workspace_statuses WHERE workspace_id = ?", (clone_from_workspace_id,)).fetchall():
                    c.execute("INSERT INTO workspace_statuses(id, workspace_id, code, label_ar, category, color_token, requires_note, counts_in_net_base, allowed_transitions_json, sort_order, is_active) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (str(uuid.uuid4()), wid, st["code"], st["label_ar"], st["category"], st["color_token"], st["requires_note"], st["counts_in_net_base"], st["allowed_transitions_json"], st["sort_order"], st["is_active"]))
                for tpl in c.execute("SELECT * FROM whatsapp_templates WHERE workspace_id = ?", (clone_from_workspace_id,)).fetchall():
                    c.execute("INSERT INTO whatsapp_templates(id, workspace_id, name, status_trigger, body_template, gender_aware, is_default) VALUES (?, ?, ?, ?, ?, ?, ?)", (str(uuid.uuid4()), wid, tpl["name"], tpl["status_trigger"], tpl["body_template"], tpl["gender_aware"], tpl["is_default"]))
            else:
                for code, label, cat, col, req_note, in_net, trans, order_i in DEFAULT_WORKSPACE_STATUSES:
                    c.execute("INSERT INTO workspace_statuses(id, workspace_id, code, label_ar, category, color_token, requires_note, counts_in_net_base, allowed_transitions_json, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (str(uuid.uuid4()), wid, code, label, cat, col, req_note, in_net, trans, order_i))
                for tname, trig, body, is_def in DEFAULT_WA_TEMPLATES:
                    c.execute("INSERT INTO whatsapp_templates(id, workspace_id, name, status_trigger, body_template, gender_aware, is_default) VALUES (?, ?, ?, ?, ?, 1, ?)", (str(uuid.uuid4()), wid, tname, trig, body, is_def))
            owner_role = c.execute("SELECT id FROM roles WHERE org_id = ? AND code = 'owner'", (actor["org_id"],)).fetchone()
            if owner_role:
                c.execute("INSERT OR IGNORE INTO workspace_memberships(id, workspace_id, user_id, role_id) VALUES (?, ?, ?, ?)", (str(uuid.uuid4()), wid, actor["id"], owner_role["id"]))
            for m in (member_assignments or []):
                r = c.execute("SELECT id FROM roles WHERE org_id = ? AND code = ?", (actor["org_id"], m.get("role_code", "agent"))).fetchone()
                if r:
                    c.execute("INSERT OR REPLACE INTO workspace_memberships(id, workspace_id, user_id, role_id) VALUES (?, ?, ?, ?)", (str(uuid.uuid4()), wid, m["user_id"], r["id"]))
            self.auth._audit(c, actor["org_id"], wid, actor["id"], actor["full_name"], "workspace.create", "workspace", wid, None, {"name": name, "cloned_from": clone_from_workspace_id})
        return {"id": wid, "name": name, "color": color, "icon": icon, "workflow_settings": wf}

    def update_workspace(self, actor: Dict[str, Any], workspace_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.edit")
        allowed = {"name", "description", "color", "icon", "badge_url", "is_pinned", "is_archived"}
        fields, vals = [], []
        for k, v in updates.items():
            if k in allowed:
                fields.append(f"{k} = ?")
                vals.append(int(bool(v)) if k.startswith("is_") else sanitize_text(v, 300))
        if "workflow_settings" in updates and isinstance(updates["workflow_settings"], dict):
            fields.append("workflow_settings_json = ?")
            vals.append(json.dumps(updates["workflow_settings"], ensure_ascii=False))
        if not fields:
            return {"id": workspace_id, "updated": False}
        fields.append("updated_at = ?")
        vals.extend([utc_iso(), workspace_id])
        with self.db.transaction() as c:
            c.execute(f"UPDATE workspaces SET {', '.join(fields)} WHERE id = ?", vals)
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "workspace.update", "workspace", workspace_id, None, updates)
        return {"id": workspace_id, "updated": True}

    def delete_workspace(self, actor: Dict[str, Any], workspace_id: str, confirm_name: str):
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.delete")
        ws = self.db.connect().execute("SELECT name FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws:
            raise AuthError("مساحة العمل غير موجودة", 404)
        if ws["name"].strip() != str(confirm_name or "").strip():
            raise AuthError("يجب كتابة اسم مساحة العمل بدقة لتأكيد الحذف", 400)
        with self.db.transaction() as c:
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "workspace.delete", "workspace", workspace_id, {"name": ws["name"]}, None)
            c.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))

    def preview_import_file(self, filename: str, content_bytes: bytes, custom_mapping: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        clean_name = validate_upload(filename, content_bytes)
        matrix = self._parse_tabular_bytes(clean_name, content_bytes)
        if not matrix:
            raise AuthError("الملف لا يحتوي على صفوف صالحة", 400)
        best_idx, best_score = 0, -1
        for i in range(min(10, len(matrix))):
            mapped = auto_map_headers([str(x or "") for x in matrix[i]])
            score = len(mapped) * 2 + (3 if "phone_raw" in mapped.values() else 0)
            if score > best_score:
                best_score, best_idx = score, i
        headers = [str(c or "").replace("\ufeff", "").strip() for c in matrix[best_idx]]
        mapping = custom_mapping if custom_mapping else auto_map_headers(headers)
        preview_rows, issues_count, valid_count, total_data_rows = [], 0, 0, 0
        for r_idx in range(best_idx + 1, len(matrix)):
            row = matrix[r_idx]
            if not any(str(c or "").strip() for c in row):
                continue
            total_data_rows += 1
            raw_obj = {headers[c]: (str(row[c]).strip() if c < len(row) and row[c] is not None else "") for c in range(len(headers)) if headers[c]}
            mapped_obj: Dict[str, Any] = {}
            for src_col, target_field in mapping.items():
                val = raw_obj.get(src_col, "")
                if target_field and (target_field not in mapped_obj or (not mapped_obj[target_field] and val)):
                    mapped_obj[target_field] = val
            gov_norm, gov_auto = normalize_governorate(mapped_obj.get("governorate", ""))
            qty = max(1, int(parse_num(mapped_obj.get("quantity", 1), 1)))
            val_num = parse_num(mapped_obj.get("order_value", 0), 0.0)
            issues = validate_order_fields(mapped_obj.get("customer_name", ""), mapped_obj.get("phone_raw", ""), gov_norm, mapped_obj.get("address", ""), qty, val_num)
            if issues: issues_count += 1
            else: valid_count += 1
            if len(preview_rows) < 25:
                preview_rows.append({
                    "row_num": r_idx + 1, "customer_name": mapped_obj.get("customer_name", ""),
                    "phone": normalize_egypt_phone(mapped_obj.get("phone_raw", ""))[0] or mapped_obj.get("phone_raw", ""),
                    "governorate": gov_norm, "gov_auto_fixed": gov_auto, "address": mapped_obj.get("address", ""),
                    "quantity": qty, "order_value": val_num, "status_code": map_status_to_code(mapped_obj.get("status_code", "")), "issues": issues,
                })
        return {"filename": clean_name, "headers": [h for h in headers if h], "suggested_mapping": mapping, "total_rows": total_data_rows, "valid_rows": valid_count, "rows_with_issues": issues_count, "preview": preview_rows}

    def workspace_manager_overview(self, actor: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_org_permission(actor, "workspace.manage_all")
        ws_list = self.list_workspaces(actor, include_archived=True)
        conn = self.db.connect()
        total_users = conn.execute("SELECT COUNT(*) AS c FROM users WHERE org_id = ? AND is_active = 1", (actor["org_id"],)).fetchone()["c"]
        for w in ws_list:
            b = conn.execute("SELECT COALESCE(SUM(LENGTH(customer_name)+LENGTH(address)+LENGTH(notes)+LENGTH(custom_fields_json)+180), 0) AS b FROM orders WHERE workspace_id = ?", (w["id"],)).fetchone()["b"]
            w["estimated_data_kb"] = round(b / 1024.0, 2)
        return {
            "total_workspaces": len(ws_list), "active_workspaces": sum(1 for w in ws_list if not w["is_archived"]),
            "total_orders_all": sum(w["total_orders"] for w in ws_list), "total_confirmed_all": sum(w["confirmed_orders"] for w in ws_list),
            "total_users": total_users,
            "sync_error_workspaces": [w for w in ws_list if w["sync_status"] == "error"],
            "inactive_workspaces": [w for w in ws_list if w["total_orders"] == 0 or w["is_archived"]],
            "low_performance_workspaces": [w for w in ws_list if w["total_orders"] >= 5 and w["confirmation_rate"] < 45.0],
            "workspaces": ws_list,
        }

    def _parse_tabular_bytes(self, filename: str, data: bytes) -> List[List[Any]]:
        if filename.lower().endswith((".xlsx", ".xls")):
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            return [list(r) for r in wb.active.iter_rows(values_only=True)]
        try: text = data.decode("utf-8-sig")
        except UnicodeDecodeError: text = data.decode("cp1256", errors="replace")
        first = next((l for l in text.splitlines() if l.strip()), "")
        delim = "\t" if first.count("\t") > first.count(",") else (";" if first.count(";") > first.count(",") else ",")
        return list(csv.reader(io.StringIO(text), delimiter=delim))
