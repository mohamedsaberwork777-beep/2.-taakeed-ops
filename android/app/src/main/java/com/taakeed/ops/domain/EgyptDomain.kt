package com.taakeed.ops.domain

import java.time.LocalDate
import java.time.ZoneOffset
import kotlin.math.max
import kotlin.math.roundToInt

object EgyptDomain {
    val OFFICIAL_GOVS: Set<String> = setOf(
        "القاهرة", "الجيزة", "الإسكندرية", "الدقهلية", "الشرقية", "المنوفية",
        "القليوبية", "البحيرة", "الغربية", "دمياط", "كفر الشيخ", "بورسعيد",
        "الإسماعيلية", "السويس", "الفيوم", "بني سويف", "المنيا", "أسيوط",
        "سوهاج", "قنا", "الأقصر", "أسوان", "البحر الأحمر", "مطروح",
        "الوادي الجديد", "شمال سيناء", "جنوب سيناء"
    )

    private val GOV_PATTERNS: List<Pair<String, List<String>>> = listOf(
        "شمال سيناء" to listOf("شمال سيناء", "north sinai", "العريش", "بئر العبد", "بير العبد", "رفح"),
        "جنوب سيناء" to listOf("جنوب سيناء", "south sinai", "شرم الشيخ", "دهب", "الطور", "نويبع"),
        "الوادي الجديد" to listOf("الوادي الجديد", "new valley", "الخارجه", "الداخله"),
        "البحر الأحمر" to listOf("البحر الاحمر", "اللحر الاحمر", "red sea", "الغردقه", "سفاجا", "الجونه"),
        "كفر الشيخ" to listOf("كفر الشيخ", "كفرالشيخ", "kafr el sheikh", "kfs", "دسوق", "بيلا", "قلين"),
        "بني سويف" to listOf("بني سويف", "بنى سويف", "beni suef", "bns", "ببا", "الواسطي"),
        "بورسعيد" to listOf("بورسعيد", "بور سعيد", "port said", "pts", "بورفؤاد"),
        "الإسماعيلية" to listOf("الاسماعيليه", "اسماعيليه", "ismailia", "ism", "القنطره", "فايد"),
        "الإسكندرية" to listOf("الاسكندريه", "اسكندريه", "alexandria", "alex", "alx", "العجمي", "سيدي بشر", "محرم بك", "سموحه", "ميامي", "لوران"),
        "القاهرة" to listOf("القاهره", "قاهره", "القاهر", "cairo", "cai", "التجمع", "مدينه نصر", "المعادي", "شبرا مصر", "الشروق", "حلوان", "عين شمس", "المرج", "المقطم", "الرحاب", "مدينتي", "العاصمه الاداريه"),
        "الجيزة" to listOf("الجيزه", "جيزه", "الخيزه", "giza", "gz", "الشيخ زايد", "6 اكتوبر", "٦ اكتوبر", "اكتوبر", "الهرم", "فيصل", "امبابه", "الدقي", "المهندسين", "حدائق الاهرام"),
        "الدقهلية" to listOf("الدقهليه", "دقهليه", "dakahlia", "dk", "المنصوره", "طلخا", "ميت غمر", "بلقاس", "دكرنس"),
        "الشرقية" to listOf("الشرقيه", "شرقيه", "sharqia", "shr", "الزقازيق", "العاشر من رمضان", "فاقوس", "بلبيس", "ابو كبير", "ابو حماد"),
        "المنوفية" to listOf("المنوفيه", "منوفيه", "menofia", "mnf", "شبين الكوم", "اشمون", "السادات", "منوف", "قويسنا"),
        "القليوبية" to listOf("القليوبيه", "قليوبيه", "qalyubia", "qlb", "بنها", "شبرا الخيمه", "العبور", "قليوب", "طوخ"),
        "البحيرة" to listOf("البحيره", "بحيره", "beheira", "bh", "دمنهور", "كفر الدوار", "النوباريه", "الدلنجات", "رشيد"),
        "الغربية" to listOf("الغربيه", "غربيه", "gharbia", "ghr", "طنطا", "المحله", "زفتي", "كفر الزيات", "سمنود"),
        "دمياط" to listOf("دمياط", "ضميات", "damietta", "dmt", "فارسكور", "راس البر"),
        "السويس" to listOf("السويس", "سويس", "suez", "suz", "العين السخنه"),
        "الفيوم" to listOf("الفيوم", "فيوم", "الفيزم", "fayoum", "fym", "ابشواي", "اطسا", "سنورس"),
        "المنيا" to listOf("المنيا", "منيا", "minya", "mny", "ملوي", "سمالوط", "مطاي"),
        "أسيوط" to listOf("اسيوط", "assiut", "asy", "القوصيه", "ديروط", "منفلوط", "الغنايم"),
        "سوهاج" to listOf("سوهاج", "sohag", "shg", "جرجا", "طهطا", "العسيرات"),
        "قنا" to listOf("قنا", "qena", "qna", "نجع حمادي", "دشنا", "قوص"),
        "الأقصر" to listOf("الاقصر", "اقصر", "luxor", "lxr", "اسنا", "ارمنت"),
        "أسوان" to listOf("اسوان", "aswan", "asw", "ادفو", "كوم امبو", "دراو"),
        "مطروح" to listOf("مطروح", "مرسي مطروح", "matrouh", "mtr", "العلمين", "الحمام")
    )

    val OWNER_PERMISSIONS: List<String> = listOf(
        "workspace.view", "workspace.create", "workspace.edit", "workspace.archive", "workspace.delete", "workspace.manage_all",
        "orders.view", "orders.edit", "orders.delete", "orders.bulk", "orders.assign", "orders.import", "orders.export",
        "reports.view", "reports.view_master", "reports.export", "employees.view", "employees.manage",
        "integrations.manage", "whatsapp.manage", "audit.view", "backups.manage"
    )

    fun toLatinDigits(raw: String?): String {
        val s = raw.orEmpty()
        val sb = StringBuilder(s.length)
        for (ch in s) {
            when (ch) {
                in '٠'..'٩' -> sb.append(('0'.code + (ch.code - '٠'.code)).toChar())
                in '۰'..'۹' -> sb.append(('0'.code + (ch.code - '۰'.code)).toChar())
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }

    // 1:1 identical with frontend/js/egypt-domain.js cleanArabicKey()
    fun cleanArabicKey(raw: String?): String {
        return raw.orEmpty()
            .replace(Regex("[\u200E\u200F\u202A-\u202E\uFEFF]"), "")
            .lowercase()
            .replace(Regex("[أإآ]"), "ا")
            .replace("ة", "ه")
            .replace("ى", "ي")
            .replace(Regex("[\u064B-\u065F]"), "")
            .replace(Regex("[،,.;:/\\\\_\\-()]+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
    }

    // 1:1 identical with frontend/js/egypt-domain.js normalizeEgyptPhone()
    fun normalizeEgyptPhone(raw: String?): Pair<String, String> {
        var digits = toLatinDigits(raw).replace(Regex("\\D"), "")
        if (digits.isEmpty()) return "" to ""
        if (digits.startsWith("0020")) digits = digits.drop(4)
        else if (digits.startsWith("20") && digits.length >= 12) digits = digits.drop(2)
        if (digits.length > 11 && !digits.startsWith("0")) return "+$digits" to "+$digits"
        if (!digits.startsWith("0") && digits.length == 10 && Regex("^1[0125]").containsMatchIn(digits)) {
            digits = "0$digits"
        }
        return digits to ("+20" + digits.trimStart('0'))
    }

    fun normalizeGovernorate(rawGov: String?): Pair<String, Boolean> {
        val orig = rawGov.orEmpty().trim()
        if (orig.isEmpty() || orig in OFFICIAL_GOVS || Regex("^[0-9a-f]{8}-[0-9a-f]{4}-", RegexOption.IGNORE_CASE).containsMatchIn(orig)) {
            return orig to false
        }
        val cleaned = cleanArabicKey(orig)
        for ((official, aliases) in GOV_PATTERNS) {
            if (aliases.any { cleaned == it }) return official to (official != orig)
        }
        for ((official, aliases) in GOV_PATTERNS) {
            for (alias in aliases) {
                if (alias.length <= 3) {
                    if (Regex("(?:^|\\s)${Regex.escape(alias)}(?:$|\\s)", RegexOption.IGNORE_CASE).containsMatchIn(cleaned)) {
                        return official to (official != orig)
                    }
                } else if (cleaned.contains(alias)) {
                    return official to (official != orig)
                }
            }
        }
        return orig to false
    }

    fun validateOrderFields(
        customerName: String,
        phoneRaw: String,
        governorate: String,
        address: String,
        quantity: Int,
        orderValue: Double
    ): List<String> {
        val issues = mutableListOf<String>()
        val n = customerName.trim()
        val lettersOnly = n.replace(Regex("[^\\u0621-\\u064Aa-zA-Z]"), "")
        if (n.isEmpty() || Regex("^[\\d\\s+\\-_.]+$").matches(toLatinDigits(n)) || lettersOnly.length < 2) {
            issues.add("الاسم ناقص أو غير صحيح")
        }
        val (display, _) = normalizeEgyptPhone(phoneRaw)
        if (!Regex("^01[0125]\\d{8}$").matches(display)) {
            issues.add("رقم الهاتف غير مطابق للصيغة المصرية (11 رقمًا)")
        }
        if (governorate.trim() !in OFFICIAL_GOVS) {
            issues.add("المحافظة غير مطابقة للـ 27 محافظة")
        }
        val addr = address.trim()
        if (addr.length < 15 || addr.split(Regex("\\s+")).size < 3) {
            issues.add("العنوان قصير أو ناقص التفاصيل")
        }
        if (quantity <= 0 || orderValue <= 0.0) {
            issues.add("الكمية أو قيمة الأوردر غير صالحة")
        }
        return issues
    }

    // 1:1 identical with frontend/js/egypt-domain.js duplicateSignatureKey()
    fun duplicateSignatureKey(
        phoneRaw: String,
        offerName: String,
        quantity: Int,
        orderValue: Double,
        orderDateIso: String
    ): String {
        val pk = toLatinDigits(phoneRaw).replace(Regex("\\D"), "").takeLast(10)
        val offer = cleanArabicKey(offerName.ifBlank { "default" }).replace(Regex("\\s+"), "_").take(40)
        val epochMs = try {
            LocalDate.parse(orderDateIso.take(10)).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
        } catch (_: Exception) {
            System.currentTimeMillis()
        }
        val bucket = epochMs / (86_400_000L * 5L)
        return "${pk}_${offer}_${max(1, quantity)}_${orderValue.roundToInt()}_b$bucket"
    }
}
