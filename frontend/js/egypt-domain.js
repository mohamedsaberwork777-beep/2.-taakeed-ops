// Taakeed Ops v2.0.0 — Shared Egyptian Order Domain Engine (Zero External Dependencies)

export const OFFICIAL_GOVS = new Set([
  "القاهرة", "الجيزة", "الإسكندرية", "الدقهلية", "الشرقية", "المنوفية",
  "القليوبية", "البحيرة", "الغربية", "دمياط", "كفر الشيخ", "بورسعيد",
  "الإسماعيلية", "السويس", "الفيوم", "بني سويف", "المنيا", "أسيوط",
  "سوهاج", "قنا", "الأقصر", "أسوان", "البحر الأحمر", "مطروح",
  "الوادي الجديد", "شمال سيناء", "جنوب سيناء"
]);

const GOV_PATTERNS = [
  ["شمال سيناء", ["شمال سيناء", "north sinai", "العريش", "بئر العبد", "بير العبد", "رفح"]],
  ["جنوب سيناء", ["جنوب سيناء", "south sinai", "شرم الشيخ", "دهب", "الطور", "نويبع"]],
  ["الوادي الجديد", ["الوادي الجديد", "new valley", "الخارجه", "الداخله"]],
  ["البحر الأحمر", ["البحر الاحمر", "اللحر الاحمر", "red sea", "الغردقه", "سفاجا", "الجونه"]],
  ["كفر الشيخ", ["كفر الشيخ", "كفرالشيخ", "kafr el sheikh", "kfs", "دسوق", "بيلا", "قلين"]],
  ["بني سويف", ["بني سويف", "بنى سويف", "beni suef", "bns", "ببا", "الواسطي"]],
  ["بورسعيد", ["بورسعيد", "بور سعيد", "port said", "pts", "بورفؤاد"]],
  ["الإسماعيلية", ["الاسماعيليه", "اسماعيليه", "ismailia", "ism", "القنطره", "فايد"]],
  ["الإسكندرية", ["الاسكندريه", "اسكندريه", "alexandria", "alex", "alx", "العجمي", "سيدي بشر", "محرم بك", "سموحه", "ميامي", "لوران"]],
  ["القاهرة", ["القاهره", "قاهره", "القاهر", "cairo", "cai", "التجمع", "مدينه نصر", "المعادي", "شبرا مصر", "الشروق", "حلوان", "عين شمس", "المرج", "المقطم", "الرحاب", "مدينتي", "العاصمه الاداريه"]],
  ["الجيزة", ["الجيزه", "جيزه", "الخيزه", "giza", "gz", "الشيخ زايد", "6 اكتوبر", "٦ اكتوبر", "اكتوبر", "الهرم", "فيصل", "امبابه", "الدقي", "المهندسين", "حدائق الاهرام"]],
  ["الدقهلية", ["الدقهليه", "دقهليه", "dakahlia", "dk", "المنصوره", "طلخا", "ميت غمر", "بلقاس", "دكرنس"]],
  ["الشرقية", ["الشرقيه", "شرقيه", "sharqia", "shr", "الزقازيق", "العاشر من رمضان", "فاقوس", "بلبيس", "ابو كبير", "ابو حماد"]],
  ["المنوفية", ["المنوفيه", "منوفيه", "menofia", "mnf", "شبين الكوم", "اشمون", "السادات", "منوف", "قويسنا"]],
  ["القليوبية", ["القليوبيه", "قليوبيه", "qalyubia", "qlb", "بنها", "شبرا الخيمه", "العبور", "قليوب", "طوخ"]],
  ["البحيرة", ["البحيره", "بحيره", "beheira", "bh", "دمنهور", "كفر الدوار", "النوباريه", "الدلنجات", "رشيد"]],
  ["الغربية", ["الغربيه", "غربيه", "gharbia", "ghr", "طنطا", "المحله", "زفتي", "كفر الزيات", "سمنود"]],
  ["دمياط", ["دمياط", "ضميات", "damietta", "dmt", "فارسكور", "راس البر"]],
  ["السويس", ["السويس", "سويس", "suez", "suz", "العين السخنه"]],
  ["الفيوم", ["الفيوم", "فيوم", "الفيزم", "fayoum", "fym", "ابشواي", "اطسا", "سنورس"]],
  ["المنيا", ["المنيا", "منيا", "minya", "mny", "ملوي", "سمالوط", "مطاي"]],
  ["أسيوط", ["اسيوط", "assiut", "asy", "القوصيه", "ديروط", "منفلوط", "الغنايم"]],
  ["سوهاج", ["سوهاج", "sohag", "shg", "جرجا", "طهطا", "العسيرات"]],
  ["قنا", ["قنا", "qena", "qna", "نجع حمادي", "دشنا", "قوص"]],
  ["الأقصر", ["الاقصر", "اقصر", "luxor", "lxr", "اسنا", "ارمنت"]],
  ["أسوان", ["اسوان", "aswan", "asw", "ادفو", "كوم امبو", "دراو"]],
  ["مطروح", ["مطروح", "مرسي مطروح", "matrouh", "mtr", "العلمين", "الحمام"]]
];

const FEMALE_NAMES = new Set("فاطمه مني مي منه منار مروه مريم ميرا ميار ملك نور نورا نورهان نيهال ندي نهي نهله ندا نجلاء نسرين نرمين هبه هدي هنا هند هاجر هيام هادل هايدي ساره سلمي سمر سميه سهيله سحر سوزان شيماء شرين شيرين شروق دينا داليا دعاء دنيا رنا رانيا رشا ريم ريهام رحمه رضوي روان اميره امل ايه ايمان اسراء اسماء انجي الاء عبير علا عزه غاده فرح فريده ليلي لمياء ياسمين يارا جني جيهان حبيبه حنان خلود sara sarah rana rasha marwa hana amira mariam mona mai menna nour noura nourhan nihal heba hoda dina".split(/\s+/));
const MALE_NAMES = new Set("خليل محمد احمد محمود مصطفي علي عمر عمرو خالد ابراهيم اسلام ادم ايمن اشرف امير اندرو بيشوي باڤلي ثروت حامد حسن حسين حمزه رمضان زايد زين سعيد سيد السيد شريف طارق عادل عبد عبيده عدنان علاء عماد عز فتحي فريد لؤي مجدي مختار معتز معتصم مهاب ناصر هاني هشام وائل وديع ياسر يوسف اليزيد نادر ahmed mohamed mohammed mahmoud mostafa omar amr ali khaled eslam islam yasser steven sayed alaa".split(/\s+/));

export const SYSTEM_ROLE_PERMISSIONS = {
  owner: [
    "workspace.view", "workspace.create", "workspace.edit", "workspace.archive", "workspace.delete", "workspace.manage_all",
    "orders.view", "orders.edit", "orders.delete", "orders.bulk", "orders.assign", "orders.import", "orders.export",
    "reports.view", "reports.view_master", "reports.export", "employees.view", "employees.manage",
    "integrations.manage", "whatsapp.manage", "audit.view", "backups.manage"
  ],
  admin: [
    "workspace.view", "workspace.create", "workspace.edit", "workspace.archive", "workspace.manage_all",
    "orders.view", "orders.edit", "orders.delete", "orders.bulk", "orders.assign", "orders.import", "orders.export",
    "reports.view", "reports.view_master", "reports.export", "employees.view", "employees.manage",
    "integrations.manage", "whatsapp.manage", "audit.view", "backups.manage"
  ],
  supervisor: [
    "workspace.view", "workspace.edit", "orders.view", "orders.edit", "orders.bulk", "orders.assign",
    "orders.import", "orders.export", "reports.view", "reports.view_master", "reports.export",
    "employees.view", "integrations.manage", "whatsapp.manage", "audit.view"
  ],
  team_leader: [
    "workspace.view", "orders.view", "orders.edit", "orders.bulk", "orders.assign", "orders.export",
    "reports.view", "reports.export", "employees.view", "audit.view"
  ],
  agent: ["workspace.view", "orders.view", "orders.edit", "reports.view"],
  viewer: ["workspace.view", "reports.view", "reports.export"]
};

export const ROLE_LABELS_AR = {
  owner: "المالك",
  admin: "مدير النظام",
  supervisor: "مشرف",
  team_leader: "قائد فريق",
  agent: "موظف تأكيد",
  viewer: "مشاهد تقارير"
};

export const STATUS_META = {
  new: { label: "جديد", cls: "neutral", countsInNet: true },
  calling: { label: "قيد الاتصال", cls: "moved", countsInNet: true },
  confirmed: { label: "مؤكد", cls: "ok", countsInNet: true },
  no_answer: { label: "لا يرد", cls: "noans", countsInNet: true },
  hold: { label: "معلق", cls: "hold", countsInNet: true },
  delayed: { label: "مؤجل", cls: "delay", countsInNet: false },
  rejected: { label: "مرفوض", cls: "reject", countsInNet: true },
  invalid_phone: { label: "رقم غير صحيح", cls: "reject", countsInNet: true },
  needs_review: { label: "يحتاج مراجعة", cls: "delay", countsInNet: true },
  duplicate: { label: "مكرر", cls: "dup", countsInNet: false },
  moved: { label: "أتنقل", cls: "moved", countsInNet: true },
  delivered: { label: "تم التسليم", cls: "ok", countsInNet: true },
  cancelled: { label: "تم الإلغاء", cls: "reject", countsInNet: true }
};

export function toLatinDigits(s) {
  return String(s ?? "")
    .replace(/[٠-٩]/g, c => String("٠١٢٣٤٥٦٧٨٩".indexOf(c)))
    .replace(/[۰-۹]/g, c => String("۰۱۲۳۴۵۶۷۸۹".indexOf(c)));
}

export function parseNum(val, fallback = 0) {
  const cleaned = toLatinDigits(val).replace(/[,٬\s]/g, "").replace(/[^\d.-]/g, "");
  const n = Number(cleaned);
  return Number.isFinite(n) && cleaned !== "" ? n : fallback;
}

export function cleanArabicKey(str) {
  return String(str || "")
    .replace(/[\u200E\u200F\u202A-\u202E\uFEFF]/g, "")
    .toLowerCase()
    .replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي")
    .replace(/[\u064B-\u065F]/g, "")
    .replace(/[،,.;:/\\_\-()]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function normalizeEgyptPhone(raw) {
  let digits = toLatinDigits(raw).replace(/\D/g, "");
  if (!digits) return { display: "", tel: "" };
  if (digits.startsWith("0020")) digits = digits.slice(4);
  else if (digits.startsWith("20") && digits.length >= 12) digits = digits.slice(2);
  if (digits.length > 11 && !digits.startsWith("0")) return { display: "+" + digits, tel: "+" + digits };
  if (!digits.startsWith("0") && digits.length === 10 && /^1[0125]/.test(digits)) digits = "0" + digits;
  return { display: digits, tel: "+20" + digits.replace(/^0+/, "") };
}

export function normalizeGovernorate(rawGov) {
  const orig = String(rawGov || "").trim();
  if (!orig || OFFICIAL_GOVS.has(orig) || /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(orig)) return { gov: orig, autoFixed: false };
  const cleaned = cleanArabicKey(orig);
  for (const [official, aliases] of GOV_PATTERNS) {
    if (aliases.some(a => cleaned === a)) return { gov: official, autoFixed: official !== orig };
  }
  for (const [official, aliases] of GOV_PATTERNS) {
    for (const alias of aliases) {
      if (alias.length <= 3) {
        if (new RegExp(`(?:^|\\s)${alias}(?:$|\\s)`, "i").test(cleaned)) return { gov: official, autoFixed: official !== orig };
      } else if (cleaned.includes(alias)) {
        return { gov: official, autoFixed: official !== orig };
      }
    }
  }
  return { gov: orig, autoFixed: false };
}

export function validateOrderFields({ customer_name, phone_raw, governorate, address, quantity, order_value }) {
  const issues = [];
  const n = String(customer_name || "").trim();
  if (!n || /^[\d\s+\-_.]+$/.test(toLatinDigits(n)) || n.replace(/[^\u0621-\u064Aa-zA-Z]/g, "").length < 2) {
    issues.push("الاسم ناقص أو غير صحيح");
  }
  const { display } = normalizeEgyptPhone(phone_raw);
  if (!/^01[0125]\d{8}$/.test(display)) {
    issues.push("رقم الهاتف غير مطابق للصيغة المصرية (11 رقمًا)");
  }
  if (!OFFICIAL_GOVS.has(String(governorate || "").trim())) {
    issues.push("المحافظة غير مطابقة للـ 27 محافظة");
  }
  const addr = String(address || "").trim();
  if (addr.length < 15 || addr.split(/\s+/).length < 3) {
    issues.push("العنوان قصير أو ناقص التفاصيل");
  }
  if (parseNum(quantity, 0) <= 0 || parseNum(order_value, 0) <= 0) {
    issues.push("الكمية أو قيمة الأوردر غير صالحة");
  }
  return issues;
}

export function detectGender(name) {
  const words = cleanArabicKey(name).split(" ").filter(w => !/^(دكتور|دكتوره|مهندس|مهندسه|استاذ|استاذه|د|م|dr|eng)$/.test(w));
  const first = words[0] || "";
  if (first === "ام") return "f";
  if (first.startsWith("عبد") || first.startsWith("abd")) return "m";
  if (FEMALE_NAMES.has(first)) return "f";
  if (MALE_NAMES.has(first)) return "m";
  return "";
}

export function duplicateSignatureKey(phoneRaw, offerName, qty, value, orderDate) {
  const pk = toLatinDigits(phoneRaw).replace(/\D/g, "").slice(-10);
  const offer = cleanArabicKey(offerName || "default").replace(/\s+/g, "_").slice(0, 40);
  // 5-day bucket to prevent accidental duplicates within window
  const d = orderDate ? Date.parse(orderDate) : Date.now();
  const bucket = Math.floor((Number.isFinite(d) ? d : Date.now()) / (86400000 * 5));
  return `${pk}_${offer}_${Math.max(1, Math.round(parseNum(qty, 1)))}_${Math.round(parseNum(value, 0))}_b${bucket}`;
}

export function renderWhatsAppMessage(order, trigger = "confirm", customTemplate = "") {
  const g = order.gender_override || detectGender(order.customer_name);
  const title = g === "f" ? "أستاذة " : (g === "m" ? "أستاذ " : "");
  const name = order.customer_name || "يا فندم";
  const tpl = customTemplate || (
    trigger === "no_answer"
      ? "أهلاً {title}{name}\nحاولنا التواصل مع حضرتك لتأكيد طلبك ({offer} - {cost} ج.م) ولم نتمكن من الوصول.\nبرجاء تأكيد الطلب والعنوان لسرعة الشحن."
      : trigger === "confirmed"
        ? "أهلاً {title}{name}\nتم تأكيد طلب حضرتك بنجاح ({offer} - {cost} ج.م).\nسيتواصل معك المندوب قبل التسليم."
        : "أهلاً {title}{name}\nنؤكد مع حضرتك تفاصيل الطلب:\n- العرض: {offer}\n- الكمية: {qty}\n- الإجمالي: {cost} ج.م\n- العنوان: {gov} - {address}\nهل نؤكد الطلب للشحن؟"
  );
  return tpl
    .replaceAll("{title}", title)
    .replaceAll("{name}", name)
    .replaceAll("{offer}", order.offer_name || "الأوردر")
    .replaceAll("{qty}", String(order.quantity || 1))
    .replaceAll("{cost}", String(Math.round(parseNum(order.order_value, 0))))
    .replaceAll("{gov}", order.governorate || "")
    .replaceAll("{address}", order.address || "");
}

export function safeCsvCell(val) {
  const s = String(val ?? "");
  return s && ["=", "+", "-", "@", "\t", "\r"].includes(s[0]) ? "'" + s : s;
}

export function parseCsvText(text) {
  const clean = String(text || "").replace(/^\uFEFF/, "");
  const firstLine = clean.split(/\r?\n/).find(l => l.trim()) || "";
  const delim = (firstLine.match(/;/g) || []).length > (firstLine.match(/,/g) || []).length ? ";" : ",";
  const rows = [];
  let row = [], cur = "", inQ = false;
  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    if (inQ) {
      if (ch === '"' && clean[i + 1] === '"') { cur += '"'; i++; }
      else if (ch === '"') inQ = false;
      else cur += ch;
    } else {
      if (ch === '"') inQ = true;
      else if (ch === delim) { row.push(cur.trim()); cur = ""; }
      else if (ch === "\n") { row.push(cur.trim()); if (row.some(Boolean)) rows.push(row); row = []; cur = ""; }
      else if (ch !== "\r") cur += ch;
    }
  }
  if (cur || row.length) { row.push(cur.trim()); if (row.some(Boolean)) rows.push(row); }
  return rows;
}

export function computeKpis(orders) {
  let total = orders.length, confirmed = 0, rejected = 0, delayed = 0, no_answer = 0, hold = 0, duplicate = 0, pending = 0, data_issues = 0, revenue = 0;
  const byAgent = {};
  const seenIds = new Set();
  for (const o of orders) {
    if (o.id && seenIds.has(o.id)) continue;
    if (o.id) seenIds.add(o.id);
    const st = o.status_code || "new";
    if (st === "confirmed" || st === "delivered") { confirmed++; revenue += parseNum(o.order_value, 0); }
    else if (st === "rejected" || st === "cancelled" || st === "invalid_phone") rejected++;
    else if (st === "delayed") delayed++;
    else if (st === "no_answer") no_answer++;
    else if (st === "hold" || st === "needs_review") hold++;
    else if (st === "duplicate") duplicate++;
    else pending++;
    if (o.has_data_issues && !o.is_duplicate_locked) data_issues++;

    const aKey = o.assigned_uid || "unassigned";
    const aName = o.assigned_name || "غير معيّن";
    if (!byAgent[aKey]) byAgent[aKey] = { uid: aKey, name: aName, total: 0, confirmed: 0, net: 0, rejected: 0, no_answer: 0, issues: 0 };
    byAgent[aKey].total++;
    if (st !== "duplicate" && st !== "delayed") byAgent[aKey].net++;
    if (st === "confirmed" || st === "delivered") byAgent[aKey].confirmed++;
    if (st === "rejected" || st === "cancelled") byAgent[aKey].rejected++;
    if (st === "no_answer") byAgent[aKey].no_answer++;
    if (o.has_data_issues && !o.is_duplicate_locked) byAgent[aKey].issues++;
  }
  const net_base = Math.max(0, total - duplicate - delayed);
  const confirmation_rate = net_base > 0 ? Number(((confirmed * 100) / net_base).toFixed(1)) : 0;
  const rejection_rate = net_base > 0 ? Number(((rejected * 100) / net_base).toFixed(1)) : 0;
  const completion_rate = total > 0 ? Number((((total - pending) * 100) / total).toFixed(1)) : 0;
  const agents = Object.values(byAgent).map(a => ({
    ...a,
    rate: a.net > 0 ? Number(((a.confirmed * 100) / a.net).toFixed(1)) : 0
  })).sort((a, b) => b.confirmed - a.confirmed);

  return {
    total_orders: total, net_base, confirmed_orders: confirmed, rejected_orders: rejected,
    delayed_orders: delayed, no_answer_orders: no_answer, hold_orders: hold,
    duplicate_orders: duplicate, pending_orders: pending, data_issue_orders: data_issues,
    confirmed_value: Math.round(revenue), confirmation_rate, rejection_rate, completion_rate,
    by_agent: agents
  };
}
