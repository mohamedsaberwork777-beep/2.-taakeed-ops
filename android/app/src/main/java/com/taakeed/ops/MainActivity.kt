package com.taakeed.ops

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.credentials.CredentialManager
import androidx.credentials.GetCredentialRequest
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseUser
import com.google.firebase.auth.GoogleAuthProvider
import com.taakeed.ops.ai.PendingAiWriteAction
import com.taakeed.ops.ai.TaakeedAiService
import com.taakeed.ops.cloud.*
import com.taakeed.ops.ui.components.*
import com.taakeed.ops.ui.theme.LocalTaakeedColors
import com.taakeed.ops.ui.theme.TaakeedTheme
import com.taakeed.ops.whatsapp.WhatsAppIntentRouter
import com.taakeed.ops.whatsapp.WhatsAppTarget
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

class MainActivity : ComponentActivity() {
    private val repo by lazy { FirebaseCloudRepository() }
    private val aiService by lazy { TaakeedAiService(repo) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val sysDark = isSystemInDarkTheme()
            var darkTheme by remember { mutableStateOf(sysDark) }
            CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
                TaakeedTheme(darkTheme = darkTheme) {
                    TaakeedCloudAppRoot(
                        repo = repo,
                        aiService = aiService,
                        darkTheme = darkTheme,
                        onToggleTheme = { darkTheme = !darkTheme }
                    )
                }
            }
        }
    }
}

private data class NavTabSpec(val label: String, val icon: ImageVector)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaakeedCloudAppRoot(
    repo: FirebaseCloudRepository,
    aiService: TaakeedAiService,
    darkTheme: Boolean,
    onToggleTheme: () -> Unit
) {
    val c = LocalTaakeedColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snackbarHostState = remember { SnackbarHostState() }

    var currentUser by remember { mutableStateOf<FirebaseUser?>(repo.auth.currentUser) }
    var authError by remember { mutableStateOf<String?>(null) }
    var isSigningIn by remember { mutableStateOf(false) }

    DisposableEffect(Unit) {
        val listener = FirebaseAuth.AuthStateListener { fa -> currentUser = fa.currentUser }
        repo.auth.addAuthStateListener(listener)
        onDispose { repo.auth.removeAuthStateListener(listener) }
    }

    if (currentUser == null) {
        Surface(modifier = Modifier.fillMaxSize(), color = c.surfaceCanvas) {
            Box(modifier = Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
                SurfaceBox {
                    Column(
                        modifier = Modifier.padding(24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Box(
                            modifier = Modifier.size(56.dp).clip(RoundedCornerShape(16.dp)).background(c.primarySoft),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(Icons.Outlined.FactCheck, contentDescription = null, tint = c.onPrimarySoft, modifier = Modifier.size(30.dp))
                        }
                        Spacer(Modifier.height(14.dp))
                        Text("تأكيد أوبس", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = c.ink)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            "منصة إدارة الأوردرات وتقارير التأكيد اللحظية + Taakeed AI",
                            fontSize = 13.sp,
                            color = c.inkSecondary
                        )
                        Spacer(Modifier.height(22.dp))
                        Button(
                            enabled = !isSigningIn,
                            modifier = Modifier.fillMaxWidth().height(48.dp),
                            shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                            onClick = {
                                scope.launch {
                                    isSigningIn = true; authError = null
                                    try {
                                        val webClientId = BuildConfig.GOOGLE_WEB_CLIENT_ID
                                        if (webClientId.isBlank()) throw IllegalStateException("GOOGLE_WEB_CLIENT_ID غير مضبوط في إعدادات البناء.")
                                        val cm = CredentialManager.create(context)
                                        val googleIdOption = GetGoogleIdOption.Builder()
                                            .setFilterByAuthorizedAccounts(false)
                                            .setServerClientId(webClientId)
                                            .build()
                                        val req = GetCredentialRequest.Builder().addCredentialOption(googleIdOption).build()
                                        val result = cm.getCredential(context, req)
                                        val googleCred = GoogleIdTokenCredential.createFrom(result.credential.data)
                                        val authRes = repo.auth.signInWithCredential(GoogleAuthProvider.getCredential(googleCred.idToken, null)).await()
                                        authRes.user?.let { repo.ensureUserProfile(it) }
                                    } catch (e: Exception) {
                                        authError = e.localizedMessage ?: "تعذر تسجيل الدخول عبر Google"
                                    } finally {
                                        isSigningIn = false
                                    }
                                }
                            }
                        ) {
                            Text(if (isSigningIn) "جاري تسجيل الدخول..." else "تسجيل الدخول بحساب Gmail", fontWeight = FontWeight.Bold)
                        }
                        if (authError != null) {
                            Spacer(Modifier.height(10.dp))
                            Text(authError!!, color = c.stReject, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
        return
    }

    val user = currentUser!!
    val workspaces by repo.observeWorkspaces(user.uid).collectAsState(initial = emptyList())
    var activeWsId by remember { mutableStateOf("") }
    LaunchedEffect(workspaces) {
        if (activeWsId.isBlank() && workspaces.isNotEmpty()) activeWsId = workspaces.first().id
    }

    val activeWs = workspaces.firstOrNull { it.id == activeWsId }
    val myMember by remember(activeWsId, user.uid) {
        if (activeWsId.isBlank()) flowOf(null) else repo.observeMyMember(activeWsId, user.uid)
    }.collectAsState(initial = null)
    val orders by remember(activeWsId) {
        if (activeWsId.isBlank()) flowOf(emptyList()) else repo.observeOrders(activeWsId)
    }.collectAsState(initial = emptyList())
    val activities by remember(activeWsId) {
        if (activeWsId.isBlank()) flowOf(emptyList()) else repo.observeActivities(activeWsId)
    }.collectAsState(initial = emptyList())
    val tasks by remember(activeWsId) {
        if (activeWsId.isBlank()) flowOf(emptyList()) else repo.observeTasks(activeWsId)
    }.collectAsState(initial = emptyList())
    val aiConversations by remember(activeWsId, user.uid) {
        if (activeWsId.isBlank()) flowOf(emptyList()) else repo.observeAiConversations(activeWsId, user.uid)
    }.collectAsState(initial = emptyList())

    var activeConvId by remember { mutableStateOf("") }
    LaunchedEffect(aiConversations) {
        if (activeConvId.isBlank() && aiConversations.isNotEmpty()) activeConvId = aiConversations.first().id
    }
    val aiMessages by remember(activeWsId, activeConvId) {
        if (activeWsId.isBlank() || activeConvId.isBlank()) flowOf(emptyList()) else repo.observeAiMessages(activeWsId, activeConvId)
    }.collectAsState(initial = emptyList())

    var selectedTab by remember { mutableIntStateOf(0) }
    var reportPeriod by remember { mutableStateOf("day") } // day | week | all
    var ordersFilter by remember { mutableStateOf("pending") }
    var ordersSearch by remember { mutableStateOf("") }
    var selectedOrderForSheet by remember { mutableStateOf<CloudOrder?>(null) }
    var waTarget by remember { mutableStateOf(WhatsAppTarget.BUSINESS_CLONE_CHOOSER) }

    var pendingAiAction by remember { mutableStateOf<PendingAiWriteAction?>(null) }
    var aiLoading by remember { mutableStateOf(false) }
    var showNewOrderDialog by remember { mutableStateOf(false) }
    var showNewWsDialog by remember { mutableStateOf(false) }
    var showClaimInviteDialog by remember { mutableStateOf(false) }

    val pendingCount = orders.count { it.statusCode.isBlank() || it.statusCode == "new" }
    val pendingLocal = orders.count { it.hasPendingWrites }

    val navTabs = listOf(
        NavTabSpec("التقارير", Icons.Outlined.BarChart),
        NavTabSpec("الأوردرات", Icons.Outlined.AssignmentTurnedIn),
        NavTabSpec("Taakeed AI", Icons.Outlined.AutoAwesome),
        NavTabSpec("المساحات", Icons.Outlined.FolderOpen),
        NavTabSpec("الإعدادات", Icons.Outlined.Settings)
    )

    val topTitle = when (selectedTab) {
        0 -> "تقرير التأكيدات"
        1 -> "الأوردرات"
        2 -> "Taakeed AI"
        3 -> "مساحات العمل"
        else -> "الإعدادات"
    }
    val todayLabel = remember {
        try { LocalDate.now().format(DateTimeFormatter.ofPattern("EEEE d MMMM", Locale("ar"))) }
        catch (_: Exception) { LocalDate.now().toString() }
    }
    val topSub = when (selectedTab) {
        0 -> activeWs?.name?.let { "$it • $todayLabel" } ?: todayLabel
        1 -> activeWs?.name ?: "اختر مساحة عمل"
        2 -> "مساعد الأعمال الذكي (${BuildConfig.GEMINI_MODEL})"
        3 -> "${workspaces.size} مساحات عمل سحابية"
        else -> "الواتساب، المظهر، والمزامنة"
    }

    fun openWhatsAppFor(order: CloudOrder) {
        val clean = order.phoneNormalized.filter { it.isDigit() }
        val e164 = if (clean.startsWith("0")) "20${clean.drop(1)}" else clean
        val msg = "أهلاً ${order.customerName}\nنؤكد مع حضرتك الطلب: ${order.offerName} (${order.orderValue.toInt()} ج.م)\nالعنوان: ${order.governorate} - ${order.address}"
        WhatsAppIntentRouter.openChat(context, e164, msg, waTarget)
    }

    fun callPhone(phone: String) {
        val clean = phone.trim()
        if (clean.isNotBlank()) {
            context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$clean")))
        }
    }

    Scaffold(
        containerColor = c.surfaceCanvas,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            Surface(color = c.surfaceCanvas, shadowElevation = 0.dp) {
                Column {
                    TopAppBar(
                        colors = TopAppBarDefaults.topAppBarColors(
                            containerColor = c.surfaceCanvas,
                            titleContentColor = c.ink,
                            actionIconContentColor = c.inkSecondary
                        ),
                        title = {
                            Column {
                                Text(topTitle, fontSize = 18.sp, fontWeight = FontWeight.Bold, color = c.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(topSub, fontSize = 11.5.sp, color = c.inkSecondary, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        },
                        actions = {
                            if (selectedTab == 1 && activeWsId.isNotBlank()) {
                                IconButton(onClick = { showNewOrderDialog = true }) {
                                    Icon(Icons.Outlined.Add, contentDescription = "إضافة أوردر", tint = c.primary)
                                }
                            } else if (selectedTab == 2 && activeWsId.isNotBlank()) {
                                IconButton(onClick = {
                                    scope.launch {
                                        activeConvId = repo.createAiConversation(activeWsId, "محادثة جديدة")
                                        pendingAiAction = null
                                    }
                                }) {
                                    Icon(Icons.Outlined.AddComment, contentDescription = "محادثة جديدة", tint = c.primary)
                                }
                            }
                            // Cloud Sync Status Indicator
                            IconButton(onClick = { selectedTab = 3 }) {
                                Box {
                                    Icon(Icons.Outlined.CloudQueue, contentDescription = "حالة المزامنة")
                                    Box(
                                        modifier = Modifier
                                            .size(8.dp)
                                            .align(Alignment.TopEnd)
                                            .clip(CircleShape)
                                            .background(if (pendingLocal > 0) c.stDelay else c.stOk)
                                            .border(1.5.dp, c.surfaceCanvas, CircleShape)
                                    )
                                }
                            }
                            // Light / Dark Mode Toggle (Matches Prototype Top Bar)
                            IconButton(onClick = onToggleTheme) {
                                Icon(
                                    if (darkTheme) Icons.Outlined.LightMode else Icons.Outlined.DarkMode,
                                    contentDescription = "تبديل المظهر"
                                )
                            }
                        }
                    )
                    HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                }
            }
        },
        bottomBar = {
            Surface(color = c.surfaceCard, shadowElevation = 0.dp) {
                Column {
                    HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                    NavigationBar(
                        containerColor = c.surfaceCard,
                        tonalElevation = 0.dp
                    ) {
                        navTabs.forEachIndexed { idx, spec ->
                            val selected = selectedTab == idx
                            NavigationBarItem(
                                selected = selected,
                                onClick = { selectedTab = idx },
                                colors = NavigationBarItemDefaults.colors(
                                    selectedIconColor = c.onPrimarySoft,
                                    selectedTextColor = c.ink,
                                    indicatorColor = c.primarySoft,
                                    unselectedIconColor = c.inkSecondary,
                                    unselectedTextColor = c.inkSecondary
                                ),
                                icon = {
                                    if (idx == 1 && pendingCount > 0) {
                                        BadgedBox(
                                            badge = {
                                                Badge(containerColor = c.stNoAns, contentColor = Color.White) {
                                                    Text(if (pendingCount > 99) "99+" else "$pendingCount", fontSize = 10.sp)
                                                }
                                            }
                                        ) {
                                            Icon(spec.icon, contentDescription = spec.label, modifier = Modifier.size(22.dp))
                                        }
                                    } else {
                                        Icon(spec.icon, contentDescription = spec.label, modifier = Modifier.size(22.dp))
                                    }
                                },
                                label = {
                                    Text(
                                        spec.label,
                                        fontSize = 11.sp,
                                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                        maxLines = 1
                                    )
                                }
                            )
                        }
                    }
                }
            }
        }
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
            when (selectedTab) {
                0 -> PrototypeReportsScreen(
                    hasWorkspace = activeWsId.isNotBlank(),
                    orders = orders,
                    period = reportPeriod,
                    onPeriodChange = { reportPeriod = it },
                    onJumpToOrders = { filterVal -> ordersFilter = filterVal; selectedTab = 1 },
                    onCreateWorkspace = { showNewWsDialog = true },
                    onClaimInvite = { showClaimInviteDialog = true },
                    onAddOrder = { showNewOrderDialog = true },
                    onOpenAi = { selectedTab = 2 },
                    onOpenOrder = { ord -> selectedOrderForSheet = ord },
                    onShareReport = { reportText ->
                        val sendIntent = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_TEXT, reportText)
                        }
                        context.startActivity(Intent.createChooser(sendIntent, "مشاركة تقرير التأكيدات"))
                    }
                )
                1 -> PrototypeOrdersScreen(
                    hasWorkspace = activeWsId.isNotBlank(),
                    orders = orders,
                    selectedFilter = ordersFilter,
                    searchQuery = ordersSearch,
                    onFilterChange = { ordersFilter = it },
                    onSearchChange = { ordersSearch = it },
                    onCreateWorkspace = { showNewWsDialog = true },
                    onAddOrder = { showNewOrderDialog = true },
                    onOpenOrder = { selectedOrderForSheet = it },
                    onCall = { callPhone(it) },
                    onWhatsApp = { openWhatsAppFor(it) }
                )
                2 -> PrototypeAiScreen(
                    hasWorkspace = activeWsId.isNotBlank(),
                    messages = aiMessages,
                    isLoading = aiLoading,
                    pendingAction = pendingAiAction,
                    onCreateWorkspace = { showNewWsDialog = true },
                    onSend = { prompt ->
                        if (activeWsId.isBlank()) return@PrototypeAiScreen
                        scope.launch {
                            aiLoading = true
                            try {
                                val cid = activeConvId.ifBlank {
                                    repo.createAiConversation(activeWsId, prompt.take(45)).also { activeConvId = it }
                                }
                                repo.appendAiMessage(activeWsId, cid, "user", prompt, titleIfFirst = if (aiMessages.isEmpty()) prompt.take(45) else null)
                                val reply = aiService.askTaakeedAi(
                                    workspaceId = activeWsId,
                                    workspaceName = activeWs?.name ?: "مساحة العمل",
                                    member = myMember,
                                    orders = orders,
                                    activities = activities,
                                    tasks = tasks,
                                    userPrompt = prompt
                                )
                                pendingAiAction = reply.pendingAction
                                repo.appendAiMessage(activeWsId, cid, "assistant", reply.text, reply.references)
                            } catch (e: Exception) {
                                snackbarHostState.showSnackbar(e.localizedMessage ?: "تعذر الاتصال بـ Taakeed AI")
                            } finally {
                                aiLoading = false
                            }
                        }
                    },
                    onConfirmAction = { act ->
                        scope.launch {
                            pendingAiAction = null
                            try {
                                val msg = aiService.executeConfirmedAction(activeWsId, act, orders)
                                if (activeConvId.isNotBlank()) repo.appendAiMessage(activeWsId, activeConvId, "assistant", msg)
                                snackbarHostState.showSnackbar(msg)
                            } catch (e: Exception) {
                                val err = "تعذر التنفيذ: ${e.localizedMessage}"
                                if (activeConvId.isNotBlank()) repo.appendAiMessage(activeWsId, activeConvId, "assistant", err)
                                snackbarHostState.showSnackbar(err)
                            }
                        }
                    },
                    onCancelAction = {
                        pendingAiAction = null
                        scope.launch {
                            if (activeConvId.isNotBlank()) repo.appendAiMessage(activeWsId, activeConvId, "assistant", "تم إلغاء العملية ولم يتم تعديل أي بيانات.")
                        }
                    }
                )
                3 -> PrototypeWorkspacesScreen(
                    workspaces = workspaces,
                    activeId = activeWsId,
                    onSelect = { activeWsId = it; activeConvId = ""; selectedTab = 0 },
                    onCreateWorkspace = { showNewWsDialog = true },
                    onClaimInvite = { showClaimInviteDialog = true }
                )
                4 -> PrototypeSettingsScreen(
                    user = user,
                    roleCode = myMember?.roleCode ?: "owner",
                    darkTheme = darkTheme,
                    waTarget = waTarget,
                    onSelectTheme = { wantDark -> if (wantDark != darkTheme) onToggleTheme() },
                    onSelectWaTarget = { waTarget = it },
                    onSignOut = { repo.auth.signOut() },
                    activeWsId = activeWsId,
                    orders = orders,
                    repo = repo,
                    onNotify = { msg -> scope.launch { snackbarHostState.showSnackbar(msg) } }
                )
            }
        }
    }

    // ==================== ORDER CONFIRMATION MODAL BOTTOM SHEET ====================
    val sheetOrder = selectedOrderForSheet
    if (sheetOrder != null && activeWsId.isNotBlank()) {
        OrderConfirmationBottomSheet(
            order = sheetOrder,
            onDismiss = { selectedOrderForSheet = null },
            onCall = { callPhone(sheetOrder.phoneNormalized.ifBlank { sheetOrder.phoneRaw }) },
            onWhatsApp = { openWhatsAppFor(sheetOrder) },
            onSetStatus = { newStatus, noteText ->
                scope.launch {
                    try {
                        val queuedOffline = repo.updateOrderStatusTransactional(activeWsId, sheetOrder, newStatus, noteText)
                        selectedOrderForSheet = null
                        if (newStatus == "no_answer") openWhatsAppFor(sheetOrder)
                        snackbarHostState.showSnackbar(
                            if (queuedOffline) "تم الحفظ محليًا — ستتم المزامنة تلقائيًا فور عودة الإنترنت"
                            else "تم تحديث حالة الأوردر لحظيًا"
                        )
                    } catch (e: Exception) {
                        snackbarHostState.showSnackbar(e.localizedMessage ?: "تعذر التحديث")
                    }
                }
            }
        )
    }

    // ==================== DIALOGS: NEW ORDER, NEW WORKSPACE, CLAIM INVITE ====================
    if (showNewOrderDialog && activeWsId.isNotBlank()) {
        var cName by remember { mutableStateOf("") }
        var cPhone by remember { mutableStateOf("") }
        var cGov by remember { mutableStateOf("") }
        var cAddr by remember { mutableStateOf("") }
        var cVal by remember { mutableStateOf("999") }
        AlertDialog(
            containerColor = c.surfaceCard,
            onDismissRequest = { showNewOrderDialog = false },
            title = { Text("إضافة أوردر جديد", fontWeight = FontWeight.Bold, color = c.ink) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = cName, onValueChange = { cName = it }, label = { Text("اسم العميل") }, singleLine = true)
                    OutlinedTextField(value = cPhone, onValueChange = { cPhone = it }, label = { Text("رقم الهاتف (01xxxxxxxxx)") }, singleLine = true)
                    OutlinedTextField(value = cGov, onValueChange = { cGov = it }, label = { Text("المحافظة") }, singleLine = true)
                    OutlinedTextField(value = cAddr, onValueChange = { cAddr = it }, label = { Text("العنوان التفصيلي") })
                    OutlinedTextField(value = cVal, onValueChange = { cVal = it }, label = { Text("التكلفة (ج.م)") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    onClick = {
                        scope.launch {
                            try {
                                val res = repo.createOrderAtomic(activeWsId, cName, cPhone, cGov, cAddr, "بوكس أيام الخمس قطع 100 مل", 1, cVal.toDoubleOrNull() ?: 999.0, LocalDate.now().toString())
                                showNewOrderDialog = false
                                snackbarHostState.showSnackbar(if (res.isDuplicate) "تم كشف أوردر مكرر وقُفل تلقائيًا" else "تمت إضافة الأوردر ومزامنته لحظيًا")
                            } catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                        }
                    }
                ) { Text("حفظ الأوردر") }
            },
            dismissButton = { TextButton(onClick = { showNewOrderDialog = false }) { Text("إلغاء", color = c.inkSecondary) } }
        )
    }

    if (showNewWsDialog) {
        var wsName by remember { mutableStateOf("") }
        var wsDesc by remember { mutableStateOf("") }
        AlertDialog(
            containerColor = c.surfaceCard,
            onDismissRequest = { showNewWsDialog = false },
            title = { Text("إنشاء مساحة عمل جديدة", fontWeight = FontWeight.Bold, color = c.ink) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = wsName, onValueChange = { wsName = it }, label = { Text("اسم المساحة (مثال: أوردرات القاهرة)") }, singleLine = true)
                    OutlinedTextField(value = wsDesc, onValueChange = { wsDesc = it }, label = { Text("وصف مختصر (اختياري)") })
                }
            },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    onClick = {
                        scope.launch {
                            try {
                                activeWsId = repo.createWorkspace(wsName, wsDesc)
                                showNewWsDialog = false
                                snackbarHostState.showSnackbar("تم إنشاء مساحة العمل ومزامنتها")
                            } catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                        }
                    }
                ) { Text("إنشاء") }
            },
            dismissButton = { TextButton(onClick = { showNewWsDialog = false }) { Text("إلغاء", color = c.inkSecondary) } }
        )
    }

    if (showClaimInviteDialog) {
        var invWsId by remember { mutableStateOf("") }
        AlertDialog(
            containerColor = c.surfaceCard,
            onDismissRequest = { showClaimInviteDialog = false },
            title = { Text("قبول دعوة مساحة عمل", fontWeight = FontWeight.Bold, color = c.ink) },
            text = { OutlinedTextField(value = invWsId, onValueChange = { invWsId = it }, label = { Text("معرّف المساحة (Workspace ID)") }, singleLine = true) },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    onClick = {
                        scope.launch {
                            try {
                                repo.claimWorkspaceInvite(invWsId.trim())
                                activeWsId = invWsId.trim()
                                showClaimInviteDialog = false
                                snackbarHostState.showSnackbar("تم الانضمام للمساحة بنجاح")
                            } catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                        }
                    }
                ) { Text("انضمام") }
            },
            dismissButton = { TextButton(onClick = { showClaimInviteDialog = false }) { Text("إلغاء", color = c.inkSecondary) } }
        )
    }
}

// =============================================================================
// SCREEN 1: PROTOTYPE-EXACT REPORTS SCREEN (Zero Purple, 8-Metric Matrix, Dist Bar)
// =============================================================================
@Composable
private fun PrototypeReportsScreen(
    hasWorkspace: Boolean,
    orders: List<CloudOrder>,
    period: String,
    onPeriodChange: (String) -> Unit,
    onJumpToOrders: (String) -> Unit,
    onCreateWorkspace: () -> Unit,
    onClaimInvite: () -> Unit,
    onAddOrder: () -> Unit,
    onOpenAi: () -> Unit,
    onOpenOrder: (CloudOrder) -> Unit,
    onShareReport: (String) -> Unit
) {
    val c = LocalTaakeedColors.current
    val todayStr = remember { LocalDate.now().toString() }
    val weekCutoff = remember { LocalDate.now().minusDays(6).toString() }

    val scoped = remember(orders, period) {
        when (period) {
            "day" -> orders.filter { it.orderDate == todayStr }.ifEmpty { orders }
            "week" -> orders.filter { it.orderDate >= weekCutoff }
            else -> orders
        }
    }

    val total = scoped.size
    val confirmed = scoped.count { it.statusCode == "confirmed" || it.statusCode == "delivered" }
    val noAns = scoped.count { it.statusCode == "no_answer" }
    val rejected = scoped.count { it.statusCode == "rejected" || it.statusCode == "cancelled" || it.statusCode == "invalid_phone" }
    val delayed = scoped.count { it.statusCode == "delayed" }
    val hold = scoped.count { it.statusCode == "hold" || it.statusCode == "needs_review" }
    val dup = scoped.count { it.statusCode == "duplicate" }
    val pending = scoped.count { it.statusCode.isBlank() || it.statusCode == "new" || it.statusCode == "calling" }
    val issuesCnt = scoped.count { it.hasDataIssues && !it.isDuplicateLocked }
    val netBase = (total - dup - delayed).coerceAtLeast(0)
    val rate = if (netBase > 0) (confirmed * 100) / netBase else 0
    val revenue = scoped.filter { it.statusCode == "confirmed" || it.statusCode == "delivered" }.sumOf { it.orderValue }.toInt()
    val done = (total - pending).coerceAtLeast(0)
    val progressFrac = if (total > 0) done.toFloat() / total.toFloat() else 0f

    var expandConfirmed by remember { mutableStateOf(false) }
    var expandErrors by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 14.dp, vertical = 10.dp)
    ) {
        // First-time onboarding card when user has no workspace yet
        if (!hasWorkspace) {
            SurfaceBox(modifier = Modifier.padding(bottom = 12.dp)) {
                Column(modifier = Modifier.padding(18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(
                        modifier = Modifier.size(46.dp).clip(CircleShape).background(c.primarySoft),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(Icons.Outlined.FolderOpen, contentDescription = null, tint = c.onPrimarySoft)
                    }
                    Spacer(Modifier.height(10.dp))
                    Text("أنشئ مساحة العمل الأولى للبدء", fontSize = 15.sp, fontWeight = FontWeight.Bold, color = c.ink)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "حسابك متصل بالسحابة بنجاح. أنشئ مساحة عمل جديدة أو اقبل دعوة فريقك لعرض الأوردرات والتقارير لحظيًا.",
                        fontSize = 12.5.sp,
                        color = c.inkSecondary
                    )
                    Spacer(Modifier.height(14.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                        Button(
                            modifier = Modifier.weight(1f).height(44.dp),
                            shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                            onClick = onCreateWorkspace
                        ) { Text("مساحة جديدة", fontWeight = FontWeight.Bold) }
                        OutlinedButton(
                            modifier = Modifier.weight(1f).height(44.dp),
                            shape = RoundedCornerShape(12.dp),
                            border = BorderStroke(1.dp, c.border),
                            onClick = onClaimInvite
                        ) { Text("قبول دعوة", color = c.ink) }
                    }
                }
            }
        } else {
            // Shift Progress Strip (Matches Prototype `.shift-strip`)
            Surface(
                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                shape = RoundedCornerShape(12.dp),
                color = c.surfaceCard,
                border = BorderStroke(1.dp, c.border)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Min),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Box(modifier = Modifier.width(3.dp).fillMaxHeight().background(c.primary))
                    Row(
                        modifier = Modifier.weight(1f).padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = when {
                                    total == 0 -> "لا توجد أوردرات في هذه المساحة بعد"
                                    pending > 0 -> "متبقي $pending أوردر جديد للتأكيد"
                                    else -> "اكتمل تأكيد أوردرات النطاق"
                                },
                                fontSize = 13.5.sp,
                                fontWeight = FontWeight.Bold,
                                color = c.ink
                            )
                            Text(
                                text = "إنجاز العمل: $done من $total (${(progressFrac * 100).toInt()}%)",
                                fontSize = 11.5.sp,
                                color = c.inkSecondary
                            )
                            Spacer(Modifier.height(6.dp))
                            LinearProgressIndicator(
                                progress = { progressFrac },
                                modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(999.dp)),
                                color = c.primary,
                                trackColor = c.surfaceContainer
                            )
                        }
                        Button(
                            onClick = { if (total == 0) onAddOrder() else onJumpToOrders("pending") },
                            shape = RoundedCornerShape(8.dp),
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary)
                        ) {
                            Text(if (total == 0) "+ أوردر" else "متابعة التأكيد", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }
        }

        // Segmented Period Control
        PrototypeSegmentedControl(
            options = listOf("day" to "اليوم", "week" to "الأسبوع", "all" to "الكل"),
            selectedKey = period,
            onSelect = onPeriodChange,
            modifier = Modifier.padding(bottom = 12.dp)
        )

        // Hero KPI + Stacked Distribution Bar + Unified 8-Cell Metric Matrix (Single Cohesive Surface)
        SurfaceBox(modifier = Modifier.padding(bottom = 12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(14.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Bottom
            ) {
                Column {
                    Text("نسبة التأكيد الصافية", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = c.inkSecondary)
                    Spacer(Modifier.height(2.dp))
                    Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("$rate%", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = c.ink, lineHeight = 32.sp)
                        Text("$confirmed من $netBase", fontSize = 12.sp, color = c.inkSecondary, modifier = Modifier.padding(bottom = 4.dp))
                    }
                }
                Column(horizontalAlignment = Alignment.End) {
                    Text("$revenue ج.م", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = c.stOk)
                    Text("قيمة المؤكد", fontSize = 11.5.sp, color = c.inkSecondary)
                }
            }

            HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)

            // Stacked Status Distribution Bar
            val denom = total.coerceAtLeast(1).toFloat()
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 14.dp, vertical = 11.dp)
                    .height(8.dp)
                    .clip(RoundedCornerShape(999.dp))
                    .background(c.surfaceContainer),
                horizontalArrangement = Arrangement.spacedBy(2.dp)
            ) {
                if (confirmed > 0) Box(Modifier.fillMaxHeight().weight(confirmed / denom).background(c.stOk))
                if (noAns > 0) Box(Modifier.fillMaxHeight().weight(noAns / denom).background(c.stNoAns))
                if (hold > 0) Box(Modifier.fillMaxHeight().weight(hold / denom).background(c.stHold))
                if (delayed > 0) Box(Modifier.fillMaxHeight().weight(delayed / denom).background(c.stDelay))
                if (rejected > 0) Box(Modifier.fillMaxHeight().weight(rejected / denom).background(c.stReject))
                val rest = pending + dup
                if (rest > 0) Box(Modifier.fillMaxHeight().weight(rest / denom).background(c.border))
            }

            HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)

            // Row 1 of Unified 4x2 Metric Matrix
            Row(modifier = Modifier.fillMaxWidth().background(c.borderSubtle), horizontalArrangement = Arrangement.spacedBy(1.dp)) {
                MetricCellButton("$total", "الإجمالي", c.ink, { onJumpToOrders("all") }, Modifier.weight(1f))
                MetricCellButton("$confirmed", "المؤكد", c.stOk, { onJumpToOrders("confirmed") }, Modifier.weight(1f))
                MetricCellButton("$noAns", "لم يرد", c.stNoAns, { onJumpToOrders("no_answer") }, Modifier.weight(1f))
                MetricCellButton("$rejected", "المرفوض", c.stReject, { onJumpToOrders("rejected") }, Modifier.weight(1f))
            }
            HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
            // Row 2 of Unified 4x2 Metric Matrix
            Row(modifier = Modifier.fillMaxWidth().background(c.borderSubtle), horizontalArrangement = Arrangement.spacedBy(1.dp)) {
                MetricCellButton("$delayed", "المؤجل", c.stDelay, { onJumpToOrders("delayed") }, Modifier.weight(1f))
                MetricCellButton("$hold", "معلق", c.stHold, { onJumpToOrders("hold") }, Modifier.weight(1f))
                MetricCellButton("$pending", "جديد", c.ink, { onJumpToOrders("pending") }, Modifier.weight(1f))
                MetricCellButton("$issuesCnt", "أخطاء بيانات", if (issuesCnt > 0) c.stReject else c.ink, { onJumpToOrders("check") }, Modifier.weight(1f))
            }
        }

        // Primary Report Action Buttons (Share Report + Taakeed AI Analysis)
        Row(modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                modifier = Modifier.weight(1f).height(44.dp),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                onClick = {
                    val text = buildString {
                        appendLine("تقرير التأكيدات — $todayStr")
                        appendLine("──────────────────")
                        appendLine("إجمالي الأوردرات: $total")
                        appendLine("المؤكد: $confirmed ($rate% من صافي $netBase)")
                        appendLine("قيمة المؤكد: $revenue ج.م")
                        appendLine("لم يرد: $noAns | مرفوض: $rejected | مؤجل: $delayed | معلق: $hold | جديد: $pending")
                    }
                    onShareReport(text)
                }
            ) {
                Icon(Icons.Outlined.Share, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("مشاركة التقرير", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            }
            OutlinedButton(
                modifier = Modifier.weight(1f).height(44.dp),
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, c.border),
                colors = ButtonDefaults.outlinedButtonColors(containerColor = c.surfaceCard, contentColor = c.ink),
                onClick = onOpenAi
            ) {
                Icon(Icons.Outlined.AutoAwesome, contentDescription = null, tint = c.primary, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("تحليل Taakeed AI", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            }
        }

        // Sales Rep Performance Section
        val byAgent = remember(scoped) {
            scoped.groupBy { it.assignedName.ifBlank { "غير معيّن" } }.map { (name, list) ->
                val ok = list.count { it.statusCode == "confirmed" || it.statusCode == "delivered" }
                val na = list.count { it.statusCode == "no_answer" }
                val rej = list.count { it.statusCode == "rejected" || it.statusCode == "cancelled" }
                val net = list.count { it.statusCode != "duplicate" && it.statusCode != "delayed" }
                val pct = if (net > 0) (ok * 100) / net else 0
                Triple(name, list.size, Triple(ok, pct, "$na لم يرد • $rej مرفوض"))
            }.sortedByDescending { it.third.second }
        }
        if (byAgent.isNotEmpty()) {
            SectionTitleRow("أداء الموظفين", "${byAgent.size} موظفين")
            SurfaceBox(modifier = Modifier.padding(bottom = 12.dp)) {
                byAgent.forEachIndexed { idx, (name, tot, stats) ->
                    val (ok, pct, meta) = stats
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Box(
                            modifier = Modifier.size(34.dp).clip(CircleShape).background(c.surfaceContainer),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(name.take(2), fontSize = 12.sp, fontWeight = FontWeight.Bold, color = c.ink)
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(name, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = c.ink)
                            Text("مؤكد $ok من $tot • $meta", fontSize = 11.5.sp, color = c.inkSecondary)
                            Spacer(Modifier.height(5.dp))
                            LinearProgressIndicator(
                                progress = { pct / 100f },
                                modifier = Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(999.dp)),
                                color = c.primary,
                                trackColor = c.surfaceContainer
                            )
                        }
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(999.dp))
                                .background(if (pct >= 60) c.stOkBg else c.surfaceLow)
                                .border(1.dp, if (pct >= 60) c.stOkBd else c.borderSubtle, RoundedCornerShape(999.dp))
                                .padding(horizontal = 9.dp, vertical = 3.dp)
                        ) {
                            Text("$pct%", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = if (pct >= 60) c.stOk else c.ink)
                        }
                    }
                    if (idx < byAgent.lastIndex) HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                }
            }
        }

        // Collapsible Drilldowns (Confirmed & Data Errors)
        SectionTitleRow("التدقيق والتفاصيل")
        val confirmedList = scoped.filter { it.statusCode == "confirmed" || it.statusCode == "delivered" }
        SurfaceBox(modifier = Modifier.padding(bottom = 10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().clickable { expandConfirmed = !expandConfirmed }.padding(14.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("قائمة الأوردرات المؤكدة", fontSize = 13.5.sp, fontWeight = FontWeight.Bold, color = c.ink)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("${confirmedList.size}", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = c.stOk)
                    Icon(if (expandConfirmed) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore, contentDescription = null, tint = c.inkSecondary)
                }
            }
            if (expandConfirmed) {
                HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                if (confirmedList.isEmpty()) {
                    Text("لا توجد أوردرات مؤكدة في هذا النطاق.", fontSize = 12.5.sp, color = c.inkSecondary, modifier = Modifier.padding(14.dp))
                } else {
                    confirmedList.take(25).forEachIndexed { idx, o ->
                        Row(
                            modifier = Modifier.fillMaxWidth().clickable { onOpenOrder(o) }.padding(horizontal = 14.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text("${o.customerName} • ${o.governorate}", fontSize = 12.5.sp, color = c.ink)
                            Text("${o.orderValue.toInt()} ج", fontSize = 12.5.sp, fontWeight = FontWeight.Bold, color = c.stOk)
                        }
                        if (idx < confirmedList.lastIndex) HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                    }
                }
            }
        }

        val errorList = scoped.filter { it.hasDataIssues && !it.isDuplicateLocked }
        SurfaceBox(modifier = Modifier.padding(bottom = 16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().clickable { expandErrors = !expandErrors }.padding(14.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("ملاحظات وأخطاء البيانات", fontSize = 13.5.sp, fontWeight = FontWeight.Bold, color = c.ink)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("${errorList.size}", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = if (errorList.isNotEmpty()) c.stReject else c.stOk)
                    Icon(if (expandErrors) Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore, contentDescription = null, tint = c.inkSecondary)
                }
            }
            if (expandErrors) {
                HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                if (errorList.isEmpty()) {
                    Text("جميع بيانات الأوردرات سليمة ومطابقة.", fontSize = 12.5.sp, color = c.stOk, modifier = Modifier.padding(14.dp))
                } else {
                    errorList.take(25).forEachIndexed { idx, o ->
                        Row(
                            modifier = Modifier.fillMaxWidth().clickable { onOpenOrder(o) }.padding(horizontal = 14.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text("${o.customerName.ifBlank { "بدون اسم" }} • ${o.phoneNormalized}", fontSize = 12.5.sp, color = c.stReject)
                            Icon(Icons.Outlined.ChevronLeft, contentDescription = null, tint = c.inkTertiary, modifier = Modifier.size(18.dp))
                        }
                        if (idx < errorList.lastIndex) HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                    }
                }
            }
        }
    }
}

// =============================================================================
// SCREEN 2: PROTOTYPE-EXACT ORDERS SCREEN (Compact Rows + Accent Bar + Quick Call/WA)
// =============================================================================
@Composable
private fun PrototypeOrdersScreen(
    hasWorkspace: Boolean,
    orders: List<CloudOrder>,
    selectedFilter: String,
    searchQuery: String,
    onFilterChange: (String) -> Unit,
    onSearchChange: (String) -> Unit,
    onCreateWorkspace: () -> Unit,
    onAddOrder: () -> Unit,
    onOpenOrder: (CloudOrder) -> Unit,
    onCall: (String) -> Unit,
    onWhatsApp: (CloudOrder) -> Unit
) {
    val c = LocalTaakeedColors.current
    if (!hasWorkspace) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp), contentAlignment = Alignment.Center) {
            SurfaceBox {
                Column(modifier = Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Outlined.Inbox, contentDescription = null, tint = c.inkSecondary, modifier = Modifier.size(36.dp))
                    Spacer(Modifier.height(10.dp))
                    Text("لا توجد مساحة عمل نشطة", fontWeight = FontWeight.Bold, color = c.ink)
                    Spacer(Modifier.height(12.dp))
                    Button(onClick = onCreateWorkspace, colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary)) {
                        Text("إنشاء مساحة عمل")
                    }
                }
            }
        }
        return
    }

    val pendingCnt = orders.count { it.statusCode.isBlank() || it.statusCode == "new" }
    val reviewCnt = orders.count { it.statusCode == "no_answer" || it.statusCode == "hold" }
    val checkCnt = orders.count { it.hasDataIssues && !it.isDuplicateLocked }
    val okCnt = orders.count { it.statusCode == "confirmed" || it.statusCode == "delivered" }

    val filtered = remember(orders, selectedFilter, searchQuery) {
        val q = searchQuery.trim().lowercase()
        orders.filter { o ->
            val st = o.statusCode.ifBlank { "new" }
            val matchFilter = when (selectedFilter) {
                "pending" -> st == "new"
                "review" -> st == "no_answer" || st == "hold"
                "check" -> o.hasDataIssues && !o.isDuplicateLocked
                "confirmed" -> st == "confirmed" || st == "delivered"
                "all" -> true
                else -> st == selectedFilter
            }
            val matchQ = q.isBlank() || "${o.customerName} ${o.phoneNormalized} ${o.phoneRaw} ${o.governorate} ${o.address}".lowercase().contains(q)
            matchFilter && matchQ
        }
    }

    val filterChips = listOf(
        Triple("pending", "المتبقي", pendingCnt),
        Triple("check", "بيانات غلط", checkCnt),
        Triple("confirmed", "مؤكد", okCnt),
        Triple("no_answer", "لم يرد", orders.count { it.statusCode == "no_answer" }),
        Triple("hold", "معلق", orders.count { it.statusCode == "hold" }),
        Triple("delayed", "مؤجل", orders.count { it.statusCode == "delayed" }),
        Triple("rejected", "مرفوض", orders.count { it.statusCode == "rejected" }),
        Triple("duplicate", "مكرر", orders.count { it.statusCode == "duplicate" })
    )

    Column(modifier = Modifier.fillMaxSize().padding(horizontal = 14.dp, vertical = 10.dp)) {
        PrototypeSegmentedControl(
            options = listOf("pending" to "جديد ($pendingCnt)", "review" to "مراجعة ($reviewCnt)", "all" to "الكل (${orders.size})"),
            selectedKey = if (selectedFilter in setOf("pending", "review", "all")) selectedFilter else "all",
            onSelect = onFilterChange,
            modifier = Modifier.padding(bottom = 10.dp)
        )

        OutlinedTextField(
            value = searchQuery,
            onValueChange = onSearchChange,
            modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
            shape = RoundedCornerShape(999.dp),
            singleLine = true,
            placeholder = { Text("بحث بالاسم، الرقم، المحافظة، أو العنوان...", fontSize = 13.sp, color = c.inkTertiary) },
            leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null, tint = c.inkTertiary) },
            trailingIcon = {
                if (searchQuery.isNotBlank()) {
                    IconButton(onClick = { onSearchChange("") }) { Icon(Icons.Outlined.Close, contentDescription = "مسح") }
                }
            },
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = c.surfaceCard,
                unfocusedContainerColor = c.surfaceCard,
                focusedBorderColor = c.primary,
                unfocusedBorderColor = c.border
            )
        )

        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(bottom = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            filterChips.forEach { (key, label, count) ->
                val active = selectedFilter == key
                val isWarn = key == "check" && count > 0
                Box(
                    modifier = Modifier
                        .height(34.dp)
                        .clip(RoundedCornerShape(8.dp))
                        .background(
                            when {
                                active && isWarn -> c.stReject
                                active -> c.primarySoft
                                isWarn -> c.stRejectBg
                                else -> c.surfaceCard
                            }
                        )
                        .border(
                            1.dp,
                            when {
                                active && isWarn -> c.stReject
                                active -> c.primary
                                isWarn -> c.stRejectBd
                                else -> c.border
                            },
                            RoundedCornerShape(8.dp)
                        )
                        .clickable { onFilterChange(key) }
                        .padding(horizontal = 11.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text(
                        text = "$label  $count",
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = when {
                            active && isWarn -> Color.White
                            active -> c.onPrimarySoft
                            isWarn -> c.stReject
                            else -> c.inkSecondary
                        }
                    )
                }
            }
        }

        if (filtered.isEmpty()) {
            SurfaceBox {
                Column(modifier = Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Outlined.Inbox, contentDescription = null, tint = c.inkSecondary, modifier = Modifier.size(34.dp))
                    Spacer(Modifier.height(8.dp))
                    Text("لا توجد أوردرات مطابقة", fontWeight = FontWeight.Bold, color = c.ink)
                    Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = onAddOrder, colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary)) {
                            Text("+ إضافة أوردر")
                        }
                        if (selectedFilter != "all" || searchQuery.isNotBlank()) {
                            OutlinedButton(onClick = { onSearchChange(""); onFilterChange("all") }) { Text("عرض الكل") }
                        }
                    }
                }
            }
        } else {
            SurfaceBox(modifier = Modifier.weight(1f)) {
                LazyColumn(modifier = Modifier.fillMaxSize()) {
                    items(filtered, key = { it.id }) { o ->
                        val vis = statusVisualFor(if (o.isDuplicateLocked) "duplicate" else o.statusCode, c)
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(IntrinsicSize.Min)
                                .clickable { onOpenOrder(o) },
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Box(modifier = Modifier.width(4.dp).fillMaxHeight().background(vis.fg))
                            Column(modifier = Modifier.weight(1f).padding(start = 12.dp, end = 6.dp, top = 11.dp, bottom = 11.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Text(
                                        o.customerName.ifBlank { "بدون اسم" },
                                        fontSize = 14.5.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = c.ink,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f)
                                    )
                                    Spacer(Modifier.width(6.dp))
                                    StatusPill(o.statusCode, o.isDuplicateLocked)
                                }
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    "${o.governorate.ifBlank { "—" }}  •  ${o.phoneNormalized.ifBlank { o.phoneRaw }}  •  ${o.orderValue.toInt()} ج",
                                    fontSize = 12.sp,
                                    color = c.inkSecondary,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                if (o.hasPendingWrites) {
                                    Spacer(Modifier.height(3.dp))
                                    Text("محفوظ محليًا بانتظار المزامنة", fontSize = 11.sp, color = c.stDelay, fontWeight = FontWeight.SemiBold)
                                }
                            }
                            if (!o.isDuplicateLocked) {
                                Row(modifier = Modifier.padding(end = 6.dp)) {
                                    IconButton(onClick = { onCall(o.phoneNormalized.ifBlank { o.phoneRaw }) }) {
                                        Icon(Icons.Outlined.Phone, contentDescription = "اتصال", tint = c.inkSecondary, modifier = Modifier.size(20.dp))
                                    }
                                    IconButton(onClick = { onWhatsApp(o) }) {
                                        Icon(Icons.Outlined.ChatBubbleOutline, contentDescription = "واتساب", tint = c.primary, modifier = Modifier.size(20.dp))
                                    }
                                }
                            } else {
                                Icon(Icons.Outlined.Lock, contentDescription = "مقفل", tint = c.inkTertiary, modifier = Modifier.padding(end = 14.dp).size(18.dp))
                            }
                        }
                        HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                    }
                }
            }
        }
    }
}

// =============================================================================
// ORDER CONFIRMATION MODAL BOTTOM SHEET (One-Handed Prototype Layout)
// =============================================================================
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun OrderConfirmationBottomSheet(
    order: CloudOrder,
    onDismiss: () -> Unit,
    onCall: () -> Unit,
    onWhatsApp: () -> Unit,
    onSetStatus: (String, String?) -> Unit
) {
    val c = LocalTaakeedColors.current
    var noteText by remember(order.id) { mutableStateOf(order.notes) }
    var showMoreStatuses by remember { mutableStateOf(false) }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = c.surfaceCard,
        shape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp)
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(order.customerName.ifBlank { "بدون اسم" }, fontSize = 16.sp, fontWeight = FontWeight.Bold, color = c.ink)
                        StatusPill(order.statusCode, order.isDuplicateLocked)
                    }
                    Text("${order.governorate.ifBlank { "—" }} • ${order.orderValue.toInt()} ج.م", fontSize = 12.sp, color = c.inkSecondary)
                }
                IconButton(onClick = onDismiss) { Icon(Icons.Outlined.Close, contentDescription = "إغلاق", tint = c.inkSecondary) }
            }

            HorizontalDivider(modifier = Modifier.padding(vertical = 10.dp), color = c.borderSubtle)

            // Direct Contact Bar (Phone + WhatsApp)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    modifier = Modifier.weight(1f).height(44.dp),
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, c.border),
                    enabled = !order.isDuplicateLocked,
                    onClick = onCall
                ) {
                    Icon(Icons.Outlined.Phone, contentDescription = null, modifier = Modifier.size(18.dp), tint = c.ink)
                    Spacer(Modifier.width(6.dp))
                    Text(order.phoneNormalized.ifBlank { order.phoneRaw }, color = c.ink, fontSize = 13.sp)
                }
                Button(
                    modifier = Modifier.weight(1f).height(44.dp),
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = c.primarySoft, contentColor = c.onPrimarySoft),
                    enabled = !order.isDuplicateLocked,
                    onClick = onWhatsApp
                ) {
                    Icon(Icons.Outlined.ChatBubbleOutline, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("رسالة واتساب", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                }
            }

            Spacer(Modifier.height(12.dp))
            Text("العنوان التفصيلي", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = c.inkSecondary)
            Spacer(Modifier.height(4.dp))
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(c.surfaceLow)
                    .border(1.dp, c.borderSubtle, RoundedCornerShape(12.dp))
                    .padding(12.dp)
            ) {
                Text(order.address.ifBlank { "لم يتم إدخال عنوان" }, fontSize = 13.sp, color = c.ink)
            }

            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = noteText,
                onValueChange = { noteText = it },
                enabled = !order.isDuplicateLocked,
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                label = { Text("ملاحظات التأكيد (اختياري)") },
                singleLine = true
            )

            if (!order.isDuplicateLocked) {
                Spacer(Modifier.height(14.dp))
                // Full-width Primary Confirm Button (50dp one-handed target)
                Button(
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    onClick = { onSetStatus("confirmed", noteText) }
                ) {
                    Icon(Icons.Outlined.Check, contentDescription = null, modifier = Modifier.size(20.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("تأكيد الأوردر", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(8.dp))
                // 3-Column Secondary Action Row
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        modifier = Modifier.weight(1f).height(44.dp),
                        shape = RoundedCornerShape(12.dp),
                        contentPadding = PaddingValues(horizontal = 6.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = c.stNoAnsBg, contentColor = c.stNoAns),
                        border = BorderStroke(1.dp, c.stNoAnsBd),
                        onClick = { onSetStatus("no_answer", noteText) }
                    ) { Text("لم يرد + واتس", fontSize = 12.sp, fontWeight = FontWeight.Bold, maxLines = 1) }

                    Button(
                        modifier = Modifier.weight(1f).height(44.dp),
                        shape = RoundedCornerShape(12.dp),
                        contentPadding = PaddingValues(horizontal = 6.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = c.stHoldBg, contentColor = c.stHold),
                        border = BorderStroke(1.dp, c.stHoldBd),
                        onClick = { onSetStatus("hold", noteText) }
                    ) { Text("معلق", fontSize = 12.sp, fontWeight = FontWeight.Bold) }

                    Button(
                        modifier = Modifier.weight(1f).height(44.dp),
                        shape = RoundedCornerShape(12.dp),
                        contentPadding = PaddingValues(horizontal = 6.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = c.stRejectBg, contentColor = c.stReject),
                        border = BorderStroke(1.dp, c.stRejectBd),
                        onClick = { onSetStatus("rejected", noteText) }
                    ) { Text("رفض الطلب", fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                }

                TextButton(onClick = { showMoreStatuses = !showMoreStatuses }, modifier = Modifier.align(Alignment.CenterHorizontally)) {
                    Text(if (showMoreStatuses) "إخفاء الحالات الإضافية" else "حالات إضافية (مؤجل / أتنقل)", fontSize = 12.5.sp, color = c.inkSecondary)
                }
                if (showMoreStatuses) {
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            modifier = Modifier.weight(1f).height(40.dp),
                            shape = RoundedCornerShape(10.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.stDelayBg, contentColor = c.stDelay),
                            border = BorderStroke(1.dp, c.stDelayBd),
                            onClick = { onSetStatus("delayed", noteText) }
                        ) { Text("مؤجل", fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                        Button(
                            modifier = Modifier.weight(1f).height(40.dp),
                            shape = RoundedCornerShape(10.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.stMovedBg, contentColor = c.stMoved),
                            border = BorderStroke(1.dp, c.stMovedBd),
                            onClick = { onSetStatus("moved", noteText) }
                        ) { Text("أتنقل", fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                    }
                }
            }
        }
    }
}

// =============================================================================
// SCREEN 3: TAAKEED AI SCREEN
// =============================================================================
@Composable
private fun PrototypeAiScreen(
    hasWorkspace: Boolean,
    messages: List<AiChatMessage>,
    isLoading: Boolean,
    pendingAction: PendingAiWriteAction?,
    onCreateWorkspace: () -> Unit,
    onSend: (String) -> Unit,
    onConfirmAction: (PendingAiWriteAction) -> Unit,
    onCancelAction: () -> Unit
) {
    val c = LocalTaakeedColors.current
    if (!hasWorkspace) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp), contentAlignment = Alignment.Center) {
            SurfaceBox {
                Column(modifier = Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Outlined.AutoAwesome, contentDescription = null, tint = c.primary, modifier = Modifier.size(36.dp))
                    Spacer(Modifier.height(8.dp))
                    Text("أنشئ مساحة عمل لتفعيل Taakeed AI", fontWeight = FontWeight.Bold, color = c.ink)
                    Spacer(Modifier.height(12.dp))
                    Button(onClick = onCreateWorkspace, colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary)) { Text("إنشاء مساحة عمل") }
                }
            }
        }
        return
    }

    var input by remember { mutableStateOf("") }
    val suggestions = listOf("إيه اللي حصل النهارده؟", "مين عنده أوردرات متأخرة؟", "قولي أداء الموظفين")

    Column(modifier = Modifier.fillMaxSize().padding(horizontal = 14.dp, vertical = 10.dp)) {
        LazyColumn(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item {
                SurfaceBox {
                    Text(TaakeedAiService.GREETING_AR, modifier = Modifier.padding(14.dp), fontSize = 13.5.sp, color = c.ink)
                }
            }
            items(messages, key = { it.id }) { m ->
                val isUser = m.role == "user"
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    color = if (isUser) c.primary else c.surfaceCard,
                    border = if (isUser) null else BorderStroke(1.dp, c.borderSubtle)
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(m.text, color = if (isUser) c.onPrimary else c.ink, fontSize = 13.5.sp)
                        if (m.references.isNotEmpty()) {
                            Spacer(Modifier.height(4.dp))
                            Text("المراجع: ${m.references.joinToString(" • ")}", fontSize = 11.sp, color = if (isUser) c.onPrimary.copy(alpha = 0.85f) else c.inkTertiary)
                        }
                    }
                }
            }
            if (pendingAction != null) {
                item {
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(14.dp),
                        color = c.surfaceCard,
                        border = BorderStroke(1.5.dp, c.primary)
                    ) {
                        Column(modifier = Modifier.padding(14.dp)) {
                            Text("تأكيد تنفيذ عملية تعديل", fontWeight = FontWeight.Bold, color = c.ink)
                            Spacer(Modifier.height(4.dp))
                            Text(pendingAction.confirmationMessage, fontSize = 13.sp, color = c.inkSecondary)
                            Spacer(Modifier.height(10.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = { onConfirmAction(pendingAction) }, colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary)) { Text("تأكيد التنفيذ") }
                                OutlinedButton(onClick = onCancelAction) { Text("إلغاء", color = c.stReject) }
                            }
                        }
                    }
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            suggestions.forEach { q ->
                OutlinedButton(
                    shape = RoundedCornerShape(999.dp),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                    border = BorderStroke(1.dp, c.border),
                    onClick = { if (!isLoading) onSend(q) }
                ) { Text(q, fontSize = 12.sp, color = c.inkSecondary) }
            }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                shape = RoundedCornerShape(12.dp),
                placeholder = { Text("اسأل Taakeed AI...", fontSize = 13.sp) },
                enabled = !isLoading,
                singleLine = true,
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = c.surfaceCard,
                    unfocusedContainerColor = c.surfaceCard,
                    focusedBorderColor = c.primary,
                    unfocusedBorderColor = c.border
                )
            )
            Button(
                enabled = !isLoading && input.isNotBlank(),
                modifier = Modifier.height(52.dp),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                onClick = { val t = input.trim(); input = ""; onSend(t) }
            ) { Text(if (isLoading) "..." else "إرسال", fontWeight = FontWeight.Bold) }
        }
    }
}

// =============================================================================
// SCREEN 4: WORKSPACES SCREEN
// =============================================================================
@Composable
private fun PrototypeWorkspacesScreen(
    workspaces: List<CloudWorkspace>,
    activeId: String,
    onSelect: (String) -> Unit,
    onCreateWorkspace: () -> Unit,
    onClaimInvite: () -> Unit
) {
    val c = LocalTaakeedColors.current
    Column(modifier = Modifier.fillMaxSize().padding(horizontal = 14.dp, vertical = 10.dp)) {
        Row(modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                modifier = Modifier.weight(1f).height(44.dp),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                onClick = onCreateWorkspace
            ) {
                Icon(Icons.Outlined.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("مساحة جديدة", fontWeight = FontWeight.SemiBold)
            }
            OutlinedButton(
                modifier = Modifier.weight(1f).height(44.dp),
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, c.border),
                colors = ButtonDefaults.outlinedButtonColors(containerColor = c.surfaceCard, contentColor = c.ink),
                onClick = onClaimInvite
            ) { Text("قبول دعوة", fontWeight = FontWeight.SemiBold) }
        }

        if (workspaces.isEmpty()) {
            SurfaceBox {
                Column(modifier = Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("لا توجد مساحات عمل بعد", fontWeight = FontWeight.Bold, color = c.ink)
                    Spacer(Modifier.height(4.dp))
                    Text("اضغط على (مساحة جديدة) لبدء إدارة أوردراتك ومزامنتها مع كل أجهزتك.", fontSize = 12.5.sp, color = c.inkSecondary)
                }
            }
        } else {
            SurfaceBox {
                workspaces.forEachIndexed { idx, w ->
                    val isActive = w.id == activeId
                    Row(
                        modifier = Modifier.fillMaxWidth().clickable { onSelect(w.id) }.padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        Box(
                            modifier = Modifier.size(38.dp).clip(RoundedCornerShape(10.dp)).background(if (isActive) c.primarySoft else c.surfaceLow),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(Icons.Outlined.FolderOpen, contentDescription = null, tint = if (isActive) c.onPrimarySoft else c.inkSecondary)
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(w.name, fontSize = 14.sp, fontWeight = FontWeight.Bold, color = c.ink)
                            Text(
                                (w.description.ifBlank { "مساحة عمل سحابية" }) + " • ${w.memberCount} أعضاء",
                                fontSize = 12.sp,
                                color = c.inkSecondary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        if (isActive) {
                            Box(modifier = Modifier.clip(RoundedCornerShape(999.dp)).background(c.stOkBg).padding(horizontal = 8.dp, vertical = 3.dp)) {
                                Text("نشطة", fontSize = 11.sp, fontWeight = FontWeight.Bold, color = c.stOk)
                            }
                        }
                    }
                    if (idx < workspaces.lastIndex) HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
                }
            }
        }
    }
}

// =============================================================================
// SCREEN 5: PROTOTYPE-EXACT SETTINGS SCREEN
// =============================================================================
@Composable
private fun PrototypeSettingsScreen(
    user: FirebaseUser,
    roleCode: String,
    darkTheme: Boolean,
    waTarget: WhatsAppTarget,
    onSelectTheme: (Boolean) -> Unit,
    onSelectWaTarget: (WhatsAppTarget) -> Unit,
    onSignOut: () -> Unit,
    activeWsId: String,
    orders: List<CloudOrder>,
    repo: FirebaseCloudRepository,
    onNotify: (String) -> Unit
) {
    val c = LocalTaakeedColors.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    fun parseCsvLine(line: String): List<String> {
        val result = mutableListOf<String>()
        val cur = StringBuilder()
        var inQuotes = false
        var i = 0
        while (i < line.length) {
            val ch = line[i]
            when {
                ch == '"' && inQuotes && i + 1 < line.length && line[i + 1] == '"' -> { cur.append('"'); i++ }
                ch == '"' -> inQuotes = !inQuotes
                ch == ',' && !inQuotes -> { result.add(cur.toString().trim()); cur.clear() }
                else -> cur.append(ch)
            }
            i++
        }
        result.add(cur.toString().trim())
        return result
    }

    fun escCsv(v: Any?): String {
        val s = (v?.toString() ?: "").replace("\"", "\"\"")
        val safe = if (s.startsWith("=") || s.startsWith("+") || s.startsWith("-") || s.startsWith("@")) "'$s" else s
        return "\"$safe\""
    }

    fun escHtml(v: Any?): String = (v?.toString() ?: "")
        .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")

    val importCsvLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        if (activeWsId.isBlank()) {
            onNotify("اختر مساحة عمل أولًا من تبويب المساحات")
            return@rememberLauncherForActivityResult
        }
        scope.launch {
            try {
                val raw = context.contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
                val text = raw.removePrefix("\uFEFF")
                val lines = text.split(Regex("\\r?\\n")).filter { it.isNotBlank() }
                if (lines.size < 2) {
                    onNotify("الملف فارغ")
                    return@launch
                }
                val headers = parseCsvLine(lines.first()).map { it.lowercase() }
                fun col(row: List<String>, vararg keys: String): String {
                    for (k in keys) {
                        val idx = headers.indexOfFirst { it == k.lowercase() }
                        if (idx >= 0 && idx < row.size) return row[idx]
                    }
                    return ""
                }
                var added = 0
                var dups = 0
                for (ln in lines.drop(1)) {
                    val r = parseCsvLine(ln)
                    val name = col(r, "الاسم", "name")
                    val phone = col(r, "رقم الهاتف", "phone")
                    if (name.isBlank() && phone.isBlank()) continue
                    val gov = col(r, "المحافظة", "governorate")
                    val addr = col(r, "العنوان", "address")
                    val offer = col(r, "اسم العرض", "العرض", "offer").ifBlank { "بوكس أيام" }
                    val qty = col(r, "عدد العروض", "الكمية", "qty").toIntOrNull() ?: 1
                    val cost = col(r, "التكلفة", "القيمة", "cost").toDoubleOrNull() ?: 999.0
                    val res = repo.createOrderAtomic(activeWsId, name, phone, gov, addr, offer, qty, cost, LocalDate.now().toString())
                    if (res.isDuplicate) dups++ else added++
                }
                onNotify("تم استيراد $added أوردر جديد ($dups مكرر)")
            } catch (e: Exception) {
                onNotify("فشل استيراد الملف: ${e.localizedMessage ?: "خطأ"}")
            }
        }
    }

    val exportCsvLauncher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            try {
                val headers = listOf("الاسم", "رقم الهاتف", "المحافظة", "العنوان", "العرض", "الكمية", "القيمة", "الحالة", "الملاحظات", "التاريخ")
                val sb = StringBuilder("\uFEFF").append(headers.joinToString(",")).append("\n")
                for (o in orders) {
                    sb.append(
                        listOf(o.customerName, o.phoneNormalized.ifBlank { o.phoneRaw }, o.governorate, o.address, o.offerName, o.quantity, o.orderValue, o.statusCode, o.notes, o.orderDate)
                            .joinToString(",") { escCsv(it) }
                    ).append("\n")
                }
                context.contentResolver.openOutputStream(uri)?.use { it.write(sb.toString().toByteArray(Charsets.UTF_8)) }
                onNotify("تم حفظ ملف CSV (${orders.size} أوردر)")
            } catch (e: Exception) {
                onNotify("فشل التصدير: ${e.localizedMessage ?: "خطأ"}")
            }
        }
    }

    val exportExcelLauncher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/vnd.ms-excel")) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            try {
                val headers = listOf("الاسم", "رقم الهاتف", "المحافظة", "العنوان", "العرض", "الكمية", "القيمة", "الحالة", "الملاحظات", "التاريخ")
                val th = headers.joinToString("") { "<th style=\"background:#0f766e;color:#fff;padding:6px 10px;border:1px solid #cbd5e1;\">${escHtml(it)}</th>" }
                val trs = orders.joinToString("") { o ->
                    val cells = listOf(o.customerName, o.phoneNormalized.ifBlank { o.phoneRaw }, o.governorate, o.address, o.offerName, o.quantity, o.orderValue, o.statusCode, o.notes, o.orderDate)
                        .joinToString("") { "<td style=\"padding:5px 8px;border:1px solid #cbd5e1;\">${escHtml(it)}</td>" }
                    "<tr>$cells</tr>"
                }
                val html = "\uFEFF<html dir=\"rtl\" xmlns:o=\"urn:schemas-microsoft-com:office:office\" xmlns:x=\"urn:schemas-microsoft-com:office:excel\"><head><meta charset=\"utf-8\"></head><body><table border=\"1\"><thead><tr>$th</tr></thead><tbody>$trs</tbody></table></body></html>"
                context.contentResolver.openOutputStream(uri)?.use { it.write(html.toByteArray(Charsets.UTF_8)) }
                onNotify("تم حفظ ملف Excel (${orders.size} أوردر)")
            } catch (e: Exception) {
                onNotify("فشل التصدير: ${e.localizedMessage ?: "خطأ"}")
            }
        }
    }
    val waOptions = listOf(
        WhatsAppTarget.BUSINESS_CLONE_CHOOSER to "واتساب بيزنس (النسخة / قائمة الجهاز)",
        WhatsAppTarget.WHATSAPP_BUSINESS to "واتساب بيزنس (الأصلي)",
        WhatsAppTarget.WHATSAPP_STANDARD to "واتساب العادي",
        WhatsAppTarget.CLIPBOARD_ONLY to "نسخ الرسالة فقط"
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 14.dp, vertical = 10.dp)
    ) {
        SectionTitleRow("الحساب السحابي")
        SurfaceBox {
            Column(modifier = Modifier.padding(14.dp)) {
                Text(user.displayName ?: "مستخدم", fontSize = 15.sp, fontWeight = FontWeight.Bold, color = c.ink)
                Text(user.email.orEmpty(), fontSize = 12.5.sp, color = c.inkSecondary)
                Spacer(Modifier.height(4.dp))
                Text("الدور: $roleCode • كاش أوفلاين: 100MB Cloud Firestore", fontSize = 11.5.sp, color = c.primary)
            }
        }

        SectionTitleRow("المظهر")
        SurfaceBox {
            Column(modifier = Modifier.padding(14.dp)) {
                PrototypeSegmentedControl(
                    options = listOf("light" to "فاتح (نهاري)", "dark" to "داكن (ليلي)"),
                    selectedKey = if (darkTheme) "dark" else "light",
                    onSelect = { onSelectTheme(it == "dark") }
                )
            }
        }

        SectionTitleRow("ملفات CSV و Excel")
        SurfaceBox {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { importCsvLauncher.launch(arrayOf("text/csv", "text/comma-separated-values", "text/plain", "*/*")) },
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    modifier = Modifier.fillMaxWidth().height(44.dp),
                    shape = RoundedCornerShape(10.dp)
                ) { Text("استيراد ملف CSV", fontWeight = FontWeight.Bold) }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = { exportCsvLauncher.launch("taakeed_orders.csv") },
                        modifier = Modifier.weight(1f).height(42.dp),
                        shape = RoundedCornerShape(10.dp)
                    ) { Text("تصدير CSV", fontSize = 12.5.sp) }
                    OutlinedButton(
                        onClick = { exportExcelLauncher.launch("taakeed_orders.xls") },
                        modifier = Modifier.weight(1f).height(42.dp),
                        shape = RoundedCornerShape(10.dp)
                    ) { Text("تصدير Excel", fontSize = 12.5.sp) }
                }
            }
        }

        SectionTitleRow("تطبيق الواتساب الافتراضي")
        SurfaceBox {
            waOptions.forEachIndexed { idx, (target, label) ->
                val sel = target == waTarget
                Row(
                    modifier = Modifier.fillMaxWidth().clickable { onSelectWaTarget(target) }.padding(14.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(label, fontSize = 13.5.sp, fontWeight = if (sel) FontWeight.Bold else FontWeight.Medium, color = if (sel) c.primary else c.ink)
                    if (sel) Icon(Icons.Outlined.Check, contentDescription = null, tint = c.primary, modifier = Modifier.size(18.dp))
                }
                if (idx < waOptions.lastIndex) HorizontalDivider(thickness = 1.dp, color = c.borderSubtle)
            }
        }

        Spacer(Modifier.height(16.dp))
        OutlinedButton(
            onClick = onSignOut,
            modifier = Modifier.fillMaxWidth().height(46.dp),
            shape = RoundedCornerShape(12.dp),
            border = BorderStroke(1.dp, c.stRejectBd),
            colors = ButtonDefaults.outlinedButtonColors(containerColor = c.stRejectBg, contentColor = c.stReject)
        ) {
            Icon(Icons.Outlined.Logout, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
            Text("تسجيل الخروج", fontWeight = FontWeight.Bold)
        }
    }
}
