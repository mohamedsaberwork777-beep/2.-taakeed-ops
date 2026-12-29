# Taakeed Ops v2.2.0 — Cloud + Security + AI (Firebase Spark + Google Gemini)

منصة تشغيل أعمال سحابية مركزية متعددة المساحات والأجهزة لإدارة الأوردرات وعمليات التأكيد وفرق العمل، محصّنة أمنيًا على مستوى قاعدة البيانات ومدعومة بمساعد الأعمال **Taakeed AI (Google Gemini via Firebase AI Logic SDK)** على خطة **Firebase Spark المجانية**.

## أبرز مكونات v2.2.0
- **`firebase/`:** قواعد أمان Cloud Firestore المحصّنة (`firestore.rules`)، الفهارس المركبة (`firestore.indexes.json`)، وحزمة اختبارات Firebase Emulator الحقيقية (`firebase/tests/firestore.rules.test.mjs` — 14 اختبار أمان إلزامي).
- **`frontend/`:** تطبيق الويب السحابي (Gmail Sign-In + Firestore اللحظي + الكاش الأوفلاين + Firebase App Check + شاشة **Taakeed AI** + زر عائم + **AI Insights** + 16 أداة قراءة/كتابة بموافقة صريحة + إدارة المهام ونقل الملكية).
- **`android/`:** تطبيق Android أصلي (`com.taakeed.ops`) متوافق مع Firebase AI Logic Kotlin SDK وApp Check وCredential Manager Gmail Sign-In وكاش Firestore الأوفلاين 100MB.
- **`migration/` و`scripts/`:** أداة ترحيل آمنة من SQL إلى Firestore (`migrate_sql_to_firestore.py`) وجسر Google Sheets المجاني (`google_sheets_bridge.gs`).
- **`backend/` و`deploy/`:** محفوظة بالكامل دون حذف كخيار Self-Hosting بديل.
- **`docs/`:** `TAAKEED_AI_SETUP_AR.md`، `SECURITY_AUDIT_REPORT_v2.2.0.md`، `CHANGELOG_v2.2.0.md`، و`FIREBASE_SPARK_SETUP_AR.md`.

## أوامر الاختبار والتشغيل
```bash
# 1. اختبارات الأمان السحابي والترحيل وماسح الأسرار المُصلح
python tests/test_firebase_cloud.py

# 2. اختبارات Taakeed AI والأدوات الـ 16 وحماية Prompt Injection
python tests/test_taakeed_ai.py

# 3. اختبارات الباك اند المحفوظ + قياس 50,000 أوردر
python tests/run_all_tests.py

# 4. اختبارات Firebase Firestore Emulator الحقيقية (14 اختبار أمان — يتطلب Node 20 + Firebase CLI)
cd firebase/tests && npm install && npm run test:rules
```
