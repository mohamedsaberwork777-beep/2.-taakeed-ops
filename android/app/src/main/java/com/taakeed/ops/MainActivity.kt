package com.taakeed.ops

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import com.taakeed.ops.ui.theme.TaakeedTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
                TaakeedTheme {
                    var selectedTab by remember { mutableIntStateOf(0) }
                    val tabs = listOf("التقارير", "الأوردرات", "المساحات", "الإعدادات")
                    Scaffold(
                        topBar = {
                            TopAppBar(
                                title = { Text("تأكيد أوبس (${BuildConfig.ENV_NAME})") }
                            )
                        },
                        bottomBar = {
                            NavigationBar {
                                tabs.forEachIndexed { idx, label ->
                                    NavigationBarItem(
                                        selected = selectedTab == idx,
                                        onClick = { selectedTab = idx },
                                        icon = { Text("${idx + 1}") },
                                        label = { Text(label) }
                                    )
                                }
                            }
                        }
                    ) { padding ->
                        Column(
                            modifier = Modifier
                                .fillMaxSize()
                                .padding(padding)
                                .padding(16.dp)
                        ) {
                            Text(
                                text = "الشاشة النشطة: ${tabs[selectedTab]}",
                                style = MaterialTheme.typography.titleLarge
                            )
                            Spacer(modifier = Modifier.height(8.dp))
                            Text(
                                text = "الخادم المرتبط: ${BuildConfig.API_BASE_URL}",
                                style = MaterialTheme.typography.bodyMedium
                            )
                        }
                    }
                }
            }
        }
    }
}
