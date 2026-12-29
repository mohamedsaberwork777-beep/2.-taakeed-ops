# دليل تحويل وتشغيل Taakeed Ops v2.0.0 على Firebase Spark (مجاني 100% دون بطاقة بنكية)

هذا الدليل يشرح خطوة بخطوة تشغيل منصة **تأكيد أوبس (Taakeed Ops v2.0.0)** كمنصة سحابية مركزية حقيقية متعددة المستخدمين والأجهزة، بتحديث لحظي (**Real-Time**) ودخول بحساب **Gmail**، على خطة **Firebase Spark المجانية بالكامل** دون إدخال بطاقة بنكية أو تفعيل Billing أو تجارب مؤقتة.

---

## 1. الخدمات المستخدمة وحدود الخطة المجانية (Firebase Spark — صفر بطاقة بنكية)

| الخدمة | الاستخدام في Taakeed Ops | حدود خطة Spark المجانية | هل تتطلب بطاقة/Blaze؟ |
| :--- | :--- | :--- | :---: |
| **Firebase Authentication (Google Sign-In)** | تسجيل الدخول بحساب Gmail للويب وAndroid | مجانية بالكامل لمزود Google القياسي | **لا** |
| **Cloud Firestore** | قاعدة البيانات المركزية + المزامنة اللحظية (`onSnapshot`) + الكاش الأوفلاين | **1 GiB** تخزين، **50,000** قراءة/يوم، **20,000** كتابة/يوم، **20,000** حذف/يوم، **10 GiB/شهر** نقل بيانات | **لا** |
| **Firebase Hosting** | استضافة واجهة الويب بـ HTTPS مجاني | **10 GB** تخزين، **360 MB/يوم** نقل بيانات | **لا** |
| **Firestore Security Rules & Indexes** | فرض الصلاحيات وعزل مساحات العمل على مستوى قاعدة البيانات | مجانية بالكامل | **لا** |
| **Google Apps Script Web App (`scripts/google_sheets_bridge.gs`)** | بديل مجاني تمامًا لـ Cloud Functions لربط Google Sheets | مجاني بحساب Google العادي (20,000 طلب URL/يوم، 6 دقائق/تنفيذ) | **لا** |

> **خدمات تم تجنبها عمدًا لأنها تتطلب Blaze Plan (بطاقة بنكية):**
> - **Firebase Cloud Functions** (تتطلب Blaze Plan) → تم استبدالها بـ `firestore.rules` + Firestore Transactions + Google Apps Script Bridge المجاني.
> - **Firebase Cloud Storage** (أصبح يتطلب Blaze للمشاريع الجديدة) → استيراد/تصدير CSV والنسخ الاحتياطي يتم مباشرة في المتصفح/الجهاز دون Cloud Storage.

### قيود يجب معرفتها للتخطيط المستقبلي
- إذا زاد عدد القراءات اليومية على Firestore عن **50,000 قراءة/يوم** أو الكتابات عن **20,000 كتابة/يوم** (يُقدَّر ذلك بتشغيل فريق كبير يفتح آلاف الأوردرات يوميًا دون فلاتر)، تتوقف القراءة/الكتابة مؤقتًا حتى بداية اليوم التالي (بتوقيت المحيط الهادئ) **ولا يتم تحصيل أي مبالغ مالية أبدًا** لأن Billing غير مفعّل.
- تم تفعيل **Persistent Local Cache** في الويب وAndroid وتحديد `limit(300–500)` في الاستعلامات لتقليل استهلاك القراءات إلى الحد الأدنى.

---

## 2. إنشاء مشروع Firebase (دون تفعيل Billing)

1. افتح [Firebase Console](https://console.firebase.google.com) وسجّل الدخول بحساب Google.
2. اضغط **Add project** وأنشئ مشروعًا باسم مثل `taakeed-ops-cloud` (يمكنك تعطيل Google Analytics لسرعة الإنشاء).
3. **تأكد أن الخطة هي Spark (No-cost)** — لا تضغط Upgrade ولا تُدخل أي بطاقة.
4. من القائمة الجانبية افتح **Build -> Firestore Database -> Create database**:
   - اختر أقرب منطقة لمصر: **`eur3 (europe-west)`** أو **`europe-west3 (Frankfurt)`**.
   - اختر **Start in production mode** (سنرفع قواعد الأمان المخصصة فورًا).

---

## 3. إعداد تسجيل الدخول بحساب Gmail (Google Sign-In)

1. من القائمة الجانبية افتح **Build -> Authentication -> Get started**.
2. من تبويب **Sign-in method** اختر **Google** -> فعّل **Enable** -> اختر بريد الدعم -> اضغط **Save**.
3. من نفس شاشة **Google** افتح قسم **Web SDK configuration** وانسخ قيمة:
   - **`Web client ID`** (ستحتاجها لمتغير `GOOGLE_WEB_CLIENT_ID` في تطبيق Android).
4. من تبويب **Settings -> Authorized domains** تأكد من وجود نطاق الاستضافة الخاص بك (`<PROJECT_ID>.web.app` و `<PROJECT_ID>.firebaseapp.com`).

---

## 4. ربط واجهة الويب ونشرها على Firebase Hosting + نشر Security Rules

1. في Firebase Console -> **Project Settings -> General -> Your apps** اضغط أيقونة الويب (`</>`) وسجّل تطبيقًا باسم `Taakeed Ops Web`.
2. انسخ القيم الأربعة (`apiKey`, `authDomain`, `projectId`, `appId`) وضعها داخل ملف **`frontend/firebase-config.js`** بدل القيم التي تبدأ بـ `REPLACE_`.
3. انسخ `firebase/.firebaserc.example` إلى `firebase/.firebaserc` واكتب `PROJECT_ID` الفعلي.
4. من جهازك (بعد تثبيت Node.js و Firebase CLI مرة واحدة `npm install -g firebase-tools`):
```bash
cd firebase
firebase login
firebase deploy --only firestore:rules,firestore:indexes,hosting
```
5. سيظهر لك رابط HTTPS مباشر مثل `https://<PROJECT_ID>.web.app` يعمل على جميع الأجهزة فورًا!

---

## 5. إعداد تطبيق Android (Gmail Sign-In + Firestore اللحظي + الأوفلاين)

1. في Firebase Console -> **Project Settings -> Your apps** اضغط أيقونة **Android**:
   - **Android package name:** `com.taakeed.ops`
   - **App nickname:** `تأكيد أوبس`
   - **Debug signing certificate SHA-1:** أضف بصمة SHA-1 (مطلوبة لعمل Google Sign-In على Android).
2. حمّل ملف **`google-services.json`** من Firebase Console.
3. **لبناء APK تلقائيًا عبر GitHub Actions (بدون تثبيت Android Studio):**
   - حوّل ملف `google-services.json` إلى Base64:
     - على Linux/Mac: `base64 -w 0 google-services.json`
     - على Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("google-services.json"))`
   - في مستودع GitHub -> **Settings -> Secrets and variables -> Actions** أضف السرّين:
     1. **`GOOGLE_SERVICES_JSON_BASE64`**: ناتج Base64 لملف `google-services.json`.
     2. **`GOOGLE_WEB_CLIENT_ID`**: قيمة Web Client ID من الخطوة 3.
   - من تبويب **Actions** شغّل **`Build Taakeed Ops Android Cloud APK (Firebase Spark)`** وحمّل Artifact باسم **`taakeed-ops-firebase-cloud-debug-apk`** وثبّته على هاتفك.

---

## 6. ترحيل البيانات القديمة (SQLite / PostgreSQL -> Cloud Firestore) دون فقدان أي سجل

1. نفّذ أولاً فحصًا جافًا (**Dry-Run**) للتأكد من سلامة العلاقات وعدد السجلات:
```bash
python migration/migrate_sql_to_firestore.py --sqlite data/staging.db --mode dry-run
```
2. أنشئ حزمة التحقق والنسخة الاحتياطية الموثقة بـ `SHA-256`:
```bash
python migration/migrate_sql_to_firestore.py --sqlite data/staging.db --mode export-bundle --out migration/firestore_migration_bundle.json
```
3. للرفع الفعلي إلى Cloud Firestore (من Firebase Console -> Project Settings -> Service Accounts -> Generate new private key، واحفظه خارج المشروع):
```bash
pip install firebase-admin
python migration/migrate_sql_to_firestore.py --sqlite data/staging.db --mode apply-firestore --service-account /path/to/service-account.json
```
* ملاحظة أمان: يتم استبعاد `password_hash` تلقائيًا أثناء الترحيل، ويتم إنشاء دعوات Gmail تلقائية (`/workspaces/{wsId}/invites/{email}`) لكل عضو قديم ليحصل على نفس صلاحياته فور أول دخول بـ Gmail!

---

## 7. قائمة جميع المتغيرات المطلوب إعدادها

| المتغير / الملف | المكان | الوظيفة |
| :--- | :--- | :--- |
| `FIREBASE_CONFIG` (`apiKey`, `authDomain`, `projectId`, `appId`) | `frontend/firebase-config.js` | ربط واجهة الويب بمشروع Firebase |
| `projects.default` (`YOUR_FIREBASE_PROJECT_ID`) | `firebase/.firebaserc` | تحديد المشروع المستهدف عند تنفيذ `firebase deploy` |
| `GOOGLE_SERVICES_JSON_BASE64` | GitHub Actions Secret | حقن `android/app/google-services.json` بأمان أثناء بناء APK |
| `GOOGLE_WEB_CLIENT_ID` | GitHub Actions Secret / `android/gradle.properties` | تفعيل Google Sign-In عبر Android Credential Manager |
| `SHARED_SECRET` *(اختياري)* | Google Apps Script -> Script Properties | حماية رابط Google Sheets Bridge المجاني |
