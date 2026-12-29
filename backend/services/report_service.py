import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from backend.core.security import safe_csv_cell
from backend.db.database import Database
from backend.services.auth_service import AuthService

class ReportService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def _compute_kpis(self, conn, where_sql: str, params: List[Any]) -> Dict[str, Any]:
        row = conn.execute(
            f"""SELECT COUNT(DISTINCT o.id) AS total_orders,
                  SUM(CASE WHEN o.status_code IN ('confirmed','delivered') THEN 1 ELSE 0 END) AS confirmed_orders,
                  SUM(CASE WHEN o.status_code IN ('rejected','cancelled','invalid_phone') THEN 1 ELSE 0 END) AS rejected_orders,
                  SUM(CASE WHEN o.status_code = 'delayed' THEN 1 ELSE 0 END) AS delayed_orders,
                  SUM(CASE WHEN o.status_code = 'no_answer' THEN 1 ELSE 0 END) AS no_answer_orders,
                  SUM(CASE WHEN o.status_code IN ('hold','needs_review') THEN 1 ELSE 0 END) AS hold_orders,
                  SUM(CASE WHEN o.status_code = 'duplicate' THEN 1 ELSE 0 END) AS duplicate_orders,
                  SUM(CASE WHEN o.status_code IN ('new','calling') THEN 1 ELSE 0 END) AS pending_orders,
                  SUM(CASE WHEN o.has_data_issues = 1 AND o.is_duplicate_locked = 0 THEN 1 ELSE 0 END) AS data_issue_orders,
                  COALESCE(SUM(CASE WHEN o.status_code IN ('confirmed','delivered') THEN o.order_value ELSE 0 END), 0) AS confirmed_value,
                  COALESCE(AVG(NULLIF(o.processing_seconds, 0)), 0) AS avg_processing_seconds,
                  COALESCE(AVG(o.attempts_count), 0) AS avg_attempts
                FROM orders o LEFT JOIN users u ON u.id = o.assigned_user_id WHERE {where_sql}""",
            params,
        ).fetchone()
        total, conf, rej = int(row["total_orders"] or 0), int(row["confirmed_orders"] or 0), int(row["rejected_orders"] or 0)
        delayed, no_ans, hold = int(row["delayed_orders"] or 0), int(row["no_answer_orders"] or 0), int(row["hold_orders"] or 0)
        dup, pending = int(row["duplicate_orders"] or 0), int(row["pending_orders"] or 0)
        net_base = max(0, total - dup - delayed)
        return {
            "total_orders": total, "net_base": net_base, "confirmed_orders": conf, "rejected_orders": rej,
            "delayed_orders": delayed, "no_answer_orders": no_ans, "hold_orders": hold, "duplicate_orders": dup,
            "pending_orders": pending, "data_issue_orders": int(row["data_issue_orders"] or 0),
            "confirmed_value": round(float(row["confirmed_value"] or 0), 2),
            "confirmation_rate": round((conf * 100.0) / net_base, 1) if net_base > 0 else 0.0,
            "rejection_rate": round((rej * 100.0) / net_base, 1) if net_base > 0 else 0.0,
            "completion_rate": round((max(0, total - pending) * 100.0) / total, 1) if total > 0 else 0.0,
            "avg_processing_seconds": round(float(row["avg_processing_seconds"] or 0), 1),
            "avg_attempts": round(float(row["avg_attempts"] or 0), 2),
        }

    def workspace_report(self, actor: Dict[str, Any], workspace_id: str, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.auth.require_workspace_permission(actor, workspace_id, "reports.view")
        f = filters or {}
        conn = self.db.connect()
        where, params = ["o.workspace_id = ?"], [workspace_id]
        for k, col in [("date_from", "o.order_date >="), ("date_to", "o.order_date <="), ("assigned_user_id", "o.assigned_user_id ="), ("status_code", "o.status_code ="), ("shift", "u.shift ="), ("source", "o.source ="), ("governorate", "o.governorate =")]:
            if f.get(k): where.append(f"{col} ?"); params.append(f[k])
        where_sql = " AND ".join(where)
        kpis = self._compute_kpis(conn, where_sql, params)
        agents = conn.execute(
            f"""SELECT COALESCE(u.id, 'unassigned') AS user_id, COALESCE(u.full_name, 'غير معيّن') AS full_name,
                       COALESCE(u.shift, '-') AS shift, COUNT(o.id) AS total_orders,
                       SUM(CASE WHEN o.status_code IN ('confirmed','delivered') THEN 1 ELSE 0 END) AS confirmed_orders,
                       SUM(CASE WHEN o.status_code NOT IN ('duplicate','delayed') THEN 1 ELSE 0 END) AS net_base,
                       SUM(CASE WHEN o.has_data_issues = 1 AND o.is_duplicate_locked = 0 THEN 1 ELSE 0 END) AS data_issues
                FROM orders o LEFT JOIN users u ON u.id = o.assigned_user_id WHERE {where_sql}
                GROUP BY COALESCE(u.id, 'unassigned') ORDER BY confirmed_orders DESC""", params,
        ).fetchall()
        by_agent = [{**dict(a), "confirmation_rate": round((a["confirmed_orders"] * 100.0) / a["net_base"], 1) if a["net_base"] else 0.0} for a in agents]
        today_s = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        yest_s = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        tk = self._compute_kpis(conn, "o.workspace_id = ? AND o.order_date = ?", [workspace_id, today_s])
        yk = self._compute_kpis(conn, "o.workspace_id = ? AND o.order_date = ?", [workspace_id, yest_s])
        anomalies = []
        if kpis["rejection_rate"] >= 25.0 and kpis["total_orders"] >= 5:
            anomalies.append({"type": "high_rejection", "severity": "warning", "message": f"معدل الرفض مرتفع ({kpis['rejection_rate']}%)"})
        return {"workspace_id": workspace_id, "kpis": kpis, "by_agent": by_agent, "comparisons": {"today_vs_yesterday": {"today_rate": tk["confirmation_rate"], "yesterday_rate": yk["confirmation_rate"], "delta_rate": round(tk["confirmation_rate"] - yk["confirmation_rate"], 1)}}, "anomalies": anomalies}

    def executive_master_report(self, actor: Dict[str, Any], filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.auth.require_org_permission(actor, "reports.view_master")
        conn = self.db.connect()
        ws_rows = conn.execute("SELECT id, name, color FROM workspaces WHERE org_id = ? AND is_archived = 0", (actor["org_id"],)).fetchall() if actor.get("is_org_owner") else conn.execute("SELECT w.id, w.name, w.color FROM workspaces w JOIN workspace_memberships wm ON wm.workspace_id = w.id WHERE w.org_id = ? AND wm.user_id = ? AND w.is_archived = 0", (actor["org_id"], actor["id"])).fetchall()
        ws_ids = [r["id"] for r in ws_rows]
        if not ws_ids: return {"kpis": self._compute_kpis(conn, "1=0", []), "by_workspace": [], "by_agent": []}
        ph = ",".join("?" for _ in ws_ids)
        master_kpis = self._compute_kpis(conn, f"o.workspace_id IN ({ph})", ws_ids)
        by_ws = [{"workspace_id": w["id"], "workspace_name": w["name"], "color": w["color"], **self._compute_kpis(conn, "o.workspace_id = ?", [w["id"]])} for w in ws_rows]
        return {"kpis": master_kpis, "by_workspace": by_ws}

    def drilldown_orders(self, actor: Dict[str, Any], workspace_id: str, metric: str, extra: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        self.auth.require_workspace_permission(actor, workspace_id, "reports.view")
        where, params = ["workspace_id = ?"], [workspace_id]
        m_map = {"confirmed": "status_code IN ('confirmed','delivered')", "rejected": "status_code IN ('rejected','cancelled','invalid_phone')", "no_answer": "status_code = 'no_answer'", "delayed": "status_code = 'delayed'", "pending": "status_code IN ('new','calling')", "data_issues": "has_data_issues = 1 AND is_duplicate_locked = 0"}
        if metric in m_map: where.append(m_map[metric])
        return [dict(r) for r in self.db.connect().execute(f"SELECT id, customer_name, phone_normalized, governorate, order_value, status_code, order_date FROM orders WHERE {' AND '.join(where)} ORDER BY order_date DESC LIMIT 500", params).fetchall()]

    def export_report(self, actor: Dict[str, Any], workspace_id: str, fmt: str = "pdf") -> Tuple[str, str, bytes]:
        self.auth.require_workspace_permission(actor, workspace_id, "reports.export")
        rep = self.workspace_report(actor, workspace_id)
        k = rep["kpis"]
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
        if fmt == "pdf":
            buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=A4)
            c.setFont("Helvetica-Bold", 15); c.drawString(50, 800, f"Taakeed Ops - Confirmation Report ({ts})")
            c.setFont("Helvetica", 11); y = 770
            for line in [f"Workspace: {workspace_id}", f"Total: {k['total_orders']}", f"Confirmed: {k['confirmed_orders']} ({k['confirmation_rate']}%)", f"Revenue: {k['confirmed_value']} EGP", f"Rejected: {k['rejected_orders']} ({k['rejection_rate']}%)"]:
                c.drawString(50, y, line); y -= 20
            c.showPage(); c.save()
            return f"report_{ts}.pdf", "application/pdf", buf.getvalue()
        elif fmt == "xlsx":
            wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Summary"; ws.append(["Metric", "Value"])
            for mk, mv in k.items(): ws.append([mk, mv])
            buf = io.BytesIO(); wb.save(buf)
            return f"report_{ts}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buf.getvalue()
        sio = io.StringIO(); w = csv.writer(sio); w.writerow(["Metric", "Value"])
        for mk, mv in k.items(): w.writerow([safe_csv_cell(mk), mv])
        return f"report_{ts}.csv", "text/csv; charset=utf-8", ("\ufeff" + sio.getvalue()).encode("utf-8")
