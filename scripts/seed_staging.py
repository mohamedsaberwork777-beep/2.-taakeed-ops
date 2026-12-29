import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.server import TaakeedApp

def seed(db_path: str = str(Path(__file__).resolve().parent.parent / "data" / "staging.db")):
    if os.path.exists(db_path): os.remove(db_path)
    app = TaakeedApp(db_path=db_path)
    app.auth.bootstrap_organization("شركة تأكيد للتجارة (Staging)", "owner@staging.taakeed.local", "مدير التشغيل", "StagingPass#2026")
    owner = app.auth.login("owner@staging.taakeed.local", "StagingPass#2026")["user"]
    ws1 = app.workspaces.create_workspace(owner, "مساحة العطور — شيت القاهرة", "مبيعات حملات ميتا", "#0F6B54", "sparkles")
    ws2 = app.workspaces.create_workspace(owner, "مساحة الملابس المنزلية — جملة", "مبيعات الجملة والقطاعي", "#0B69A3", "shopping-bag")
    ws3 = app.workspaces.create_workspace(owner, "مساحة الإكسسوارات — الصعيد", "حملات الصعيد", "#9A6700", "package")
    a1 = app.auth.create_user(owner, "agent1@staging.taakeed.local", "سارة أحمد (تجريبي)", "AgentPass#2026", "morning", [{"workspace_id": ws1["id"], "role_code": "agent"}])
    a2 = app.auth.create_user(owner, "agent2@staging.taakeed.local", "أحمد محمود (تجريبي)", "AgentPass#2026", "evening", [{"workspace_id": ws2["id"], "role_code": "agent"}])
    app.sync.bind_sheet_to_workspace(owner, ws1["id"], "1STAGING_SHEET_PERFUME_001", "Orders_Q4", {"الاسم": "customer_name", "رقم الهاتف": "phone_raw"}, spreadsheet_name="شيت العطور التجريبي")
    for n, p, g, addr, q, v, st, uid in [
        ("عميل تجريبي 1", "01012345678", "القاهرة", "مدينة نصر شارع عباس العقاد عمارة 14 الدور الثالث", 1, 999, "confirmed", a1["id"]),
        ("عميل تجريبي 2", "01123456789", "الاسكندريه", "سموحة شارع فوزي معاذ برج النور شقة 8", 2, 1998, "new", a1["id"]),
        ("عميل تجريبي 3", "01234567890", "الجيزه", "الشيخ زايد الحي الأول المجاورة الثانية فيلا 12", 1, 999, "no_answer", a1["id"]),
        ("عميل تجريبي 4", "01545678901", "الدقهلية", "المنصورة شارع قناة السويس أمام المحافظة", 1, 999, "rejected", a1["id"]),
    ]:
        app.orders.create_order(owner, ws1["id"], {"customer_name": n, "phone_raw": p, "governorate": g, "address": addr, "quantity": q, "order_value": v, "offer_name": "بوكس تجريبي", "status_code": st, "assigned_user_id": uid, "notes": "بيانات مصطنعة للاختبار"})
    app.orders.create_order(owner, ws2["id"], {"customer_name": "عميل جملة تجريبي", "phone_raw": "01099887766", "governorate": "الشرقية", "address": "الزقازيق شارع المحطة بجوار البنك الأهلي", "quantity": 5, "order_value": 4500, "offer_name": "باقة جملة", "status_code": "confirmed", "assigned_user_id": a2["id"]})
    print(f"Staging DB seeded cleanly at {db_path}: 3 Workspaces, 3 Users, 5 Orders.")

if __name__ == "__main__":
    seed()
