# دليل التشغيل من الصفر والنشر والنسخ الاحتياطي — v1.1.0

## 1. التشغيل المحلي من الصفر
```bash
unzip taakeed_ops_v1.1.0_staging_ready.zip
cd taakeed_ops_v1.1.0
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python tests/run_all_tests.py
python scripts/seed_staging.py
TAAKEED_DB_PATH=data/staging.db python -m backend.server
```

## 2. النسخ الاحتياطي والاستعادة
- إنشاء نسخة مساحة: `POST /api/workspaces/{ws_id}/backups` (تُحفظ مع `sha256_checksum`).
- استعادة نسخة مساحة: `POST /api/workspaces/{ws_id}/backups/{backup_id}/restore` (يتحقق من `SHA-256` ويستعيد الجداول والعلاقات داخل معاملة ذرية دون المساس بأي مساحة أخرى).
- في الإنتاج على PostgreSQL: تفعيل نسخ Render اليومية (PITR) + `pg_dump --format=custom` أسبوعيًا لتخزين مشفر خارجي.
