# دليل نشر Taakeed Ops على Railway وبناء Android APK

هذا هو الدليل الأساسي لنشر بيئة **Staging** (ثم **Production**) لمنصة **تأكيد أوبس (Taakeed Ops)** على **Railway** مع قاعدة بيانات **PostgreSQL** وتوليد تطبيق **Android APK** عبر **GitHub Actions**.

> **ملاحظة:** تم الإبقاء على ملفات Render القديمة (`deploy/render.yaml` و `render.yaml`) كمرجع دون حذفها، ولا تتعارض نهائيًا مع ملف `railway.toml` المستخدم كمسار نشر أساسي على Railway.

---

## 1. إعداد مشروع Railway وقاعدة بيانات PostgreSQL

1. افتح لوحة [Railway](https://railway.app) وأنشئ مشروعًا جديدًا (**New Project**).
2. أضف قاعدة بيانات **PostgreSQL** داخل المشروع عبر **+ Create -> Database -> Add PostgreSQL**.
   - ستُنشأ خدمة باسم افتراضي غالبًا **`Postgres`** (تحقّق من الاسم الفعلي للخدمة في مشروعك).
3. أضف خدمة التطبيق عبر **+ Create -> GitHub Repo** واختر مستودعك:
   `https://github.com/mohamedsaberwork777-beep/2.-taakeed-ops` (فرع `main`).
4. **مهم جدًا بخصوص Docker Build Context:**
   - في إعدادات خدمة التطبيق على Railway (**Settings -> Source / Root Directory**)، **اترك Root Directory فارغًا** (جذر المستودع).
   - **لا** تضبط Root Directory على `deploy`؛ لأن `railway.toml` في جذر المستودع يوجّه Railway لاستخدام `dockerfilePath = "deploy/Dockerfile"` مع الحفاظ على جذر المستودع كسياق بناء ليصل إلى `requirements.txt` و`backend/` و`frontend/` و`scripts/`.

---

## 2. إعداد متغيرات البيئة (Railway Variables & Reference Variable)

داخل خدمة التطبيق في Railway اذهب إلى تبويب **Variables** وأضف المتغيرات التالية (لا تضع أي أسرار داخل GitHub أو ملفات الكود):

| المتغير | القيمة / المصدر | إجباري في Staging؟ | ملاحظات |
| :--- | :--- | :---: | :--- |
| **`DATABASE_URL`** | `${{Postgres.DATABASE_URL}}` | **نعم (إجباري)** | متغير مرجعي (Reference Variable) من خدمة PostgreSQL؛ إذا كان اسم خدمة القاعدة مختلفًا غيّر `Postgres` إلى الاسم الفعلي |
| **`TAAKEED_ENV`** | `staging` | **نعم (إجباري)** | يمنع الرجوع الصامت إلى SQLite ويفعّل فحص الأسرار والسجلات المهيكلة |
| **`TAAKEED_ENFORCE_HTTPS`** | `true` | **نعم (إجباري)** | يفعّل HSTS ويرفض اتصالات HTTP غير الآمنة خلف البروكسي |
| **`TAAKEED_SECRET_KEY`** | مفتاح عشوائي ≥ 32 حرفًا | **نعم (إجباري)** | ولّده محليًا بالأمر أسفل الجدول |
| **`TAAKEED_ENCRYPTION_KEY`** | مفتاح Fernet صالح | **نعم (إجباري)** | ولّده محليًا بالأمر أسفل الجدول؛ يتحقق الخادم من صحته عند الإقلاع |
| **`GOOGLE_OAUTH_CLIENT_ID`** | *(اختياري حاليًا)* | لا | اتركه فارغًا حاليًا ولن يمنع تشغيل التطبيق |
| **`GOOGLE_OAUTH_CLIENT_SECRET`** | *(اختياري حاليًا)* | لا | اتركه فارغًا حاليًا |
| **`GOOGLE_OAUTH_REDIRECT_URI`** | *(اختياري حاليًا)* | لا | `https://<YOUR-RAILWAY-DOMAIN>/api/google/oauth/callback` لاحقًا |

> **ملاحظة حول `PORT`:** تحقن Railway متغير `PORT` تلقائيًا، ويستمع `backend/server.py` على `0.0.0.0:$PORT` كما يقرأ `deploy/Dockerfile` نفس `$PORT` في فحص `HEALTHCHECK`.

### توليد المفاتيح السرية محليًا (لا ترسلها في أي محادثة):
```bash
# 1. توليد TAAKEED_SECRET_KEY (64 حرفًا)
python -c "import secrets; print(secrets.token_hex(32))"

# 2. توليد TAAKEED_ENCRYPTION_KEY (مفتاح Fernet صالح)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

---

## 3. تفعيل النطاق العام وفحص الجاهزية (Health Check & Migrations)

1. من تبويب **Settings -> Networking -> Public Networking** داخل خدمة التطبيق على Railway اضغط **Generate Domain** للحصول على رابط HTTPS مثل:
   `https://<your-service>.up.railway.app`
2. عند تشغيل الحاوية:
   - ينتظر الخادم جاهزية PostgreSQL مع إعادة المحاولة تلقائيًا (`TAAKEED_DB_CONNECT_RETRIES=10`).
   - يطبّق `backend/migrations/postgres/001_initial_schema.sql` بأمان (`CREATE TABLE IF NOT EXISTS` دون حذف أو تعديل أي بيانات موجودة).
   - يفحص Railway المسار `/api/health` الذي ينفذ استعلامًا فعليًا (`SELECT 1` + عدد الـ Migrations) ويرجع `200 OK` عند اتصال PostgreSQL أو `503 Service Unavailable` إذا كانت القاعدة غير متاحة.
3. تأكد من نجاح النشر بفتح:
   `https://<your-service>.up.railway.app/api/health`
   يجب أن ترى `"status": "ok"` و `"engine": "postgresql"` و `"connected": true`.

---

## 4. تهيئة أول حساب مدير واختبار السيرفر الحي

1. **إنشاء حساب المالك الأول (مرة واحدة فقط — يُقفل المسار بعدها بـ 403 تلقائيًا):**
```bash
curl -X POST https://<your-service>.up.railway.app/api/auth/bootstrap \
  -H "Content-Type: application/json" \
  -d '{"org_name":"Taakeed Ops Staging","email":"owner@yourdomain.com","full_name":"المدير العام","password":"STRONG_PASSWORD_HERE"}'
```
2. **تشغيل سكريبت التحقق الشامل ضد السيرفر الحي:**
```bash
python scripts/verify_staging.py https://<your-service>.up.railway.app owner@yourdomain.com 'STRONG_PASSWORD_HERE'
```

---

## 5. بناء وتنزيل Android APK المتصل بسيرفر Railway عبر GitHub Actions

1. افتح مستودعك على GitHub وانتقل إلى تبويب **Actions**:
   `https://github.com/mohamedsaberwork777-beep/2.-taakeed-ops/actions`
2. من القائمة الجانبية اختر Workflow باسم:
   **`Build Taakeed Ops Android APK (Railway Staging & Production Release)`**
3. اضغط **Run workflow** وأدخل في خانة **`staging_api_url`** رابط Railway العام الذي حصلت عليه (بصيغة `https://<your-service>.up.railway.app/`).
4. بعد انتهاء التشغيل بنجاح، ستجد ملف الـ APK للتحميل أسفل الصفحة في قسم **Artifacts** باسم:
   **`taakeed-ops-railway-staging-debug-apk`**
   (مأخوذ من المسار `android/app/build/outputs/apk/staging/debug/*.apk`).
5. فك الضغط وثبّت ملف `.apk` على هاتف Android مباشرة (نسخة Debug قابلة للتثبيت للاختبار دون الحاجة إلى Keystore خاص).
