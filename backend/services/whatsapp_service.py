import uuid
from typing import Any, Dict, List, Optional
from backend.core.egypt_domain import detect_gender, normalize_egypt_phone
from backend.core.security import sanitize_text, utc_iso
from backend.db.database import Database
from backend.services.auth_service import AuthError, AuthService

class WhatsAppService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def list_templates(self, actor: Dict[str, Any], workspace_id: str) -> List[Dict[str, Any]]:
        self.auth.require_workspace_permission(actor, workspace_id, "workspace.view")
        return [dict(r) for r in self.db.connect().execute("SELECT * FROM whatsapp_templates WHERE workspace_id = ? ORDER BY is_default DESC, created_at ASC", (workspace_id,)).fetchall()]

    def save_template(self, actor: Dict[str, Any], workspace_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "whatsapp.manage")
        tid = payload.get("id") or str(uuid.uuid4())
        name, trigger, body = sanitize_text(payload.get("name", ""), 100), sanitize_text(payload.get("status_trigger", "custom"), 40), sanitize_text(payload.get("body_template", ""), 1500)
        if not name or not body: raise AuthError("اسم القالب ونص الرسالة مطلوبان", 400)
        with self.db.transaction() as c:
            if c.execute("SELECT id FROM whatsapp_templates WHERE id = ? AND workspace_id = ?", (tid, workspace_id)).fetchone():
                c.execute("UPDATE whatsapp_templates SET name=?, status_trigger=?, body_template=?, gender_aware=?, is_default=?, updated_at=? WHERE id=?", (name, trigger, body, 1 if payload.get("gender_aware", True) else 0, 1 if payload.get("is_default") else 0, utc_iso(), tid))
            else:
                c.execute("INSERT INTO whatsapp_templates(id, workspace_id, name, status_trigger, body_template, gender_aware, is_default) VALUES (?, ?, ?, ?, ?, ?, ?)", (tid, workspace_id, name, trigger, body, 1 if payload.get("gender_aware", True) else 0, 1 if payload.get("is_default") else 0))
        return {"id": tid, "name": name, "status_trigger": trigger}

    def prepare_message(self, actor: Dict[str, Any], workspace_id: str, order_id: str, template_id: Optional[str] = None, status_trigger: str = "confirm", app_target: str = "business_clone") -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "orders.edit")
        conn = self.db.connect()
        o = conn.execute("SELECT * FROM orders WHERE id = ? AND workspace_id = ?", (order_id, workspace_id)).fetchone()
        if not o: raise AuthError("الأوردر غير موجود", 404)
        tpl = conn.execute("SELECT * FROM whatsapp_templates WHERE id = ? AND workspace_id = ?", (template_id, workspace_id)).fetchone() if template_id else conn.execute("SELECT * FROM whatsapp_templates WHERE workspace_id = ? AND status_trigger = ? ORDER BY is_default DESC LIMIT 1", (workspace_id, status_trigger)).fetchone()
        body_tpl = tpl["body_template"] if tpl else "أهلاً {title}{name}\nنؤكد مع حضرتك الطلب: {offer} ({cost} ج.م)."
        g = o["gender_override"] or detect_gender(o["customer_name"])
        title = "أستاذة " if g == "f" else ("أستاذ " if g == "m" else "")
        rendered = body_tpl.replace("{title}", title).replace("{name}", o["customer_name"] or "يا فندم").replace("{offer}", o["offer_name"] or o["products_summary"] or "الأوردر").replace("{qty}", str(o["quantity"])).replace("{cost}", str(int(round(o["order_value"])))).replace("{gov}", o["governorate"] or "").replace("{address}", o["address"] or "")
        disp, tel = normalize_egypt_phone(o["phone_raw"])
        clean_tel = tel.lstrip("+")
        with self.db.transaction() as c:
            c.execute("INSERT INTO whatsapp_message_logs(workspace_id, order_id, user_id, template_id, app_target, rendered_message) VALUES (?, ?, ?, ?, ?, ?)", (workspace_id, order_id, actor["id"], tpl["id"] if tpl else None, sanitize_text(app_target, 32), rendered))
            c.execute("UPDATE orders SET attempts_count = attempts_count + 1, last_attempt_at = ?, updated_at = ? WHERE id = ?", (utc_iso(), utc_iso(), order_id))
            c.execute("INSERT INTO order_activities(order_id, workspace_id, user_id, activity_type, payload_json) VALUES (?, ?, ?, 'whatsapp', ?)", (order_id, workspace_id, actor["id"], f'{{"app_target":"{sanitize_text(app_target, 32)}"}}'))
        return {"order_id": order_id, "phone_display": disp, "phone_e164": clean_tel, "rendered_message": rendered, "app_target": app_target, "wa_web_url": f"https://wa.me/{clean_tel}"}
