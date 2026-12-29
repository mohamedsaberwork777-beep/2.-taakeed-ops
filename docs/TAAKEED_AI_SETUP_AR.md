# دليل إعداد وتشغيل Taakeed Ops v2.2.0 + Taakeed AI (Google Gemini + Firebase Spark)

هذا الدليل يشرح بدقة خطوات تفعيل المنصة السحابية ومساعد الأعمال **Taakeed AI** عبر **Firebase AI Logic SDK** على خطة **Firebase Spark المجانية** دون إدخال بطاقة بنكية أو تضمين أي مفتاح API سري في الكود.

---

## 1. نطاق الوصول والخصوصية (تنبيه مهم)
* تسجيل الدخول بحساب **Google (Gmail)** يُستخدم لتحديد هوية المستخدم (`Firebase Auth UID`) فقط.
* **لا يطلب النظام** أي صلاحيات OAuth لقراءة بريد Gmail أو ملفات Google Drive الخاصة بالمستخدم.
* يقرأ **Taakeed AI** فقط البيانات المصرح بها داخل مساحة عمل المستخدم في Cloud Firestore وفق دوره (`Owner / Admin / Supervisor / Team Leader / Agent / Viewer`).

---

## 2. خطوات الإعداد في Firebase Console (خطة Spark المجانية)

### أ. المشروع وقاعدة البيانات والاستضافة
1. افتح [Firebase Console](https://console.firebase.google.com) وأنشئ مشروعًا على خطة **Spark (No-cost)** دون تفعيل Billing.
2. أنشئ **Cloud Firestore** في منطقة `eur3` أو `europe-west3` بوضع Production.
3. من **Authentication -> Sign-in method** فعّل **Google**، وانسخ **`Web client ID`** (ستحتاجه لـ Android).
4. أضف تطبيق **Web** وانسخ `apiKey`, `authDomain`, `projectId`, `appId` إلى `frontend/firebase-config.js` (دون رفع مفاتيح حقيقية في مستودع عام).
5. أضف تطبيق **Android** باسم الحزمة **`com.taakeed.ops`** مع بصمة **SHA-1** لشهادة التوقيع، وحمّل **`google-services.json`** (لا ترفعه إلى Git).

### ب. تفعيل Firebase AI Logic (Gemini Developer API — مؤهل لخطة Spark)
1. من القائمة الجانبية في Firebase Console افتح **Build -> AI Logic** واضغط **Get started**.
2. اختر مزوّد **Gemini Developer API** (لا تختر Vertex AI لأن Vertex AI يتطلب خطة Blaze).
3. راجع الحصص المجانية الحالية لنموذج **`gemini-2.5-flash`** (المحدّد افتراضيًا في `AI_CONFIG.model` و`BuildConfig.GEMINI_MODEL`).
   * **تنبيه شفاف حول الحدود:** الطبقة المجانية في Gemini Developer API **ليست غير محدودة**؛ لها حدود يومية وفي الدقيقة للطلبات والرموز (Tokens). يتضمن التطبيق حدًا وقائيًا يوميًا لكل مستخدم (`dailyUserSoftQuota = 80`) وفاصلًا زمنيًا (`1.5s`) لمنع استنزاف الحصة ومعالجة خطأ `429 / Quota Exhausted` بلطف.

### ج. تفعيل Firebase App Check (حماية طلبات AI وFirestore)
1. من **Build -> App Check** فعّل التطبيقين:
   * **Web:** سجّل مفتاح **reCAPTCHA v3** في Google Cloud ثم ضع الـ **Site Key** في `APP_CHECK_CONFIG.recaptchaV3SiteKey` داخل `frontend/firebase-config.js`.
   * **Android:** فعّل **Play Integrity** لنسخ Release، و**Debug Provider** أثناء التطوير المحلي (مُعدّ بالفعل داخل `TaakeedApp.kt`).

### د. نشر القواعد والفهارس وواجهة الويب
```bash
cp firebase/.firebaserc.example firebase/.firebaserc
# استبدل YOUR_FIREBASE_PROJECT_ID بمعرّف مشروعك الفعلي داخل firebase/.firebaserc
cd firebase
firebase login
firebase deploy --only firestore:rules,firestore:indexes,hosting
```

---

## 3. بناء Android APK عبر GitHub Actions
أضف السرّين التاليين في GitHub Repository -> **Settings -> Secrets and variables -> Actions**:
1. `GOOGLE_SERVICES_JSON_BASE64`: ناتج تحويل `google-services.json` إلى Base64.
2. `GOOGLE_WEB_CLIENT_ID`: قيمة Web Client ID من Firebase Auth Google Sign-In.

ثم شغّل Workflow **`Build Taakeed Ops Android Cloud APK (Firebase Spark)`** لتحميل `taakeed-ops-firebase-cloud-debug-apk`.

---

## 4. تشغيل اختبارات Firebase Emulator الحقيقية محليًا
```bash
cd firebase/tests
npm install
npm run test:rules
```
ينفّذ هذا الأمر جميع اختبارات الأمان الـ 14 الإلزامية على **Firestore Emulator الحقيقي** عبر `@firebase/rules-unit-testing`.

---

## 5. حدود خطة Spark وما يتطلب Blaze لاحقًا
| الميزة | متاحة مجانًا على Spark؟ | ملاحظات / بديل Spark |
| :--- | :---: | :--- |
| تسجيل دخول Gmail + Firestore اللحظي + الكاش الأوفلاين | **نعم** | 1 GiB تخزين، 50K قراءة/يوم، 20K كتابة/يوم |
| Firebase Hosting + App Check + Firestore Rules | **نعم** | 10 GB تخزين، 360 MB/يوم |
| Taakeed AI (Firebase AI Logic — Gemini Developer API) | **نعم (ضمن حصص مجانية محدودة)** | نموذج `gemini-2.5-flash`؛ عند تجاوز الحصة تظهر رسالة واضحة دون خصم مالي |
| AI Insights على لوحة التقارير | **نعم (عند الطلب On-Demand)** | حساب الحقائق محليًا + زر تحليل فوري عند الطلب لتفادي Polling مكلف |
| مهام مجدولة تلقائيًا بالخلفية (Cloud Functions Cron) أو تصدير PDF على الخادم | **لا (تتطلب Blaze)** | بديل Spark: التحليل عند الطلب + تصدير CSV من المتصفح + Apps Script Bridge (`scripts/google_sheets_bridge.gs`) |
