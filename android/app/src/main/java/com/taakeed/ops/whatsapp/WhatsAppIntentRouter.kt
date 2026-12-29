package com.taakeed.ops.whatsapp

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri

enum class WhatsAppTarget { BUSINESS_CLONE_CHOOSER, WHATSAPP_BUSINESS, WHATSAPP_STANDARD, CUSTOM_PACKAGE, CLIPBOARD_ONLY }

object WhatsAppIntentRouter {
    fun isPackageInstalled(context: Context, pkg: String): Boolean = try {
        context.packageManager.getPackageInfo(pkg, 0); true
    } catch (_: PackageManager.NameNotFoundException) { false }

    fun openChat(context: Context, phoneE164Digits: String, message: String, target: WhatsAppTarget, customPackage: String? = null): Boolean {
        if (target == WhatsAppTarget.CLIPBOARD_ONLY) { copyToClipboard(context, message); return true }
        val uri = Uri.parse("https://api.whatsapp.com/send?phone=$phoneE164Digits&text=${Uri.encode(message)}")
        val baseIntent = Intent(Intent.ACTION_VIEW, uri).apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
        return try {
            when (target) {
                WhatsAppTarget.WHATSAPP_STANDARD -> { baseIntent.setPackage("com.whatsapp"); context.startActivity(baseIntent) }
                WhatsAppTarget.WHATSAPP_BUSINESS -> { baseIntent.setPackage("com.whatsapp.w4b"); context.startActivity(baseIntent) }
                WhatsAppTarget.CUSTOM_PACKAGE -> { customPackage?.takeIf { it.isNotBlank() }?.let { baseIntent.setPackage(it) }; context.startActivity(baseIntent) }
                WhatsAppTarget.BUSINESS_CLONE_CHOOSER -> context.startActivity(Intent.createChooser(baseIntent, "اختر نسخة واتساب").apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) })
                WhatsAppTarget.CLIPBOARD_ONLY -> copyToClipboard(context, message)
            }
            true
        } catch (_: Exception) { copyToClipboard(context, message); false }
    }

    fun copyToClipboard(context: Context, text: String) {
        (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Taakeed Message", text))
    }
}
