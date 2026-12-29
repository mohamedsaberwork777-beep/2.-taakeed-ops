package com.taakeed.ops.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

data class TaakeedSemanticColors(
    val surfaceCanvas: Color,
    val surfaceCard: Color,
    val surfaceLow: Color,
    val surfaceContainer: Color,
    val ink: Color,
    val inkSecondary: Color,
    val inkTertiary: Color,
    val border: Color,
    val borderSubtle: Color,
    val primary: Color,
    val onPrimary: Color,
    val primarySoft: Color,
    val onPrimarySoft: Color,
    val stOk: Color, val stOkBg: Color, val stOkBd: Color,
    val stReject: Color, val stRejectBg: Color, val stRejectBd: Color,
    val stNoAns: Color, val stNoAnsBg: Color, val stNoAnsBd: Color,
    val stDelay: Color, val stDelayBg: Color, val stDelayBd: Color,
    val stHold: Color, val stHoldBg: Color, val stHoldBd: Color,
    val stDup: Color, val stDupBg: Color, val stDupBd: Color,
    val stMoved: Color, val stMovedBg: Color, val stMovedBd: Color,
    val stNew: Color, val stNewBg: Color, val stNewBd: Color
)

val LightSemanticColors = TaakeedSemanticColors(
    surfaceCanvas = Color(0xFFF5F6F4),
    surfaceCard = Color(0xFFFFFFFF),
    surfaceLow = Color(0xFFF0F2EF),
    surfaceContainer = Color(0xFFE7EBE7),
    ink = Color(0xFF141C1A),
    inkSecondary = Color(0xFF4E5B56),
    inkTertiary = Color(0xFF73807B),
    border = Color(0xFFD8DFDA),
    borderSubtle = Color(0xFFE6EBE7),
    primary = Color(0xFF0F6B54),
    onPrimary = Color(0xFFFFFFFF),
    primarySoft = Color(0xFFE0F2EC),
    onPrimarySoft = Color(0xFF0A4637),
    stOk = Color(0xFF13734A), stOkBg = Color(0xFFE3F5EC), stOkBd = Color(0xFFB6E3CC),
    stReject = Color(0xFFC02B2B), stRejectBg = Color(0xFFFDECEC), stRejectBd = Color(0xFFF5C2C2),
    stNoAns = Color(0xFFC2550A), stNoAnsBg = Color(0xFFFFF1E6), stNoAnsBd = Color(0xFFF6CFAF),
    stDelay = Color(0xFF9A6700), stDelayBg = Color(0xFFFEF6E0), stDelayBd = Color(0xFFEED898),
    stHold = Color(0xFF3F4BB8), stHoldBg = Color(0xFFECEFFE), stHoldBd = Color(0xFFC4CBF8),
    stDup = Color(0xFF52606D), stDupBg = Color(0xFFEDF0F3), stDupBd = Color(0xFFCFD7DF),
    stMoved = Color(0xFF0B69A3), stMovedBg = Color(0xFFE6F4FC), stMovedBd = Color(0xFFB5DDF5),
    stNew = Color(0xFF55615D), stNewBg = Color(0xFFEEF1EF), stNewBd = Color(0xFFD5DDD8)
)

val DarkSemanticColors = TaakeedSemanticColors(
    surfaceCanvas = Color(0xFF0E1312),
    surfaceCard = Color(0xFF161D1B),
    surfaceLow = Color(0xFF1C2523),
    surfaceContainer = Color(0xFF232E2B),
    ink = Color(0xFFE8EEEC),
    inkSecondary = Color(0xFF9EADA7),
    inkTertiary = Color(0xFF72827C),
    border = Color(0xFF2C3935),
    borderSubtle = Color(0xFF212B28),
    primary = Color(0xFF2EB890),
    onPrimary = Color(0xFF06281E),
    primarySoft = Color(0xFF13392E),
    onPrimarySoft = Color(0xFFA9EBD6),
    stOk = Color(0xFF46D194), stOkBg = Color(0xFF112D21), stOkBd = Color(0xFF1E543D),
    stReject = Color(0xFFF27272), stRejectBg = Color(0xFF321819), stRejectBd = Color(0xFF602A2C),
    stNoAns = Color(0xFFF59A52), stNoAnsBg = Color(0xFF311F13), stNoAnsBd = Color(0xFF633B1D),
    stDelay = Color(0xFFEAB949), stDelayBg = Color(0xFF2E2511), stDelayBd = Color(0xFF5D4A1C),
    stHold = Color(0xFF8C98F5), stHoldBg = Color(0xFF1B1F3A), stHoldBd = Color(0xFF353D70),
    stDup = Color(0xFF9AA9B8), stDupBg = Color(0xFF1F262C), stDupBd = Color(0xFF3A4652),
    stMoved = Color(0xFF56B8EE), stMovedBg = Color(0xFF122938), stMovedBd = Color(0xFF22506D),
    stNew = Color(0xFF9EADA7), stNewBg = Color(0xFF1E2725), stNewBd = Color(0xFF323F3B)
)

val LocalTaakeedColors = staticCompositionLocalOf { LightSemanticColors }

val LightTaakeedScheme = lightColorScheme(
    primary = LightSemanticColors.primary,
    onPrimary = LightSemanticColors.onPrimary,
    primaryContainer = LightSemanticColors.primarySoft,
    onPrimaryContainer = LightSemanticColors.onPrimarySoft,
    secondary = Color(0xFF2B6B5A),
    onSecondary = Color.White,
    secondaryContainer = LightSemanticColors.primarySoft,
    onSecondaryContainer = LightSemanticColors.onPrimarySoft,
    tertiary = Color(0xFF0B69A3),
    onTertiary = Color.White,
    background = LightSemanticColors.surfaceCanvas,
    onBackground = LightSemanticColors.ink,
    surface = LightSemanticColors.surfaceCanvas,
    onSurface = LightSemanticColors.ink,
    surfaceVariant = LightSemanticColors.surfaceLow,
    onSurfaceVariant = LightSemanticColors.inkSecondary,
    surfaceContainerLowest = LightSemanticColors.surfaceCard,
    surfaceContainerLow = LightSemanticColors.surfaceCard,
    surfaceContainer = LightSemanticColors.surfaceLow,
    surfaceContainerHigh = LightSemanticColors.surfaceContainer,
    surfaceContainerHighest = Color(0xFFDDE2DD),
    outline = LightSemanticColors.border,
    outlineVariant = LightSemanticColors.borderSubtle,
    error = LightSemanticColors.stReject,
    onError = Color.White,
    errorContainer = LightSemanticColors.stRejectBg,
    onErrorContainer = LightSemanticColors.stReject
)

val DarkTaakeedScheme = darkColorScheme(
    primary = DarkSemanticColors.primary,
    onPrimary = DarkSemanticColors.onPrimary,
    primaryContainer = DarkSemanticColors.primarySoft,
    onPrimaryContainer = DarkSemanticColors.onPrimarySoft,
    secondary = Color(0xFF63C9AA),
    onSecondary = Color(0xFF06281E),
    secondaryContainer = DarkSemanticColors.primarySoft,
    onSecondaryContainer = DarkSemanticColors.onPrimarySoft,
    tertiary = Color(0xFF56B8EE),
    onTertiary = Color(0xFF082436),
    background = DarkSemanticColors.surfaceCanvas,
    onBackground = DarkSemanticColors.ink,
    surface = DarkSemanticColors.surfaceCanvas,
    onSurface = DarkSemanticColors.ink,
    surfaceVariant = DarkSemanticColors.surfaceLow,
    onSurfaceVariant = DarkSemanticColors.inkSecondary,
    surfaceContainerLowest = DarkSemanticColors.surfaceCard,
    surfaceContainerLow = DarkSemanticColors.surfaceCard,
    surfaceContainer = DarkSemanticColors.surfaceLow,
    surfaceContainerHigh = DarkSemanticColors.surfaceContainer,
    surfaceContainerHighest = Color(0xFF2B3835),
    outline = DarkSemanticColors.border,
    outlineVariant = DarkSemanticColors.borderSubtle,
    error = DarkSemanticColors.stReject,
    onError = Color(0xFF321819),
    errorContainer = DarkSemanticColors.stRejectBg,
    onErrorContainer = DarkSemanticColors.stReject
)

@Composable
fun TaakeedTheme(darkTheme: Boolean = false, content: @Composable () -> Unit) {
    val semantic = if (darkTheme) DarkSemanticColors else LightSemanticColors
    CompositionLocalProvider(LocalTaakeedColors provides semantic) {
        MaterialTheme(
            colorScheme = if (darkTheme) DarkTaakeedScheme else LightTaakeedScheme,
            content = content
        )
    }
}
