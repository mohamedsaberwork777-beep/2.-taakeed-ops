package com.taakeed.ops.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.taakeed.ops.ui.theme.LocalTaakeedColors
import com.taakeed.ops.ui.theme.TaakeedSemanticColors

data class StatusVisual(
    val label: String,
    val fg: Color,
    val bg: Color,
    val bd: Color
)

fun statusVisualFor(code: String, c: TaakeedSemanticColors): StatusVisual = when (code) {
    "confirmed", "delivered" -> StatusVisual(if (code == "delivered") "تم التسليم" else "مؤكد", c.stOk, c.stOkBg, c.stOkBd)
    "no_answer" -> StatusVisual("لم يرد", c.stNoAns, c.stNoAnsBg, c.stNoAnsBd)
    "hold", "needs_review" -> StatusVisual("معلق", c.stHold, c.stHoldBg, c.stHoldBd)
    "delayed" -> StatusVisual("مؤجل", c.stDelay, c.stDelayBg, c.stDelayBd)
    "rejected", "cancelled", "invalid_phone" -> StatusVisual("مرفوض", c.stReject, c.stRejectBg, c.stRejectBd)
    "duplicate" -> StatusVisual("مكرر", c.stDup, c.stDupBg, c.stDupBd)
    "moved", "calling" -> StatusVisual(if (code == "calling") "قيد الاتصال" else "أتنقل", c.stMoved, c.stMovedBg, c.stMovedBd)
    else -> StatusVisual("جديد", c.stNew, c.stNewBg, c.stNewBd)
}

@Composable
fun SurfaceBox(
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit
) {
    val c = LocalTaakeedColors.current
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        color = c.surfaceCard,
        border = BorderStroke(1.dp, c.borderSubtle),
        shadowElevation = 0.dp
    ) {
        Column(content = content)
    }
}

@Composable
fun PrototypeSegmentedControl(
    options: List<Pair<String, String>>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    val c = LocalTaakeedColors.current
    Row(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(c.surfaceLow)
            .border(1.dp, c.borderSubtle, RoundedCornerShape(12.dp))
            .padding(3.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp)
    ) {
        options.forEach { (key, label) ->
            val active = key == selectedKey
            Box(
                modifier = Modifier
                    .weight(1f)
                    .height(36.dp)
                    .clip(RoundedCornerShape(9.dp))
                    .background(if (active) c.surfaceCard else Color.Transparent)
                    .clickable { onSelect(key) },
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = label,
                    fontSize = 12.5.sp,
                    fontWeight = if (active) FontWeight.Bold else FontWeight.SemiBold,
                    color = if (active) c.ink else c.inkSecondary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    }
}

@Composable
fun StatusPill(statusCode: String, isDuplicateLocked: Boolean = false) {
    val c = LocalTaakeedColors.current
    val v = statusVisualFor(if (isDuplicateLocked) "duplicate" else statusCode, c)
    Row(
        modifier = Modifier
            .height(24.dp)
            .clip(RoundedCornerShape(999.dp))
            .background(v.bg)
            .border(1.dp, v.bd, RoundedCornerShape(999.dp))
            .padding(horizontal = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        Box(modifier = Modifier.size(6.dp).clip(CircleShape).background(v.fg))
        Text(
            text = if (isDuplicateLocked) "مكرر (مقفل)" else v.label,
            fontSize = 11.5.sp,
            fontWeight = FontWeight.SemiBold,
            color = v.fg,
            maxLines = 1
        )
    }
}

@Composable
fun MetricCellButton(
    value: String,
    label: String,
    valueColor: Color,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    val c = LocalTaakeedColors.current
    Column(
        modifier = modifier
            .background(c.surfaceCard)
            .clickable { onClick() }
            .padding(vertical = 11.dp, horizontal = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Text(text = value, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = valueColor, maxLines = 1)
        Spacer(Modifier.height(2.dp))
        Text(text = label, fontSize = 11.sp, color = c.inkSecondary, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
fun SectionTitleRow(title: String, trailing: String? = null) {
    val c = LocalTaakeedColors.current
    Row(
        modifier = Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 6.dp, start = 2.dp, end = 2.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(text = title, fontSize = 13.sp, fontWeight = FontWeight.Bold, color = c.inkSecondary)
        if (trailing != null) {
            Text(text = trailing, fontSize = 12.sp, color = c.inkTertiary)
        }
    }
}
