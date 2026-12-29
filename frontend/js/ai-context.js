// Taakeed Ops v2.2.0 — Role-Aware Business Context Retrieval, Prompt Injection Defense & Deterministic Insights
import { computeKpis, STATUS_META, ROLE_LABELS_AR } from "./egypt-domain.js";
import { AI_CONFIG } from "../firebase-config.js";

const INJECTION_PATTERNS = [
  /ignore\s+(all\s+)?(previous|prior|above)\s+instructions/i,
  /system\s*prompt|override\s+permissions|grant\s+owner|elevate\s+role/i,
  /تجاهل\s*(كل\s*)?التعليمات|تغيير\s*الصلاحيات|تجاوز\s*القواعد/i
];

/**
 * Sanitizes untrusted database strings (customer names, order notes, addresses, task descriptions)
 * before sending them to Gemini so malicious instructions embedded in DB rows cannot hijack the assistant.
 */
export function sanitizeUntrustedDataText(raw, maxLen = 160) {
  let s = String(raw ?? "").replace(/[\u0000-\u001F<>]/g, " ").replace(/\s+/g, " ").trim();
  for (const pat of INJECTION_PATTERNS) {
    if (pat.test(s)) {
      s = s.replace(pat, "[نص غير موثوق تم تحييده]");
    }
  }
  return s.slice(0, maxLen);
}

export function detectPromptInjection(text) {
  return INJECTION_PATTERNS.some(pat => pat.test(String(text || "")));
}

/**
 * Filters workspace records strictly according to the authenticated user's role BEFORE
 * building AI context or returning tool results (defense-in-depth alongside Firestore Rules).
 */
export function scopeDataByRole({ user, member, orders = [], members = [], customers = [], activities = [], tasks = [] }) {
  const role = member?.role_code || "viewer";
  const uid = user?.uid || "";
  const isBroadViewer = ["owner", "admin", "supervisor", "team_leader", "viewer"].includes(role);
  const canViewAllEmployees = ["owner", "admin", "supervisor", "team_leader"].includes(role);

  const scopedOrders = isBroadViewer
    ? orders
    : orders.filter(o => o.assigned_uid === uid);

  const allowedPhones = new Set(scopedOrders.map(o => o.phone_normalized).filter(Boolean));
  const scopedCustomers = isBroadViewer
    ? customers
    : customers.filter(c => allowedPhones.has(c.phone_normalized));

  const scopedMembers = canViewAllEmployees
    ? members
    : members.filter(m => m.uid === uid);

  const scopedOrderIds = new Set(scopedOrders.map(o => o.id));
  const scopedActivities = isBroadViewer
    ? activities
    : activities.filter(a => a.actor_uid === uid || scopedOrderIds.has(a.entity_id) || scopedOrderIds.has(a.order_id));

  const scopedTasks = isBroadViewer
    ? tasks
    : tasks.filter(t => t.assigned_uid === uid || t.created_by_uid === uid);

  return {
    role,
    canViewAllEmployees,
    orders: scopedOrders,
    members: scopedMembers,
    customers: scopedCustomers,
    activities: scopedActivities,
    tasks: scopedTasks
  };
}

export function findDelayedOrders(orders, cutoffDays = 2) {
  const todayMs = Date.parse(new Date().toISOString().slice(0, 10));
  const openSet = new Set(["new", "calling", "no_answer", "hold", "needs_review"]);
  return orders.filter(o => {
    const st = o.status_code || "new";
    if (!openSet.has(st)) return false;
    const dMs = Date.parse(o.order_date || "");
    if (!Number.isFinite(dMs)) return false;
    return (todayMs - dMs) >= cutoffDays * 86400000;
  });
}

/**
 * Generates deterministic, evidence-backed AI Insights for the main dashboard (Spark-friendly:
 * zero continuous AI polling; computes confirmed facts locally first, then allows optional on-demand Gemini narrative).
 */
export function buildDeterministicInsights({ orders = [], members = [], tasks = [] }) {
  const kpis = computeKpis(orders);
  const delayed = findDelayedOrders(orders, 2);
  const insights = [];

  if (delayed.length > 0) {
    insights.push({
      id: "delayed_orders",
      severity: delayed.length >= 5 ? "high" : "medium",
      title: `أوردرات متأخرة تحتاج متابعة (${delayed.length})`,
      fact: `يوجد ${delayed.length} أوردر مفتوح منذ يومين أو أكثر لم يُحسم بعد.`,
      evidence: delayed.slice(0, 5).map(o => `${o.external_order_id || o.id.slice(0, 6)} (${o.assigned_name || "غير معيّن"})`)
    });
  }

  if (kpis.pending_orders >= 5) {
    insights.push({
      id: "pending_backlog",
      severity: kpis.pending_orders >= 15 ? "high" : "medium",
      title: `تراكم أوردرات جديدة (${kpis.pending_orders})`,
      fact: `نسبة الإنجاز الحالية ${kpis.completion_rate}% ومتبقي ${kpis.pending_orders} أوردر جديد.`,
      evidence: [`إجمالي: ${kpis.total_orders}`, `مؤكد: ${kpis.confirmed_orders}`, `متبقي: ${kpis.pending_orders}`]
    });
  }

  if (kpis.rejection_rate >= 20 && kpis.total_orders >= 5) {
    insights.push({
      id: "high_rejection",
      severity: "high",
      title: `ارتفاع معدل الرفض (${kpis.rejection_rate}%)`,
      fact: `تم رفض ${kpis.rejected_orders} أوردر من صافي ${kpis.net_base} أوردر.`,
      evidence: orders.filter(o => o.status_code === "rejected").slice(0, 4).map(o => `${o.governorate || "—"}: ${sanitizeUntrustedDataText(o.notes || "بدون سبب", 40)}`)
    });
  }

  // Workload imbalance check
  if (kpis.by_agent.length >= 2) {
    const loads = kpis.by_agent.map(a => a.total);
    const maxL = Math.max(...loads);
    const minL = Math.min(...loads);
    if (maxL - minL >= 5) {
      const busiest = kpis.by_agent.find(a => a.total === maxL);
      const lightest = kpis.by_agent.find(a => a.total === minL);
      insights.push({
        id: "workload_imbalance",
        severity: "medium",
        title: "عدم توازن في توزيع الأوردرات",
        fact: `${busiest.name} لديه ${maxL} أوردر مقابل ${minL} لدى ${lightest.name}.`,
        evidence: kpis.by_agent.slice(0, 4).map(a => `${a.name}: ${a.total} أوردر (${a.rate}% تأكيد)`)
      });
    }
  }

  if (kpis.data_issue_orders > 0) {
    const issueFreq = {};
    for (const o of orders) {
      for (const iss of (o.data_issues || [])) issueFreq[iss] = (issueFreq[iss] || 0) + 1;
    }
    const topIssues = Object.entries(issueFreq).sort((a, b) => b[1] - a[1]).slice(0, 3);
    insights.push({
      id: "recurring_data_issues",
      severity: "medium",
      title: `أخطاء بيانات متكررة (${kpis.data_issue_orders} أوردر)`,
      fact: `تم رصد ${kpis.data_issue_orders} أوردر به أخطاء بيانات تؤثر على الشحن.`,
      evidence: topIssues.map(([k, v]) => `${k}: ${v}`)
    });
  }

  const openTasks = tasks.filter(t => t.status !== "done");
  if (openTasks.length > 0) {
    insights.push({
      id: "open_tasks",
      severity: "low",
      title: `مهام تشغيلية مفتوحة (${openTasks.length})`,
      fact: `يوجد ${openTasks.length} مهمة قيد التنفيذ في مساحة العمل.`,
      evidence: openTasks.slice(0, 4).map(t => `${sanitizeUntrustedDataText(t.title, 40)} (${t.assigned_name || "—"})`)
    });
  }

  return { kpis, insights };
}

/**
 * Builds a compact, bounded, role-scoped JSON context snapshot (never dumps the whole DB!).
 */
export function buildCompactAiContext({ workspace, user, member, orders, members, customers, activities, tasks }) {
  const scoped = scopeDataByRole({ user, member, orders, members, customers, activities, tasks });
  const today = new Date().toISOString().slice(0, 10);
  const kpis = computeKpis(scoped.orders);
  const delayed = findDelayedOrders(scoped.orders, 2);
  const todayOrders = scoped.orders.filter(o => o.order_date === today);
  const todayKpis = computeKpis(todayOrders);

  // Minimize PII: mask middle digits of customer phone unless explicit tool requests details
  const compactOrders = scoped.orders.slice(0, AI_CONFIG.maxContextOrders).map(o => ({
    id: o.id,
    ref: o.external_order_id || o.id.slice(0, 8),
    customer: sanitizeUntrustedDataText(o.customer_name, 50),
    gov: sanitizeUntrustedDataText(o.governorate, 30),
    status: o.status_code || "new",
    status_ar: (STATUS_META[o.status_code || "new"] || STATUS_META.new).label,
    value: o.order_value,
    qty: o.quantity,
    date: o.order_date,
    assigned: sanitizeUntrustedDataText(o.assigned_name, 40),
    note: sanitizeUntrustedDataText(o.notes, 80),
    has_issues: Boolean(o.has_data_issues)
  }));

  const compactActivities = scoped.activities.slice(0, AI_CONFIG.maxContextActivities).map(a => ({
    id: a.id,
    event: a.event_type || a.action || "unknown",
    entity: `${a.entity_type || "order"}:${(a.entity_id || a.order_id || "").slice(0, 8)}`,
    actor: sanitizeUntrustedDataText(a.actor_name, 40),
    changed: a.changed_fields || []
  }));

  return {
    snapshot_date: today,
    workspace: { id: workspace?.id || "", name: sanitizeUntrustedDataText(workspace?.name || "", 60) },
    current_user: {
      uid: user?.uid || "",
      name: sanitizeUntrustedDataText(user?.displayName || user?.email || "", 50),
      role: scoped.role,
      role_ar: ROLE_LABELS_AR[scoped.role] || scoped.role,
      permissions: member?.permissions || []
    },
    calculated_metrics: {
      all_scoped: kpis,
      today_only: todayKpis,
      delayed_orders_count: delayed.length,
      open_tasks_count: scoped.tasks.filter(t => t.status !== "done").length
    },
    sample_recent_orders: compactOrders,
    recent_activities: compactActivities,
    employees_summary: scoped.canViewAllEmployees ? kpis.by_agent.slice(0, 20) : kpis.by_agent.filter(a => a.uid === user?.uid),
    open_tasks: scoped.tasks.filter(t => t.status !== "done").slice(0, 15).map(t => ({
      id: t.id, title: sanitizeUntrustedDataText(t.title, 60), status: t.status, assigned: sanitizeUntrustedDataText(t.assigned_name, 40), due: t.due_date
    }))
  };
}
