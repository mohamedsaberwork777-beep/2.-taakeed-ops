import csv
import io
import json
import queue
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

from backend.config import ORDER_LOCK_TTL_SECONDS
from backend.core.egypt_domain import duplicate_signature, map_status_to_code, normalize_egypt_phone, normalize_governorate, parse_num, validate_order_fields
from backend.core.security import safe_csv_cell, sanitize_text, utc_iso, utc_now, validate_upload
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService

class RealtimeBroker:
    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers: Dict[str, List[queue.Queue]] = {}
    def subscribe(self, workspace_id: str) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.setdefault(workspace_id, []).append(q)
        return q
    def unsubscribe(self, workspace_id: str, q: queue.Queue):
        with self._lock:
            lst = self._subscribers.get(workspace_id, [])
            if q in lst: lst.remove(q)
    def publish(self, workspace_id: str, event_type: str, data: Dict[str, Any]):
        payload = {"type": event_type, "workspace_id": workspace_id, "ts": utc_iso(), "data": data}
        with self._lock:
            for q in list(self._subscribers.get(workspace_id, [])):
                try: q.put_nowait(payload)
                except queue.Full: pass

class OrderService:
    def __init__(self, db: Database, auth: AuthService, broker: Optional[RealtimeBroker] = None):
        self.db = db
        self.auth = auth
        self.broker = broker or RealtimeBroker()

    def _today_str(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _workspace_workflow(self, conn, workspace_id: str) -> Dict[str, Any]:
        row = conn.execute("SELECT workflow_settings_json FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not row: raise AuthError("مساحة العمل غير موجودة", 404)
        return json.loads(row["workflow_settings_json"] or "{}")

    def list_statuses(self, actor: Dict[str, Any], workspace_id: str) -> List[Dict[str, Any]]:
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.view")
        rows = self.db.connect().execute("SELECT * FROM workspace_statuses WHERE workspace_id = ? AND is_active = 1 ORDER BY sort_order ASC", (workspace_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["allowed_transitions"] = json.loads(d.pop("allowed_transitions_json") or '["*"]')
            d["requires_note"] = bool(d["requires_note"])
            d["counts_in_net_base"] = bool(d["counts_in_net_base"])
            out.append(d)
        return out

    def upsert_status(self, actor: Dict[str, Any], workspace_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.edit")
        code = sanitize_text(payload.get("code", ""), 40)
        label_ar = sanitize_text(payload.get("label_ar", ""), 60)
        if not code or not label_ar: raise AuthError("كود الحالة والاسم العربي مطلوبان", 400)
        category = sanitize_text(payload.get("category", "other"), 32)
        color_token = sanitize_text(payload.get("color_token", "neutral"), 32)
        req_note = 1 if payload.get("requires_note") else 0
        in_net = 0 if payload.get("counts_in_net_base") is False else 1
        transitions = json.dumps(payload.get("allowed_transitions", ["*"]), ensure_ascii=False)
        sort_order = int(payload.get("sort_order", 50))
        sid = str(uuid.uuid4())
        with self.db.transaction() as c:
            existing = c.execute("SELECT id FROM workspace_statuses WHERE workspace_id = ? AND code = ?", (workspace_id, code)).fetchone()
            if existing:
                sid = existing["id"]
                c.execute("UPDATE workspace_statuses SET label_ar=?, category=?, color_token=?, requires_note=?, counts_in_net_base=?, allowed_transitions_json=?, sort_order=?, is_active=1 WHERE id=?", (label_ar, category, color_token, req_note, in_net, transitions, sort_order, sid))
            else:
                c.execute("INSERT INTO workspace_statuses(id, workspace_id, code, label_ar, category, color_token, requires_note, counts_in_net_base, allowed_transitions_json, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (sid, workspace_id, code, label_ar, category, color_token, req_note, in_net, transitions, sort_order))
        return {"id": sid, "code": code, "label_ar": label_ar}

    def create_order(self, actor: Dict[str, Any], workspace_id: str, data: Dict[str, Any], source: str = "manual") -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        oid = str(uuid.uuid4())
        now_s = utc_iso()
        with self.db.transaction() as c:
            wf = self._workspace_workflow(c, workspace_id)
            row = self._prepare_order_row(c, workspace_id, oid, data, wf, source, now_s)
            self._insert_prepared_order(c, row)
            self._upsert_customer(c, workspace_id, row["phone_normalized"], row["customer_name"], row["governorate"], row["status_code"], now_s)
            c.execute("INSERT INTO order_activities(order_id, workspace_id, user_id, activity_type, payload_json) VALUES (?, ?, ?, 'create', ?)", (oid, workspace_id, actor["id"], json.dumps({"source": source}, ensure_ascii=False)))
            c.execute("UPDATE workspaces SET last_activity_at = ?, updated_at = ? WHERE id = ?", (now_s, now_s, workspace_id))
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "order.create", "order", oid, None, {"customer_name": row["customer_name"], "status": row["status_code"]}, source)
        self.broker.publish(workspace_id, "order.created", {"order_id": oid, "status_code": row["status_code"]})
        return self.get_order(actor, workspace_id, oid)

    def _prepare_order_row(self, conn, workspace_id: str, oid: str, data: Dict[str, Any], wf: Dict[str, Any], source: str, now_s: str) -> Dict[str, Any]:
        name = sanitize_text(data.get("customer_name", ""), 160)
        phone_raw = sanitize_text(data.get("phone_raw", ""), 40)
        phone_norm, _ = normalize_egypt_phone(phone_raw)
        gov_orig = sanitize_text(data.get("governorate", ""), 120)
        gov_norm, gov_fixed = normalize_governorate(gov_orig)
        address = sanitize_text(data.get("address", ""), 500)
        offer = sanitize_text(data.get("offer_name", ""), 200)
        products = sanitize_text(data.get("products_summary", offer), 300)
        qty = max(1, int(parse_num(data.get("quantity", 1), 1)))
        val = float(parse_num(data.get("order_value", wf.get("default_box_price", 999) * qty), 0.0))
        order_date = sanitize_text(data.get("order_date", ""), 10) or self._today_str()
        if len(order_date) != 10 or order_date[4] != "-":
            order_date = self._today_str()
        status_code = map_status_to_code(data.get("status_code", "new")) if data.get("status_code") else "new"
        notes = sanitize_text(data.get("notes", ""), 600)
        internal_notes = sanitize_text(data.get("internal_notes", ""), 600)
        priority = int(data.get("priority", 2))
        if priority not in (1, 2, 3): priority = 2
        cf = data.get("custom_fields", {})
        if not isinstance(cf, dict): cf = {}
        issues = validate_order_fields(name, phone_raw, gov_norm, address, qty, val)
        dup_sig = duplicate_signature(phone_raw, offer, qty, val)
        dup_window = int(wf.get("dup_window_days", 5))
        is_dup = 0
        if phone_norm:
            try:
                od = datetime.strptime(order_date, "%Y-%m-%d")
                min_d, max_d = (od - timedelta(days=dup_window)).strftime("%Y-%m-%d"), (od + timedelta(days=dup_window)).strftime("%Y-%m-%d")
            except Exception:
                min_d, max_d = order_date, order_date
            if conn.execute("SELECT id FROM orders WHERE workspace_id = ? AND duplicate_signature = ? AND order_date BETWEEN ? AND ? LIMIT 1", (workspace_id, dup_sig, min_d, max_d)).fetchone():
                is_dup = 1
                status_code = "duplicate"
        return {
            "id": oid, "workspace_id": workspace_id, "external_order_id": sanitize_text(data.get("external_order_id", ""), 80),
            "customer_name": name, "phone_raw": phone_raw, "phone_normalized": phone_norm, "governorate": gov_norm,
            "governorate_orig": gov_orig if gov_fixed else "", "address": address, "products_summary": products,
            "offer_name": offer, "quantity": qty, "order_value": val, "source": sanitize_text(data.get("source", source), 40),
            "order_date": order_date, "status_code": status_code, "assigned_user_id": data.get("assigned_user_id"),
            "priority": priority, "notes": notes, "internal_notes": internal_notes,
            "custom_fields_json": json.dumps(cf, ensure_ascii=False), "is_duplicate_locked": is_dup,
            "duplicate_signature": dup_sig, "has_data_issues": 1 if (issues and not is_dup) else 0,
            "data_issues_json": json.dumps(issues, ensure_ascii=False), "sheet_row_number": data.get("sheet_row_number"),
            "confirmed_at": now_s if status_code in ("confirmed", "delivered") else None, "created_at": now_s, "updated_at": now_s,
        }

    def _insert_prepared_order(self, conn, r: Dict[str, Any]):
        conn.execute(
            """INSERT INTO orders(
                id, workspace_id, external_order_id, customer_name, phone_raw, phone_normalized,
                governorate, governorate_orig, address, products_summary, offer_name, quantity,
                order_value, source, order_date, status_code, assigned_user_id, priority,
                notes, internal_notes, custom_fields_json, is_duplicate_locked, duplicate_signature,
                has_data_issues, data_issues_json, sheet_row_number, confirmed_at, created_at, updated_at
            ) VALUES (
                :id, :workspace_id, :external_order_id, :customer_name, :phone_raw, :phone_normalized,
                :governorate, :governorate_orig, :address, :products_summary, :offer_name, :quantity,
                :order_value, :source, :order_date, :status_code, :assigned_user_id, :priority,
                :notes, :internal_notes, :custom_fields_json, :is_duplicate_locked, :duplicate_signature,
                :has_data_issues, :data_issues_json, :sheet_row_number, :confirmed_at, :created_at, :updated_at
            )""", r,
        )

    def _upsert_customer(self, conn, workspace_id: str, phone_norm: str, name: str, gov: str, status_code: str, now_s: str):
        if not phone_norm: return
        ex = conn.execute("SELECT id FROM customers WHERE workspace_id = ? AND phone_normalized = ?", (workspace_id, phone_norm)).fetchone()
        inc_conf = 1 if status_code in ("confirmed", "delivered") else 0
        inc_rej = 1 if status_code in ("rejected", "cancelled") else 0
        if ex:
            conn.execute("UPDATE customers SET display_name = CASE WHEN ? != '' THEN ? ELSE display_name END, governorate = CASE WHEN ? != '' THEN ? ELSE governorate END, total_orders = total_orders + 1, confirmed_orders = confirmed_orders + ?, rejected_orders = rejected_orders + ?, last_order_at = ?, updated_at = ? WHERE id = ?", (name, name, gov, gov, inc_conf, inc_rej, now_s, now_s, ex["id"]))
        else:
            conn.execute("INSERT INTO customers(id, workspace_id, phone_normalized, display_name, governorate, total_orders, confirmed_orders, rejected_orders, last_order_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)", (str(uuid.uuid4()), workspace_id, phone_norm, name, gov, inc_conf, inc_rej, now_s))

    def get_order(self, actor: Dict[str, Any], workspace_id: str, order_id: str) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.view")
        conn = self.db.connect()
        row = conn.execute("SELECT o.*, u.full_name AS assigned_user_name, lu.full_name AS locked_by_name FROM orders o LEFT JOIN users u ON u.id = o.assigned_user_id LEFT JOIN users lu ON lu.id = o.locked_by_user_id WHERE o.id = ? AND o.workspace_id = ?", (order_id, workspace_id)).fetchone()
        if not row: raise AuthError("الأوردر غير موجود في مساحة العمل هذه", 404)
        d = self._hydrate_order(dict(row))
        d["history"] = [dict(h) for h in conn.execute("SELECT h.*, u.full_name AS user_name FROM order_status_history h LEFT JOIN users u ON u.id = h.changed_by_user_id WHERE h.order_id = ? AND h.workspace_id = ? ORDER BY h.id DESC LIMIT 30", (order_id, workspace_id)).fetchall()]
        d["activities"] = [dict(a) for a in conn.execute("SELECT a.*, u.full_name AS user_name FROM order_activities a LEFT JOIN users u ON u.id = a.user_id WHERE a.order_id = ? AND a.workspace_id = ? ORDER BY a.id DESC LIMIT 30", (order_id, workspace_id)).fetchall()]
        d["customer_history"] = [dict(x) for x in conn.execute("SELECT id, order_date, offer_name, order_value, status_code FROM orders WHERE workspace_id = ? AND phone_normalized = ? AND id != ? ORDER BY order_date DESC LIMIT 10", (workspace_id, d["phone_normalized"], order_id)).fetchall()] if d["phone_normalized"] else []
        return d

    def _hydrate_order(self, d: Dict[str, Any]) -> Dict[str, Any]:
        d["custom_fields"] = json.loads(d.pop("custom_fields_json", "{}") or "{}")
        d["data_issues"] = json.loads(d.pop("data_issues_json", "[]") or "[]")
        d["is_duplicate_locked"] = bool(d.get("is_duplicate_locked"))
        d["has_data_issues"] = bool(d.get("has_data_issues"))
        d["is_locked"] = bool(d.get("locked_by_user_id") and d.get("lock_expires_at") and d["lock_expires_at"] > utc_iso())
        return d

    def list_orders(self, actor: Dict[str, Any], workspace_id: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.view")
        f = filters or {}
        where, params = ["o.workspace_id = ?"], [workspace_id]
        if f.get("order_date"): where.append("o.order_date = ?"); params.append(f["order_date"])
        if f.get("date_from"): where.append("o.order_date >= ?"); params.append(f["date_from"])
        if f.get("date_to"): where.append("o.order_date <= ?"); params.append(f["date_to"])
        if f.get("status_code"):
            st = f["status_code"]
            if st == "review": where.append("o.status_code IN ('no_answer','hold','needs_review')")
            elif st == "check": where.append("o.has_data_issues = 1 AND o.is_duplicate_locked = 0")
            elif st != "all": where.append("o.status_code = ?"); params.append(st)
        if f.get("assigned_user_id"):
            if f["assigned_user_id"] == "unassigned": where.append("o.assigned_user_id IS NULL")
            else: where.append("o.assigned_user_id = ?"); params.append(f["assigned_user_id"])
        if f.get("governorate"): where.append("o.governorate = ?"); params.append(f["governorate"])
        if f.get("source"): where.append("o.source = ?"); params.append(f["source"])
        if f.get("priority"): where.append("o.priority = ?"); params.append(int(f["priority"]))
        if f.get("q"):
            q = f"%{f['q'].strip()}%"
            where.append("(o.customer_name LIKE ? OR o.phone_normalized LIKE ? OR o.phone_raw LIKE ? OR o.governorate LIKE ? OR o.address LIKE ? OR o.external_order_id LIKE ?)")
            params.extend([q] * 6)
        page, page_size = max(1, int(f.get("page", 1))), min(200, max(1, int(f.get("page_size", 50))))
        order_by = "o.priority ASC, o.created_at DESC" if f.get("sort") == "priority" else "o.created_at DESC"
        conn = self.db.connect()
        where_sql = " AND ".join(where)
        total = conn.execute(f"SELECT COUNT(*) AS c FROM orders o WHERE {where_sql}", params).fetchone()["c"]
        rows = conn.execute(f"SELECT o.*, u.full_name AS assigned_user_name, lu.full_name AS locked_by_name FROM orders o LEFT JOIN users u ON u.id = o.assigned_user_id LEFT JOIN users lu ON lu.id = o.locked_by_user_id WHERE {where_sql} ORDER BY {order_by} LIMIT ? OFFSET ?", params + [page_size, (page - 1) * page_size]).fetchall()
        return {"total": total, "page": page, "page_size": page_size, "items": [self._hydrate_order(dict(r)) for r in rows]}

    def acquire_lock(self, actor: Dict[str, Any], workspace_id: str, order_id: str, ttl_seconds: Optional[int] = None) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        now = utc_now()
        now_s = utc_iso(now)
        with self.db.transaction() as c:
            wf = self._workspace_workflow(c, workspace_id)
            exp_s = utc_iso(now + timedelta(seconds=int(ttl_seconds or wf.get("lock_ttl_seconds", ORDER_LOCK_TTL_SECONDS))))
            o = c.execute("SELECT locked_by_user_id, lock_expires_at FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id)).fetchone()
            if not o: raise AuthError("الأوردر غير موجود", 404)
            if o["locked_by_user_id"] and o["locked_by_user_id"] != actor["id"] and o["lock_expires_at"] and o["lock_expires_at"] > now_s:
                raise AuthError("الأوردر محجوز حاليًا بواسطة موظف آخر", 409)
            c.execute("UPDATE orders SET locked_by_user_id = ?, lock_expires_at = ? WHERE id = ? AND workspace_id = ?", (actor["id"], exp_s, order_id, workspace_id))
        self.broker.publish(workspace_id, "order.locked", {"order_id": order_id, "user_id": actor["id"], "expires_at": exp_s})
        return {"order_id": order_id, "locked_by": actor["id"], "lock_expires_at": exp_s}

    def release_lock(self, actor: Dict[str, Any], workspace_id: str, order_id: str, force: bool = False):
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        with self.db.transaction() as c:
            o = c.execute("SELECT locked_by_user_id FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id)).fetchone()
            if not o: raise AuthError("الأوردر غير موجود", 404)
            if o["locked_by_user_id"] and o["locked_by_user_id"] != actor["id"] and not force:
                raise AuthError("لا يمكنك تحرير حجز موظف آخر", 403)
            c.execute("UPDATE orders SET locked_by_user_id = NULL, lock_expires_at = NULL WHERE id = ? AND workspace_id = ?", (order_id, workspace_id))

    def update_order(self, actor: Dict[str, Any], workspace_id: str, order_id: str, updates: Dict[str, Any], expected_version: Optional[int] = None, source: str = "web") -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        now = utc_now()
        now_s = utc_iso(now)
        with self.db.transaction() as c:
            o = c.execute("SELECT * FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id)).fetchone()
            if not o: raise AuthError("الأوردر غير موجود في مساحة العمل هذه", 404)
            if o["is_duplicate_locked"] and not updates.get("unlock_duplicate"): raise AuthError("الأوردر مقفل تلقائيًا كمكرر", 409)
            if o["locked_by_user_id"] and o["locked_by_user_id"] != actor["id"] and o["lock_expires_at"] and o["lock_expires_at"] > now_s:
                raise AuthError("تعارض تعديل: الأوردر محجوز قيد المعالجة بواسطة موظف آخر", 409)
            if expected_version is not None and int(expected_version) != int(o["version"]):
                raise AuthError("تم تعديل الأوردر بواسطة مستخدم آخر. يرجى التحديث والمحاولة مجددًا.", 409)
            old_status = o["status_code"]
            new_status = updates.get("status_code", old_status)
            if new_status != old_status:
                st_cur = c.execute("SELECT allowed_transitions_json FROM workspace_statuses WHERE workspace_id = ? AND code = ?", (workspace_id, old_status)).fetchone()
                st_new = c.execute("SELECT * FROM workspace_statuses WHERE workspace_id = ? AND code = ? AND is_active = 1", (workspace_id, new_status)).fetchone()
                if not st_new: raise AuthError(f"الحالة غير معرفة في مساحة العمل: {new_status}", 400)
                if st_cur:
                    allowed_t = json.loads(st_cur["allowed_transitions_json"] or '["*"]')
                    if "*" not in allowed_t and new_status not in allowed_t:
                        raise AuthError(f"الانتقال من ({old_status}) إلى ({new_status}) غير مسموح وفق قواعد مساحة العمل", 400)

            name = sanitize_text(updates.get("customer_name", o["customer_name"]), 160)
            phone_raw = sanitize_text(updates.get("phone_raw", o["phone_raw"]), 40)
            phone_norm, _ = normalize_egypt_phone(phone_raw)
            gov_norm, _ = normalize_governorate(sanitize_text(updates.get("governorate", o["governorate"]), 120))
            address = sanitize_text(updates.get("address", o["address"]), 500)
            offer = sanitize_text(updates.get("offer_name", o["offer_name"]), 200)
            qty = max(1, int(parse_num(updates.get("quantity", o["quantity"]), o["quantity"])))
            val = float(parse_num(updates.get("order_value", o["order_value"]), o["order_value"]))
            notes = sanitize_text(updates.get("notes", o["notes"]), 600)
            internal_notes = sanitize_text(updates.get("internal_notes", o["internal_notes"]), 600)
            priority = int(updates.get("priority", o["priority"]))
            follow_up_at = updates.get("follow_up_at", o["follow_up_at"])
            gender_override = sanitize_text(updates.get("gender_override", o["gender_override"]), 4)
            cf_json = json.dumps(updates["custom_fields"], ensure_ascii=False) if isinstance(updates.get("custom_fields"), dict) else o["custom_fields_json"]
            issues = validate_order_fields(name, phone_raw, gov_norm, address, qty, val)
            new_ver = int(o["version"]) + 1
            confirmed_at = o["confirmed_at"]
            proc_sec = o["processing_seconds"]
            if new_status in ("confirmed", "delivered") and not confirmed_at:
                confirmed_at = now_s
                try:
                    proc_sec = max(1, int((now - datetime.strptime(o["created_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)).total_seconds()))
                except Exception:
                    proc_sec = None

            c.execute(
                """UPDATE orders SET customer_name=?, phone_raw=?, phone_normalized=?, governorate=?, address=?,
                     offer_name=?, quantity=?, order_value=?, status_code=?, notes=?, internal_notes=?,
                     priority=?, follow_up_at=?, gender_override=?, custom_fields_json=?,
                     has_data_issues=?, data_issues_json=?, version=?, confirmed_at=?, processing_seconds=?,
                     locked_by_user_id=NULL, lock_expires_at=NULL, updated_at=? WHERE id=? AND workspace_id=?""",
                (name, phone_raw, phone_norm, gov_norm, address, offer, qty, val, new_status, notes, internal_notes, priority, follow_up_at, gender_override, cf_json, 1 if issues else 0, json.dumps(issues, ensure_ascii=False), new_ver, confirmed_at, proc_sec, now_s, order_id, workspace_id),
            )
            if new_status != old_status:
                c.execute("INSERT INTO order_status_history(order_id, workspace_id, changed_by_user_id, old_status, new_status, note, source) VALUES (?, ?, ?, ?, ?, ?, ?)", (order_id, workspace_id, actor["id"], old_status, new_status, notes, source))
                c.execute("INSERT INTO order_activities(order_id, workspace_id, user_id, activity_type, payload_json) VALUES (?, ?, ?, 'status', ?)", (order_id, workspace_id, actor["id"], json.dumps({"from": old_status, "to": new_status}, ensure_ascii=False)))
                if c.execute("SELECT id FROM sheet_connections WHERE workspace_id = ?", (workspace_id,)).fetchone():
                    c.execute("INSERT OR IGNORE INTO sync_queue(workspace_id, order_id, idempotency_key, operation, payload_json) VALUES (?, ?, ?, 'upsert_row', ?)", (workspace_id, order_id, f"{workspace_id}:{order_id}:v{new_ver}", json.dumps({"status_code": new_status, "notes": notes, "governorate": gov_norm, "version": new_ver}, ensure_ascii=False)))
            c.execute("UPDATE workspaces SET last_activity_at = ?, updated_at = ? WHERE id = ?", (now_s, now_s, workspace_id))
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "order.update", "order", order_id, {"status_code": old_status}, {"status_code": new_status, "version": new_ver}, source)
        self.broker.publish(workspace_id, "order.updated", {"order_id": order_id, "status_code": new_status, "version": new_ver})
        return self.get_order(actor, workspace_id, order_id)

    def delete_order(self, actor: Dict[str, Any], workspace_id: str, order_id: str):
        self.auth.require_workspace_permission(actor, workspace_id, "orders.delete")
        with self.db.transaction() as c:
            o = c.execute("SELECT id, customer_name FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id)).fetchone()
            if not o: raise AuthError("الأوردر غير موجود", 404)
            c.execute("DELETE FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id))
            self.auth._audit(c, actor["org_id"], workspace_id, actor["id"], actor["full_name"], "order.delete", "order", order_id, {"customer_name": o["customer_name"]}, None)

    def log_call_attempt(self, actor: Dict[str, Any], workspace_id: str, order_id: str, outcome: str = "dialed") -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        now_s = utc_iso()
        with self.db.transaction() as c:
            if c.execute("UPDATE orders SET attempts_count = attempts_count + 1, last_attempt_at = ?, updated_at = ? WHERE id = ? AND workspace_id = ?", (now_s, now_s, order_id, workspace_id)).rowcount == 0:
                raise AuthError("الأوردر غير موجود", 404)
            c.execute("INSERT INTO order_activities(order_id, workspace_id, user_id, activity_type, payload_json) VALUES (?, ?, ?, 'call', ?)", (order_id, workspace_id, actor["id"], json.dumps({"outcome": sanitize_text(outcome, 60)}, ensure_ascii=False)))
        return self.get_order(actor, workspace_id, order_id)

    def bulk_action(self, actor: Dict[str, Any], workspace_id: str, order_ids: List[str], action: str, value: Any = None) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.bulk")
        now_s, updated = utc_iso(), 0
        with self.db.transaction() as c:
            for oid in order_ids:
                o = c.execute("SELECT id, status_code, assigned_user_id FROM orders WHERE id = ? AND workspace_id = ?", (oid, workspace_id)).fetchone()
                if not o: continue
                if action == "set_status":
                    c.execute("UPDATE orders SET status_code = ?, version = version + 1, updated_at = ? WHERE id = ? AND workspace_id = ?", (value, now_s, oid, workspace_id))
                    c.execute("INSERT INTO order_status_history(order_id, workspace_id, changed_by_user_id, old_status, new_status, source) VALUES (?, ?, ?, ?, ?, 'bulk')", (oid, workspace_id, actor["id"], o["status_code"], value))
                    updated += 1
                elif action == "assign":
                    self.auth.require_workspace_permission(actor, workspace_id, "orders.assign")
                    c.execute("UPDATE orders SET assigned_user_id = ?, updated_at = ? WHERE id = ? AND workspace_id = ?", (value, now_s, oid, workspace_id))
                    c.execute("INSERT INTO order_assignments(order_id, workspace_id, from_user_id, to_user_id, assigned_by_user_id, mode) VALUES (?, ?, ?, ?, ?, 'bulk')", (oid, workspace_id, o["assigned_user_id"], value, actor["id"]))
                    updated += 1
        return {"updated": updated, "action": action}

    def auto_distribute_orders(self, actor: Dict[str, Any], workspace_id: str, shift: Optional[str] = None) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.assign")
        now_s = utc_iso()
        with self.db.transaction() as c:
            sql = """SELECT u.id, u.full_name, (SELECT COUNT(*) FROM orders o WHERE o.workspace_id = ? AND o.assigned_user_id = u.id AND o.status_code IN ('new','calling','no_answer','hold')) AS active_load
                     FROM workspace_memberships wm JOIN users u ON u.id = wm.user_id JOIN roles r ON r.id = wm.role_id
                     WHERE wm.workspace_id = ? AND u.is_active = 1 AND r.code IN ('agent','team_leader','supervisor')"""
            params: List[Any] = [workspace_id, workspace_id]
            if shift: sql += " AND u.shift = ?"; params.append(shift)
            agents = [dict(a) for a in c.execute(sql, params).fetchall()]
            if not agents: return {"assigned": 0, "distribution": {}}
            unassigned = c.execute("SELECT id FROM orders WHERE workspace_id = ? AND assigned_user_id IS NULL AND status_code = 'new' AND is_duplicate_locked = 0 ORDER BY priority ASC, created_at ASC", (workspace_id,)).fetchall()
            dist: Dict[str, int] = {}
            for row in unassigned:
                agents.sort(key=lambda a: a["active_load"])
                t = agents[0]
                c.execute("UPDATE orders SET assigned_user_id = ?, updated_at = ? WHERE id = ?", (t["id"], now_s, row["id"]))
                c.execute("INSERT INTO order_assignments(order_id, workspace_id, from_user_id, to_user_id, assigned_by_user_id, mode) VALUES (?, ?, NULL, ?, ?, 'workload_auto')", (row["id"], workspace_id, t["id"], actor["id"]))
                t["active_load"] += 1
                dist[t["full_name"]] = dist.get(t["full_name"], 0) + 1
        return {"assigned": len(unassigned), "distribution": dist}

    def import_orders_file(self, actor: Dict[str, Any], workspace_id: str, filename: str, content_bytes: bytes, column_mapping: Dict[str, str], skip_duplicates: bool = True) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.import")
        clean_name = validate_upload(filename, content_bytes)
        from backend.services.workspace_service import WorkspaceService
        matrix = WorkspaceService(self.db, self.auth)._parse_tabular_bytes(clean_name, content_bytes)
        if len(matrix) < 2: raise AuthError("الملف لا يحتوي على بيانات للاستيراد", 400)
        headers = [str(c or "").replace("\ufeff", "").strip() for c in matrix[0]]
        now_s, job_id = utc_iso(), str(uuid.uuid4())
        imported = skipped_dup = failed = 0
        with self.db.transaction() as c:
            wf = self._workspace_workflow(c, workspace_id)
            for row in matrix[1:]:
                if not any(str(x or "").strip() for x in row): continue
                raw_obj = {headers[i]: (str(row[i]).strip() if i < len(row) and row[i] is not None else "") for i in range(len(headers)) if headers[i]}
                mapped = {tgt: raw_obj[src] for src, tgt in column_mapping.items() if tgt and src in raw_obj}
                if not mapped.get("phone_raw") and not mapped.get("customer_name"): failed += 1; continue
                prep = self._prepare_order_row(c, workspace_id, str(uuid.uuid4()), mapped, wf, "import", now_s)
                if prep["is_duplicate_locked"] and skip_duplicates: skipped_dup += 1; continue
                self._insert_prepared_order(c, prep)
                imported += 1
            c.execute("INSERT INTO import_jobs(id, workspace_id, filename, file_type, status, rows_total, rows_imported, rows_skipped_dup, rows_failed, column_mapping_json, created_by) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?)", (job_id, workspace_id, clean_name, clean_name.rsplit(".", 1)[-1].lower(), imported + skipped_dup + failed, imported, skipped_dup, failed, json.dumps(column_mapping, ensure_ascii=False), actor["id"]))
        return {"job_id": job_id, "imported": imported, "skipped_duplicates": skipped_dup, "failed": failed}

    def export_orders(self, actor: Dict[str, Any], workspace_id: str, fmt: str = "csv", only_confirmed: bool = False, order_ids: Optional[List[str]] = None) -> Tuple[str, str, bytes]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.export")
        where, params = ["workspace_id = ?"], [workspace_id]
        if only_confirmed: where.append("status_code IN ('confirmed','delivered')")
        if order_ids: where.append(f"id IN ({','.join('?' for _ in order_ids)})"); params.extend(order_ids)
        rows = self.db.connect().execute(f"SELECT * FROM orders WHERE {' AND '.join(where)} ORDER BY order_date DESC, created_at DESC", params).fetchall()
        headers = ["Order ID", "الاسم", "رقم الهاتف", "المحافظة", "العنوان", "العرض", "الكمية", "القيمة", "الحالة", "الملاحظات", "التاريخ"]
        data_rows = [[safe_csv_cell(r["external_order_id"] or r["id"][:8]), safe_csv_cell(r["customer_name"]), safe_csv_cell(r["phone_normalized"] or r["phone_raw"]), safe_csv_cell(r["governorate"]), safe_csv_cell(r["address"]), safe_csv_cell(r["offer_name"]), r["quantity"], r["order_value"], safe_csv_cell(r["status_code"]), safe_csv_cell(r["notes"]), r["order_date"]] for r in rows]
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
        if fmt == "xlsx":
            wb = openpyxl.Workbook()
            ws = wb.active; ws.title = "Orders"; ws.sheet_view.rightToLeft = True; ws.append(headers)
            for dr in data_rows: ws.append(dr)
            buf = io.BytesIO(); wb.save(buf)
            content, fname, mime = buf.getvalue(), f"orders_{'shipping_' if only_confirmed else ''}{ts}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            sio = io.StringIO(); w = csv.writer(sio); w.writerow(headers); w.writerows(data_rows)
            content, fname, mime = ("\ufeff" + sio.getvalue()).encode("utf-8"), f"orders_{'shipping_' if only_confirmed else ''}{ts}.csv", "text/csv; charset=utf-8"
        with self.db.transaction() as c:
            c.execute("INSERT INTO export_jobs(id, workspace_id, export_type, filename, rows_exported, created_by) VALUES (?, ?, ?, ?, ?, ?)", (str(uuid.uuid4()), workspace_id, "shipping_csv" if only_confirmed else fmt, fname, len(rows), actor["id"]))
        return fname, mime, content
