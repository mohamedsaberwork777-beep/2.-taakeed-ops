import re
from typing import Dict, List, Tuple

OFFICIAL_GOVS = {
    "القاهرة", "الجيزة", "الإسكندرية", "الدقهلية", "الشرقية", "المنوفية",
    "القليوبية", "البحيرة", "الغربية", "دمياط", "كفر الشيخ", "بورسعيد",
    "الإسماعيلية", "السويس", "الفيوم", "بني سويف", "المنيا", "أسيوط",
    "سوهاج", "قنا", "الأقصر", "أسوان", "البحر الأحمر", "مطروح",
    "الوادي الجديد", "شمال سيناء", "جنوب سيناء",
}

GOV_PATTERNS: List[Tuple[str, List[str]]] = [
    ("شمال سيناء", ["شمال سيناء", "north sinai", "العريش", "بئر العبد", "بير العبد", "الشيخ زويد", "رفح"]),
    ("جنوب سيناء", ["جنوب سيناء", "south sinai", "شرم الشيخ", "دهب", "الطور", "نويبع", "طابا", "راس سدر"]),
    ("الوادي الجديد", ["الوادي الجديد", "new valley", "الخارجه", "الداخله", "الفرافره"]),
    ("البحر الأحمر", ["البحر الاحمر", "اللحر الاحمر", "red sea", "الغردقه", "سفاجا", "القصير", "مرسي علم", "راس غارب", "الجونه"]),
    ("كفر الشيخ", ["كفر الشيخ", "كفرالشيخ", "kafr el sheikh", "kafr elsheikh", "kfs", "دسوق", "بيلا", "الحامول", "بلطيم", "قلين"]),
    ("بني سويف", ["بني سويف", "بنى سويف", "بنيسويف", "beni suef", "benisuef", "bns", "ببا", "الواسطي", "الفشن", "اهناسيا"]),
    ("بورسعيد", ["بورسعيد", "بور سعيد", "port said", "portsaid", "pts", "بورفؤاد"]),
    ("الإسماعيلية", ["الاسماعيليه", "اسماعيليه", "ismailia", "ism", "القنطره", "فايد", "التل الكبير"]),
    ("الإسكندرية", ["الاسكندريه", "اسكندريه", "alexandria", "alex", "alx", "العجمي", "سيدي بشر", "محرم بك", "سموحه", "الورديان", "ميامي", "لوران", "برج العرب"]),
    ("القاهرة", ["القاهره", "قاهره", "القاهر", "cairo", "cai", "التجمع", "مدينه نصر", "المعادي", "شبرا مصر", "مصر الجديده", "الشروق", "حلوان", "عين شمس", "المرج", "العباسيه", "المقطم", "روض الفرج", "الرحاب", "مدينتي", "حدائق القبه", "النزهه", "العاصمه الاداريه"]),
    ("الجيزة", ["الجيزه", "جيزه", "الخيزه", "giza", "gz", "الشيخ زايد", "6 اكتوبر", "٦ اكتوبر", "اكتوبر", "الهرم", "فيصل", "الفيصل", "الطالبيه", "ترسا", "امبابه", "الدقي", "المهندسين", "العجوزه", "حدائق الاهرام", "البدرشين", "ابورواش"]),
    ("الدقهلية", ["الدقهليه", "دقهليه", "dakahlia", "dk", "المنصوره", "طلخا", "ميت غمر", "السنبلاوين", "بلقاس", "دكرنس", "شربين", "ميت سلسيل"]),
    ("الشرقية", ["الشرقيه", "شرقيه", "sharqia", "sharkia", "shr", "الزقازيق", "العاشر من رمضان", "فاقوس", "بلبيس", "ابو كبير", "ابوكبير", "ابو حماد", "منيا القمح", "كفر صقر", "الصالحيه", "الحسينيه", "ديرب نجم"]),
    ("المنوفية", ["المنوفيه", "منوفيه", "menofia", "monufia", "mnf", "شبين الكوم", "اشمون", "السادات", "مدينه السادات", "منوف", "قويسنا", "الباجور", "تلا", "الشهداء", "بركه السبع"]),
    ("القليوبية", ["القليوبيه", "قليوبيه", "qalyubia", "kaliobia", "qlb", "بنها", "شبرا الخيمه", "العبور", "قليوب", "الخانكه", "طوخ", "القناطر", "الخصوص", "كفر شكر"]),
    ("البحيرة", ["البحيره", "بحيره", "beheira", "behira", "bh", "دمنهور", "كفر الدوار", "النوباريه", "ايتاي البارود", "الدلنجات", "رشيد", "ادكو", "كوم حماده", "ابو المطامير", "حوش عيسي"]),
    ("الغربية", ["الغربيه", "غربيه", "gharbia", "ghr", "طنطا", "المحله", "زفتي", "كفر الزيات", "كفرالزيات", "سمنود", "السنطه", "بسيون", "قطور"]),
    ("دمياط", ["دمياط", "ضميات", "damietta", "dmt", "فارسكور", "راس البر", "الزرقا", "كفر سعد", "عزبه البرج"]),
    ("السويس", ["السويس", "سويس", "suez", "suz", "العين السخنه"]),
    ("الفيوم", ["الفيوم", "فيوم", "الفيزم", "fayoum", "fayum", "fym", "ابشواي", "اطسا", "سنورس", "طاميه"]),
    ("المنيا", ["المنيا", "منيا", "minya", "menya", "mny", "ملوي", "سمالوط", "مطاي", "بني مزار", "مغاغه", "ابو قرقاص", "ديرمواس"]),
    ("أسيوط", ["اسيوط", "assiut", "asyut", "asy", "القوصيه", "ديروط", "منفلوط", "ابوتيج", "الغنايم", "ابنوب", "البداري"]),
    ("سوهاج", ["سوهاج", "sohag", "shg", "جرجا", "طهطا", "طما", "اخميم", "البلينا", "العسيرات", "المراغه", "جهينه"]),
    ("قنا", ["قنا", "qena", "qna", "نجع حمادي", "دشنا", "قوص", "فرشوط", "ابو تشت", "نقاده"]),
    ("الأقصر", ["الاقصر", "اقصر", "luxor", "lxr", "اسنا", "ارمنت"]),
    ("أسوان", ["اسوان", "aswan", "asw", "ادفو", "كوم امبو", "دراو", "نصر النوبه"]),
    ("مطروح", ["مطروح", "مرسي مطروح", "matrouh", "matruh", "mtr", "العلمين", "الحمام", "الضبعه", "سيوه"]),
]

FEMALE_NAMES = set("فاطمه مني مي منه منار مروه مريم ميرا ميار ملك نور نورا نورهان نيهال ندي نهي نهله ندا نجلاء نسرين نرمين هبه هدي هنا هند هاجر هيام هادل هايدي ساره سلمي سمر سميه سهيله سحر سوزان شيماء شرين شيرين شروق دينا داليا دعاء دنيا رنا رانيا رشا ريم ريهام رحمه رضوي روان اميره امل ايه ايمان اسراء اسماء انجي الاء عبير علا عزه غاده فرح فريده ليلي لمياء ياسمين يارا جني جيهان حبيبه حنان خلود sara sarah rana rasha marwa hana amira mariam mona mai menna nour noura nourhan nihal heba hoda dina dalia doaa rania reem salma shimaa sherine yasmin yara abeer aya eman esraa asmaa habiba hanan farah nada nadia mira".split())
MALE_NAMES = set("خليل محمد احمد محمود مصطفي علي عمر عمرو خالد ابراهيم اسلام ادم ايمن اشرف امير اندرو بيشوي باڤلي ثروت حامد حسن حسين حمزه رمضان زايد زين سعيد سيد السيد شريف طارق عادل عبد عبيده عدنان علاء عماد عز فتحي فريد لؤي مجدي مختار معتز معتصم مهاب ناصر هاني هشام وائل وديع ياسر يوسف اليزيد نادر ahmed mohamed mohammed mahmoud mostafa omar amr ali khaled eslam islam yasser steven sayed alaa emadeldin abdelrahman aziz farid saper mouris".split())

HEADER_ALIASES: Dict[str, List[str]] = {
    "customer_name": ["الاسم", "اسم العميل", "العميل", "اسم", "الاسم ثلاثي", "الاسم الكامل", "name", "customer", "customer name", "full name", "client"],
    "phone_raw": ["رقم الهاتف", "الهاتف", "رقم الموبايل", "الموبايل", "رقم التليفون", "التليفون", "تليفون", "موبايل", "هاتف", "الرقم", "رقم الجوال", "الجوال", "واتساب", "phone", "phone number", "mobile", "tel", "telephone"],
    "governorate": ["المحافظة", "المحافظه", "محافظة", "محافظه", "المدينة", "المدينه", "المنطقة", "gov", "governorate", "city", "state", "region"],
    "address": ["العنوان", "عنوان", "العنوان بالتفصيل", "العنوان التفصيلي", "عنوان التوصيل", "عنوان الشحن", "address", "full address", "shipping address"],
    "quantity": ["عدد العروض", "العدد", "الكمية", "الكميه", "عدد القطع", "qty", "quantity", "count", "pieces"],
    "order_value": ["التكلفة", "التكلفه", "السعر", "الاجمالي", "الإجمالي", "المبلغ", "المطلوب", "cost", "price", "total", "amount"],
    "offer_name": ["اسم العرض", "العرض", "المنتج", "اسم المنتج", "الطلب", "الاوردر", "الأوردر", "الصنف", "offer", "product", "item"],
    "order_date": ["التاريخ", "تاريخ", "تاريخ الطلب", "تاريخ الاوردر", "date", "order date", "created at"],
    "status_code": ["الحالة", "الحاله", "حالة الطلب", "حالة التأكيد", "status", "order status", "state"],
    "notes": ["الملاحظات", "ملاحظات", "ملاحظة", "ملاحظه", "تعليق", "السبب", "notes", "note", "comment", "remarks"],
    "assigned_agent": ["السيلز", "المسؤول", "المسئول", "الموظف", "الموظفة", "مندوب التأكيد", "sales", "agent", "rep"],
    "external_order_id": ["رقم الطلب", "كود الطلب", "order id", "order_id", "id", "sku"],
    "source": ["المصدر", "القناة", "source", "channel", "campaign"],
}

STATUS_LABEL_TO_CODE: Dict[str, str] = {
    "": "new", "جديد": "new", "بدون حالة": "new", "قيد الاتصال": "calling",
    "تم التاكيد": "confirmed", "تم التأكيد": "confirmed", "مؤكد": "confirmed", "تم طباعة البوليصة": "confirmed",
    "لم يتم الرد": "no_answer", "لا يرد": "no_answer", "لم يرد": "no_answer",
    "معلق": "hold", "يحتاج مراجعة": "needs_review", "مؤجل": "delayed",
    "رفض الطلب": "rejected", "مرفوض": "rejected", "مكرر": "duplicate",
    "أتنقل": "moved", "رقم غير صحيح": "invalid_phone", "تم التسليم": "delivered", "تم الإلغاء": "cancelled",
}

DEFAULT_WORKSPACE_STATUSES = [
    ("new", "جديد", "new", "neutral", 0, 1, '["*"]', 1),
    ("calling", "قيد الاتصال", "in_progress", "moved", 0, 1, '["*"]', 2),
    ("confirmed", "مؤكد", "confirmed", "ok", 0, 1, '["*"]', 3),
    ("no_answer", "لا يرد", "no_answer", "noans", 0, 1, '["*"]', 4),
    ("hold", "معلق", "hold", "hold", 1, 1, '["*"]', 5),
    ("delayed", "مؤجل", "delayed", "delay", 1, 0, '["*"]', 6),
    ("rejected", "مرفوض", "rejected", "reject", 1, 1, '["*"]', 7),
    ("invalid_phone", "رقم غير صحيح", "rejected", "reject", 0, 1, '["*"]', 8),
    ("needs_review", "يحتاج مراجعة", "in_progress", "delay", 0, 1, '["*"]', 9),
    ("duplicate", "مكرر", "duplicate", "dup", 0, 0, '["new","duplicate"]', 10),
    ("moved", "أتنقل", "other", "moved", 0, 1, '["*"]', 11),
    ("delivered", "تم التسليم", "confirmed", "ok", 0, 1, '["delivered"]', 12),
    ("cancelled", "تم الإلغاء", "rejected", "reject", 1, 1, '["*"]', 13),
]

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

def to_latin_digits(s) -> str:
    return str(s if s is not None else "").translate(_AR_DIGITS)

def parse_num(val, fallback: float = 0.0) -> float:
    cleaned = re.sub(r"[^\d.\-]", "", re.sub(r"[,٬\s]", "", to_latin_digits(val)))
    if not cleaned or cleaned in {"-", ".", "-."}:
        return fallback
    try:
        return float(cleaned)
    except ValueError:
        return fallback

def clean_arabic_key(s: str) -> str:
    s = re.sub(r"[\u200E\u200F\u202A-\u202E\uFEFF]", "", str(s or "")).lower()
    s = re.sub(r"[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    s = re.sub(r"[\u064B-\u065F]", "", s)
    s = re.sub(r"[،,.;:/\\_\-()]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def normalize_egypt_phone(raw) -> Tuple[str, str]:
    digits = re.sub(r"\D", "", to_latin_digits(raw))
    if not digits:
        return "", ""
    if digits.startswith("0020"):
        digits = digits[4:]
    elif digits.startswith("20") and len(digits) >= 12:
        digits = digits[2:]
    if len(digits) > 11 and not digits.startswith("0"):
        return "+" + digits, "+" + digits
    if not digits.startswith("0") and len(digits) == 10 and re.match(r"^1[0125]", digits):
        digits = "0" + digits
    return digits, "+20" + digits.lstrip("0")

def phone_dedup_key(raw) -> str:
    return re.sub(r"\D", "", to_latin_digits(raw))[-10:]

def normalize_governorate(raw_gov: str) -> Tuple[str, bool]:
    orig = str(raw_gov or "").strip()
    if not orig or orig in OFFICIAL_GOVS or re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-", orig, re.I):
        return orig, False
    cleaned = clean_arabic_key(orig)
    for official, aliases in GOV_PATTERNS:
        if any(cleaned == a for a in aliases):
            return official, official != orig
    for official, aliases in GOV_PATTERNS:
        for alias in aliases:
            if len(alias) <= 3:
                if re.search(rf"(?:^|\s){re.escape(alias)}(?:$|\s)", cleaned, re.I):
                    return official, official != orig
            elif alias in cleaned:
                return official, official != orig
    return orig, False

def validate_order_fields(name: str, phone: str, gov: str, address: str, qty: int, value: float) -> List[str]:
    issues: List[str] = []
    n = str(name or "").strip()
    if not n or re.match(r"^[\d\s+\-_.]+$", to_latin_digits(n)) or re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-", n, re.I):
        issues.append("الاسم ناقص أو غير صحيح")
    elif len(re.sub(r"[^\u0621-\u064Aa-zA-Z]", "", n)) < 2:
        issues.append("الاسم قصير جدًا")
    disp, _ = normalize_egypt_phone(phone)
    if not re.match(r"^01[0125]\d{8}$", disp):
        issues.append("رقم الهاتف غير مطابق للصيغة المصرية (11 رقمًا)")
    if str(gov or "").strip() not in OFFICIAL_GOVS:
        issues.append("المحافظة غير مطابقة للـ 27 محافظة")
    addr = str(address or "").strip()
    if len(addr) < 15 or len(addr.split()) < 3:
        issues.append("العنوان قصير أو ناقص التفاصيل")
    if qty <= 0 or value <= 0:
        issues.append("الكمية أو قيمة الأوردر غير صالحة")
    return issues

def detect_gender(name: str) -> str:
    words = [w for w in clean_arabic_key(name).split() if not re.match(r"^(دكتور|دكتوره|مهندس|مهندسه|استاذ|استاذه|د|م|dr|eng)$", w)]
    first = words[0] if words else ""
    if first == "ام" or re.match(r"^(دكتوره|مهندسه|استاذه)( |$)", clean_arabic_key(name)):
        return "f"
    if first.startswith("عبد") or first.startswith("abd"):
        return "m"
    for c in [first, first + (words[1] if len(words) > 1 else "")]:
        if c in FEMALE_NAMES:
            return "f"
        if c in MALE_NAMES:
            return "m"
    return ""

def duplicate_signature(phone_raw: str, offer_name: str, qty: int, value: float) -> str:
    pk = phone_dedup_key(phone_raw)
    offer = re.sub(r"\s+", " ", str(offer_name or "")).strip().lower()
    return f"{pk}|{offer}|{int(qty or 1)}|{int(round(float(value or 0)))}"

def auto_map_headers(headers: List[str]) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    used = set()
    for raw_h in headers:
        h = str(raw_h or "").replace("\ufeff", "").strip()
        if not h:
            continue
        norm = clean_arabic_key(h)
        matched = None
        for target, aliases in HEADER_ALIASES.items():
            if target not in used and any(norm == clean_arabic_key(a) for a in aliases):
                matched = target; break
        if not matched:
            for target, aliases in HEADER_ALIASES.items():
                if target not in used and any(len(clean_arabic_key(a)) >= 4 and clean_arabic_key(a) in norm for a in aliases):
                    matched = target; break
        if matched:
            mapping[h] = matched; used.add(matched)
    return mapping

def map_status_to_code(raw_status: str) -> str:
    s = str(raw_status or "").strip()
    if s in STATUS_LABEL_TO_CODE:
        return STATUS_LABEL_TO_CODE[s]
    sc = clean_arabic_key(s)
    for k, v in STATUS_LABEL_TO_CODE.items():
        if k and clean_arabic_key(k) == sc:
            return v
    return "new"
