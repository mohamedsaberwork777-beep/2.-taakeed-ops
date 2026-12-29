# دليل النشر الاحترافي — GitHub Private Repo -> Render Staging (Frankfurt) -> Google OAuth -> Android APK

## المرحلة الأولى: رفع المشروع إلى GitHub Private Repository
1. فك ضغط `taakeed_ops_v1.1.0_staging_ready.zip` وادخل لمجلد `taakeed_ops_v1.1.0`.
2. أنشئ مستودعًا خاصًا (**Private Repository**) على GitHub باسم مثلاً `taakeed-ops`.
3. نفّذ الأوامر التالية محليًا (تأكد أن `.gitignore` موجود قبل `git add`):
```bash
git init -b main
git add .
git commit -m "chore: release taakeed-ops v1.1.0 staging-ready"
git checkout -b staging
git remote add origin https://github.com/<YOUR_USER>/taakeed-ops.git
git push -u origin main
git push -u origin staging
```
4. تأكد في تبويب **Actions** على GitHub أن Workflow `Taakeed Ops Backend QA & Security Gate` نجح باللون الأخضر.

## المرحلة الثانية: نشر بيئة Staging على Render (منطقة Frankfurt)
1. من لوحة [Render Dashboard](https://dashboard.render.com) اضغط **New -> Blueprint**.
2. اربط مستودع GitHub الخاص `taakeed-ops` واختر فرع `staging` (سيقرأ Render ملف `render.yaml` من جذر المستودع تلقائيًا).
3. عند ظهور المتغيرات المطلوبة (`sync: false`)، أدخلها مباشرة في Render Secrets (لا تضعها في أي ملف أو محادثة):
   - **`TAAKEED_SECRET_KEY`**: يولّده Render تلقائيًا (`generateValue: true`).
   - **`TAAKEED_ENCRYPTION_KEY`**: ولّده محليًا على جهازك بهذا الأمر ثم الصقه في Render Secrets:
     ```bash
     python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
   - اترك متغيرات `GOOGLE_OAUTH_*` فارغة مؤقتًا حتى المرحلة الثالثة.
4. اضغط **Apply** وانتظر حتى تظهر حالة `taakeed-ops-staging` خضراء (`Live`) مع فحص `/api/health` على HTTPS.
5. **تهيئة حساب المالك الأول (مرة واحدة فقط — يُقفل بعدها بـ 403):**
```bash
curl -X POST https://taakeed-ops-staging.onrender.com/api/auth/bootstrap \
  -H "Content-Type: application/json" \
  -d '{"org_name":"Taakeed Staging","email":"owner@yourdomain.com","full_name":"المدير العام","password":"STRONG_PASSWORD_HERE"}'
```
6. **اختبار السيرفر الحي تلقائيًا (10 اختبارات End-to-End على Staging):**
```bash
python scripts/verify_staging.py https://taakeed-ops-staging.onrender.com owner@yourdomain.com 'STRONG_PASSWORD_HERE'
```

## المرحلة الثالثة: تفعيل Google OAuth 2.0 الحقيقي
1. افتح [Google Cloud Console](https://console.cloud.google.com) -> أنشئ مشروعًا جديدًا باسم `Taakeed Ops Staging`.
2. من **APIs & Services -> Library** فعّل:
   - **Google Sheets API**
   - **Google Drive API**
3. من **OAuth consent screen** اختر `External` (في وضع Testing) وأضف حسابات Google المسموح لها بالربط في Test Users.
4. من **Credentials -> Create Credentials -> OAuth Client ID -> Web Application**:
   - أضف Authorized Redirect URI: `https://taakeed-ops-staging.onrender.com/api/google/oauth/callback`
5. انسخ `Client ID` و `Client Secret` إلى **Render Environment Secrets** داخل خدمة `taakeed-ops-staging`:
   - `GOOGLE_OAUTH_CLIENT_ID`
   - `GOOGLE_OAUTH_CLIENT_SECRET`
   - `GOOGLE_OAUTH_REDIRECT_URI=https://taakeed-ops-staging.onrender.com/api/google/oauth/callback`
6. سيعيد Render تشغيل الخدمة تلقائيًا، وبعدها يعمل `POST /api/google/oauth/start` لربط عدة حسابات Google وعدة Sheets بمساحات عمل مختلفة.

## المرحلة الرابعة: بناء Android Staging APK عبر GitHub Actions
1. في GitHub Repository -> **Settings -> Secrets and variables -> Actions** أضف:
   - `STAGING_API_BASE_URL` = `https://taakeed-ops-staging.onrender.com/`
2. من تبويب **Actions** شغّل Workflow **`Build Taakeed Ops Android APK (Staging & Release)`** وحمّل Artifact باسم `taakeed-ops-staging-debug-apk`.
3. لنسخة Production Release الموقّعة لاحقًا (بعد موافقتك على Staging)، أضف `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`, `PROD_API_BASE_URL` في GitHub Secrets.
