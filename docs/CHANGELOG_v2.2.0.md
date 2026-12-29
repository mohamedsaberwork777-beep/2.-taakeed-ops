# سجل التغييرات — Taakeed Ops v2.2.0 (Cloud + Security + AI)

## ما الجديد مقارنة بـ v2.0.1
### 1. التحصين الأمني الكامل (`firebase/firestore.rules` و`firebase/firestore.indexes.json`)
* إغلاق ثغرات Findings 1–4 بالكامل: هرمية أدوار رقمية (`roleRank`)، مصفوفة صلاحيات معيارية (`canonicalPermissions`)، منع ترقية Admin إلى Owner/Admin، حماية آخر مالك، نقل ملكية ذري صريح (`transferWorkspaceOwnership`)، فصل حقول تحديث المساحة، تحصين دورة حياة الدعوات، وتقييد سجل `activities` بقائمة أحداث وصلاحيات `client_attested`.
* إضافة قواعد وفهارس للمجموعات الجديدة: `/tasks`, `/ai_conversations/{convId}/messages`, `/ai_insights`.

### 2. إصلاح علة ماسح الأسرار + إضافة اختبارات Firebase Emulator الحقيقية
* إصلاح علة `/mnt/data/` في `tests/test_firebase_cloud.py` و`tests/run_all_tests.py` عبر استخدام المسار النسبي `fp.relative_to(ROOT).parts` قبل الاستبعاد، مع اختبار إثبات يعمل داخل مسار افتراضي يحتوي على `/mnt/data/`.
* إنشاء حزمة اختبارات **Firebase Firestore Emulator** الحقيقية (`firebase/tests/firestore.rules.test.mjs` و`package.json` و`.github/workflows/firebase-emulator-tests.yml`) تغطي جميع اختبارات الأمان الـ 14 الإلزامية.

### 3. دمج Taakeed AI (Google Gemini via Firebase AI Logic SDK)
* **الويب:** إضافة `frontend/js/ai-context.js`, `frontend/js/ai-tools.js`, `frontend/js/taakeed-ai.js`، وتحديث `frontend/firebase-config.js` (دعم `AI_CONFIG` وFirebase App Check) و`frontend/index.html` (شاشة Taakeed AI المخصصة + زر FAB عائم + قسم AI Insights في لوحة التقارير + شاشة المهام + نقل الملكية وإدارة الأدوار).
* **Android:** ترقية `android/app/build.gradle.kts` (`firebase-bom:33.15.0` + `firebase-ai` + `firebase-appcheck-playintegrity`/`debug`)، تحديث `TaakeedApp.kt` و`FirebaseCloudRepository.kt` (الأحداث التشغيلية المركزية والمهام ومحادثات AI)، وإضافة `TaakeedAiService.kt` وتبويب `TaakeedAiTab` وزر FAB في `MainActivity.kt`.
* **16 أداة محكومة بالتطبيق:** 9 أدوات قراءة تلقائية + 7 أدوات كتابة مقيدة بتأكيد صريح من المستخدم.

## البنود التي لم تُختبر حيًا في بيئة المحادثة المعزولة (وتتطلب التشغيل المحلي / السحابي)
1. **تشغيل اختبارات Firebase Emulator الفعلية:** البيئة الحالية لا تحتوي على Node.js أو Firebase CLI؛ نفّذ محليًا:
   `cd firebase/tests && npm install && npm run test:rules` (أو عبر GitHub Actions Workflow `.github/workflows/firebase-emulator-tests.yml`).
2. **اختبار استدعاء Google Gemini الحي عبر Firebase AI Logic:** يتطلب ربط مشروع Firebase حقيقي في `frontend/firebase-config.js` وتفعيل AI Logic -> Gemini Developer API في Firebase Console ثم `firebase deploy`.
3. **بناء Android APK الفعلي (`gradle assembleDebug`):** يتطلب Android SDK / Gradle؛ نفّذه عبر `.github/workflows/android-build.yml` بعد إضافة `GOOGLE_SERVICES_JSON_BASE64` و`GOOGLE_WEB_CLIENT_ID` في GitHub Secrets.
4. **اختبار المزامنة الحية بين هاتف Android فعلي ومتصفح ويب:** يُجرى بعد خطوتي النشر وبناء APK أعلاه.
