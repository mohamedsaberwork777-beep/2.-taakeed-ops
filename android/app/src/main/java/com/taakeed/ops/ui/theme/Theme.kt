package com.taakeed.ops.ui.theme
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
val LightTaakeedScheme = lightColorScheme(primary = Color(0xFF0F6B54), onPrimary = Color.White, primaryContainer = Color(0xFFE0F2EC), onPrimaryContainer = Color(0xFF0A4637), background = Color(0xFFF5F6F4), surface = Color.White, onSurface = Color(0xFF141C1A), error = Color(0xFFC02B2B))
val DarkTaakeedScheme = darkColorScheme(primary = Color(0xFF2EB890), onPrimary = Color(0xFF06281E), primaryContainer = Color(0xFF13392E), onPrimaryContainer = Color(0xFFA9EBD6), background = Color(0xFF0E1312), surface = Color(0xFF161D1B), onSurface = Color(0xFFE8EEEC), error = Color(0xFFF27272))
@Composable fun TaakeedTheme(darkTheme: Boolean = false, content: @Composable () -> Unit) { MaterialTheme(colorScheme = if (darkTheme) DarkTaakeedScheme else LightTaakeedScheme, content = content) }
