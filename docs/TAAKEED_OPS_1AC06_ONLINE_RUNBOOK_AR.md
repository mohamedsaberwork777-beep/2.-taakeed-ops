# دليل التشغيل السحابي الأونلاين — Taakeed Ops (المشروع: `taakeed-ops-1ac06`)

## 1. تقييم اختيار قاعدة البيانات: Cloud Firestore مقابل Firebase SQL Connect (سابقًا Data Connect) مقابل Railway PostgreSQL

| المعيار | **Cloud Firestore (الخيار المعتمد للعمل الأونلاين الفوري)** | **Firebase SQL Connect (سابقًا Data Connect)** | **Railway PostgreSQL (محفوظ كخيار بديل)** |
| :--- | :--- | :--- | :--- |
| **التوافق مع الخطة المجانية Spark (دون بطاقة)** | **نعم بالكامل** (1 GiB تخزين، 50K قراءة/يوم، 20K كتابة/يوم) | **لا** — يعتمد على Cloud SQL for PostgreSQL ويتطلب **Blaze Plan** وفوترة منفصلة للخادم بعد أي فترة تجريبية | يتطلب رصيدًا/اشتراك استضافة بعد الحد التجريبي |
| **المزامنة اللحظية Real-Time بين الأجهزة** | **أصلية ومباشرة (`onSnapshot`)** دون Polling | ليست مزامنة لحظية أصلية مثل Firestore (تعتمد على GraphQL queries/mutations) | تعتمد على SSE / Polling عبر خادم Python |
| **العمل أوفلاين (Offline Persistence)** | **مدمج أصليًا** (Multi-Tab IndexedDB للويب + 100MB للـ Android) | محدود مقارنةً بـ Firestore | يتطلب طبقة تخزين ومزامنة مخصصة |
| **الأمان والصلاحيات بدون سيرفر خلفي** | **Firestore Security Rules** كاملة (مكتوبة ومختبرة بـ 14 اختبار Emulator) | عبر `@auth` في GraphQL على Blaze | عبر خادم Python RBAC |
| **متى نحتفظ بـ PostgreSQL / Railway؟** | نحتفظ بمجلد `backend/` و`railway.toml` و`migration/migrate_sql_to_firestore.py` دون حذف لسهولة الترحيل أو التقارير التحليلية الضخمة (50K+ سجل) مستقبلًا | مناسب فقط عند الترقية لاحقًا لـ Blaze والاحتياج لاستعلامات SQL معقدة على Cloud SQL | مناسب إذا قررت الشركة تشغيل سيرفر مخصص لاحقًا |

---

## 2. التشغيل الأوتوماتيكي بسطر واحد على جهازك (Windows 10)

بعد فك ضغط المشروع على جهازك، افتح **PowerShell** داخل مجلد المشروع ونفّذ:
```powershell
.\scripts\deploy_firebase_online.ps1
```
يقوم السكربت تلقائيًا بـ:
1. تثبيت Firebase CLI (إن لم يكن مثبتًا) وتسجيل الدخول بحساب Google المالك للمشروع `taakeed-ops-1ac06`.
2. إنشاء/جلب تطبيق الويب وتعبئة `frontend/firebase-config.js` بالقيم الحقيقية تلقائيًا (كما أن الواجهة تقرأ `/__/firebase/init.json` تلقائيًا عند نشرها على Firebase Hosting).
3. إنشاء/جلب تطبيق Android (`com.taakeed.ops`) وتحميل `android/app/google-services.json` (مستثنى من Git تلقائيًا).
4. نشر `firestore.rules` و`firestore.indexes.json` وواجهة الويب على الرابط المباشر:
   **`https://taakeed-ops-1ac06.web.app`**

---

## 3. الخطوتان اليدويتان الوحيدتان داخل Firebase Console (دقيقة واحدة)
افتح `https://console.firebase.google.com/project/taakeed-ops-1ac06`:
1. **Authentication -> Sign-in method -> Google -> Enable -> Save** (وانسخ `Web client ID` لسرّ `GOOGLE_WEB_CLIENT_ID` في GitHub Actions).
2. **Firestore Database -> Create database** (إن لم تكن منشأة بعد، اختر منطقة `eur3` أو `europe-west3` بوضع Production — ثم يُطبّق السكربت قواعد الأمان فورًا؛ **لا تستخدم Test Mode**).
3. *(اختياري لتفعيل Taakeed AI)*: **AI Logic -> Get started -> Gemini Developer API**.

---

## 4. النشر التلقائي المستمر عبر GitHub Actions
تمت إضافة Workflow `.github/workflows/firebase-deploy.yml`:
* أضف سرًا واحدًا في GitHub Secrets باسم `FIREBASE_SERVICE_ACCOUNT_TAAKEED_OPS` (ملف Service Account JSON من Firebase Project Settings -> Service accounts).
* بعدها أي `git push` إلى `main` ينشر القواعد والفهارس وتحديثات الواجهة تلقائيًا إلى `taakeed-ops-1ac06`.
