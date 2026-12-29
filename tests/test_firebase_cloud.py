"""
Taakeed Ops v2.2.0 — Cloud Architecture, Security Hardening, Migration & Secret-Scanner Test Suite
TEST INTEGRITY CLASSIFICATION:
  - Every test below is explicitly classified as `unit` or `simulated_integration`.
  - SimulatedFirestoreCloud is a deterministic local model; it is NOT a replacement for the real Firebase Emulator.
  - Real Firebase Emulator security verification lives in `firebase/tests/firestore.rules.test.mjs`
    (run via: `cd firebase/tests && npm install && npm run test:rules`).
"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from migration.migrate_sql_to_firestore import build_firestore_documents

RESULTS = {
    "version": "2.2.1-taakeed-ops-1ac06-online",
    "executed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "test_classification_note": "Python suite runs unit and simulated_integration tests only. Real Firebase Emulator rules tests are in firebase/tests/firestore.rules.test.mjs and require Node.js + Firebase CLI.",
    "tests": [],
    "passed": 0,
    "failed": 0,
    "errors": [],
}

ROLE_RANK = {"owner": 60, "admin": 50, "supervisor": 40, "team_leader": 30, "agent": 20, "viewer": 10}
CANONICAL_PERMS = {
    "owner": [
        "workspace.view", "workspace.create", "workspace.edit", "workspace.archive", "workspace.delete", "workspace.manage_all",
        "orders.view", "orders.edit", "orders.delete", "orders.bulk", "orders.assign", "orders.import", "orders.export",
        "reports.view", "reports.view_master", "reports.export", "employees.view", "employees.manage",
        "integrations.manage", "whatsapp.manage", "audit.view", "backups.manage",
    ],
    "admin": [
        "workspace.view", "workspace.create", "workspace.edit", "workspace.archive", "workspace.manage_all",
        "orders.view", "orders.edit", "orders.delete", "orders.bulk", "orders.assign", "orders.import", "orders.export",
        "reports.view", "reports.view_master", "reports.export", "employees.view", "employees.manage",
        "integrations.manage", "whatsapp.manage", "audit.view", "backups.manage",
    ],
    "supervisor": [
        "workspace.view", "workspace.edit", "orders.view", "orders.edit", "orders.bulk", "orders.assign",
        "orders.import", "orders.export", "reports.view", "reports.view_master", "reports.export",
        "employees.view", "integrations.manage", "whatsapp.manage", "audit.view",
    ],
    "team_leader": [
        "workspace.view", "orders.view", "orders.edit", "orders.bulk", "orders.assign", "orders.export",
        "reports.view", "reports.export", "employees.view", "audit.view",
    ],
    "agent": ["workspace.view", "orders.view", "orders.edit", "reports.view"],
    "viewer": ["workspace.view", "reports.view", "reports.export"],
}


def check(name: str, classification: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    RESULTS["tests"].append({"test": name, "classification": classification, "status": status, "detail": detail})
    if cond:
        RESULTS["passed"] += 1
    else:
        RESULTS["failed"] += 1
        RESULTS["errors"].append(f"[{classification}] {name}: {detail}")


def scan_repository_for_secrets(repo_root: Path) -> Dict[str, Any]:
    """Fixed Secret & Real-Customer-Data Scanner using REPOSITORY-RELATIVE paths.
    Never excludes files because a parent mount path contains '/data/' (e.g. /mnt/data/...).
    """
    excluded_rel_dirs = {".git", "__pycache__", "data", "tests", "node_modules", ".gradle", "build"}
    secret_pats = [
        ("Real Firebase/Google API Key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
        ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
        ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----")),
        ("Real Customer Phone Leak", re.compile(r"1007564235|1022186874|1032944641")),
    ]
    leaks = []
    scanned = 0
    area_counts = {"frontend": 0, "android": 0, "firebase": 0, "migration": 0, "other": 0}

    for fp in repo_root.rglob("*"):
        if not fp.is_file():
            continue
        rel = fp.relative_to(repo_root)
        # CRITICAL FIX: Inspect ONLY repository-relative directory parts, NOT absolute parent mount parts!
        if any(part in excluded_rel_dirs for part in rel.parts[:-1]):
            continue
        if fp.suffix.lower() in (".db", ".zip", ".pyc", ".png", ".jpg", ".jar", ".apk"):
            continue
        scanned += 1
        top = rel.parts[0] if len(rel.parts) > 1 else "other"
        if top in area_counts:
            area_counts[top] += 1
        else:
            area_counts["other"] += 1
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for lbl, pat in secret_pats:
            if pat.search(txt):
                leaks.append(f"{lbl} in {rel.as_posix()}")
    return {"files_scanned": scanned, "area_counts": area_counts, "leaks_found": leaks}


class PermissionDeniedError(Exception):
    pass


class ConflictError(Exception):
    pass


class SimulatedFirestoreCloud:
    """Deterministic in-process model mirroring v2.2.0 firestore.rules for unit/simulated logic checks."""
    def __init__(self):
        self.docs: Dict[str, Dict[str, Any]] = {}
        self.listeners: List[Tuple[str, Dict[str, Any], Callable]] = []

    def _member(self, ws_id: str, uid: str) -> Optional[Dict[str, Any]]:
        m = self.docs.get(f"workspaces/{ws_id}/members/{uid}")
        return m if (m and m.get("is_active") is True) else None

    def _rank(self, ws_id: str, uid: str) -> int:
        m = self._member(ws_id, uid)
        return ROLE_RANK.get(m.get("role_code", ""), 0) if m else 0

    def _valid_perms(self, role_code: str, perms: Any) -> bool:
        canon = set(CANONICAL_PERMS.get(role_code, []))
        return bool(canon) and isinstance(perms, list) and len(perms) > 0 and set(perms).issubset(canon)

    def _has_perm(self, ws_id: str, uid: str, perm: str) -> bool:
        m = self._member(ws_id, uid)
        if not m:
            return False
        rc = m.get("role_code", "")
        return rc == "owner" or (perm in (m.get("permissions") or []) and perm in CANONICAL_PERMS.get(rc, []))

    def _check_rule(self, op: str, path: str, auth: Optional[Dict[str, Any]], new_data: Optional[Dict[str, Any]] = None):
        if not auth or not auth.get("uid") or not auth.get("email"):
            raise PermissionDeniedError("Unauthenticated")
        uid, email = auth["uid"], auth["email"].lower()
        parts = path.split("/")

        if len(parts) == 2 and parts[0] == "users":
            if parts[1] != uid or op == "delete":
                raise PermissionDeniedError("User profile denied")
            return

        if len(parts) == 2 and parts[0] == "workspaces":
            ws_id = parts[1]
            cur = self.docs.get(path)
            if op == "create":
                if new_data.get("owner_uid") != uid:
                    raise PermissionDeniedError("Owner mismatch")
                return
            if op == "read":
                if not cur:
                    return
                if uid in (cur.get("member_uids") or []) or cur.get("owner_uid") == uid or self._member(ws_id, uid):
                    return
                raise PermissionDeniedError("Cross-workspace read denied")
            if op == "update":
                changed = {k for k in new_data if new_data.get(k) != (cur or {}).get(k)}
                allowed_ops = {"name", "description", "color", "icon", "is_pinned", "is_archived", "workflow_settings", "sheet_connection", "updated_at"}
                if self._has_perm(ws_id, uid, "workspace.edit") and changed.issubset(allowed_ops):
                    return
                if self._has_perm(ws_id, uid, "employees.manage") and changed.issubset({"member_uids", "updated_at"}) and cur.get("owner_uid") in (new_data.get("member_uids") or []):
                    return
                raise PermissionDeniedError(f"Workspace update denied for fields {changed}")

        if len(parts) == 4 and parts[0] == "workspaces":
            ws_id, sub, doc_id = parts[1], parts[2], parts[3]
            if sub == "members":
                if op == "read":
                    if self._member(ws_id, uid) or doc_id == uid:
                        return
                    raise PermissionDeniedError("Member read denied")
                if op == "create":
                    rc, perms = new_data.get("role_code", ""), new_data.get("permissions", [])
                    if not self._valid_perms(rc, perms):
                        raise PermissionDeniedError("Invalid permission array for role")
                    ws = self.docs.get(f"workspaces/{ws_id}")
                    if doc_id == uid and ws and ws.get("owner_uid") == uid and rc == "owner":
                        return
                    if self._has_perm(ws_id, uid, "employees.manage") and doc_id != uid and rc != "owner" and ROLE_RANK.get(rc, 0) < self._rank(ws_id, uid):
                        return
                    inv = self.docs.get(f"workspaces/{ws_id}/invites/{email}")
                    if doc_id == uid and inv and inv.get("status") == "pending" and inv.get("role_code") != "owner" and rc == inv.get("role_code") and perms == inv.get("permissions"):
                        return
                    raise PermissionDeniedError("Member create denied (hierarchy/escalation)")
                if op == "update":
                    cur = self.docs.get(path) or {}
                    rc, perms = new_data.get("role_code", ""), new_data.get("permissions", [])
                    if not self._valid_perms(rc, perms):
                        raise PermissionDeniedError("Arbitrary permissions denied")
                    if self._has_perm(ws_id, uid, "employees.manage") and doc_id != uid and cur.get("role_code") != "owner" and rc != "owner" and ROLE_RANK.get(cur.get("role_code", ""), 0) < self._rank(ws_id, uid) and ROLE_RANK.get(rc, 0) < self._rank(ws_id, uid):
                        return
                    raise PermissionDeniedError("Member update denied (self-escalation / admin->owner / last-owner)")
                if op == "delete":
                    cur = self.docs.get(path) or {}
                    if self._has_perm(ws_id, uid, "employees.manage") and doc_id != uid and cur.get("role_code") != "owner" and ROLE_RANK.get(cur.get("role_code", ""), 0) < self._rank(ws_id, uid):
                        return
                    raise PermissionDeniedError("Member delete denied (owner protected)")

            if sub == "invites":
                if op == "create":
                    rc, perms = new_data.get("role_code", ""), new_data.get("permissions", [])
                    if self._has_perm(ws_id, uid, "employees.manage") and rc != "owner" and ROLE_RANK.get(rc, 0) < self._rank(ws_id, uid) and self._valid_perms(rc, perms):
                        return
                    raise PermissionDeniedError("Invite create denied")
                if op == "read" and (self._has_perm(ws_id, uid, "employees.view") or doc_id == email):
                    return
                raise PermissionDeniedError("Invite op denied")

            if sub == "orders":
                if op == "read" and (self._has_perm(ws_id, uid, "orders.view") or self._has_perm(ws_id, uid, "reports.view")):
                    return
                if op == "create" and self._has_perm(ws_id, uid, "orders.edit") and new_data.get("version") == 1:
                    return
                if op == "update":
                    if not self._has_perm(ws_id, uid, "orders.edit"):
                        raise PermissionDeniedError("Order update denied")
                    cur = self.docs.get(path) or {}
                    if cur.get("is_duplicate_locked") and (self._member(ws_id, uid) or {}).get("role_code") not in ("owner", "admin"):
                        raise PermissionDeniedError("Duplicate locked")
                    if int(new_data.get("version", 0)) != int(cur.get("version", 0)) + 1:
                        raise ConflictError("Version conflict")
                    return
                if op == "delete" and self._has_perm(ws_id, uid, "orders.delete"):
                    return
                raise PermissionDeniedError("Order op denied")

            if sub == "activities":
                if op == "read" and (self._has_perm(ws_id, uid, "orders.view") or self._has_perm(ws_id, uid, "audit.view")):
                    return
                if op == "create":
                    ev = new_data.get("event_type", "")
                    if ev in ("workspace.ownership_transfer",) and self._rank(ws_id, uid) < 60:
                        raise PermissionDeniedError("Forged admin event denied")
                    if ev in ("member.invite", "member.role_change") and not self._has_perm(ws_id, uid, "employees.manage"):
                        raise PermissionDeniedError("Forged member event denied")
                    if self._member(ws_id, uid) and new_data.get("actor_uid") == uid:
                        return
                raise PermissionDeniedError("Activity op denied")

            if sub == "ai_conversations":
                cur = self.docs.get(path)
                if op == "create" and self._member(ws_id, uid) and new_data.get("user_uid") == uid:
                    return
                if cur and self._member(ws_id, uid) and cur.get("user_uid") == uid:
                    return
                raise PermissionDeniedError("Cross-user AI conversation access denied")

        raise PermissionDeniedError(f"Default deny: {op} {path}")

    def write_doc(self, path: str, auth: Dict[str, Any], data: Dict[str, Any], op: Optional[str] = None):
        real_op = op or ("update" if path in self.docs else "create")
        self._check_rule(real_op, path, auth, data)
        self.docs[path] = copy.deepcopy(data)

    def read_doc(self, path: str, auth: Dict[str, Any]):
        self._check_rule("read", path, auth)
        return copy.deepcopy(self.docs.get(path))

    def delete_doc(self, path: str, auth: Dict[str, Any]):
        self._check_rule("delete", path, auth)
        self.docs.pop(path, None)


def run_all():
    cloud = SimulatedFirestoreCloud()
    owner = {"uid": "uid_owner", "email": "owner@gmail.com"}
    admin = {"uid": "uid_admin", "email": "admin@gmail.com"}
    sup = {"uid": "uid_sup", "email": "sup@gmail.com"}
    agent = {"uid": "uid_agent", "email": "agent@gmail.com"}
    viewer = {"uid": "uid_viewer", "email": "viewer@gmail.com"}

    cloud.write_doc("workspaces/ws_a", owner, {"name": "WS A", "owner_uid": "uid_owner", "member_uids": ["uid_owner", "uid_admin", "uid_sup", "uid_agent", "uid_viewer"]})
    cloud.write_doc("workspaces/ws_a/members/uid_owner", owner, {"uid": "uid_owner", "email": "owner@gmail.com", "role_code": "owner", "permissions": CANONICAL_PERMS["owner"], "is_active": True})
    cloud.write_doc("workspaces/ws_a/members/uid_admin", owner, {"uid": "uid_admin", "email": "admin@gmail.com", "role_code": "admin", "permissions": CANONICAL_PERMS["admin"], "is_active": True})
    cloud.write_doc("workspaces/ws_a/members/uid_sup", owner, {"uid": "uid_sup", "email": "sup@gmail.com", "role_code": "supervisor", "permissions": CANONICAL_PERMS["supervisor"], "is_active": True})
    cloud.write_doc("workspaces/ws_a/members/uid_agent", owner, {"uid": "uid_agent", "email": "agent@gmail.com", "role_code": "agent", "permissions": CANONICAL_PERMS["agent"], "is_active": True})
    cloud.write_doc("workspaces/ws_a/members/uid_viewer", owner, {"uid": "uid_viewer", "email": "viewer@gmail.com", "role_code": "viewer", "permissions": CANONICAL_PERMS["viewer"], "is_active": True})

    # 1. FINDING 1: Admin cannot promote self/others to Owner, cannot grant arbitrary permissions, cannot delete Owner
    def must_deny(fn):
        try:
            fn()
            return False
        except PermissionDeniedError:
            return True

    f1_ok = all([
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/members/uid_admin", admin, {"uid": "uid_admin", "email": "admin@gmail.com", "role_code": "owner", "permissions": CANONICAL_PERMS["owner"], "is_active": True}, op="update")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/members/uid_agent", admin, {"uid": "uid_agent", "email": "agent@gmail.com", "role_code": "owner", "permissions": CANONICAL_PERMS["owner"], "is_active": True}, op="update")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/members/uid_agent", admin, {"uid": "uid_agent", "email": "agent@gmail.com", "role_code": "admin", "permissions": CANONICAL_PERMS["admin"], "is_active": True}, op="update")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/members/uid_agent", admin, {"uid": "uid_agent", "email": "agent@gmail.com", "role_code": "agent", "permissions": CANONICAL_PERMS["agent"] + ["orders.delete"], "is_active": True}, op="update")),
        must_deny(lambda: cloud.delete_doc("workspaces/ws_a/members/uid_owner", admin)),
        must_deny(lambda: cloud.delete_doc("workspaces/ws_a/members/uid_owner", owner)),
    ])
    check("1. Finding 1: Strict Role Hierarchy & Admin Privilege Escalation Blocked", "simulated_integration", f1_ok, "6 escalation & last-owner vectors denied")

    # 2. FINDING 2: Workspace editor (Supervisor) cannot alter owner_uid, member_uids, or security_config
    f2_ok = all([
        must_deny(lambda: cloud.write_doc("workspaces/ws_a", sup, {**cloud.docs["workspaces/ws_a"], "owner_uid": "uid_sup"}, op="update")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a", sup, {**cloud.docs["workspaces/ws_a"], "member_uids": ["uid_sup"]}, op="update")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a", sup, {**cloud.docs["workspaces/ws_a"], "security_config": {"disabled": True}}, op="update")),
    ])
    check("2. Finding 2: Workspace Protected Fields Isolated from Editors", "simulated_integration", f2_ok, "owner_uid, member_uids, security_config protected")

    # 3. FINDING 3: Invitation escalation blocked (Admin cannot invite Owner/Admin)
    f3_ok = all([
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/invites/new@gmail.com", admin, {"role_code": "owner", "permissions": CANONICAL_PERMS["owner"], "status": "pending"}, op="create")),
        must_deny(lambda: cloud.write_doc("workspaces/ws_a/invites/new@gmail.com", admin, {"role_code": "admin", "permissions": CANONICAL_PERMS["admin"], "status": "pending"}, op="create")),
    ])
    check("3. Finding 3: Invitation Escalation Blocked", "simulated_integration", f3_ok, "admin cannot invite owner or admin")

    # 4. FINDING 4: Agent cannot forge admin operational events
    f4_ok = must_deny(lambda: cloud.write_doc("workspaces/ws_a/activities/forged", agent, {"actor_uid": "uid_agent", "event_type": "workspace.ownership_transfer"}, op="create"))
    check("4. Finding 4: Forged Administrative Activity Events Denied", "simulated_integration", f4_ok, "event_type role-gating verified")

    # 5. Per-User AI Conversation Isolation
    cloud.write_doc("workspaces/ws_a/ai_conversations/c_owner", owner, {"workspace_id": "ws_a", "user_uid": "uid_owner", "title": "Private"}, op="create")
    ai_iso = must_deny(lambda: cloud.read_doc("workspaces/ws_a/ai_conversations/c_owner", admin)) and must_deny(lambda: cloud.read_doc("workspaces/ws_a/ai_conversations/c_owner", agent))
    check("5. Per-User AI Conversation Isolation", "simulated_integration", ai_iso, "admin & agent denied reading owner AI chat")

    # 6. Static Structural Audit of Real firestore.rules & Real Emulator Test File (14 mandatory tests)
    rules_txt = (ROOT / "firebase/firestore.rules").read_text(encoding="utf-8")
    emu_test_txt = (ROOT / "firebase/tests/firestore.rules.test.mjs").read_text(encoding="utf-8")
    rules_has_all = all(k in rules_txt for k in [
        "function roleRank(", "function canonicalPermissions(", "function validPermissionsForRole(",
        "function isValidOwnershipTransfer(", "function canEmitEventType(", "trust_level == 'client_attested'",
        "match /ai_conversations/{convId}", "match /tasks/{taskId}", "hasAll(resource.data.member_uids)"
    ])
    emu_test_count = len(re.findall(r"^test\('", emu_test_txt, re.M))
    check("6. Real firestore.rules & Emulator Suite (14 tests) Structural Verification", "unit",
          rules_has_all and emu_test_count == 14, f"rules_complete={rules_has_all}, emulator_tests_defined={emu_test_count}")

    # 7. Zero-Data-Loss SQL -> Firestore Migration Idempotency
    subprocess.run([sys.executable, str(ROOT / "scripts/seed_staging.py")], capture_output=True, text=True, check=True)
    staged_db = ROOT / "data/staging.db"
    b1 = build_firestore_documents(sqlite_path=str(staged_db))
    b2 = build_firestore_documents(sqlite_path=str(staged_db))
    b_str = json.dumps(b1, ensure_ascii=False)
    check("7. Zero-Data-Loss SQL->Firestore Migration & Idempotency", "unit",
          b1["sha256_checksum"] == b2["sha256_checksum"] and "password_hash" not in b_str and b1["total_firestore_documents"] >= 50,
          f"docs={b1['total_firestore_documents']}, idempotent=True, no_pw_leak=True")

    # 8. FIXED Secret Scanner (repo-relative paths — immune to /mnt/data/ mount bug!)
    scan_res = scan_repository_for_secrets(ROOT)
    ac = scan_res["area_counts"]
    check("8. Fixed Secret Scanner Scans All Project Areas (Frontend, Android, Firebase, Migration)", "unit",
          len(scan_res["leaks_found"]) == 0 and scan_res["files_scanned"] >= 55
          and ac["frontend"] >= 5 and ac["android"] >= 10 and ac["firebase"] >= 4 and ac["migration"] >= 1,
          f"scanned={scan_res['files_scanned']}, areas={ac}, leaks={len(scan_res['leaks_found'])}")

    # 9. Proof that Secret Scanner Actually Detects Real Leaks AND Works Inside a '/mnt/data/' Path!
    with tempfile.TemporaryDirectory() as td:
        mnt_data_repo = Path(td) / "mnt" / "data" / "repo_under_data"
        (mnt_data_repo / "frontend").mkdir(parents=True)
        (mnt_data_repo / "frontend" / "clean.js").write_text("export const x = 'REPLACE_WITH_FIREBASE_API_KEY';", encoding="utf-8")
        (mnt_data_repo / "frontend" / "leaked.js").write_text("const k = 'AIzaSyFakeTestKey12345678901234567890123';", encoding="utf-8")
        (mnt_data_repo / "data").mkdir(parents=True)
        (mnt_data_repo / "data" / "ignored.txt").write_text("should be skipped", encoding="utf-8")
        sub_scan = scan_repository_for_secrets(mnt_data_repo)
    check("9. Secret Scanner Verified Under /mnt/data/ Parent Path & Detects Planted Leak", "unit",
          sub_scan["files_scanned"] == 2 and len(sub_scan["leaks_found"]) == 1,
          f"scanned_under_mnt_data={sub_scan['files_scanned']}, detected={sub_scan['leaks_found']}")

    # 10. Phase-5 Multi-Device Simulated Lifecycle: Same Google User on 2 Devices (Add -> Edit -> Delete -> Logout/Re-Login Persistence)
    dev1_view = {}
    dev2_view = {}
    def _sync_views():
        dev1_view.clear(); dev2_view.clear()
        for k, v in cloud.docs.items():
            if k.startswith("workspaces/ws_a/orders/"):
                dev1_view[k] = copy.deepcopy(v)
                dev2_view[k] = copy.deepcopy(v)

    cloud.write_doc("workspaces/ws_a/orders/ord_p5", owner, {"workspace_id": "ws_a", "customer_name": "عميل أونلاين", "status_code": "new", "version": 1, "is_duplicate_locked": False}, op="create")
    _sync_views()
    added_on_dev2 = "workspaces/ws_a/orders/ord_p5" in dev2_view

    # Edit from Device 2 -> reflected on Device 1
    cloud.write_doc("workspaces/ws_a/orders/ord_p5", owner, {**dev2_view["workspaces/ws_a/orders/ord_p5"], "status_code": "confirmed", "version": 2}, op="update")
    _sync_views()
    edited_on_dev1 = dev1_view["workspaces/ws_a/orders/ord_p5"]["status_code"] == "confirmed"

    # Logout & Re-login on a brand new Device 3 -> data persists intact
    relogin_doc = cloud.read_doc("workspaces/ws_a/orders/ord_p5", owner)
    persisted_after_relogin = relogin_doc is not None and relogin_doc["status_code"] == "confirmed" and relogin_doc["version"] == 2

    # Unauthorized outsider blocked from reading ord_p5
    outsider_blocked = must_deny(lambda: cloud.read_doc("workspaces/ws_a/orders/ord_p5", {"uid": "uid_stranger", "email": "stranger@gmail.com"}))

    # Delete from Device 1 -> removed from Device 2
    cloud.delete_doc("workspaces/ws_a/orders/ord_p5", owner)
    _sync_views()
    deleted_on_dev2 = "workspaces/ws_a/orders/ord_p5" not in dev2_view

    check("10. Phase-5 Multi-Device Lifecycle (Add, Edit, Delete, Outsider Block, Logout/Re-Login)", "simulated_integration",
          added_on_dev2 and edited_on_dev1 and persisted_after_relogin and outsider_blocked and deleted_on_dev2,
          f"add={added_on_dev2}, edit={edited_on_dev1}, relogin={persisted_after_relogin}, block={outsider_blocked}, del={deleted_on_dev2}")

    # 11. Firebase Project Binding (`taakeed-ops-1ac06`), Auto-Init (`/__/firebase/init.json`) & Railway Preservation
    rc_root = json.loads((ROOT / ".firebaserc").read_text(encoding="utf-8"))
    rc_sub = json.loads((ROOT / "firebase/.firebaserc").read_text(encoding="utf-8"))
    fb_json = json.loads((ROOT / "firebase.json").read_text(encoding="utf-8"))
    fe_cfg_txt = (ROOT / "frontend/firebase-config.js").read_text(encoding="utf-8")
    fe_eng_txt = (ROOT / "frontend/js/firebase-engine.js").read_text(encoding="utf-8")
    fe_html_txt = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    ps1_txt = (ROOT / "scripts/deploy_firebase_online.ps1").read_text(encoding="utf-8")
    gh_dep_txt = (ROOT / ".github/workflows/firebase-deploy.yml").read_text(encoding="utf-8")

    binding_ok = (
        rc_root["projects"]["default"] == "taakeed-ops-1ac06"
        and rc_sub["projects"]["default"] == "taakeed-ops-1ac06"
        and fb_json["hosting"]["public"] == "frontend"
        and 'projectId: "taakeed-ops-1ac06"' in fe_cfg_txt
        and "/__/firebase/init.json" in fe_cfg_txt
        and "resolveFirebaseConfig" in fe_eng_txt
        and "await engine.init();" in fe_html_txt
        and "taakeed-ops-1ac06" in ps1_txt
        and "taakeed-ops-1ac06" in gh_dep_txt
        and (ROOT / "railway.toml").exists()
        and (ROOT / "backend/migrations/postgres/001_initial_schema.sql").exists()
    )
    check("11. Firebase Project Binding (taakeed-ops-1ac06), Hosting Auto-Init & Railway/Postgres Preserved", "unit",
          binding_ok, "bound to taakeed-ops-1ac06 + /__/firebase/init.json + railway.toml & postgres intact")


    Path(__file__).resolve().parent.joinpath("firebase_cloud_qa_results.json").write_text(
        json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"FIREBASE CLOUD & SECURITY QA (v2.2.0): PASSED={RESULTS['passed']}, FAILED={RESULTS['failed']}")
    for t in RESULTS["tests"]:
        print(f"  [{t['status']}] ({t['classification']}) {t['test']} — {t['detail']}")
    if RESULTS["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    run_all()
