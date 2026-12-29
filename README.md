# Taakeed Ops — تأكيد أوبس (v1.1.0 Staging Ready)

منصة برمجية متكاملة متعددة المساحات (Multi-Workspace) لإدارة الأوردرات وعمليات التأكيد وفرق العمل ومزامنة Google Sheets والتقارير الإدارية، مع دعم تطبيق Android أصلي ولوحة إدارة ويب.

## الجديد في الإصدار v1.1.0 (جاهز لـ GitHub و Render Staging)
- **تطابق كامل لقاعدة بيانات PostgreSQL 16 (33 جدولًا):** إضافة جميع الجداول الـ 33 + الفهارس المركبة + `pg_trgm` + سياسة Row-Level Security في `backend/migrations/postgres/001_initial_schema.sql`.
- **محرك قاعدة بيانات مزدوج (`backend/db/database.py`):** يتصل تلقائيًا بـ PostgreSQL (`psycopg` v3) عند وجود `DATABASE_URL=postgresql://...` على Render، ويعمل على SQLite WAL محليًا وفي الاختبارات.
- **تكامل Google OAuth 2.0 و Google Sheets API v4 الحقيقي (`backend/services/google_sheets_client.py`):** دعم ربط عدة حسابات Google وتجديد Tokens تلقائيًا وتشفيرها بـ Fernet.
- **تشديد أمان Staging/Production:** فرض متغيرات الأسرار عند التشغيل، قفل `/api/auth/bootstrap` تلقائيًا بعد إنشاء المالك الأول، ترويسات `HSTS` و `CSP`، وسجلات JSON مهيكلة متوافقة مع Render Log Explorer.
- **جاهزية GitHub & CI/CD:** ملف `.gitignore` صارم، `render.yaml` في جذر المستودع لـ Render Staging (Frankfurt)، وملفا GitHub Actions في `.github/workflows/` (بوابة اختبارات QA + بناء Android Staging Debug APK و Production Release APK).
- **اكتمال هيكل مشروع Android Gradle:** إضافة `settings.gradle.kts`, `build.gradle.kts`, `gradle.properties`, `MainActivity.kt`, `TaakeedApp.kt` مع Flavors مستقلة لـ `staging` و `production`.

## التشغيل السريع محليًا (Staging)
```bash
pip install -r requirements.txt
python scripts/seed_staging.py
TAAKEED_DB_PATH=data/staging.db python -m backend.server
```
ثم افتح المتصفح على `http://127.0.0.1:8080`.
لتشغيل الاختبارات الشاملة:
```bash
python tests/run_all_tests.py
```
