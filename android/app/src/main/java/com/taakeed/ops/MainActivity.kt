package com.taakeed.ops

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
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
import com.taakeed.ops.ui.theme.TaakeedTheme
import com.taakeed.ops.whatsapp.WhatsAppIntentRouter
import com.taakeed.ops.whatsapp.WhatsAppTarget
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import java.time.LocalDate

class MainActivity : ComponentActivity() {
    private val repo by lazy { FirebaseCloudRepository() }
    private val aiService by lazy { TaakeedAiService(repo) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
                TaakeedTheme {
                    TaakeedCloudAppRoot(repo = repo, aiService = aiService)
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaakeedCloudAppRoot(repo: FirebaseCloudRepository, aiService: TaakeedAiService) {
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
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(
                modifier = Modifier.fillMaxSize().padding(28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center
            ) {
                Text("تأكيد أوبس v2.2.0", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                Text(
                    "سجّل الدخول بحساب Gmail للاتصال بقاعدة البيانات السحابية ومساعد الأعمال Taakeed AI.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Spacer(Modifier.height(24.dp))
                Button(
                    enabled = !isSigningIn,
                    modifier = Modifier.fillMaxWidth().height(50.dp),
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
                ) { Text(if (isSigningIn) "جاري تسجيل الدخول..." else "تسجيل الدخول بحساب Gmail") }
                if (authError != null) {
                    Spacer(Modifier.height(12.dp))
                    Text(authError!!, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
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
    var pendingAiAction by remember { mutableStateOf<PendingAiWriteAction?>(null) }
    var aiLoading by remember { mutableStateOf(false) }
    var showNewOrderDialog by remember { mutableStateOf(false) }
    var showNewWsDialog by remember { mutableStateOf(false) }
    var showClaimInviteDialog by remember { mutableStateOf(false) }
    val tabs = listOf("التقارير", "الأوردرات", "Taakeed AI", "المساحات", "الإعدادات")

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHostState) },
        floatingActionButton = {
            if (selectedTab != 2 && activeWsId.isNotBlank()) {
                ExtendedFloatingActionButton(
                    onClick = { selectedTab = 2 },
                    containerColor = MaterialTheme.colorScheme.primary,
                    contentColor = MaterialTheme.colorScheme.onPrimary
                ) { Text("Taakeed AI") }
            }
        },
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(activeWs?.name ?: "تأكيد أوبس", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        val pendingLocal = orders.count { it.hasPendingWrites }
                        Text(
                            if (pendingLocal > 0) "أوفلاين • محفوظ محليًا ($pendingLocal)" else "متصل • مزامنة لحظية",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }
                },
                actions = {
                    if (selectedTab == 1 && activeWsId.isNotBlank()) {
                        TextButton(onClick = { showNewOrderDialog = true }) { Text("+ أوردر") }
                    } else if (selectedTab == 2 && activeWsId.isNotBlank()) {
                        TextButton(onClick = {
                            scope.launch {
                                activeConvId = repo.createAiConversation(activeWsId, "محادثة جديدة")
                                pendingAiAction = null
                            }
                        }) { Text("+ محادثة") }
                    } else if (selectedTab == 3) {
                        TextButton(onClick = { showClaimInviteDialog = true }) { Text("دعوة") }
                        TextButton(onClick = { showNewWsDialog = true }) { Text("+ مساحة") }
                    }
                }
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
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
            when (selectedTab) {
                0 -> ReportsAndInsightsTab(orders = orders, onAskAi = { selectedTab = 2 })
                1 -> OrdersTab(
                    orders = orders,
                    onStatusChange = { order, status ->
                        scope.launch {
                            try {
                                val queuedOffline = repo.updateOrderStatusTransactional(activeWsId, order, status, null)
                                snackbarHostState.showSnackbar(
                                    if (queuedOffline) "تم الحفظ محليًا وسيُزامن فور عودة الإنترنت"
                                    else "تم تحديث حالة الأوردر لحظيًا"
                                )
                            } catch (e: Exception) {
                                snackbarHostState.showSnackbar(e.localizedMessage ?: "تعذر التحديث")
                            }
                        }
                    },
                    onCall = { phone -> context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone"))) },
                    onWhatsApp = { order ->
                        val clean = order.phoneNormalized.filter { it.isDigit() }
                        val e164 = if (clean.startsWith("0")) "20${clean.drop(1)}" else clean
                        val msg = "أهلاً ${order.customerName}\nنؤكد مع حضرتك الطلب: ${order.offerName} (${order.orderValue.toInt()} ج.م)\nالعنوان: ${order.governorate} - ${order.address}"
                        WhatsAppIntentRouter.openChat(context, e164, msg, WhatsAppTarget.BUSINESS_CLONE_CHOOSER)
                    }
                )
                2 -> TaakeedAiTab(
                    messages = aiMessages,
                    isLoading = aiLoading,
                    pendingAction = pendingAiAction,
                    onSend = { prompt ->
                        if (activeWsId.isBlank()) return@TaakeedAiTab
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
                3 -> WorkspacesTab(workspaces = workspaces, activeId = activeWsId, onSelect = { activeWsId = it; activeConvId = ""; selectedTab = 1 })
                4 -> Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
                    Text("الحساب: ${user.displayName ?: ""}", style = MaterialTheme.typography.titleMedium)
                    Text(user.email.orEmpty(), style = MaterialTheme.typography.bodyMedium)
                    Text("الدور الحالي: ${myMember?.roleCode ?: "-"}", style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(12.dp))
                    Text("محرك الذكاء الاصطناعي: Firebase AI Logic (${BuildConfig.GEMINI_MODEL})", style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(20.dp))
                    OutlinedButton(onClick = { repo.auth.signOut() }, modifier = Modifier.fillMaxWidth()) { Text("تسجيل الخروج") }
                }
            }
        }
    }

    if (showNewOrderDialog && activeWsId.isNotBlank()) {
        var cName by remember { mutableStateOf("") }
        var cPhone by remember { mutableStateOf("") }
        var cGov by remember { mutableStateOf("") }
        var cAddr by remember { mutableStateOf("") }
        var cVal by remember { mutableStateOf("999") }
        AlertDialog(
            onDismissRequest = { showNewOrderDialog = false },
            title = { Text("إضافة أوردر جديد") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = cName, onValueChange = { cName = it }, label = { Text("اسم العميل") })
                    OutlinedTextField(value = cPhone, onValueChange = { cPhone = it }, label = { Text("رقم الهاتف") })
                    OutlinedTextField(value = cGov, onValueChange = { cGov = it }, label = { Text("المحافظة") })
                    OutlinedTextField(value = cAddr, onValueChange = { cAddr = it }, label = { Text("العنوان") })
                    OutlinedTextField(value = cVal, onValueChange = { cVal = it }, label = { Text("القيمة (ج)") })
                }
            },
            confirmButton = {
                Button(onClick = {
                    scope.launch {
                        try {
                            val res = repo.createOrderAtomic(activeWsId, cName, cPhone, cGov, cAddr, "بوكس أيام الخمس قطع 100 مل", 1, cVal.toDoubleOrNull() ?: 999.0, LocalDate.now().toString())
                            showNewOrderDialog = false
                            snackbarHostState.showSnackbar(if (res.isDuplicate) "تم كشف أوردر مكرر وقُفل تلقائيًا" else "تمت إضافة الأوردر")
                        } catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                    }
                }) { Text("حفظ") }
            },
            dismissButton = { TextButton(onClick = { showNewOrderDialog = false }) { Text("إلغاء") } }
        )
    }

    if (showNewWsDialog) {
        var wsName by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showNewWsDialog = false },
            title = { Text("مساحة عمل جديدة") },
            text = { OutlinedTextField(value = wsName, onValueChange = { wsName = it }, label = { Text("اسم المساحة") }) },
            confirmButton = {
                Button(onClick = {
                    scope.launch {
                        try { activeWsId = repo.createWorkspace(wsName); showNewWsDialog = false }
                        catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                    }
                }) { Text("إنشاء") }
            },
            dismissButton = { TextButton(onClick = { showNewWsDialog = false }) { Text("إلغاء") } }
        )
    }

    if (showClaimInviteDialog) {
        var invWsId by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showClaimInviteDialog = false },
            title = { Text("قبول دعوة مساحة عمل") },
            text = { OutlinedTextField(value = invWsId, onValueChange = { invWsId = it }, label = { Text("Workspace ID") }) },
            confirmButton = {
                Button(onClick = {
                    scope.launch {
                        try { repo.claimWorkspaceInvite(invWsId.trim()); activeWsId = invWsId.trim(); showClaimInviteDialog = false }
                        catch (e: Exception) { snackbarHostState.showSnackbar(e.localizedMessage ?: "خطأ") }
                    }
                }) { Text("انضمام") }
            },
            dismissButton = { TextButton(onClick = { showClaimInviteDialog = false }) { Text("إلغاء") } }
        )
    }
}

@Composable
private fun ReportsAndInsightsTab(orders: List<CloudOrder>, onAskAi: () -> Unit) {
    val total = orders.size
    val confirmed = orders.count { it.statusCode == "confirmed" || it.statusCode == "delivered" }
    val rejected = orders.count { it.statusCode == "rejected" || it.statusCode == "cancelled" }
    val noAns = orders.count { it.statusCode == "no_answer" }
    val delayed = orders.count { it.statusCode == "delayed" }
    val dup = orders.count { it.statusCode == "duplicate" }
    val net = (total - dup - delayed).coerceAtLeast(0)
    val rate = if (net > 0) (confirmed * 100) / net else 0
    val revenue = orders.filter { it.statusCode == "confirmed" || it.statusCode == "delivered" }.sumOf { it.orderValue }.toInt()

    Column(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text("نسبة التأكيد الصافية", style = MaterialTheme.typography.labelLarge)
                Text("$rate% ($confirmed من $net)", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Text("قيمة المؤكد: $revenue ج.م", color = MaterialTheme.colorScheme.primary)
            }
        }
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("مؤشرات Taakeed AI (حقائق مسجلة)", fontWeight = FontWeight.Bold)
                Text("إجمالي: $total • مؤكد: $confirmed • مرفوض: $rejected • لا يرد: $noAns • مؤجل: $delayed")
                Spacer(Modifier.height(4.dp))
                Button(onClick = onAskAi) { Text("تحليل تفصيلي عبر Taakeed AI") }
            }
        }
    }
}

@Composable
private fun TaakeedAiTab(
    messages: List<AiChatMessage>,
    isLoading: Boolean,
    pendingAction: PendingAiWriteAction?,
    onSend: (String) -> Unit,
    onConfirmAction: (PendingAiWriteAction) -> Unit,
    onCancelAction: () -> Unit
) {
    var input by remember { mutableStateOf("") }
    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        LazyColumn(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item {
                Card(modifier = Modifier.fillMaxWidth()) {
                    Text(TaakeedAiService.GREETING_AR, modifier = Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium)
                }
            }
            items(messages, key = { it.id }) { m ->
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = if (m.role == "user") MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant
                    )
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(m.text, style = MaterialTheme.typography.bodyMedium)
                        if (m.references.isNotEmpty()) {
                            Spacer(Modifier.height(4.dp))
                            Text("المراجع: ${m.references.joinToString(" • ")}", style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
            }
            if (pendingAction != null) {
                item {
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(modifier = Modifier.padding(12.dp)) {
                            Text("تأكيد تنفيذ تعديل", fontWeight = FontWeight.Bold)
                            Text(pendingAction.confirmationMessage)
                            Spacer(Modifier.height(8.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = { onConfirmAction(pendingAction) }) { Text("تأكيد التنفيذ") }
                                OutlinedButton(onClick = onCancelAction) { Text("إلغاء") }
                            }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("اسأل Taakeed AI بالعامية المصرية...") },
                enabled = !isLoading
            )
            Button(enabled = !isLoading && input.isNotBlank(), onClick = { val t = input.trim(); input = ""; onSend(t) }) {
                Text(if (isLoading) "..." else "إرسال")
            }
        }
    }
}

@Composable
private fun OrdersTab(orders: List<CloudOrder>, onStatusChange: (CloudOrder, String) -> Unit, onCall: (String) -> Unit, onWhatsApp: (CloudOrder) -> Unit) {
    LazyColumn(modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(vertical = 10.dp)) {
        items(orders, key = { it.id }) { o ->
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(12.dp)) {
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(o.customerName.ifBlank { "بدون اسم" }, fontWeight = FontWeight.Bold)
                        Text(if (o.hasPendingWrites) "${o.statusCode} (محلي)" else o.statusCode, color = MaterialTheme.colorScheme.primary)
                    }
                    Text("${o.governorate} • ${o.phoneNormalized} • ${o.orderValue.toInt()} ج", style = MaterialTheme.typography.bodySmall)
                    if (o.address.isNotBlank()) Text(o.address, style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Button(enabled = !o.isDuplicateLocked, onClick = { onStatusChange(o, "confirmed") }) { Text("تأكيد") }
                        OutlinedButton(enabled = !o.isDuplicateLocked, onClick = { onStatusChange(o, "no_answer") }) { Text("لا يرد") }
                        OutlinedButton(onClick = { onCall(o.phoneNormalized) }) { Text("اتصال") }
                        OutlinedButton(onClick = { onWhatsApp(o) }) { Text("واتساب") }
                    }
                }
            }
        }
    }
}

@Composable
private fun WorkspacesTab(workspaces: List<CloudWorkspace>, activeId: String, onSelect: (String) -> Unit) {
    LazyColumn(modifier = Modifier.fillMaxSize().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items(workspaces, key = { it.id }) { w ->
            Card(onClick = { onSelect(w.id) }, modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(14.dp)) {
                    Text(w.name + if (w.id == activeId) " (نشطة)" else "", fontWeight = FontWeight.Bold)
                    if (w.description.isNotBlank()) Text(w.description, style = MaterialTheme.typography.bodySmall)
                    Text("الأعضاء: ${w.memberCount}", style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
}
