# البنية المعمارية ومخطط قاعدة البيانات — Taakeed Ops v1.1.0

## 1. المخطط المعماري (Architecture Diagram)
```text
┌────────────────────────────────────┐    ┌────────────────────────────────────┐
│  Android Native App (Kotlin/M3)    │    │    Web Admin & Responsive SPA      │
│  Flavors: staging / production     │    │  Workspaces / Master / Orders      │
│  Room + SQLCipher + WorkManager    │    │  RTL + Light/Dark + Auth Gate      │
└─────────────────┬──────────────────┘    └─────────────────┬──────────────────┘
                  │ HTTPS + Bearer JWT                      │ HTTPS + Bearer JWT
                  └────────────────────┬────────────────────┘
                                       ▼
          ┌────────────────────────────────────────────────────────┐
          │         Taakeed Ops Backend API (Python 3.11)          │
          │ Auth/RBAC (PBKDF2+JWT) | Rate Limiter | HSTS & CSP     │
          │ Workspace Isolation | Order Locks (409) | JSON Logs    │
          └──────────┬──────────────────────────────────┬──────────┘
                     │                                  │
                     ▼                                  ▼
 ┌────────────────────────────────────────┐  ┌─────────────────────────────────┐
 │ Dual-Engine DB Adapter (database.py)   │  │ Google OAuth 2.0 + Sheets v4    │
 │ Prod/Staging: PostgreSQL 16 (33 tables)│  │ Multi-Account Fernet Encrypted  │
 │ Dev/QA: SQLite WAL (PRAGMA FK = ON)    │  │ Drift + Conflict Center + 429   │
 └────────────────────────────────────────┘  └─────────────────────────────────┘
```

## 2. جداول قاعدة البيانات (33 جدولًا متطابقة بين SQLite و PostgreSQL 16)
1. **المنظمة والهوية والصلاحيات (7):** `organizations`, `users`, `roles`, `permissions`, `role_permissions`, `user_sessions`, `login_logs`
2. **مساحات العمل (4):** `workspaces`, `workspace_memberships`, `workspace_statuses`, `workspace_custom_fields`
3. **الأوردرات والعملاء والنشاط (7):** `customers`, `orders`, `order_status_history`, `order_assignments`, `order_notes`, `order_activities`, `saved_filters`
4. **المزامنة والتكامل السحابي (6):** `google_connections`, `sheet_connections`, `sync_jobs`, `sync_queue`, `sync_logs`, `sync_conflicts`
5. **واتساب والتقارير والتدقيق والنسخ (9):** `whatsapp_templates`, `whatsapp_message_logs`, `notifications`, `reports`, `audit_logs`, `import_jobs`, `export_jobs`, `backups`, `schema_migrations`

## 3. تفسير الإصلاح الجذري لخطأ Foreign Key في `sync_service.py`
* **الجذر الهندسي للمشكلة:** جدول `sync_logs` يحتوي على قيد علائقي `sync_job_id TEXT REFERENCES sync_jobs(id) ON DELETE SET NULL`. في الإصدار الأولي، كانت دالة `process_remote_pull_rows` تفحص تغيّر الأعمدة (Column Drift) وتُدرج تحذيرًا في `sync_logs` مرتبطًا بـ `job_id` قبل إدراج السجل الأب في `sync_jobs`، فرفضت قاعدة البيانات العملية احترامًا لقيد `PRAGMA foreign_keys = ON`.
* **الحل الجذري المطبّق:** إعادة ترتيب المعاملة الذرية داخل `with self.db.transaction()` بحيث يُنشأ السجل الأب في `sync_jobs` أولاً، ثم تُكتب سجلات `sync_logs` (تحذير تغيّر الأعمدة ثم ملخص الإتمام) مع الإبقاء التام على `PRAGMA foreign_keys = ON` والتحقق من سلامة القيود بـ `PRAGMA foreign_key_check` في اختبارات QA.
