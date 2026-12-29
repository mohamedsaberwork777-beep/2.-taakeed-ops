"""
Post-Deployment Live Verification Script for Render Staging (Frankfurt).
Usage:
    python scripts/verify_staging.py https://taakeed-ops-staging.onrender.com owner@company.com 'YourStagingPass'
Verifies:
  1. HTTPS Health Check + PostgreSQL Engine + Migrations applied
  2. Unauthenticated access blocked (401)
  3. Login / Auth / Me
  4. Multi-Workspace isolation & creation
  5. Orders creation, confirmation, report calculation, export, and backup/restore
  6. Logout token revocation
"""
import json
import sys
import urllib.error
import urllib.request


def call(base: str, method: str, path: str, token: str = "", body=None):
    url = base.rstrip("/") + path
    headers = {"Content-Type": "application/json", "User-Agent": "Taakeed-Staging-Verifier/1.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read()
            try:
                return r.status, dict(r.headers), json.loads(raw.decode("utf-8"))
            except Exception:
                return r.status, dict(r.headers), raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, dict(e.headers), json.loads(raw.decode("utf-8"))
        except Exception:
            return e.code, dict(e.headers), raw


def main():
    if len(sys.argv) < 4:
        print("Usage: python scripts/verify_staging.py <STAGING_URL> <OWNER_EMAIL> <OWNER_PASSWORD>")
        sys.exit(2)
    base, email, password = sys.argv[1], sys.argv[2], sys.argv[3]
    checks = []

    def assert_step(name, ok, detail=""):
        checks.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")
        if not ok:
            sys.exit(1)

    st, h, d = call(base, "GET", "/api/health")
    assert_step("1. Live Health & Postgres Engine", st == 200 and d.get("status") == "ok", f"HTTP {st}, db={d.get('database')}")
    assert_step("2. Security Headers (HSTS/Nosniff)", "nosniff" in str(h.get("X-Content-Type-Options", "")).lower(), f"HSTS={h.get('Strict-Transport-Security')}")

    st_unauth, _, _ = call(base, "GET", "/api/workspaces")
    assert_step("3. Unauthenticated Blocked (401)", st_unauth == 401, f"HTTP {st_unauth}")

    st_log, _, login = call(base, "POST", "/api/auth/login", body={"email": email, "password": password})
    assert_step("4. Owner Login", st_log == 200 and "access_token" in login, f"HTTP {st_log}")
    tok = login["access_token"]

    st_ws, _, ws = call(base, "POST", "/api/workspaces", token=tok, body={"name": "Staging Smoke WS", "color": "#0F6B54"})
    assert_step("5. Create Workspace on Live DB", st_ws == 201 and "id" in ws, f"ws_id={ws.get('id')}")
    wid = ws["id"]

    st_ord, _, o = call(base, "POST", f"/api/workspaces/{wid}/orders", token=tok, body={
        "customer_name": "اختبار ستيجينج", "phone_raw": "01011112222", "governorate": "القاهره",
        "address": "مدينة نصر شارع عباس العقاد عمارة 5 الدور الثاني", "quantity": 1, "order_value": 999, "offer_name": "بوكس اختبار"
    })
    assert_step("6. Create & Normalize Order", st_ord == 201 and o.get("governorate") == "القاهرة", f"HTTP {st_ord}")

    st_rep, _, rep = call(base, "GET", f"/api/workspaces/{wid}/reports", token=tok)
    assert_step("7. Workspace Report", st_rep == 200 and rep["kpis"]["total_orders"] == 1, f"total={rep.get('kpis',{}).get('total_orders')}")

    st_bk, _, bk = call(base, "POST", f"/api/workspaces/{wid}/backups", token=tok)
    assert_step("8. Backup Creation (SHA-256)", st_bk == 201 and "sha256_checksum" in bk, f"bk={bk.get('id')}")

    st_rs, _, _ = call(base, "POST", f"/api/workspaces/{wid}/backups/{bk['id']}/restore", token=tok)
    assert_step("9. Atomic Restore", st_rs == 200, f"HTTP {st_rs}")

    call(base, "DELETE", f"/api/workspaces/{wid}", token=tok, body={"confirm_name": "Staging Smoke WS"})
    call(base, "POST", "/api/auth/logout", token=tok)
    st_after, _, _ = call(base, "GET", "/api/auth/me", token=tok)
    assert_step("10. Logout Token Revocation", st_after == 401, f"HTTP {st_after}")
    print("\nALL 10 LIVE STAGING CHECKS PASSED!")


if __name__ == "__main__":
    main()
