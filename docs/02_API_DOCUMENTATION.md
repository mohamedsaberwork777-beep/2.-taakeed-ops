# توثيق واجهة البرمجة — Taakeed Ops REST API v1.1.0

جميع المسارات المحمية تتطلب الترويسة `Authorization: Bearer <JWT_ACCESS_TOKEN>`.

| المسار | الطريقة | الصلاحية | الوظيفة |
| :--- | :---: | :--- | :--- |
| `/api/health` | GET | عام | فحص صحة الخادم ومحرك القاعدة وعدد Migrations |
| `/api/auth/bootstrap` | POST | عام (مرة واحدة فقط) | تهيئة المنظمة والمالك (يُقفل تلقائيًا بـ `403` بعد أول استخدام) |
| `/api/auth/login` | POST | عام | تسجيل الدخول + قفل الحساب بعد 5 محاولات خاطئة (`423`) |
| `/api/auth/logout` | POST | مصادَق | إبطال فوري للجلسة في `user_sessions` |
| `/api/auth/password-reset/request` | POST | عام | إنشاء رمز استعادة كلمة المرور (لا يُكشف في الاستجابة) |
| `/api/auth/password-reset/complete` | POST | عام | تحديث كلمة المرور وفك القفل وإبطال الجلسات |
| `/api/google/oauth/start` | POST | `integrations.manage` | توليد رابط تفويض Google OAuth 2.0 بحالة `state` موقّعة |
| `/api/google/oauth/callback` | GET | `state` موقّع | استلام كود Google وتخزين التوكنات مشفرة بـ Fernet |
| `/api/google/connections` | GET | `integrations.manage` | عرض حسابات Google المربوطة بالمنظمة |
| `/api/google/connections/{id}/spreadsheets` | GET | `integrations.manage` | جلب قائمة ملفات Google Sheets من حساب محدد |
| `/api/users` | GET/POST | `employees.view`/`manage` | عرض وإنشاء الموظفين وربطهم بالمساحات والأدوار |
| `/api/users/{id}/revoke-sessions` | POST | `employees.manage` | إنهاء جميع جلسات موظف فورًا |
| `/api/users/{id}/active` | PATCH | `employees.manage` | تفعيل أو تعطيل حساب موظف |
| `/api/roles` | POST | `employees.manage` | إنشاء دور مخصص بصلاحيات محددة |
| `/api/manager/workspaces` | GET | `workspace.manage_all` | لوحة مدير المساحات (الأخطاء، الحجم، الأداء) |
| `/api/workspaces` | GET/POST | عضوية / `workspace.create` | قائمة المساحات وإنشاء/استنساخ مساحة عمل |
| `/api/workspaces/import-preview` | POST | مصادَق | معاينة وتحليل ملف CSV/XLSX قبل الاستيراد |
| `/api/workspaces/{ws}` | PATCH/DELETE | `workspace.edit`/`delete` | تعديل، تثبيت، أرشفة، أو حذف المساحة بتأكيد الاسم |
| `/api/workspaces/{ws}/statuses` | GET/POST | `workspace.view`/`edit` | عرض وتخصيص حالات الأوردرات وقواعد الانتقال |
| `/api/workspaces/{ws}/orders` | GET/POST | `orders.view`/`edit` | البحث والفلترة وإنشاء الأوردرات |
| `/api/workspaces/{ws}/orders/{id}` | GET/PATCH/DELETE | `orders.view`/`edit`/`delete` | تفاصيل الأوردر وتحديثه مع فحص `expected_version` (`409`) |
| `/api/workspaces/{ws}/orders/{id}/lock` | POST/DELETE | `orders.edit` | حجز وتحرير الأوردر لمنع التعديل المتعارض |
| `/api/workspaces/{ws}/orders/bulk` | POST | `orders.bulk` | تنفيذ إجراءات جماعية |
| `/api/workspaces/{ws}/orders/auto-distribute` | POST | `orders.assign` | توزيع تلقائي متوازن حسب الحمل النشط |
| `/api/workspaces/{ws}/orders/import` | POST | `orders.import` | استيراد ملف أوردرات للمساحة |
| `/api/workspaces/{ws}/orders/export` | GET | `orders.export` | تصدير CSV أو XLSX أو ملف الشحن |
| `/api/workspaces/{ws}/reports` | GET | `reports.view` | تقرير المساحة ومقارنة اليوم بالأمس والشذوذات |
| `/api/workspaces/{ws}/reports/drilldown` | GET | `reports.view` | استعراض الأوردرات المكوّنة لأي رقم في التقرير |
| `/api/workspaces/{ws}/reports/export` | GET | `reports.export` | تصدير التقرير بصيغ PDF / XLSX / CSV |
| `/api/reports/master` | GET | `reports.view_master` | التقرير الإداري الإجمالي لكل المساحات دون تكرار |
| `/api/workspaces/{ws}/sync` | GET | `workspace.view` | حالة المزامنة والطابور والتعارضات والسجلات |
| `/api/workspaces/{ws}/sync/sheet` | POST | `integrations.manage` | ربط/تغيير Google Sheet لمساحة العمل |
| `/api/workspaces/{ws}/sync/pull` | POST | `integrations.manage` | سحب حي من Google Sheets API v4 |
| `/api/workspaces/{ws}/sync/conflicts/{cid}/resolve` | POST | `integrations.manage` | فض تعارض المزامنة (`keep_local` أو `accept_remote`) |
| `/api/workspaces/{ws}/sync/offline-batch` | POST | `orders.edit` | مزامنة دفعات تعديلات تطبيق Android الأوفلاين |
| `/api/workspaces/{ws}/backups` | POST | `backups.manage` | إنشاء نسخة احتياطية للمساحة ببصمة `SHA-256` |
| `/api/workspaces/{ws}/backups/{bid}/restore` | POST | `backups.manage` | استعادة ذرية كاملة لبيانات وعلاقات المساحة |
