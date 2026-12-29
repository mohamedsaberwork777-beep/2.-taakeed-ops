# تقرير التدقيق الأمني والإصلاحات — Taakeed Ops v2.2.0

## 1. ملخص الثغرات الأربع المؤكدة في v2.0.1 وكيفية إغلاقها في v2.2.0

| # | الثغرة المكتشفة في `v2.0.1` | الإصلاح المنفّذ في `firebase/firestore.rules` وعملاء Web/Android |
| :-: | :--- | :--- |
| **Finding 1** | **تصعيد صلاحيات Admin (`Admin Privilege Escalation`):** سمحت قاعدة `members` لأي مستخدم يملك `employees.manage` بتعديل أو إنشاء عضويات دون تقييد صارم لـ `role_code` و`permissions`، مما أتاح للـ Admin ترقية نفسه أو غيره إلى Owner أو تمرير مصفوفة صلاحيات عشوائية. | 1. تعريف هرمية أدوار صارمة (`owner=60 > admin=50 > supervisor=40 > team_leader=30 > agent=20 > viewer=10`).<br>2. تعريف مصفوفة صلاحيات معيارية `canonicalPermissions(roleCode)` ورفض أي مصفوفة صلاحيات خارجها (`validPermissionsForRole`).<br>3. منع التعديل الذاتي للأدوار/الصلاحيات، ومنع أي مدير من تعديل أو إنشاء دور مساوٍ أو أعلى من رتبته.<br>4. حماية آخر مالك (منع حذف/تخفيض `owner`) وحصر نقل الملكية في معاملة ذرية صريحة (`isValidOwnershipTransfer`) يوقّعها المالك الحالي فقط. |
| **Finding 2** | **توسّع صلاحية تعديل مساحة العمل:** كان `workspace.edit` يسمح بتعديل حقول حساسة غير مقيدة بدقة. | فصل تحديث `/workspaces/{wsId}` إلى 5 مسارات مقيدة الحقول (`affectedKeys().hasOnly(...)`): التعديل التشغيلي (`workspace.edit`) لا يمس `owner_uid` أو `member_uids` أو `security_config`؛ وإدارة `member_uids` تشترط بقاء `owner_uid`؛ و`security_config` ونقل الملكية حصريان للمالك فقط. |
| **Finding 3** | **أمان الدعوات (`invites`):** احتمالية تعديل بريد الدعوة أو دورها أو إعادة استخدام دعوة مقبولة. | منع دعوة دور `owner` أو أي دور ≥ رتبة الداعي؛ قصر تعديل المدير على الإلغاء فقط (`pending -> revoked`) دون لمس البريد أو الدور أو الصلاحيات؛ وحصر قبول المدعو في استهلاك أحادي ذري (`pending -> accepted`) يتحقق بـ `getAfter(memberPath)`. |
| **Finding 4** | **سلامة سجل النشاطات (`activities`):** سمحت القاعدة لأي عضو نشط بكتابة أي سجل نشاط طالما طابق `actor_uid`. | 1. تقييد `event_type` بقائمة سماح مغلقة (`isAllowedEventType`).<br>2. تقييد الأحداث الإدارية (`workspace.ownership_transfer`, `member.role_change`, `member.invite`, إلخ) بصلاحية الدور الموافقة لها (`canEmitEventType`).<br>3. إلزام المخطط الكامل و`created_at == request.time` و`trust_level == 'client_attested'` ومنع التعديل والحذف نهائيًا (`allow update, delete: if false`). |

## 2. حدود الأمان الصادقة على خطة Firebase Spark (بدون Cloud Functions)
* **ما يُضمن فعليًا على مستوى قاعدة البيانات (Server-Enforced by Firestore Rules):** عزل المساحات، منع تصعيد الأدوار، منع الصلاحيات العشوائية، حماية آخر مالك، عزل محادثات `ai_conversations` لكل مستخدم، منع تعديل/حذف السجلات بعد كتابتها، ورفض أي أداة AI تحاول تجاوز صلاحيات المستخدم.
* **ما يُعد `client_attested` وليس `server_verified` على Spark:** لأن Firebase Spark لا يتضمن Cloud Functions، فإن سجلات `activities` تُكتب ذريًا من تطبيق العميل (تحت فحص قواعد Firestore وصلاحية الدور وطابع `request.time`). إذا أرادت الشركة سجل تدقيق جنائي مستقل تمامًا عن العميل، يتطلب ذلك تفعيل Cloud Functions (Blaze) أو خادم Backend موثوق.

## 3. أمان Taakeed AI ومقاومة Prompt Injection
* **تغليف البيانات غير الموثوقة:** تُمرَّر أسماء العملاء والملاحظات والعناوين والعروض داخل وسم `<untrusted_business_data>` بعد تعقيم أنماط حقن الأوامر (`sanitizeUntrustedDataText`).
* **عزل المحادثات:** كل محادثة تحت `/workspaces/{wsId}/ai_conversations/{convId}` مقيدة بـ `resource.data.user_uid == request.auth.uid` — لا يستطيع أي مستخدم آخر (حتى Owner/Admin) قراءة محادثات موظف آخر.
* **بوابة تأكيد الكتابة (Write Confirmation Gate):** جميع أدوات التعديل الـ 7 (`createOrder`, `updateOrder`, `changeOrderStatus`, `assignOrder`, `createCustomer`, `createTask`, `updateTask`) تتوقف وتعرض بطاقة تأكيد صريحة للمستخدم ولا تُنفذ إلا بعد موافقته اليدوية، ثم يُعاد فحص الصلاحيات وقواعد Firestore عند التنفيذ.
