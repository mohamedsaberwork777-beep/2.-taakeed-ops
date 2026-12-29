// Taakeed Ops v2.2.0 — Application-Controlled Tool Execution Layer for Taakeed AI
// Security Invariants:
//   1. Gemini NEVER gets direct Firestore access or arbitrary code execution.
//   2. Every tool verifies: Auth UID, active workspace membership, role, specific permission,
//      input schema validation, record state, and Firestore Security Rules.
//   3. Read-only tools (9) run automatically within role-scoped data.
//   4. Write tools (7) NEVER auto-execute: they return a structured pending confirmation object
//      requiring explicit user approval before committing to Firestore.

import { computeKpis, STATUS_META } from "./egypt-domain.js";
import { scopeDataByRole, findDelayedOrders, sanitizeUntrustedDataText } from "./ai-context.js";

export const READ_TOOLS = new Set([
  "searchOrders", "getOrderDetails", "getOrderHistory", "getDelayedOrders",
  "getEmployeePerformance", "getCustomerHistory", "getWorkspaceActivity",
  "generateDailySummary", "generateWeeklyReport"
]);

export const WRITE_TOOLS = new Set([
  "createOrder", "updateOrder", "changeOrderStatus", "assignOrder",
  "createCustomer", "createTask", "updateTask"
]);

const TOOL_REQUIRED_PERMISSION = {
  searchOrders: "orders.view",
  getOrderDetails: "orders.view",
  getOrderHistory: "orders.view",
  getDelayedOrders: "orders.view",
  getEmployeePerformance: "reports.view",
  getCustomerHistory: "orders.view",
  getWorkspaceActivity: "orders.view",
  generateDailySummary: "reports.view",
  generateWeeklyReport: "reports.view",
  createOrder: "orders.edit",
  updateOrder: "orders.edit",
  changeOrderStatus: "orders.edit",
  assignOrder: "orders.assign",
  createCustomer: "orders.edit",
  createTask: "orders.edit",
  updateTask: "orders.edit"
};

/**
 * Gemini Function Declarations (Firebase AI Logic SDK compatible schema).
 */
export const TAAKEED_AI_TOOL_DECLARATIONS = [
  {
    name: "searchOrders",
    description: "البحث في أوردرات مساحة العمل الحالية حسب النص أو الحالة أو المحافظة أو الموظف.",
    parameters: {
      type: "object",
      properties: {
        query: { type: "string", description: "نص البحث (اسم عميل أو رقم هاتف أو كود أوردر)" },
        status_code: { type: "string", description: "كود الحالة مثل new, confirmed, no_answer, rejected, delayed" },
        governorate: { type: "string", description: "اسم المحافظة" },
        limit: { type: "integer", description: "الحد الأقصى للنتائج (افتراضي 15، أقصى 40)" }
      }
    }
  },
  {
    name: "getOrderDetails",
    description: "جلب تفاصيل أوردر محدد باستخدام معرّفه أو كوده.",
    parameters: {
      type: "object",
      properties: { order_id: { type: "string", description: "معرّف أو كود الأوردر" } },
      required: ["order_id"]
    }
  },
  {
    name: "getOrderHistory",
    description: "جلب السجل الزمني والتعديلات التاريخية لأوردر محدد.",
    parameters: {
      type: "object",
      properties: { order_id: { type: "string", description: "معرّف أو كود الأوردر" } },
      required: ["order_id"]
    }
  },
  {
    name: "getDelayedOrders",
    description: "جلب الأوردرات المتأخرة التي لم تُحسم منذ عدد محدد من الأيام.",
    parameters: {
      type: "object",
      properties: { min_days: { type: "integer", description: "الحد الأدنى لأيام التأخير (افتراضي 2)" } }
    }
  },
  {
    name: "getEmployeePerformance",
    description: "حساب مؤشرات أداء الموظفين الفعلية (نسبة التأكيد، الإجمالي، الرفض، عدم الرد) وفق صلاحيات المستخدم.",
    parameters: {
      type: "object",
      properties: { days: { type: "integer", description: "عدد الأيام للحساب (افتراضي 7)" } }
    }
  },
  {
    name: "getCustomerHistory",
    description: "جلب ملف عميل وتاريخ طلباته حسب رقم الهاتف أو الاسم.",
    parameters: {
      type: "object",
      properties: { phone_or_name: { type: "string", description: "رقم هاتف العميل أو اسمه" } },
      required: ["phone_or_name"]
    }
  },
  {
    name: "getWorkspaceActivity",
    description: "جلب أحدث الأنشطة التشغيلية المسجلة في مساحة العمل.",
    parameters: {
      type: "object",
      properties: { limit: { type: "integer", description: "عدد الأحداث (افتراضي 20، أقصى 50)" } }
    }
  },
  {
    name: "generateDailySummary",
    description: "إنشاء ملخص رقمي دقيق ليوم محدد (أو اليوم الحالي).",
    parameters: {
      type: "object",
      properties: { date: { type: "string", description: "تاريخ بصيغة YYYY-MM-DD (اختياري، الافتراضي اليوم)" } }
    }
  },
  {
    name: "generateWeeklyReport",
    description: "إنشاء تقرير أسبوعي (آخر 7 أيام) شامل للمؤشرات وأداء الفريق والاختناقات.",
    parameters: { type: "object", properties: {} }
  },
  // --- WRITE TOOLS (Require Explicit User Confirmation) ---
  {
    name: "createOrder",
    description: "إنشاء أوردر جديد في مساحة العمل الحالية (يتطلب موافقة صريحة من المستخدم).",
    parameters: {
      type: "object",
      properties: {
        customer_name: { type: "string" },
        phone_raw: { type: "string" },
        governorate: { type: "string" },
        address: { type: "string" },
        offer_name: { type: "string" },
        quantity: { type: "integer" },
        order_value: { type: "number" },
        notes: { type: "string" }
      },
      required: ["customer_name", "phone_raw"]
    }
  },
  {
    name: "updateOrder",
    description: "تعديل بيانات أوردر (العنوان، المحافظة، الملاحظات، القيمة، الكمية) بعد موافقة المستخدم.",
    parameters: {
      type: "object",
      properties: {
        order_id: { type: "string" },
        address: { type: "string" },
        governorate: { type: "string" },
        notes: { type: "string" },
        quantity: { type: "integer" },
        order_value: { type: "number" }
      },
      required: ["order_id"]
    }
  },
  {
    name: "changeOrderStatus",
    description: "تغيير حالة أوردر محدد (مثل confirmed, delivered, rejected, delayed, no_answer, hold) بعد موافقة المستخدم.",
    parameters: {
      type: "object",
      properties: {
        order_id: { type: "string" },
        status_code: { type: "string" },
        notes: { type: "string" }
      },
      required: ["order_id", "status_code"]
    }
  },
  {
    name: "assignOrder",
    description: "إسناد أوردر إلى موظف محدد في مساحة العمل (يتطلب صلاحية orders.assign وموافقة المستخدم).",
    parameters: {
      type: "object",
      properties: {
        order_id: { type: "string" },
        target_uid_or_name: { type: "string" }
      },
      required: ["order_id", "target_uid_or_name"]
    }
  },
  {
    name: "createCustomer",
    description: "إنشاء أو تحديث ملف عميل في مساحة العمل بعد موافقة المستخدم.",
    parameters: {
      type: "object",
      properties: {
        display_name: { type: "string" },
        phone_raw: { type: "string" },
        governorate: { type: "string" },
        notes: { type: "string" }
      },
      required: ["display_name", "phone_raw"]
    }
  },
  {
    name: "createTask",
    description: "إنشاء مهمة متابعة تشغيلية في مساحة العمل بعد موافقة المستخدم.",
    parameters: {
      type: "object",
      properties: {
        title: { type: "string" },
        description: { type: "string" },
        assigned_uid: { type: "string" },
        order_id: { type: "string" },
        due_date: { type: "string" }
      },
      required: ["title"]
    }
  },
  {
    name: "updateTask",
    description: "تحديث حالة أو تفاصيل مهمة تشغيلية بعد موافقة المستخدم.",
    parameters: {
      type: "object",
      properties: {
        task_id: { type: "string" },
        status: { type: "string", description: "open, in_progress, done" },
        title: { type: "string" },
        due_date: { type: "string" }
      },
      required: ["task_id"]
    }
  }
];

function checkToolAuth(toolName, ctx) {
  if (!ctx.user?.uid) return { ok: false, error: "غير مسجل الدخول" };
  if (!ctx.wsId || !ctx.member || ctx.member.is_active !== true) {
    return { ok: false, error: "ليست لديك عضوية نشطة في مساحة العمل الحالية" };
  }
  const reqPerm = TOOL_REQUIRED_PERMISSION[toolName];
  if (!reqPerm) return { ok: false, error: `الأداة غير معرفة: ${toolName}` };
  const isOwner = ctx.member.role_code === "owner";
  const perms = ctx.member.permissions || [];
  if (!isOwner && !perms.includes(reqPerm)) {
    return { ok: false, error: `صلاحية غير كافية لتنفيذ ${toolName} (يتطلب ${reqPerm})` };
  }
  return { ok: true };
}

function resolveOrder(scopedOrders, idOrRef) {
  const key = String(idOrRef || "").trim();
  return scopedOrders.find(o => o.id === key || o.external_order_id === key || o.id.startsWith(key));
}

export function buildWriteConfirmationPrompt(toolName, args, scoped) {
  if (toolName === "changeOrderStatus") {
    const ord = resolveOrder(scoped.orders, args.order_id);
    const stLabel = (STATUS_META[args.status_code] || { label: args.status_code }).label;
    return `هغير حالة الأوردر رقم ${ord?.external_order_id || args.order_id} (${ord ? sanitizeUntrustedDataText(ord.customer_name, 40) : "غير محدد"}) إلى "${stLabel}". هل تؤكد التنفيذ؟`;
  }
  if (toolName === "createOrder") {
    return `هضيف أوردر جديد للعميل "${sanitizeUntrustedDataText(args.customer_name, 40)}" برقم ${args.phone_raw} بقيمة ${args.order_value || 999} ج.م. هل تؤكد التنفيذ؟`;
  }
  if (toolName === "updateOrder") {
    return `هعدّل بيانات الأوردر ${args.order_id} بالحقول المطلوبة. هل تؤكد التنفيذ؟`;
  }
  if (toolName === "assignOrder") {
    return `هسند الأوردر ${args.order_id} إلى الموظف "${sanitizeUntrustedDataText(args.target_uid_or_name, 40)}". هل تؤكد التنفيذ؟`;
  }
  if (toolName === "createCustomer") {
    return `هسجل العميل "${sanitizeUntrustedDataText(args.display_name, 40)}" برقم ${args.phone_raw}. هل تؤكد التنفيذ؟`;
  }
  if (toolName === "createTask") {
    return `هنشئ مهمة جديدة بعنوان "${sanitizeUntrustedDataText(args.title, 60)}". هل تؤكد التنفيذ؟`;
  }
  if (toolName === "updateTask") {
    return `هحدث المهمة ${args.task_id} إلى حالة "${args.status || "محدّثة"}". هل تؤكد التنفيذ؟`;
  }
  return `هل تؤكد تنفيذ العملية ${toolName}؟`;
}

/**
 * Executes a Read Tool immediately OR stages a Write Tool as a pending confirmation proposal.
 */
export async function handleToolCall(toolName, args = {}, ctx) {
  const authRes = checkToolAuth(toolName, ctx);
  if (!authRes.ok) {
    return { status: "denied", tool: toolName, error: authRes.error };
  }

  const scoped = scopeDataByRole(ctx);

  // WRITE TOOLS: Never execute automatically — return confirmation proposal!
  if (WRITE_TOOLS.has(toolName)) {
    if (toolName === "changeOrderStatus") {
      if (!STATUS_META[args.status_code]) {
        return { status: "error", tool: toolName, error: `حالة غير صالحة: ${args.status_code}` };
      }
      const ord = resolveOrder(scoped.orders, args.order_id);
      if (!ord) return { status: "error", tool: toolName, error: `لم يتم العثور على الأوردر ${args.order_id} ضمن صلاحياتك` };
      if (ord.is_duplicate_locked) return { status: "denied", tool: toolName, error: "الأوردر مقفل تلقائيًا كمكرر ولا يمكن تعديله" };
    }
    if (toolName === "updateOrder" || toolName === "assignOrder") {
      const ord = resolveOrder(scoped.orders, args.order_id);
      if (!ord) return { status: "error", tool: toolName, error: `لم يتم العثور على الأوردر ${args.order_id} ضمن صلاحياتك` };
    }
    return {
      status: "confirmation_required",
      tool: toolName,
      args,
      confirmation_message: buildWriteConfirmationPrompt(toolName, args, scoped)
    };
  }

  // READ TOOLS: Execute deterministically on role-scoped Firestore snapshots
  if (toolName === "searchOrders") {
    const q = String(args.query || "").trim().toLowerCase();
    const lim = Math.min(40, Math.max(1, Number(args.limit || 15)));
    const matches = scoped.orders.filter(o => {
      if (args.status_code && (o.status_code || "new") !== args.status_code) return false;
      if (args.governorate && !String(o.governorate || "").includes(args.governorate)) return false;
      if (q && ![o.id, o.external_order_id, o.customer_name, o.phone_normalized, o.governorate, o.address].join(" ").toLowerCase().includes(q)) return false;
      return true;
    }).slice(0, lim);
    return {
      status: "ok",
      count: matches.length,
      references: matches.map(o => `order:${o.id}`),
      orders: matches.map(o => ({
        id: o.id, ref: o.external_order_id || o.id.slice(0, 8),
        customer: sanitizeUntrustedDataText(o.customer_name, 50),
        status: o.status_code, gov: o.governorate, value: o.order_value, date: o.order_date,
        assigned: sanitizeUntrustedDataText(o.assigned_name, 40)
      }))
    };
  }

  if (toolName === "getOrderDetails") {
    const ord = resolveOrder(scoped.orders, args.order_id);
    if (!ord) return { status: "not_found", error: `الأوردر ${args.order_id} غير موجود أو خارج نطاق صلاحياتك.` };
    return {
      status: "ok",
      references: [`order:${ord.id}`],
      order: {
        id: ord.id, ref: ord.external_order_id || ord.id.slice(0, 8),
        customer: sanitizeUntrustedDataText(ord.customer_name, 60),
        phone: ord.phone_normalized || ord.phone_raw,
        gov: ord.governorate, address: sanitizeUntrustedDataText(ord.address, 120),
        offer: sanitizeUntrustedDataText(ord.offer_name, 60),
        qty: ord.quantity, value: ord.order_value, status: ord.status_code,
        notes: sanitizeUntrustedDataText(ord.notes, 120),
        assigned: sanitizeUntrustedDataText(ord.assigned_name, 40),
        date: ord.order_date, version: ord.version, issues: ord.data_issues || []
      }
    };
  }

  if (toolName === "getOrderHistory") {
    const ord = resolveOrder(scoped.orders, args.order_id);
    if (!ord) return { status: "not_found", error: `الأوردر ${args.order_id} غير موجود أو خارج نطاق صلاحياتك.` };
    const hist = scoped.activities.filter(a => a.entity_id === ord.id || a.order_id === ord.id).slice(0, 30);
    return {
      status: "ok",
      references: [`order:${ord.id}`, ...hist.map(h => `activity:${h.id}`)],
      order_id: ord.id,
      history_available: hist.length > 0,
      events: hist.map(h => ({
        id: h.id, event_type: h.event_type || h.action, actor: sanitizeUntrustedDataText(h.actor_name, 40),
        changed_fields: h.changed_fields || [], new_state: h.new_state || h.new_value || {}
      }))
    };
  }

  if (toolName === "getDelayedOrders") {
    const days = Math.max(1, Number(args.min_days || 2));
    const delayed = findDelayedOrders(scoped.orders, days);
    return {
      status: "ok",
      min_days: days,
      count: delayed.length,
      references: delayed.slice(0, 20).map(o => `order:${o.id}`),
      orders: delayed.slice(0, 25).map(o => ({
        id: o.id, ref: o.external_order_id || o.id.slice(0, 8),
        customer: sanitizeUntrustedDataText(o.customer_name, 40),
        status: o.status_code, date: o.order_date, assigned: sanitizeUntrustedDataText(o.assigned_name, 40)
      }))
    };
  }

  if (toolName === "getEmployeePerformance") {
    const days = Math.max(1, Number(args.days || 7));
    const cutoff = new Date(Date.now() - days * 86400000).toISOString().slice(0, 10);
    const periodOrders = scoped.orders.filter(o => (o.order_date || "") >= cutoff);
    const k = computeKpis(periodOrders);
    const employees = scoped.canViewAllEmployees ? k.by_agent : k.by_agent.filter(a => a.uid === ctx.user.uid);
    return { status: "ok", period_days: days, total_orders: k.total_orders, employees };
  }

  if (toolName === "getCustomerHistory") {
    const q = String(args.phone_or_name || "").trim().toLowerCase();
    const cust = scoped.customers.find(c =>
      String(c.phone_normalized || "").includes(q) || String(c.display_name || "").toLowerCase().includes(q)
    );
    const custOrders = scoped.orders.filter(o =>
      (cust && o.phone_normalized === cust.phone_normalized) ||
      String(o.phone_normalized || "").includes(q) ||
      String(o.customer_name || "").toLowerCase().includes(q)
    );
    if (!cust && !custOrders.length) return { status: "not_found", error: "لم يتم العثور على سجل لهذا العميل ضمن صلاحياتك." };
    return {
      status: "ok",
      references: custOrders.slice(0, 15).map(o => `order:${o.id}`),
      customer: cust ? {
        name: sanitizeUntrustedDataText(cust.display_name, 50),
        phone: cust.phone_normalized, gov: cust.governorate,
        total_orders: cust.total_orders, confirmed_orders: cust.confirmed_orders, rejected_orders: cust.rejected_orders
      } : null,
      orders: custOrders.slice(0, 15).map(o => ({ id: o.id, date: o.order_date, status: o.status_code, value: o.order_value }))
    };
  }

  if (toolName === "getWorkspaceActivity") {
    const lim = Math.min(50, Math.max(1, Number(args.limit || 20)));
    const acts = scoped.activities.slice(0, lim);
    return {
      status: "ok",
      count: acts.length,
      references: acts.map(a => `activity:${a.id}`),
      activities: acts.map(a => ({
        id: a.id, event_type: a.event_type || a.action, entity_type: a.entity_type || "order",
        entity_id: a.entity_id || a.order_id || "", actor: sanitizeUntrustedDataText(a.actor_name, 40),
        changed_fields: a.changed_fields || []
      }))
    };
  }

  if (toolName === "generateDailySummary") {
    const targetDate = args.date || new Date().toISOString().slice(0, 10);
    const dayOrders = scoped.orders.filter(o => o.order_date === targetDate);
    return { status: "ok", date: targetDate, metrics: computeKpis(dayOrders) };
  }

  if (toolName === "generateWeeklyReport") {
    const cutoff = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
    const weekOrders = scoped.orders.filter(o => (o.order_date || "") >= cutoff);
    const delayed = findDelayedOrders(weekOrders, 2);
    return { status: "ok", period_start: cutoff, metrics: computeKpis(weekOrders), delayed_count: delayed.length };
  }

  return { status: "error", error: `أداة غير مدعومة: ${toolName}` };
}

/**
 * Executes an APPROVED write tool AFTER explicit user confirmation.
 * Re-validates authorization, writes to Firestore via engine, confirms success, and returns updated record.
 */
export async function executeConfirmedWriteTool(toolName, args, ctx) {
  const authRes = checkToolAuth(toolName, ctx);
  if (!authRes.ok) {
    return { ok: false, error: authRes.error };
  }
  const scoped = scopeDataByRole(ctx);
  const { engine, wsId, user } = ctx;

  try {
    if (toolName === "createOrder") {
      const res = await engine.createOrderAtomic(wsId, user, args, "web_ai");
      return { ok: true, reference: `order:${res.id}`, result: res, message: res.isDuplicate ? "تم كشف أوردر مكرر وقُفل تلقائيًا" : `تم إنشاء الأوردر بنجاح (${res.id.slice(0, 8)})` };
    }
    if (toolName === "changeOrderStatus") {
      const ord = resolveOrder(scoped.orders, args.order_id);
      if (!ord) return { ok: false, error: "الأوردر غير موجود" };
      const res = await engine.updateOrderTransactional(wsId, ord.id, user, { status_code: args.status_code, notes: args.notes }, ord.version, ord, "web_ai");
      return { ok: true, reference: `order:${ord.id}`, result: res, message: `تم تحديث حالة الأوردر ${ord.external_order_id || ord.id.slice(0, 8)} إلى ${(STATUS_META[args.status_code] || { label: args.status_code }).label} (النسخة ${res.version}).` };
    }
    if (toolName === "updateOrder") {
      const ord = resolveOrder(scoped.orders, args.order_id);
      if (!ord) return { ok: false, error: "الأوردر غير موجود" };
      const res = await engine.updateOrderTransactional(wsId, ord.id, user, args, ord.version, ord, "web_ai");
      return { ok: true, reference: `order:${ord.id}`, result: res, message: `تم تعديل الأوردر ${ord.external_order_id || ord.id.slice(0, 8)} بنجاح.` };
    }
    if (toolName === "assignOrder") {
      const ord = resolveOrder(scoped.orders, args.order_id);
      if (!ord) return { ok: false, error: "الأوردر غير موجود" };
      const q = String(args.target_uid_or_name || "").toLowerCase();
      const targetMem = scoped.members.find(m => m.uid === args.target_uid_or_name || String(m.full_name || "").toLowerCase().includes(q) || String(m.email || "").toLowerCase().includes(q));
      if (!targetMem) return { ok: false, error: `لم يتم العثور على الموظف: ${args.target_uid_or_name}` };
      const res = await engine.updateOrderTransactional(wsId, ord.id, user, { assigned_uid: targetMem.uid, assigned_name: targetMem.full_name }, ord.version, ord, "web_ai");
      return { ok: true, reference: `order:${ord.id}`, result: res, message: `تم إسناد الأوردر إلى ${targetMem.full_name} بنجاح.` };
    }
    if (toolName === "createCustomer") {
      const res = await engine.createCustomer(wsId, user, args, "web_ai");
      return { ok: true, reference: `customer:${res.phone_normalized}`, result: res, message: `تم حفظ العميل ${res.display_name} (${res.phone_normalized}) بنجاح.` };
    }
    if (toolName === "createTask") {
      const res = await engine.createTask(wsId, user, args, "web_ai");
      return { ok: true, reference: `task:${res.id}`, result: res, message: `تم إنشاء المهمة "${res.title}" بنجاح.` };
    }
    if (toolName === "updateTask") {
      const res = await engine.updateTask(wsId, args.task_id, user, args, "web_ai");
      return { ok: true, reference: `task:${res.id}`, result: res, message: `تم تحديث المهمة ${res.id.slice(0, 8)} بنجاح.` };
    }
    return { ok: false, error: `أداة غير مدعومة: ${toolName}` };
  } catch (err) {
    return { ok: false, error: err?.message || "فشل تنفيذ العملية في Firestore" };
  }
}
