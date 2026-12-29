package com.taakeed.ops.cloud

import com.google.firebase.Timestamp
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseUser
import com.google.firebase.firestore.FieldValue
import com.google.firebase.firestore.FirebaseFirestore
import com.google.firebase.firestore.FirebaseFirestoreException
import com.google.firebase.firestore.FirebaseFirestoreSettings
import com.google.firebase.firestore.MetadataChanges
import com.google.firebase.firestore.PersistentCacheSettings
import com.google.firebase.firestore.Query
import com.google.firebase.firestore.SetOptions
import com.google.firebase.firestore.Source
import com.taakeed.ops.domain.EgyptDomain
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.tasks.await
import java.util.Date

data class CloudWorkspace(
    val id: String = "",
    val name: String = "",
    val description: String = "",
    val color: String = "#0F6B54",
    val ownerUid: String = "",
    val memberCount: Int = 1,
    val hasPendingWrites: Boolean = false
)

data class CloudMember(
    val uid: String = "",
    val email: String = "",
    val fullName: String = "",
    val roleCode: String = "viewer",
    val permissions: List<String> = emptyList(),
    val shift: String = "morning",
    val isActive: Boolean = true
)

data class CloudOrder(
    val id: String = "",
    val workspaceId: String = "",
    val externalOrderId: String = "",
    val customerName: String = "",
    val phoneRaw: String = "",
    val phoneNormalized: String = "",
    val governorate: String = "",
    val address: String = "",
    val offerName: String = "",
    val quantity: Int = 1,
    val orderValue: Double = 0.0,
    val statusCode: String = "new",
    val notes: String = "",
    val orderDate: String = "",
    val assignedUid: String = "",
    val assignedName: String = "",
    val version: Long = 1L,
    val isDuplicateLocked: Boolean = false,
    val hasDataIssues: Boolean = false,
    val lockedByUid: String? = null,
    val lockedByName: String = "",
    val hasPendingWrites: Boolean = false,
    val fromCache: Boolean = false
)

data class CloudActivity(
    val id: String = "",
    val eventType: String = "",
    val entityType: String = "",
    val entityId: String = "",
    val actorUid: String = "",
    val actorName: String = "",
    val changedFields: List<String> = emptyList(),
    val sourcePlatform: String = "android"
)

data class CloudTask(
    val id: String = "",
    val title: String = "",
    val description: String = "",
    val status: String = "open",
    val assignedUid: String = "",
    val assignedName: String = "",
    val orderId: String = "",
    val dueDate: String = ""
)

data class AiConversation(
    val id: String = "",
    val title: String = "محادثة جديدة",
    val userUid: String = "",
    val workspaceId: String = ""
)

data class AiChatMessage(
    val id: String = "",
    val role: String = "assistant",
    val text: String = "",
    val references: List<String> = emptyList()
)

data class CloudOrderResult(
    val orderId: String,
    val isDuplicate: Boolean,
    val queuedOffline: Boolean
)

class FirebaseCloudRepository(
    val auth: FirebaseAuth = FirebaseAuth.getInstance(),
    val db: FirebaseFirestore = FirebaseFirestore.getInstance()
) {
    init {
        val settings = FirebaseFirestoreSettings.Builder()
            .setLocalCacheSettings(
                PersistentCacheSettings.newBuilder()
                    .setSizeBytes(100L * 1024L * 1024L)
                    .build()
            )
            .build()
        db.firestoreSettings = settings
    }

    private fun isOfflineFailure(e: Exception): Boolean {
        if (e is FirebaseFirestoreException) {
            return e.code == FirebaseFirestoreException.Code.UNAVAILABLE ||
                e.code == FirebaseFirestoreException.Code.FAILED_PRECONDITION
        }
        val msg = e.message.orEmpty().lowercase()
        return msg.contains("offline") || msg.contains("unavailable")
    }

    // Matches hardened firestore.rules operational event schema 1:1
    private fun buildEvent(
        wsId: String,
        user: FirebaseUser,
        eventType: String,
        entityType: String,
        entityId: String,
        previousState: Map<String, Any?>? = null,
        newState: Map<String, Any?>? = null,
        changedFields: List<String> = emptyList(),
        sourcePlatform: String = "android",
        operationStatus: String = "success"
    ): HashMap<String, Any?> = hashMapOf(
        "workspace_id" to wsId,
        "actor_uid" to user.uid,
        "actor_name" to (user.displayName ?: user.email.orEmpty()),
        "event_type" to eventType,
        "entity_type" to entityType,
        "entity_id" to entityId,
        "previous_state" to previousState,
        "new_state" to newState,
        "changed_fields" to changedFields,
        "source_platform" to sourcePlatform,
        "operation_status" to operationStatus,
        "trust_level" to "client_attested",
        "created_at" to FieldValue.serverTimestamp()
    )

    suspend fun ensureUserProfile(user: FirebaseUser) {
        val emailLower = (user.email ?: "").trim().lowercase()
        db.collection("users").document(user.uid).set(
            hashMapOf(
                "uid" to user.uid,
                "email" to emailLower,
                "full_name" to (user.displayName ?: emailLower.substringBefore("@")),
                "photo_url" to (user.photoUrl?.toString() ?: ""),
                "is_active" to true,
                "last_seen_at" to FieldValue.serverTimestamp()
            ),
            SetOptions.merge()
        ).await()
    }

    suspend fun createWorkspace(name: String, description: String = "", color: String = "#0F6B54"): String {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val cleanName = name.trim()
        require(cleanName.length >= 2) { "اسم مساحة العمل يجب أن يكون حرفين على الأقل" }
        val emailLower = (user.email ?: "").trim().lowercase()
        val wsRef = db.collection("workspaces").document()
        val memRef = wsRef.collection("members").document(user.uid)
        val actRef = wsRef.collection("activities").document()

        val batch = db.batch()
        batch.set(wsRef, hashMapOf(
            "name" to cleanName,
            "description" to description.trim(),
            "color" to color,
            "icon" to "briefcase",
            "owner_uid" to user.uid,
            "member_uids" to listOf(user.uid),
            "is_pinned" to false,
            "is_archived" to false,
            "workflow_settings" to mapOf("dup_window_days" to 5, "default_box_price" to 999, "lock_ttl_seconds" to 300),
            "created_at" to FieldValue.serverTimestamp(),
            "updated_at" to FieldValue.serverTimestamp()
        ))
        batch.set(memRef, hashMapOf(
            "uid" to user.uid,
            "email" to emailLower,
            "full_name" to (user.displayName ?: emailLower),
            "role_code" to "owner",
            "permissions" to EgyptDomain.OWNER_PERMISSIONS,
            "shift" to "morning",
            "is_active" to true,
            "added_by" to user.uid,
            "created_at" to FieldValue.serverTimestamp()
        ))
        batch.set(actRef, buildEvent(
            wsId = wsRef.id, user = user, eventType = "workspace.create", entityType = "workspace",
            entityId = wsRef.id, newState = mapOf("name" to cleanName), changedFields = listOf("name", "owner_uid")
        ))
        batch.commit()
        return wsRef.id
    }

    suspend fun claimWorkspaceInvite(workspaceId: String) {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val emailLower = (user.email ?: "").trim().lowercase()
        val wsRef = db.collection("workspaces").document(workspaceId.trim())
        val invRef = wsRef.collection("invites").document(emailLower)
        val memRef = wsRef.collection("members").document(user.uid)
        val actRef = wsRef.collection("activities").document()

        db.runTransaction { tx ->
            val invSnap = tx.get(invRef)
            if (!invSnap.exists() || invSnap.getString("status") != "pending") {
                throw IllegalStateException("لا توجد دعوة نشطة لهذا البريد في مساحة العمل المحددة.")
            }
            val roleCode = invSnap.getString("role_code") ?: "agent"
            if (roleCode == "owner") throw IllegalStateException("دعوة غير صالحة")
            val perms = invSnap.get("permissions") as? List<*> ?: listOf("workspace.view", "orders.view", "orders.edit", "reports.view")
            val shift = invSnap.getString("shift") ?: "morning"
            val invitedBy = invSnap.getString("invited_by").orEmpty()

            tx.set(memRef, hashMapOf(
                "uid" to user.uid,
                "email" to emailLower,
                "full_name" to (user.displayName ?: emailLower),
                "role_code" to roleCode,
                "permissions" to perms,
                "shift" to shift,
                "is_active" to true,
                "added_by" to invitedBy,
                "created_at" to FieldValue.serverTimestamp()
            ))
            tx.update(wsRef, mapOf("member_uids" to FieldValue.arrayUnion(user.uid), "updated_at" to FieldValue.serverTimestamp()))
            tx.update(invRef, mapOf("status" to "accepted", "accepted_by_uid" to user.uid, "accepted_at" to FieldValue.serverTimestamp()))
            tx.set(actRef, buildEvent(
                wsId = workspaceId.trim(), user = user, eventType = "member.join", entityType = "member",
                entityId = user.uid, newState = mapOf("role_code" to roleCode, "email" to emailLower),
                changedFields = listOf("role_code", "is_active")
            ))
        }.await()
    }

    fun observeWorkspaces(uid: String): Flow<List<CloudWorkspace>> = callbackFlow {
        val reg = db.collection("workspaces")
            .whereArrayContains("member_uids", uid)
            .addSnapshotListener(MetadataChanges.INCLUDE) { snap, err ->
                if (err != null) return@addSnapshotListener
                val items = snap?.documents?.mapNotNull { d ->
                    if (d.getBoolean("is_archived") == true) return@mapNotNull null
                    val members = d.get("member_uids") as? List<*> ?: emptyList<Any>()
                    CloudWorkspace(
                        id = d.id,
                        name = d.getString("name").orEmpty(),
                        description = d.getString("description").orEmpty(),
                        color = d.getString("color") ?: "#0F6B54",
                        ownerUid = d.getString("owner_uid").orEmpty(),
                        memberCount = members.size,
                        hasPendingWrites = d.metadata.hasPendingWrites()
                    )
                } ?: emptyList()
                trySend(items)
            }
        awaitClose { reg.remove() }
    }

    fun observeMyMember(workspaceId: String, uid: String): Flow<CloudMember?> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId).collection("members").document(uid)
            .addSnapshotListener { d, err ->
                if (err != null) return@addSnapshotListener
                if (d == null || !d.exists()) { trySend(null); return@addSnapshotListener }
                val perms = (d.get("permissions") as? List<*>)?.mapNotNull { it?.toString() } ?: emptyList()
                trySend(CloudMember(
                    uid = d.getString("uid") ?: uid,
                    email = d.getString("email").orEmpty(),
                    fullName = d.getString("full_name").orEmpty(),
                    roleCode = d.getString("role_code") ?: "viewer",
                    permissions = perms,
                    shift = d.getString("shift") ?: "morning",
                    isActive = d.getBoolean("is_active") ?: false
                ))
            }
        awaitClose { reg.remove() }
    }

    fun observeOrders(workspaceId: String): Flow<List<CloudOrder>> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId)
            .collection("orders")
            .orderBy("order_date", Query.Direction.DESCENDING)
            .limit(300)
            .addSnapshotListener(MetadataChanges.INCLUDE) { snap, err ->
                if (err != null) return@addSnapshotListener
                val items = snap?.documents?.map { d ->
                    CloudOrder(
                        id = d.id,
                        workspaceId = workspaceId,
                        externalOrderId = d.getString("external_order_id").orEmpty(),
                        customerName = d.getString("customer_name").orEmpty(),
                        phoneRaw = d.getString("phone_raw").orEmpty(),
                        phoneNormalized = d.getString("phone_normalized").orEmpty(),
                        governorate = d.getString("governorate").orEmpty(),
                        address = d.getString("address").orEmpty(),
                        offerName = d.getString("offer_name").orEmpty(),
                        quantity = (d.getLong("quantity") ?: 1L).toInt(),
                        orderValue = d.getDouble("order_value") ?: 0.0,
                        statusCode = d.getString("status_code") ?: "new",
                        notes = d.getString("notes").orEmpty(),
                        orderDate = d.getString("order_date").orEmpty(),
                        assignedUid = d.getString("assigned_uid").orEmpty(),
                        assignedName = d.getString("assigned_name").orEmpty(),
                        version = d.getLong("version") ?: 1L,
                        isDuplicateLocked = d.getBoolean("is_duplicate_locked") ?: false,
                        hasDataIssues = d.getBoolean("has_data_issues") ?: false,
                        lockedByUid = d.getString("locked_by_uid"),
                        lockedByName = d.getString("locked_by_name").orEmpty(),
                        hasPendingWrites = d.metadata.hasPendingWrites(),
                        fromCache = d.metadata.isFromCache
                    )
                } ?: emptyList()
                trySend(items)
            }
        awaitClose { reg.remove() }
    }

    fun observeActivities(workspaceId: String): Flow<List<CloudActivity>> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId)
            .collection("activities")
            .orderBy("created_at", Query.Direction.DESCENDING)
            .limit(80)
            .addSnapshotListener { snap, err ->
                if (err != null) return@addSnapshotListener
                val items = snap?.documents?.map { d ->
                    CloudActivity(
                        id = d.id,
                        eventType = d.getString("event_type") ?: d.getString("action").orEmpty(),
                        entityType = d.getString("entity_type") ?: "order",
                        entityId = d.getString("entity_id") ?: d.getString("order_id").orEmpty(),
                        actorUid = d.getString("actor_uid").orEmpty(),
                        actorName = d.getString("actor_name").orEmpty(),
                        changedFields = (d.get("changed_fields") as? List<*>)?.mapNotNull { it?.toString() } ?: emptyList(),
                        sourcePlatform = d.getString("source_platform") ?: "android"
                    )
                } ?: emptyList()
                trySend(items)
            }
        awaitClose { reg.remove() }
    }

    fun observeTasks(workspaceId: String): Flow<List<CloudTask>> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId)
            .collection("tasks")
            .limit(100)
            .addSnapshotListener { snap, err ->
                if (err != null) return@addSnapshotListener
                val items = snap?.documents?.map { d ->
                    CloudTask(
                        id = d.id,
                        title = d.getString("title").orEmpty(),
                        description = d.getString("description").orEmpty(),
                        status = d.getString("status") ?: "open",
                        assignedUid = d.getString("assigned_uid").orEmpty(),
                        assignedName = d.getString("assigned_name").orEmpty(),
                        orderId = d.getString("order_id").orEmpty(),
                        dueDate = d.getString("due_date").orEmpty()
                    )
                } ?: emptyList()
                trySend(items)
            }
        awaitClose { reg.remove() }
    }

    // ---------- Per-User Persistent AI Conversations ----------
    fun observeAiConversations(workspaceId: String, uid: String): Flow<List<AiConversation>> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId)
            .collection("ai_conversations")
            .whereEqualTo("user_uid", uid)
            .orderBy("updated_at", Query.Direction.DESCENDING)
            .limit(30)
            .addSnapshotListener { snap, err ->
                if (err != null) return@addSnapshotListener
                trySend(snap?.documents?.map { d ->
                    AiConversation(
                        id = d.id,
                        title = d.getString("title") ?: "محادثة جديدة",
                        userUid = d.getString("user_uid") ?: uid,
                        workspaceId = workspaceId
                    )
                } ?: emptyList())
            }
        awaitClose { reg.remove() }
    }

    fun observeAiMessages(workspaceId: String, conversationId: String): Flow<List<AiChatMessage>> = callbackFlow {
        val reg = db.collection("workspaces").document(workspaceId)
            .collection("ai_conversations").document(conversationId)
            .collection("messages")
            .orderBy("created_at", Query.Direction.ASCENDING)
            .limit(100)
            .addSnapshotListener { snap, err ->
                if (err != null) return@addSnapshotListener
                trySend(snap?.documents?.map { d ->
                    AiChatMessage(
                        id = d.id,
                        role = d.getString("role") ?: "assistant",
                        text = d.getString("text").orEmpty(),
                        references = (d.get("references") as? List<*>)?.mapNotNull { it?.toString() } ?: emptyList()
                    )
                } ?: emptyList())
            }
        awaitClose { reg.remove() }
    }

    suspend fun createAiConversation(workspaceId: String, title: String = "محادثة جديدة"): String {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val ref = db.collection("workspaces").document(workspaceId).collection("ai_conversations").document()
        ref.set(hashMapOf(
            "workspace_id" to workspaceId,
            "user_uid" to user.uid,
            "title" to title.take(60),
            "created_at" to FieldValue.serverTimestamp(),
            "updated_at" to FieldValue.serverTimestamp()
        )).await()
        return ref.id
    }

    suspend fun appendAiMessage(
        workspaceId: String,
        conversationId: String,
        role: String,
        text: String,
        references: List<String> = emptyList(),
        titleIfFirst: String? = null
    ) {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val convRef = db.collection("workspaces").document(workspaceId).collection("ai_conversations").document(conversationId)
        val msgRef = convRef.collection("messages").document()
        val batch = db.batch()
        batch.set(msgRef, hashMapOf(
            "workspace_id" to workspaceId,
            "user_uid" to user.uid,
            "role" to role,
            "text" to text,
            "references" to references.take(20),
            "created_at" to FieldValue.serverTimestamp()
        ))
        val patch = hashMapOf<String, Any>("updated_at" to FieldValue.serverTimestamp())
        if (!titleIfFirst.isNullOrBlank()) patch["title"] = titleIfFirst.take(60)
        batch.update(convRef, patch)
        batch.commit()
    }

    suspend fun deleteAiConversation(workspaceId: String, conversationId: String) {
        val convRef = db.collection("workspaces").document(workspaceId).collection("ai_conversations").document(conversationId)
        val msgs = convRef.collection("messages").get().await()
        val batch = db.batch()
        msgs.documents.forEach { batch.delete(it.reference) }
        batch.delete(convRef)
        batch.commit().await()
    }

    // ---------- Offline-Safe Order Updates, Creation & Tasks ----------
    suspend fun updateOrderStatusTransactional(
        workspaceId: String,
        order: CloudOrder,
        newStatus: String,
        notes: String? = null,
        sourcePlatform: String = "android"
    ): Boolean {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        if (order.isDuplicateLocked) throw IllegalStateException("الأوردر مقفل تلقائيًا كمكرر")
        val wsRef = db.collection("workspaces").document(workspaceId)
        val orderRef = wsRef.collection("orders").document(order.id)
        val actRef = wsRef.collection("activities").document()

        return try {
            db.runTransaction { tx ->
                val snap = tx.get(orderRef)
                if (!snap.exists()) throw IllegalStateException("الأوردر غير موجود")
                if (snap.getBoolean("is_duplicate_locked") == true) throw IllegalStateException("الأوردر مقفل تلقائيًا كمكرر")
                val lockedBy = snap.getString("locked_by_uid")
                val lockExp = snap.getTimestamp("lock_expires_at")
                if (!lockedBy.isNullOrBlank() && lockedBy != user.uid && lockExp != null && lockExp.toDate().after(Date())) {
                    throw IllegalStateException("تعارض: الأوردر محجوز قيد المعالجة بواسطة موظف آخر")
                }
                val curVer = snap.getLong("version") ?: 1L
                if (curVer != order.version) throw IllegalStateException("تعارض نسخة: تم تحديث الأوردر من جهاز آخر")
                val oldStatus = snap.getString("status_code") ?: "new"
                val phoneKey = snap.getString("phone_normalized").orEmpty()
                val nextVer = curVer + 1L

                val updates = hashMapOf<String, Any?>(
                    "status_code" to newStatus,
                    "version" to nextVer,
                    "locked_by_uid" to null,
                    "locked_by_name" to "",
                    "lock_expires_at" to null,
                    "updated_at" to FieldValue.serverTimestamp()
                )
                val changed = mutableListOf("status_code")
                if (notes != null) { updates["notes"] = notes.trim(); changed.add("notes") }
                tx.update(orderRef, updates)

                val confDelta = (if (newStatus == "confirmed") 1L else 0L) - (if (oldStatus == "confirmed") 1L else 0L)
                val rejDelta = (if (newStatus == "rejected") 1L else 0L) - (if (oldStatus == "rejected") 1L else 0L)
                if (phoneKey.isNotBlank() && (confDelta != 0L || rejDelta != 0L)) {
                    tx.set(wsRef.collection("customers").document(phoneKey), hashMapOf(
                        "workspace_id" to workspaceId, "phone_normalized" to phoneKey,
                        "confirmed_orders" to FieldValue.increment(confDelta),
                        "rejected_orders" to FieldValue.increment(rejDelta),
                        "last_order_at" to FieldValue.serverTimestamp()
                    ), SetOptions.merge())
                }
                tx.set(actRef, buildEvent(
                    wsId = workspaceId, user = user, eventType = "order.status_change", entityType = "order",
                    entityId = order.id, previousState = mapOf("status_code" to oldStatus, "version" to curVer),
                    newState = mapOf("status_code" to newStatus, "version" to nextVer),
                    changedFields = changed, sourcePlatform = sourcePlatform, operationStatus = "success"
                ))
            }.await()
            false
        } catch (e: Exception) {
            if (!isOfflineFailure(e)) throw e
            val nextVer = order.version + 1L
            val batch = db.batch()
            val updates = hashMapOf<String, Any?>(
                "status_code" to newStatus, "version" to nextVer,
                "locked_by_uid" to null, "locked_by_name" to "", "lock_expires_at" to null,
                "updated_at" to FieldValue.serverTimestamp()
            )
            if (notes != null) updates["notes"] = notes.trim()
            batch.update(orderRef, updates)
            batch.set(actRef, buildEvent(
                wsId = workspaceId, user = user, eventType = "order.status_change", entityType = "order",
                entityId = order.id, previousState = mapOf("status_code" to order.statusCode, "version" to order.version),
                newState = mapOf("status_code" to newStatus, "version" to nextVer),
                changedFields = listOf("status_code"), sourcePlatform = "android_offline", operationStatus = "queued_offline"
            ))
            batch.commit()
            true
        }
    }

    suspend fun createOrderAtomic(
        workspaceId: String,
        customerName: String,
        phoneRaw: String,
        governorate: String,
        address: String,
        offerName: String,
        quantity: Int,
        orderValue: Double,
        orderDate: String,
        sourcePlatform: String = "android"
    ): CloudOrderResult {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val (phoneNorm, _) = EgyptDomain.normalizeEgyptPhone(phoneRaw)
        val (govNorm, govFixed) = EgyptDomain.normalizeGovernorate(governorate)
        val safeQty = quantity.coerceAtLeast(1)
        val issues = EgyptDomain.validateOrderFields(customerName, phoneRaw, govNorm, address, safeQty, orderValue)
        val sigKey = EgyptDomain.duplicateSignatureKey(phoneRaw, offerName, safeQty, orderValue, orderDate)

        val wsRef = db.collection("workspaces").document(workspaceId)
        val dedupRef = wsRef.collection("dedup_keys").document(sigKey)
        val orderRef = wsRef.collection("orders").document()
        val custRef = if (phoneNorm.isNotBlank()) wsRef.collection("customers").document(phoneNorm) else null
        val actRef = wsRef.collection("activities").document()

        fun buildOrderMap(isDup: Boolean): HashMap<String, Any?> = hashMapOf(
            "workspace_id" to workspaceId,
            "customer_name" to customerName.trim(),
            "phone_raw" to phoneRaw.trim(),
            "phone_normalized" to phoneNorm,
            "governorate" to govNorm,
            "governorate_orig" to if (govFixed) governorate.trim() else "",
            "address" to address.trim(),
            "offer_name" to offerName.trim(),
            "quantity" to safeQty,
            "order_value" to orderValue,
            "source" to "android_app",
            "order_date" to orderDate,
            "status_code" to if (isDup) "duplicate" else "new",
            "assigned_uid" to user.uid,
            "assigned_name" to (user.displayName ?: user.email.orEmpty()),
            "priority" to 2,
            "notes" to "",
            "attempts_count" to 0,
            "is_duplicate_locked" to isDup,
            "duplicate_signature" to sigKey,
            "has_data_issues" to (!isDup && issues.isNotEmpty()),
            "data_issues" to issues,
            "locked_by_uid" to null,
            "locked_by_name" to "",
            "lock_expires_at" to null,
            "version" to 1L,
            "created_at" to FieldValue.serverTimestamp(),
            "updated_at" to FieldValue.serverTimestamp()
        )

        fun buildCustomerMap(): HashMap<String, Any> = hashMapOf(
            "workspace_id" to workspaceId,
            "phone_normalized" to phoneNorm,
            "display_name" to customerName.trim(),
            "governorate" to govNorm,
            "total_orders" to FieldValue.increment(1L),
            "confirmed_orders" to FieldValue.increment(0L),
            "rejected_orders" to FieldValue.increment(0L),
            "last_order_at" to FieldValue.serverTimestamp()
        )

        return try {
            val isDup = db.runTransaction { tx ->
                val dup = tx.get(dedupRef).exists()
                val orderMap = buildOrderMap(dup)
                tx.set(orderRef, orderMap)
                if (!dup) tx.set(dedupRef, mapOf("workspace_id" to workspaceId, "order_id" to orderRef.id, "created_at" to FieldValue.serverTimestamp()))
                if (custRef != null) tx.set(custRef, buildCustomerMap(), SetOptions.merge())
                tx.set(actRef, buildEvent(
                    wsId = workspaceId, user = user,
                    eventType = if (dup) "order.create_duplicate_locked" else "order.create",
                    entityType = "order", entityId = orderRef.id,
                    newState = mapOf("customer_name" to customerName.trim(), "status_code" to orderMap["status_code"]),
                    changedFields = listOf("customer_name", "phone_normalized", "status_code"),
                    sourcePlatform = sourcePlatform
                ))
                dup
            }.await()
            CloudOrderResult(orderRef.id, isDup, queuedOffline = false)
        } catch (e: Exception) {
            if (!isOfflineFailure(e)) throw e
            val localDup = try { dedupRef.get(Source.CACHE).await().exists() } catch (_: Exception) { false }
            val orderMap = buildOrderMap(localDup)
            val batch = db.batch()
            batch.set(orderRef, orderMap)
            if (!localDup) batch.set(dedupRef, mapOf("workspace_id" to workspaceId, "order_id" to orderRef.id, "created_at" to FieldValue.serverTimestamp()))
            if (custRef != null) batch.set(custRef, buildCustomerMap(), SetOptions.merge())
            batch.set(actRef, buildEvent(
                wsId = workspaceId, user = user,
                eventType = if (localDup) "order.create_duplicate_locked" else "order.create",
                entityType = "order", entityId = orderRef.id,
                newState = mapOf("customer_name" to customerName.trim(), "status_code" to orderMap["status_code"]),
                changedFields = listOf("customer_name", "phone_normalized", "status_code"),
                sourcePlatform = "android_offline", operationStatus = "queued_offline"
            ))
            batch.commit()
            CloudOrderResult(orderRef.id, localDup, queuedOffline = true)
        }
    }

    suspend fun createTask(workspaceId: String, title: String, description: String = "", orderId: String = "", dueDate: String = "", sourcePlatform: String = "android"): String {
        val user = auth.currentUser ?: throw IllegalStateException("مطلوب تسجيل الدخول أولاً")
        val wsRef = db.collection("workspaces").document(workspaceId)
        val taskRef = wsRef.collection("tasks").document()
        val batch = db.batch()
        batch.set(taskRef, hashMapOf(
            "workspace_id" to workspaceId,
            "title" to title.trim(),
            "description" to description.trim(),
            "status" to "open",
            "priority" to 2,
            "assigned_uid" to user.uid,
            "assigned_name" to (user.displayName ?: user.email.orEmpty()),
            "order_id" to orderId,
            "due_date" to dueDate,
            "created_by_uid" to user.uid,
            "created_at" to FieldValue.serverTimestamp(),
            "updated_at" to FieldValue.serverTimestamp()
        ))
        batch.set(wsRef.collection("activities").document(), buildEvent(
            wsId = workspaceId, user = user, eventType = "task.create", entityType = "task",
            entityId = taskRef.id, newState = mapOf("title" to title.trim(), "status" to "open"),
            changedFields = listOf("title", "status"), sourcePlatform = sourcePlatform
        ))
        batch.commit().await()
        return taskRef.id
    }
}
