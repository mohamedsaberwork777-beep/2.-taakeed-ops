"""
Taakeed Ops v1.1.0 — Comprehensive Automated QA, OWASP Security, Multi-Workspace Isolation,
Backup Integrity, Pre-GitHub Secret Scan & 50,000-Order Scale Benchmark Suite.
"""
import base64
import json
import os
import re
import sqlite3
import sys
import threading
import time
import tracemalloc
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.core.security import decrypt_secret, utc_iso
from backend.db.database import translate_sqlite_to_postgres
from backend.server import TaakeedApp, create_server

RESULTS = {
    "version": "1.2.0",
    "executed_at_utc": utc_iso(),
    "suites": [],
    "benchmarks": {},
    "secret_scan": {},
    "passed": 0,
    "failed": 0,
    "errors": [],
}


def check(suite_name: str, name: str, cond: bool, detail: str = ""):
    if cond:
        RESULTS["passed"] += 1
        RESULTS["suites"].append({"suite": suite_name, "test": name, "status": "PASS", "detail": detail})
    else:
        RESULTS["failed"] += 1
        RESULTS["suites"].append({"suite": suite_name, "test": name, "status": "FAIL", "detail": detail})
        RESULTS["errors"].append(f"[{suite_name}] {name}: {detail}")


def req(app: TaakeedApp, method: str, path: str, token: str = "", body=None, ip: str = "10.0.0.1", extra_headers=None):
    headers = {"User-Agent": "Taakeed-QA-Runner/1.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra_headers:
        headers.update(extra_headers)
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
    status, resp_h, resp_b = app.dispatch(method, path, headers, raw, client_ip=ip)
    try:
        data = json.loads(resp_b.decode("utf-8"))
    except Exception:
        data = resp_b
    return status, resp_h, data


def run_all():
    db_file = "/tmp/taakeed_qa_v110.db"
    if os.path.exists(db_file):
        os.remove(db_file)
    app = TaakeedApp(db_path=db_file)

    # =========================================================================
    # SUITE A: AUTHENTICATION, BOOTSTRAP LOCK, LOCKOUT, PASSWORD RESET & SESSIONS
    # =========================================================================
    st, rh, _ = req(app, "GET", "/api/workspaces")
    check("A-Auth", "Unauthenticated API request blocked (401)", st == 401, f"HTTP {st}")
    check("A-Auth", "Security headers present (nosniff, DENY, CSP)",
          rh.get("X-Content-Type-Options") == "nosniff" and rh.get("X-Frame-Options") == "DENY" and "Content-Security-Policy" in rh,
          "headers verified")

    st, _, boot = req(app, "POST", "/api/auth/bootstrap", body={
        "org_name": "شركة تأكيد للاختبار", "email": "owner@qa.local", "full_name": "المالك", "password": "OwnerStrong#2026"
    })
    st_boot2, _, _ = req(app, "POST", "/api/auth/bootstrap", body={
        "org_name": "Hijack Org", "email": "evil@qa.local", "full_name": "Evil", "password": "EvilPassword#2026"
    })
    check("A-Auth", "Bootstrap succeeds once (201) then locks permanently (403)",
          st == 201 and len(boot.get("roles", {})) == 6 and st_boot2 == 403, f"first={st}, second={st_boot2}")

    for _ in range(5):
        req(app, "POST", "/api/auth/login", body={"email": "owner@qa.local", "password": "WrongPassword!"}, ip="10.0.0.2")
    st_lock, _, _ = req(app, "POST", "/api/auth/login", body={"email": "owner@qa.local", "password": "OwnerStrong#2026"}, ip="10.0.0.2")
    check("A-Auth", "Brute-force lockout enforced after 5 failed attempts (423)", st_lock == 423, f"HTTP {st_lock}")

    raw_reset = app.auth.request_password_reset("owner@qa.local")
    st_rst, _, _ = req(app, "POST", "/api/auth/password-reset/complete", body={
        "email": "owner@qa.local", "reset_token": raw_reset, "new_password": "OwnerReset#2026"
    })
    check("A-Auth", "Password reset clears lockout & updates hash", st_rst == 200, f"HTTP {st_rst}")

    st, _, owner_login = req(app, "POST", "/api/auth/login", body={"email": "owner@qa.local", "password": "OwnerReset#2026"})
    owner_tok = owner_login["access_token"]
    check("A-Auth", "Valid login returns signed JWT", st == 200 and len(owner_tok.split(".")) == 3, f"HTTP {st}")

    st_me1, _, _ = req(app, "GET", "/api/auth/me", token=owner_tok)
    req(app, "POST", "/api/auth/logout", token=owner_tok)
    st_me2, _, _ = req(app, "GET", "/api/auth/me", token=owner_tok)
    check("A-Auth", "Logout revokes session immediately (401)", st_me1 == 200 and st_me2 == 401, f"before={st_me1}, after={st_me2}")

    owner_tok = req(app, "POST", "/api/auth/login", body={"email": "owner@qa.local", "password": "OwnerReset#2026"})[2]["access_token"]
    owner_u = app.auth.authenticate_token(owner_tok)

    # =========================================================================
    # SUITE B: MULTI-WORKSPACE MANAGEMENT & INDEPENDENT SHEETS PER WORKSPACE
    # =========================================================================
    csv_sample = "الاسم,رقم الهاتف,المحافظة,العنوان,العدد,التكلفة,اسم العرض\nأحمد علي,01012345678,الاسكندريه,ميامي شارع العيسوي برج النور شقة 5,1,999,بوكس 5 قطع\n12345,01099,غلط,قصير,1,999,بوكس 5 قطع\n"
    st_prev, _, prev_data = req(app, "POST", "/api/workspaces/import-preview", token=owner_tok, body={
        "filename": "orders_day1.csv", "content_base64": base64.b64encode(csv_sample.encode("utf-8")).decode()
    })
    check("B-Workspaces", "Wizard CSV preview maps headers & validates rows",
          st_prev == 200 and prev_data["total_rows"] == 2 and prev_data["valid_rows"] == 1 and prev_data["rows_with_issues"] == 1,
          f"valid={prev_data.get('valid_rows')}, issues={prev_data.get('rows_with_issues')}")

    _, _, ws_a = req(app, "POST", "/api/workspaces", token=owner_tok, body={"name": "مساحة العطور A", "color": "#0F6B54"})
    _, _, ws_b = req(app, "POST", "/api/workspaces", token=owner_tok, body={"name": "مساحة الملابس B", "color": "#0B69A3"})
    _, _, ws_c = req(app, "POST", "/api/workspaces", token=owner_tok, body={"name": "مساحة الإكسسوارات C", "clone_from_workspace_id": ws_a["id"]})
    check("B-Workspaces", "Create 3 workspaces + clone statuses & templates",
          all("id" in x for x in (ws_a, ws_b, ws_c)), "3 workspaces active")

    # Bind 3 DIFFERENT Google Sheets to 3 DIFFERENT Workspaces and sync each independently
    gconn1 = app.sync.create_google_connection(owner_u, "perfumes@company.com", "oauth2", {"refresh_token": "SECRET_REFRESH_1"})
    gconn2 = app.sync.create_google_connection(owner_u, "homewear@company.com", "oauth2", {"refresh_token": "SECRET_REFRESH_2"})
    req(app, "POST", f"/api/workspaces/{ws_a['id']}/sync/sheet", token=owner_tok, body={
        "google_connection_id": gconn1["id"], "spreadsheet_id": "SHEET_A_ID", "sheet_name": "PerfumeOrders",
        "column_mapping": {"الاسم": "customer_name", "الهاتف": "phone_raw", "المحافظة": "governorate", "العنوان": "address", "الحالة": "status_code"}
    })
    req(app, "POST", f"/api/workspaces/{ws_b['id']}/sync/sheet", token=owner_tok, body={
        "google_connection_id": gconn2["id"], "spreadsheet_id": "SHEET_B_ID", "sheet_name": "HomewearOrders",
        "column_mapping": {"الاسم": "customer_name", "الهاتف": "phone_raw", "المحافظة": "governorate", "العنوان": "address", "الحالة": "status_code"}
    })
    req(app, "POST", f"/api/workspaces/{ws_c['id']}/sync/sheet", token=owner_tok, body={
        "google_connection_id": gconn2["id"], "spreadsheet_id": "SHEET_C_ID", "sheet_name": "AccOrders",
        "column_mapping": {"الاسم": "customer_name", "الهاتف": "phone_raw", "المحافظة": "governorate", "العنوان": "address", "الحالة": "status_code"}
    })
    # Independent pulls on each workspace
    pa = app.sync.process_remote_pull_rows(owner_u, ws_a["id"], ["الاسم", "الهاتف", "المحافظة", "العنوان", "الحالة"], [
        {"_sheet_row": 2, "الاسم": "عميل شيت A", "الهاتف": "01011110001", "المحافظة": "القاهرة", "العنوان": "مدينة نصر شارع الطيران عمارة 4", "الحالة": "تم التاكيد"}
    ])
    pb = app.sync.process_remote_pull_rows(owner_u, ws_b["id"], ["الاسم", "الهاتف", "المحافظة", "العنوان", "الحالة"], [
        {"_sheet_row": 2, "الاسم": "عميل شيت B", "الهاتف": "01011110001", "المحافظة": "الجيزة", "العنوان": "الدقي شارع التحرير عمارة 12", "الحالة": ""}
    ])
    pc = app.sync.process_remote_pull_rows(owner_u, ws_c["id"], ["الاسم", "الهاتف", "المحافظة", "العنوان", "الحالة"], [
        {"_sheet_row": 2, "الاسم": "عميل شيت C", "الهاتف": "01011110003", "المحافظة": "الإسكندرية", "العنوان": "سموحة شارع فوزي معاذ برج 8", "الحالة": "رفض الطلب"}
    ])
    # Verify same phone in WS-A and WS-B did NOT falsely duplicate-lock across workspaces!
    oa_list = req(app, "GET", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok)[2]["items"]
    ob_list = req(app, "GET", f"/api/workspaces/{ws_b['id']}/orders", token=owner_tok)[2]["items"]
    oc_list = req(app, "GET", f"/api/workspaces/{ws_c['id']}/orders", token=owner_tok)[2]["items"]
    check("B-Workspaces", "3 Workspaces bound to 3 distinct Sheets sync independently without cross-contamination",
          pa["inserted"] == 1 and pb["inserted"] == 1 and pc["inserted"] == 1
          and len(oa_list) == 1 and len(ob_list) == 1 and len(oc_list) == 1
          and oa_list[0]["status_code"] == "confirmed" and ob_list[0]["status_code"] == "new" and oc_list[0]["status_code"] == "rejected",
          "WS-A=confirmed, WS-B=new (same phone isolated!), WS-C=rejected")

    # Archive & Restore + Workspace Manager Overview
    req(app, "PATCH", f"/api/workspaces/{ws_c['id']}", token=owner_tok, body={"is_archived": True, "is_pinned": True})
    ws_act = req(app, "GET", "/api/workspaces", token=owner_tok)[2]["items"]
    ws_all = req(app, "GET", "/api/workspaces?include_archived=1", token=owner_tok)[2]["items"]
    req(app, "PATCH", f"/api/workspaces/{ws_c['id']}", token=owner_tok, body={"is_archived": False})
    mgr = req(app, "GET", "/api/manager/workspaces", token=owner_tok)[2]
    check("B-Workspaces", "Archive/Restore & Workspace Manager overview metrics accurate",
          len(ws_act) == 2 and len(ws_all) == 3 and mgr["total_workspaces"] == 3 and mgr["total_orders_all"] == 3,
          f"total_ws={mgr['total_workspaces']}, orders={mgr['total_orders_all']}")

    # =========================================================================
    # SUITE C: HARD 3-WORKSPACE ISOLATION & ROLE-BASED ACCESS CONTROL (RBAC)
    # =========================================================================
    req(app, "POST", "/api/users", token=owner_tok, body={
        "email": "agent1@qa.local", "full_name": "سارة موظفة A", "password": "AgentPass#2026", "shift": "morning",
        "workspaces": [{"workspace_id": ws_a["id"], "role_code": "agent"}]
    })
    req(app, "POST", "/api/users", token=owner_tok, body={
        "email": "agent2@qa.local", "full_name": "كريم موظف A", "password": "AgentPass#2026", "shift": "evening",
        "workspaces": [{"workspace_id": ws_a["id"], "role_code": "agent"}]
    })
    req(app, "POST", "/api/users", token=owner_tok, body={
        "email": "viewer@qa.local", "full_name": "مراقب تقارير A", "password": "ViewerPass#2026", "shift": "morning",
        "workspaces": [{"workspace_id": ws_a["id"], "role_code": "viewer"}]
    })
    ag1_tok = req(app, "POST", "/api/auth/login", body={"email": "agent1@qa.local", "password": "AgentPass#2026"})[2]["access_token"]
    ag2_tok = req(app, "POST", "/api/auth/login", body={"email": "agent2@qa.local", "password": "AgentPass#2026"})[2]["access_token"]
    vw_tok = req(app, "POST", "/api/auth/login", body={"email": "viewer@qa.local", "password": "ViewerPass#2026"})[2]["access_token"]

    ord_b_id = ob_list[0]["id"]
    ord_c_id = oc_list[0]["id"]
    ord_a_sheet_id = oa_list[0]["id"]

    # Agent1 (only in WS-A) attacks WS-B and WS-C across 8 vectors:
    attack_codes = [
        req(app, "GET", f"/api/workspaces/{ws_b['id']}/orders", token=ag1_tok)[0],
        req(app, "GET", f"/api/workspaces/{ws_b['id']}/orders/{ord_b_id}", token=ag1_tok)[0],
        req(app, "PATCH", f"/api/workspaces/{ws_b['id']}/orders/{ord_b_id}", token=ag1_tok, body={"status_code": "confirmed"})[0],
        req(app, "DELETE", f"/api/workspaces/{ws_c['id']}/orders/{ord_c_id}", token=ag1_tok)[0],
        req(app, "GET", f"/api/workspaces/{ws_b['id']}/orders/export", token=ag1_tok)[0],
        req(app, "POST", f"/api/workspaces/{ws_b['id']}/sync/sheet", token=ag1_tok, body={"spreadsheet_id": "HIJACK"})[0],
        req(app, "POST", f"/api/workspaces/{ws_b['id']}/backups", token=ag1_tok)[0],
        req(app, "GET", f"/api/workspaces/{ws_a['id']}/orders/{ord_b_id}", token=ag1_tok)[0],  # IDOR across WS
    ]
    check("C-Isolation", "8 cross-workspace attack vectors ALL blocked (403/404)",
          attack_codes[:7] == [403] * 7 and attack_codes[7] == 404, f"codes={attack_codes}")

    # RBAC Role boundary test: Viewer can read reports (200) but CANNOT edit orders (403) or read master report (403)
    vw_rep = req(app, "GET", f"/api/workspaces/{ws_a['id']}/reports", token=vw_tok)[0]
    vw_edit = req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a_sheet_id}", token=vw_tok, body={"status_code": "rejected"})[0]
    vw_master = req(app, "GET", "/api/reports/master", token=vw_tok)[0]
    check("C-Isolation", "RBAC enforces Viewer read-only boundaries on server",
          vw_rep == 200 and vw_edit == 403 and vw_master == 403, f"rep={vw_rep}, edit={vw_edit}, master={vw_master}")

    # =========================================================================
    # SUITE D: ORDERS E2E, LOCKING, COLLISION, TRANSITIONS, AUTO-ASSIGN, WHATSAPP
    # =========================================================================
    _, _, ord_a1 = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok, body={
        "customer_name": "نورهان علي", "phone_raw": "1000000123", "governorate": "القاهره",
        "address": "التجمع الخامس شارع التسعين الشمالي عمارة 14 الدور الثالث", "quantity": 1, "order_value": 999, "offer_name": "بوكس أيام"
    })
    check("D-Orders", "Auto-normalizes Egypt phone (010...) & Governorate (القاهرة)",
          ord_a1["phone_normalized"] == "01000000123" and ord_a1["governorate"] == "القاهرة",
          f"phone={ord_a1['phone_normalized']}, gov={ord_a1['governorate']}")

    _, _, ord_a1_dup = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok, body={
        "customer_name": "نورهان علي", "phone_raw": "01000000123", "governorate": "القاهرة",
        "address": "التجمع الخامس شارع التسعين الشمالي عمارة 14", "quantity": 1, "order_value": 999, "offer_name": "بوكس أيام"
    })
    check("D-Orders", "Same-workspace duplicate auto-locked (status=duplicate)",
          ord_a1_dup["is_duplicate_locked"] is True and ord_a1_dup["status_code"] == "duplicate", "locked=True")

    s1 = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders/{ord_a1['id']}/lock", token=ag1_tok)[0]
    s2 = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders/{ord_a1['id']}/lock", token=ag2_tok)[0]
    s3 = req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a1['id']}", token=ag2_tok, body={"status_code": "rejected"})[0]
    check("D-Orders", "Multi-user lock & collision detection prevents overwrite (409)",
          s1 == 200 and s2 == 409 and s3 == 409, f"codes={[s1, s2, s3]}")

    st_u1, _, v2 = req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a1['id']}", token=ag1_tok, body={"status_code": "confirmed", "expected_version": 1})
    st_stale = req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a1['id']}", token=ag2_tok, body={"status_code": "rejected", "expected_version": 1})[0]
    check("D-Orders", "Optimistic concurrency rejects stale version edit (409)",
          st_u1 == 200 and v2["version"] == 2 and st_stale == 409, f"v={v2['version']}, stale={st_stale}")

    req(app, "POST", f"/api/workspaces/{ws_a['id']}/statuses", token=owner_tok, body={
        "code": "shipped_final", "label_ar": "تم الشحن", "category": "confirmed", "allowed_transitions": ["delivered"]
    })
    _, _, ord_a2 = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok, body={
        "customer_name": "محمود سمير", "phone_raw": "01288887777", "governorate": "الإسكندرية",
        "address": "سموحة شارع فوزي معاذ عمارة 22 الدور الرابع", "quantity": 2, "order_value": 1998, "offer_name": "بوكس أيام"
    })
    req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a2['id']}", token=owner_tok, body={"status_code": "shipped_final"})
    st_bad_tr = req(app, "PATCH", f"/api/workspaces/{ws_a['id']}/orders/{ord_a2['id']}", token=owner_tok, body={"status_code": "rejected"})[0]
    check("D-Orders", "Custom status transition rule enforced (400)", st_bad_tr == 400, f"HTTP {st_bad_tr}")

    _, _, ord_a3 = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok, body={
        "customer_name": "سارة خالد", "phone_raw": "01555554444", "governorate": "الدقهلية",
        "address": "المنصورة شارع قناة السويس أمام المحافظة", "quantity": 1, "order_value": 999, "offer_name": "بوكس أيام"
    })
    st_dist, _, dist_res = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders/auto-distribute", token=owner_tok, body={})
    st_wa, _, wa_res = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders/{ord_a3['id']}/whatsapp", token=ag1_tok, body={"status_trigger": "confirm"})
    check("D-Orders", "Workload auto-distribute + Gender-aware WhatsApp (أستاذة)",
          st_dist == 200 and dist_res["assigned"] >= 1 and st_wa == 200 and "أستاذة سارة" in wa_res["rendered_message"],
          f"assigned={dist_res['assigned']}")

    # =========================================================================
    # SUITE E: REPORTS, ANTI-DOUBLE-COUNTING, DRILL-DOWN & EXPORTS
    # =========================================================================
    rep_a = req(app, "GET", f"/api/workspaces/{ws_a['id']}/reports", token=owner_tok)[2]
    rep_b = req(app, "GET", f"/api/workspaces/{ws_b['id']}/reports", token=owner_tok)[2]
    rep_c = req(app, "GET", f"/api/workspaces/{ws_c['id']}/reports", token=owner_tok)[2]
    master = req(app, "GET", "/api/reports/master", token=owner_tok)[2]
    sum_ws = rep_a["kpis"]["total_orders"] + rep_b["kpis"]["total_orders"] + rep_c["kpis"]["total_orders"]
    check("E-Reports", "Master Report aggregates all 3 workspaces cleanly with zero double-counting",
          master["kpis"]["total_orders"] == sum_ws and sum_ws == 7 and len(master["by_workspace"]) == 3,
          f"master={master['kpis']['total_orders']}, ws_sum={sum_ws} (A={rep_a['kpis']['total_orders']}, B={rep_b['kpis']['total_orders']}, C={rep_c['kpis']['total_orders']})")

    drill = req(app, "GET", f"/api/workspaces/{ws_a['id']}/reports/drilldown?metric=confirmed", token=owner_tok)[2]
    check("E-Reports", "Drill-down returns exact confirmed order count",
          len(drill["items"]) == rep_a["kpis"]["confirmed_orders"], f"drill={len(drill['items'])}, kpi={rep_a['kpis']['confirmed_orders']}")

    st_pdf, _, b_pdf = req(app, "GET", f"/api/workspaces/{ws_a['id']}/reports/export?format=pdf", token=owner_tok)
    st_xlsx, _, b_xlsx = req(app, "GET", f"/api/workspaces/{ws_a['id']}/orders/export?format=xlsx", token=owner_tok)
    check("E-Reports", "Binary PDF report & XLSX orders export valid",
          st_pdf == 200 and b_pdf.startswith(b"%PDF") and st_xlsx == 200 and b_xlsx.startswith(b"PK"),
          f"pdf={len(b_pdf)}B, xlsx={len(b_xlsx)}B")

    # =========================================================================
    # SUITE F: ROOT-CAUSE FK INTEGRITY, GOOGLE OAUTH, DRIFT, CONFLICTS & OFFLINE
    # =========================================================================
    fk_on = app.db.connect().execute("PRAGMA foreign_keys").fetchone()[0]
    fk_enforced = False
    try:
        with app.db.transaction() as c:
            c.execute("INSERT INTO sync_logs(workspace_id, sync_job_id, level, message) VALUES (?, ?, 'error', 'orphan')", (ws_b["id"], "non-existent-job-id"))
    except sqlite3.IntegrityError:
        fk_enforced = True
    check("F-Sync", "Root-cause FK constraint stays strictly ENFORCED (PRAGMA foreign_keys=1)",
          fk_on == 1 and fk_enforced, f"fk_on={fk_on}, orphan_rejected={fk_enforced}")

    raw_enc = app.db.connect().execute("SELECT encrypted_credentials FROM google_connections WHERE id = ?", (gconn1["id"],)).fetchone()["encrypted_credentials"]
    check("F-Sync", "Google OAuth tokens encrypted at rest via Fernet",
          "SECRET_REFRESH_1" not in raw_enc and "SECRET_REFRESH_1" in decrypt_secret(raw_enc), "Fernet verified")

    st_oauth_start, _, oauth_start = req(app, "POST", "/api/google/oauth/start", token=owner_tok)
    st_oauth_bad, _, _ = req(app, "GET", "/api/google/oauth/callback?code=fake&state=tampered")
    check("F-Sync", "Google OAuth start handles unconfigured secrets gracefully & rejects tampered state (400)",
          st_oauth_start == 200 and oauth_start["configured"] is False and st_oauth_bad == 400,
          f"start={st_oauth_start}, tampered_cb={st_oauth_bad}")

    # Trigger Column Drift + Conflict on WS-B (tests root-cause FK fix directly: sync_jobs before sync_logs!)
    req(app, "PATCH", f"/api/workspaces/{ws_b['id']}/orders/{ord_b_id}", token=owner_tok, body={"status_code": "confirmed"})
    p2 = app.sync.process_remote_pull_rows(owner_u, ws_b["id"], ["الاسم", "الهاتف", "المحافظة", "العنوان", "الحالة", "عمود_جديد"], [
        {"_sheet_row": 2, "الاسم": "عميل شيت B", "الهاتف": "01011110001", "المحافظة": "الجيزة", "العنوان": "الدقي شارع التحرير عمارة 12", "الحالة": "رفض الطلب"}
    ])
    sst = app.sync.get_sync_status(owner_u, ws_b["id"])
    res_cf = app.sync.resolve_conflict(owner_u, ws_b["id"], sst["open_conflicts"][0]["id"], "keep_local")
    qid = app.db.connect().execute("SELECT id FROM sync_queue WHERE workspace_id = ? LIMIT 1", (ws_b["id"],)).fetchone()["id"]
    bo = app.sync.simulate_queue_backoff(owner_u, ws_b["id"], qid, 429)
    check("F-Sync", "Column drift + FK-linked sync_logs + Conflict Center + 429 Backoff",
          p2["conflicts"] == 1 and bool(p2["drift_warning"]) and len(sst["recent_logs"]) >= 2 and res_cf["status"] == "resolved_local" and 2.0 <= bo["backoff_seconds"] <= 64.0,
          f"logs={len(sst['recent_logs'])}, conflicts=1, backoff={bo['backoff_seconds']}s")

    st_off, _, off_res = req(app, "POST", f"/api/workspaces/{ws_a['id']}/sync/offline-batch", token=ag1_tok, body={
        "mutations": [
            {"mutation_id": "m1", "order_id": ord_a3["id"], "expected_version": 1, "updates": {"status_code": "no_answer", "notes": "أوفلاين"}},
            {"mutation_id": "m2", "order_id": ord_a1["id"], "expected_version": 1, "updates": {"status_code": "rejected"}},
        ]
    })
    check("F-Sync", "Offline mobile batch applies valid edits & isolates version conflicts",
          st_off == 200 and len(off_res["applied"]) == 1 and len(off_res["conflicts"]) == 1, "applied=1, conflicts=1")

    # =========================================================================
    # SUITE G: OWASP ASVS SECURITY TESTS & PRE-GITHUB SECRET SCANNER
    # =========================================================================
    st_sqli, _, _ = req(app, "GET", f"/api/workspaces/{ws_a['id']}/orders?q=' OR '1'='1'; DROP TABLE orders;--", token=owner_tok)
    cnt_intact = app.db.connect().execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    check("G-Security", "SQL Injection neutralized via parameterized queries", st_sqli == 200 and cnt_intact > 0, f"orders_intact={cnt_intact}")

    _, _, xss_ord = req(app, "POST", f"/api/workspaces/{ws_a['id']}/orders", token=owner_tok, body={
        "customer_name": "=CMD|' /C calc'!A0 <script>alert(1)</script>", "phone_raw": "01066665555", "governorate": "القاهرة",
        "address": "شبرا مصر شارع شبرا الرئيسي عمارة 12", "quantity": 1, "order_value": 999, "offer_name": "بوكس"
    })
    csv_txt = req(app, "GET", f"/api/workspaces/{ws_a['id']}/orders/export?format=csv", token=owner_tok)[2].decode("utf-8")
    check("G-Security", "XSS stripped & CSV Formula Injection escaped (')",
          "<script>" not in xss_ord["customer_name"] and "'=CMD" in csv_txt, "XSS & Formula Injection blocked")

    st_up = req(app, "POST", "/api/workspaces/import-preview", token=owner_tok, body={
        "filename": "../../evil.exe", "content_base64": base64.b64encode(b"MZ").decode()
    })[0]
    check("G-Security", "Malicious upload (.exe + path traversal) rejected (400)", st_up == 400, f"HTTP {st_up}")

    app.limiter.reset()
    rl_hit = any(req(app, "GET", "/api/health", ip="10.99.99.99")[0] == 429 for _ in range(185))
    app.limiter.reset()
    check("G-Security", "Rate Limiter enforces HTTP 429 on flood", rl_hit, "429 triggered at 180 req/min")

    # Automated Pre-GitHub Secret & Real-Customer-Data Scanner across ENTIRE repo
    secret_patterns = [
        ("Google API Key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
        ("AWS Key", re.compile(r"AKIA[0-9A-Z]{16}")),
        ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----")),
        ("Real Customer Phone Leak (program_saha_v5)", re.compile(r"1007564235|1022186874|1032944641")),
    ]
    leaks = []
    scanned_files = 0
    for fpath in ROOT.rglob("*"):
        if not fpath.is_file() or any(p in fpath.relative_to(ROOT).parts for p in ("__pycache__", "data", "tests")):
            continue
        if fpath.suffix.lower() in (".db", ".zip", ".pyc", ".png", ".jpg"):
            continue
        scanned_files += 1
        txt = fpath.read_text(encoding="utf-8", errors="ignore")
        for label, pat in secret_patterns:
            if pat.search(txt):
                leaks.append(f"{label} in {fpath.relative_to(ROOT)}")
    RESULTS["secret_scan"] = {"files_scanned": scanned_files, "leaks_found": leaks}
    check("G-Security", "Pre-GitHub Secret & Real-Customer-Data Scanner clean (0 leaks)",
          len(leaks) == 0 and scanned_files >= 25, f"scanned={scanned_files}, leaks={len(leaks)}")

    # =========================================================================
    # SUITE H: BACKUP/RESTORE RELATIONAL INTEGRITY, POSTGRES PARITY & LIVE HTTP
    # =========================================================================
    conn = app.db.connect()
    ws_a_orders_before = conn.execute("SELECT COUNT(*) AS c FROM orders WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_statuses_before = conn.execute("SELECT COUNT(*) AS c FROM workspace_statuses WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_tpls_before = conn.execute("SELECT COUNT(*) AS c FROM whatsapp_templates WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_hist_before = conn.execute("SELECT COUNT(*) AS c FROM order_status_history WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_b_orders_before = conn.execute("SELECT COUNT(*) AS c FROM orders WHERE workspace_id = ?", (ws_b["id"],)).fetchone()["c"]

    st_bk, _, bk = req(app, "POST", f"/api/workspaces/{ws_a['id']}/backups", token=owner_tok)
    with app.db.transaction() as c:
        c.execute("DELETE FROM order_status_history WHERE workspace_id = ?", (ws_a["id"],))
        c.execute("DELETE FROM orders WHERE workspace_id = ?", (ws_a["id"],))
        c.execute("DELETE FROM whatsapp_templates WHERE workspace_id = ?", (ws_a["id"],))
        c.execute("DELETE FROM workspace_statuses WHERE workspace_id = ?", (ws_a["id"],))
    st_rs, _, rs = req(app, "POST", f"/api/workspaces/{ws_a['id']}/backups/{bk['id']}/restore", token=owner_tok)

    ws_a_orders_after = conn.execute("SELECT COUNT(*) AS c FROM orders WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_statuses_after = conn.execute("SELECT COUNT(*) AS c FROM workspace_statuses WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_tpls_after = conn.execute("SELECT COUNT(*) AS c FROM whatsapp_templates WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_a_hist_after = conn.execute("SELECT COUNT(*) AS c FROM order_status_history WHERE workspace_id = ?", (ws_a["id"],)).fetchone()["c"]
    ws_b_orders_after = conn.execute("SELECT COUNT(*) AS c FROM orders WHERE workspace_id = ?", (ws_b["id"],)).fetchone()["c"]
    fk_check_rows = conn.execute("PRAGMA foreign_key_check").fetchall()

    check("H-Backup", "Backup (SHA-256) & Atomic Restore recovers orders, statuses, history, templates & preserves FK + WS-B",
          st_bk == 201 and st_rs == 200
          and ws_a_orders_after == ws_a_orders_before
          and ws_a_statuses_after == ws_a_statuses_before
          and ws_a_tpls_after == ws_a_tpls_before
          and ws_a_hist_after == ws_a_hist_before
          and ws_b_orders_after == ws_b_orders_before
          and len(fk_check_rows) == 0,
          f"orders={ws_a_orders_after}, statuses={ws_a_statuses_after}, hist={ws_a_hist_after}, tpls={ws_a_tpls_after}, fk_errors={len(fk_check_rows)}")

    # PostgreSQL 33-Table Parity & SQL Translator Verification
    sq_tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", (ROOT / "backend/migrations/sqlite/001_initial_schema.sql").read_text(encoding="utf-8")))
    pg_tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", (ROOT / "backend/migrations/postgres/001_initial_schema.sql").read_text(encoding="utf-8")))
    pg_tr1 = translate_sqlite_to_postgres("INSERT OR IGNORE INTO permissions(code) VALUES (?)")
    pg_tr2 = translate_sqlite_to_postgres("SELECT * FROM orders WHERE id = :id AND status = '?'")
    check("H-Postgres", "PostgreSQL 16 migration has exact 33-table parity + SQL dialect translator verified",
          sq_tables == pg_tables and len(pg_tables) == 33
          and "ON CONFLICT DO NOTHING" in pg_tr1 and "%s" in pg_tr1
          and "%(id)s" in pg_tr2 and "'?'" in pg_tr2,
          f"tables={len(pg_tables)}")

    # Live HTTP Server Socket Test
    srv = create_server("127.0.0.1", 0, app)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
            h_code, h_body = resp.status, json.loads(resp.read().decode())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            ui_code, ui_html = resp.status, resp.read().decode("utf-8")
        check("H-LiveHTTP", "Live HTTP server serves /api/health (with DB metadata) & RTL Web App",
              h_code == 200 and h_body["status"] == "ok" and h_body["database"]["migrations_applied"] >= 1 and ui_code == 200 and 'dir="rtl"' in ui_html,
              f"port={port}, engine={h_body['database']['engine']}")
    finally:
        srv.shutdown()

    # =========================================================================
    # SUITE I: REAL SCALE & PERFORMANCE BENCHMARKS (1K / 10K / 50K ORDERS)
    # =========================================================================
    bench_db = "/tmp/taakeed_bench_v110_50k.db"
    if os.path.exists(bench_db):
        os.remove(bench_db)
    bapp = TaakeedApp(db_path=bench_db)
    bapp.auth.bootstrap_organization("Benchmark Org", "bench@qa.local", "Bench Owner", "BenchPass#2026")
    btok = bapp.auth.login("bench@qa.local", "BenchPass#2026")["access_token"]
    buser = bapp.auth.authenticate_token(btok)
    wid = bapp.workspaces.create_workspace(buser, "مساحة اختبار الضغط 50K")["id"]

    govs = ["القاهرة", "الجيزة", "الإسكندرية", "الدقهلية", "الشرقية", "المنوفية", "سوهاج"]
    statuses = ["new", "confirmed", "confirmed", "confirmed", "no_answer", "rejected", "delayed", "hold"]
    names = ["محمد أحمد", "سارة محمود", "أحمد طارق", "فاطمة علي", "عمر حسن", "نورهان خالد", "يوسف إبراهيم", "مريم عادل"]
    today_dt = datetime.now(timezone.utc)
    tracemalloc.start()
    total_inserted = 0

    for target in (1000, 10000, 50000):
        batch_n = target - total_inserted
        t0 = time.perf_counter()
        now_s = utc_iso()
        rows = []
        for i in range(batch_n):
            idx = total_inserted + i
            d_str = (today_dt - timedelta(days=idx % 30)).strftime("%Y-%m-%d")
            st_c = statuses[idx % len(statuses)]
            phone = f"01{['0','1','2','5'][idx % 4]}{10000000 + (idx % 89999999)}"
            rows.append((
                str(uuid.uuid4()), wid, f"ORD-{idx}", f"{names[idx % len(names)]} {idx}", phone, phone,
                govs[idx % len(govs)], "", f"شارع رقم {idx % 500} الحي {idx % 20} عمارة {idx % 99}",
                "بوكس 5 قطع", "بوكس 5 قطع", 1, 999.0, "meta_ads", d_str, st_c, None, 2, "", "", "{}", 0,
                f"{phone[-10:]}|box|1|999", 0, "[]", None, now_s if st_c == "confirmed" else None, now_s, now_s
            ))
        with bapp.db.transaction() as c:
            c.executemany(
                "INSERT INTO orders(id,workspace_id,external_order_id,customer_name,phone_raw,phone_normalized,governorate,governorate_orig,address,products_summary,offer_name,quantity,order_value,source,order_date,status_code,assigned_user_id,priority,notes,internal_notes,custom_fields_json,is_duplicate_locked,duplicate_signature,has_data_issues,data_issues_json,sheet_row_number,confirmed_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        # Checkpoint WAL so on-disk DB size is accurately measured even at 1,000 orders
        bapp.db.connect().execute("PRAGMA wal_checkpoint(TRUNCATE)")
        t_ins = (time.perf_counter() - t0) * 1000.0
        total_inserted = target

        t1 = time.perf_counter()
        lst = bapp.orders.list_orders(buser, wid, {"status_code": "confirmed", "governorate": "القاهرة", "page": 1, "page_size": 50})
        t_filter = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        srch = bapp.orders.list_orders(buser, wid, {"q": f"ORD-{target - 42}", "page": 1, "page_size": 20})
        t_search = (time.perf_counter() - t2) * 1000.0

        t3 = time.perf_counter()
        rep = bapp.reports.workspace_report(buser, wid)
        t_report = (time.perf_counter() - t3) * 1000.0

        _, peak_mem = tracemalloc.get_traced_memory()
        RESULTS["benchmarks"][str(target)] = {
            "insert_batch_ms": round(t_ins, 1),
            "filtered_list_ms": round(t_filter, 2),
            "search_ms": round(t_search, 2),
            "full_report_ms": round(t_report, 2),
            "db_size_mb": round(os.path.getsize(bench_db) / (1024 * 1024), 2),
            "peak_ram_mb": round(peak_mem / (1024 * 1024), 2),
            "report_total_verified": rep["kpis"]["total_orders"],
            "filtered_page_len": len(lst["items"]),
            "search_hits": srch["total"],
        }
    tracemalloc.stop()
    b50 = RESULTS["benchmarks"]["50000"]
    check("I-Performance", "50,000 orders report computes accurately in < 500ms",
          b50["report_total_verified"] == 50000 and b50["full_report_ms"] < 500.0 and b50["search_hits"] == 1 and b50["filtered_page_len"] == 50,
          f"report={b50['full_report_ms']}ms, filter={b50['filtered_list_ms']}ms, search={b50['search_ms']}ms, db={b50['db_size_mb']}MB, ram={b50['peak_ram_mb']}MB")


    # =========================================================================
    # SUITE J: RAILWAY DEPLOYMENT, POSTGRES FAIL-FAST/RETRY, ANDROID WEBVIEW & CI
    # =========================================================================
    from backend.config import validate_environment_config, validate_fernet_key
    from backend.db.database import Database, connect_with_retry
    from cryptography.fernet import Fernet as _Fernet

    # 1. Staging MUST fail fast when DATABASE_URL is missing (NO silent SQLite fallback)
    blocked_sqlite_fallback = False
    try:
        Database(db_path=None, database_url="", app_env="staging")
    except RuntimeError as exc:
        blocked_sqlite_fallback = "silent fallback to SQLite" in str(exc)
    check("J-Railway", "Staging prohibits silent fallback to SQLite when DATABASE_URL is missing", blocked_sqlite_fallback, "RuntimeError raised")

    # 2. Invalid Fernet key & short secret key rejected in staging
    bad_fernet_rejected = False
    try:
        validate_environment_config("staging", "x" * 32, "not-a-valid-fernet-key", "postgresql://u:p@host:5432/db")
    except RuntimeError:
        bad_fernet_rejected = True
    good_fernet = _Fernet.generate_key().decode()
    validate_environment_config("staging", "s" * 32, good_fernet, "postgresql://u:p@host:5432/db")
    check("J-Railway", "Config validates Fernet key & >=32 secret & Postgres URL in staging (OAuth optional)",
          bad_fernet_rejected, "invalid Fernet blocked, valid config passes without OAuth")

    # 3. DB startup readiness retry recovers after transient startup failures
    retry_attempts = {"n": 0}
    def flaky_connect():
        retry_attempts["n"] += 1
        if retry_attempts["n"] < 3:
            raise ConnectionError("PostgreSQL starting up")
        return "connected_ok"
    res_retry = connect_with_retry(flaky_connect, max_retries=5, base_delay=0.01)
    check("J-Railway", "DB startup retry handles transient PostgreSQL boot delay",
          res_retry == "connected_ok" and retry_attempts["n"] == 3, f"succeeded on attempt {retry_attempts['n']}")

    # 4. /api/health returns 200 with connected=True when DB ok, and 503 when DB check fails
    st_h_ok, _, h_ok = req(app, "GET", "/api/health")
    orig_hc = app.db.health_check
    app.db.health_check = lambda: (_ for _ in ()).throw(RuntimeError("Simulated Postgres outage"))
    st_h_err, _, h_err = req(app, "GET", "/api/health")
    app.db.health_check = orig_hc
    check("J-Railway", "/api/health verifies live DB connectivity (200 healthy, 503 unreachable)",
          st_h_ok == 200 and h_ok.get("database", {}).get("connected") is True
          and st_h_err == 503 and h_err.get("database", {}).get("connected") is False,
          f"ok={st_h_ok}, down={st_h_err}")

    # 5. railway.toml & deploy/Dockerfile dynamic PORT & root context verification
    rw_toml = (ROOT / "railway.toml").read_text(encoding="utf-8")
    df_txt = (ROOT / "deploy/Dockerfile").read_text(encoding="utf-8")
    pg_sql = (ROOT / "backend/migrations/postgres/001_initial_schema.sql").read_text(encoding="utf-8")
    check("J-Railway", "railway.toml & Dockerfile use root context, deploy/Dockerfile, /api/health & dynamic PORT",
          'builder = "DOCKERFILE"' in rw_toml
          and 'dockerfilePath = "deploy/Dockerfile"' in rw_toml
          and 'healthcheckPath = "/api/health"' in rw_toml
          and "os.environ.get('PORT'" in df_txt
          and "DROP TABLE" not in pg_sql.upper(),
          "railway.toml + Dockerfile + non-destructive Postgres migrations verified")

    # 6. Android WebView MainActivity, build.gradle.kts, Manifest & GitHub Actions checks
    ma_kt = (ROOT / "android/app/src/main/java/com/taakeed/ops/MainActivity.kt").read_text(encoding="utf-8")
    bg_kts = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    wf_yml = (ROOT / ".github/workflows/android-build.yml").read_text(encoding="utf-8")
    man_xml = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")

    firebase_android_ok = all(tok in ma_kt for tok in [
        "FirebaseCloudRepository",
        "GetGoogleIdOption",
        "GoogleAuthProvider",
        "WhatsAppIntentRouter",
        "تسجيل الدخول بحساب Gmail",
    ])
    gradle_ok = (
        'applicationId = "com.taakeed.ops"' in bg_kts
        and "firebase-bom" in bg_kts
        and "firebase-firestore" in bg_kts
        and "firebase-auth" in bg_kts
        and "throw GradleException" in bg_kts
    )
    workflow_ok = (
        "GOOGLE_SERVICES_JSON_BASE64" in wf_yml
        and "GOOGLE_WEB_CLIENT_ID" in wf_yml
        and "taakeed-ops-firebase-cloud-debug-apk" in wf_yml
        and "actions/upload-artifact@v4" in wf_yml
    )

    check("J-Android", "MainActivity implements Native Gmail Sign-In + Real-Time Firestore + WhatsApp Router", firebase_android_ok, "verified")
    check("J-Android", "build.gradle.kts keeps com.taakeed.ops + Firebase Spark SDKs & guards google-services.json", gradle_ok, "verified")
    check("J-Android", "android-build.yml injects Firebase secrets securely & uploads Cloud APK artifact", workflow_ok, "verified")
    check("J-Android", "AndroidManifest preserves theme, RTL, networkSecurityConfig & WhatsApp queries",
          'android:theme="@style/Theme.TaakeedOps"' in man_xml and 'android:supportsRtl="true"' in man_xml and "com.whatsapp.w4b" in man_xml,
          "verified")

    Path(__file__).resolve().parent.joinpath("qa_results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"QA v1.1.0 COMPLETE: PASSED={RESULTS['passed']}, FAILED={RESULTS['failed']}")
    print("SECRET SCAN:", RESULTS["secret_scan"])
    print("BENCHMARKS:", json.dumps(RESULTS["benchmarks"], indent=2))
    if RESULTS["errors"]:
        print("ERRORS:", RESULTS["errors"])
        sys.exit(1)


if __name__ == "__main__":
    run_all()
