// Taakeed Ops v2.2.0 — Hardened Firebase Spark Cloud Engine + App Check + Centralized Event System
// Services (100% Spark-compatible):
//   - Firebase Auth (Google Sign-In / Gmail — zero unnecessary Gmail/Drive OAuth scopes)
//   - Cloud Firestore (Real-Time onSnapshot + Multi-Tab IndexedDB Offline Cache + Atomic Transactions/Batches)
//   - Firebase App Check (reCAPTCHA v3 when configured)
//   - Firebase AI Logic SDK (initialized via taakeed-ai.js using the same Firebase App instance)

import { initializeApp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";
import {
  initializeAppCheck,
  ReCaptchaV3Provider
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app-check.js";
import {
  getAuth,
  GoogleAuthProvider,
  signInWithPopup,
  signInWithRedirect,
  signOut,
  onAuthStateChanged
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";
import {
  initializeFirestore,
  persistentLocalCache,
  persistentMultipleTabManager,
  collection,
  doc,
  getDoc,
  getDocs,
  setDoc,
  updateDoc,
  deleteDoc,
  query,
  where,
  orderBy,
  limit,
  onSnapshot,
  runTransaction,
  writeBatch,
  serverTimestamp,
  Timestamp,
  arrayUnion,
  increment
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";

import { FIREBASE_CONFIG, APP_CHECK_CONFIG, isFirebaseConfigured, isAppCheckConfigured, resolveFirebaseConfig } from "../firebase-config.js";
import {
  SYSTEM_ROLE_PERMISSIONS,
  normalizeEgyptPhone,
  normalizeGovernorate,
  validateOrderFields,
  duplicateSignatureKey,
  parseNum
} from "./egypt-domain.js";

export const ROLE_RANK = {
  owner: 60,
  admin: 50,
  supervisor: 40,
  team_leader: 30,
  agent: 20,
  viewer: 10
};

function isOfflineError(err) {
  const code = String(err?.code || "").toLowerCase();
  const msg = String(err?.message || "").toLowerCase();
  return !navigator.onLine || code === "unavailable" || code === "failed-precondition" || msg.includes("offline") || msg.includes("unavailable");
}

export function buildOperationalEvent({
  wsId,
  actorUser,
  eventType,
  entityType,
  entityId,
  previousState = null,
  newState = null,
  changedFields = [],
  sourcePlatform = "web",
  operationStatus = "success"
}) {
  return {
    workspace_id: wsId,
    actor_uid: actorUser.uid,
    actor_name: actorUser.displayName || actorUser.email || actorUser.uid,
    event_type: eventType,
    entity_type: entityType,
    entity_id: String(entityId || ""),
    previous_state: previousState,
    new_state: newState,
    changed_fields: Array.isArray(changedFields) ? changedFields : [],
    source_platform: sourcePlatform,
    operation_status: operationStatus,
    trust_level: "client_attested",
    created_at: serverTimestamp()
  };
}

export class TaakeedCloudEngine {
  constructor() {
    this.configured = false;
    this.configSource = "unconfigured";
    this.appCheckEnabled = false;
    this.app = null;
    this.auth = null;
    this.db = null;
    this.provider = null;
    this.unsubs = new Map();
    if (isFirebaseConfigured(FIREBASE_CONFIG)) {
      this._bootstrapApp(FIREBASE_CONFIG, "static_config");
    }
  }

  _bootstrapApp(cfg, source) {
    if (this.app) return true;
    this.app = initializeApp(cfg);
    if (isAppCheckConfigured(APP_CHECK_CONFIG)) {
      try {
        initializeAppCheck(this.app, {
          provider: new ReCaptchaV3Provider(APP_CHECK_CONFIG.recaptchaV3SiteKey),
          isTokenAutoRefreshEnabled: true
        });
        this.appCheckEnabled = true;
      } catch (_) {
        this.appCheckEnabled = false;
      }
    }
    this.auth = getAuth(this.app);
    this.db = initializeFirestore(this.app, {
      localCache: persistentLocalCache({ tabManager: persistentMultipleTabManager() })
    });
    this.provider = new GoogleAuthProvider();
    // Minimal default identity scopes only — NEVER requests Gmail inbox or Google Drive access
    this.provider.setCustomParameters({ prompt: "select_account" });
    this.configured = true;
    this.configSource = source;
    return true;
  }

  async init() {
    if (this.configured) return true;
    const { config, source } = await resolveFirebaseConfig();
    if (config) {
      return this._bootstrapApp(config, source);
    }
    return false;
  }

  onAuthChange(cb) {
    if (!this.configured) { cb(null); return () => {}; }
    return onAuthStateChanged(this.auth, async (user) => {
      if (user) {
        try { await this.ensureUserProfile(user); } catch (_) {}
      }
      cb(user);
    });
  }

  async signInWithGoogle() {
    if (!this.configured) throw new Error("أضف إعدادات مشروع Firebase في frontend/firebase-config.js أولاً.");
    try {
      const res = await signInWithPopup(this.auth, this.provider);
      await this.ensureUserProfile(res.user);
      return res.user;
    } catch (e) {
      if (e?.code === "auth/popup-blocked") {
        await signInWithRedirect(this.auth, this.provider);
        return null;
      }
      throw e;
    }
  }

  async signOutUser() {
    this.clearListeners();
    if (this.auth) await signOut(this.auth);
  }

  clearListeners() {
    for (const unsub of this.unsubs.values()) {
      try { unsub(); } catch (_) {}
    }
    this.unsubs.clear();
  }

  setListener(key, unsub) {
    if (this.unsubs.has(key)) {
      try { this.unsubs.get(key)(); } catch (_) {}
    }
    this.unsubs.set(key, unsub);
  }

  async ensureUserProfile(user) {
    const uRef = doc(this.db, "users", user.uid);
    const emailLower = (user.email || "").trim().toLowerCase();
    await setDoc(uRef, {
      uid: user.uid,
      email: emailLower,
      full_name: user.displayName || emailLower.split("@")[0],
      photo_url: user.photoURL || "",
      is_active: true,
      shift: "morning",
      last_seen_at: serverTimestamp()
    }, { merge: true });
  }

  // ---------- Real-Time Workspaces Listener ----------
  subscribeWorkspaces(uid, onData, onError) {
    const q = query(collection(this.db, "workspaces"), where("member_uids", "array-contains", uid));
    const unsub = onSnapshot(q, { includeMetadataChanges: true }, (snap) => {
      const items = snap.docs
        .map(d => ({ id: d.id, ...d.data(), _pending: d.metadata.hasPendingWrites, _fromCache: d.metadata.fromCache }))
        .filter(w => !w.is_archived)
        .sort((a, b) => Number(Boolean(b.is_pinned)) - Number(Boolean(a.is_pinned)));
      onData(items, { fromCache: snap.metadata.fromCache, hasPendingWrites: snap.metadata.hasPendingWrites });
    }, onError);
    this.setListener("workspaces", unsub);
    return unsub;
  }

  async createWorkspace(user, { name, description = "", color = "#0F6B54", sheetUrl = "" }) {
    const wsRef = doc(collection(this.db, "workspaces"));
    const memRef = doc(this.db, "workspaces", wsRef.id, "members", user.uid);
    const actRef = doc(collection(this.db, "workspaces", wsRef.id, "activities"));
    const emailLower = (user.email || "").toLowerCase();
    const batch = writeBatch(this.db);
    batch.set(wsRef, {
      name: String(name || "").trim(),
      description: String(description || "").trim(),
      color,
      icon: "briefcase",
      owner_uid: user.uid,
      member_uids: [user.uid],
      is_pinned: false,
      is_archived: false,
      workflow_settings: { dup_window_days: 5, default_box_price: 999, lock_ttl_seconds: 300 },
      security_config: { app_check_recommended: true, require_ai_write_confirmation: true },
      sheet_connection: sheetUrl ? { apps_script_url: sheetUrl.trim(), status: "configured" } : null,
      created_at: serverTimestamp(),
      updated_at: serverTimestamp()
    });
    batch.set(memRef, {
      uid: user.uid,
      email: emailLower,
      full_name: user.displayName || emailLower,
      role_code: "owner",
      permissions: SYSTEM_ROLE_PERMISSIONS.owner,
      shift: "morning",
      is_active: true,
      added_by: user.uid,
      created_at: serverTimestamp()
    });
    batch.set(actRef, buildOperationalEvent({
      wsId: wsRef.id,
      actorUser: user,
      eventType: "workspace.create",
      entityType: "workspace",
      entityId: wsRef.id,
      newState: { name: String(name || "").trim() },
      changedFields: ["name", "owner_uid"],
      sourcePlatform: navigator.onLine ? "web" : "web_offline",
      operationStatus: navigator.onLine ? "success" : "queued_offline"
    }));
    await batch.commit();
    return wsRef.id;
  }

  // ---------- Invitations, Role Hierarchy & Explicit Ownership Transfer ----------
  async inviteMemberByGmail(wsId, actorUser, actorMember, { email, role_code = "agent", shift = "morning" }) {
    const emailLower = String(email || "").trim().toLowerCase();
    if (!emailLower.includes("@")) throw new Error("أدخل بريد Gmail صحيحًا");
    if (role_code === "owner") throw new Error("لا يمكن دعوة عضو بدور مالك مباشرة؛ استخدم نقل الملكية الصريح.");
    const myRank = ROLE_RANK[actorMember?.role_code] || 0;
    const targetRank = ROLE_RANK[role_code] || 0;
    if (targetRank <= 0 || targetRank >= myRank) {
      throw new Error("لا يمكنك إصدار دعوة بدور مساوٍ أو أعلى من دورك الحالي.");
    }
    const perms = SYSTEM_ROLE_PERMISSIONS[role_code];
    const invRef = doc(this.db, "workspaces", wsId, "invites", emailLower);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    const batch = writeBatch(this.db);
    batch.set(invRef, {
      workspace_id: wsId,
      email: emailLower,
      role_code,
      permissions: perms,
      shift,
      status: "pending",
      invited_by: actorUser.uid,
      created_at: serverTimestamp()
    });
    batch.set(actRef, buildOperationalEvent({
      wsId, actorUser, eventType: "member.invite", entityType: "invite", entityId: emailLower,
      newState: { email: emailLower, role_code, shift }, changedFields: ["role_code", "status"],
      sourcePlatform: "web"
    }));
    await batch.commit();
    return emailLower;
  }

  async claimWorkspaceInvite(wsId, user) {
    const emailLower = (user.email || "").trim().toLowerCase();
    const wsRef = doc(this.db, "workspaces", wsId);
    const invRef = doc(this.db, "workspaces", wsId, "invites", emailLower);
    const memRef = doc(this.db, "workspaces", wsId, "members", user.uid);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    await runTransaction(this.db, async (tx) => {
      const invSnap = await tx.get(invRef);
      if (!invSnap.exists() || invSnap.data().status !== "pending") {
        throw new Error("لا توجد دعوة نشطة لهذا البريد في مساحة العمل المحددة.");
      }
      const inv = invSnap.data();
      if (inv.role_code === "owner") throw new Error("دعوة غير صالحة");
      tx.set(memRef, {
        uid: user.uid,
        email: emailLower,
        full_name: user.displayName || emailLower,
        role_code: inv.role_code,
        permissions: inv.permissions,
        shift: inv.shift || "morning",
        is_active: true,
        added_by: inv.invited_by,
        created_at: serverTimestamp()
      });
      tx.update(wsRef, { member_uids: arrayUnion(user.uid), updated_at: serverTimestamp() });
      tx.update(invRef, { status: "accepted", accepted_by_uid: user.uid, accepted_at: serverTimestamp() });
      tx.set(actRef, buildOperationalEvent({
        wsId, actorUser: user, eventType: "member.join", entityType: "member", entityId: user.uid,
        newState: { role_code: inv.role_code, email: emailLower }, changedFields: ["role_code", "is_active"]
      }));
    });
  }

  async updateMemberRole(wsId, actorUser, actorMember, targetUid, newRoleCode) {
    if (actorUser.uid === targetUid) throw new Error("لا يمكنك تعديل دورك أو صلاحياتك بنفسك.");
    if (newRoleCode === "owner") throw new Error("لنقل الملكية استخدم إجراء نقل الملكية الصريح.");
    const myRank = ROLE_RANK[actorMember?.role_code] || 0;
    const nextRank = ROLE_RANK[newRoleCode] || 0;
    if (nextRank <= 0 || nextRank >= myRank) throw new Error("لا تملك صلاحية تعيين هذا الدور.");

    const memRef = doc(this.db, "workspaces", wsId, "members", targetUid);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    await runTransaction(this.db, async (tx) => {
      const snap = await tx.get(memRef);
      if (!snap.exists()) throw new Error("العضو غير موجود");
      const cur = snap.data();
      if ((ROLE_RANK[cur.role_code] || 0) >= myRank) throw new Error("لا يمكنك تعديل عضو في نفس مستواك أو أعلى منك.");
      tx.update(memRef, {
        role_code: newRoleCode,
        permissions: SYSTEM_ROLE_PERMISSIONS[newRoleCode],
        updated_at: serverTimestamp()
      });
      tx.set(actRef, buildOperationalEvent({
        wsId, actorUser, eventType: "member.role_change", entityType: "member", entityId: targetUid,
        previousState: { role_code: cur.role_code }, newState: { role_code: newRoleCode },
        changedFields: ["role_code", "permissions"]
      }));
    });
  }

  async transferWorkspaceOwnership(wsId, currentOwnerUser, targetUid) {
    if (!targetUid || targetUid === currentOwnerUser.uid) throw new Error("اختر عضوًا نشطًا آخر لنقل الملكية إليه.");
    const wsRef = doc(this.db, "workspaces", wsId);
    const oldOwnerRef = doc(this.db, "workspaces", wsId, "members", currentOwnerUser.uid);
    const newOwnerRef = doc(this.db, "workspaces", wsId, "members", targetUid);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    await runTransaction(this.db, async (tx) => {
      const [wsSnap, oldSnap, newSnap] = await Promise.all([tx.get(wsRef), tx.get(oldOwnerRef), tx.get(newOwnerRef)]);
      if (!wsSnap.exists() || wsSnap.data().owner_uid !== currentOwnerUser.uid || oldSnap.data()?.role_code !== "owner") {
        throw new Error("فقط المالك الحالي للمساحة يمكنه نقل الملكية.");
      }
      if (!newSnap.exists() || newSnap.data().is_active !== true) {
        throw new Error("يجب أن يكون المالك الجديد عضوًا نشطًا في المساحة.");
      }
      tx.update(wsRef, { owner_uid: targetUid, updated_at: serverTimestamp() });
      tx.update(newOwnerRef, { role_code: "owner", permissions: SYSTEM_ROLE_PERMISSIONS.owner, updated_at: serverTimestamp() });
      tx.update(oldOwnerRef, { role_code: "admin", permissions: SYSTEM_ROLE_PERMISSIONS.admin, updated_at: serverTimestamp() });
      tx.set(actRef, buildOperationalEvent({
        wsId, actorUser: currentOwnerUser, eventType: "workspace.ownership_transfer", entityType: "workspace", entityId: wsId,
        previousState: { owner_uid: currentOwnerUser.uid }, newState: { owner_uid: targetUid },
        changedFields: ["owner_uid", "role_code"]
      }));
    });
  }

  // ---------- Real-Time Workspace Subcollection Listeners ----------
  subscribeWorkspaceData(wsId, uid, handlers) {
    const myMemRef = doc(this.db, "workspaces", wsId, "members", uid);
    this.setListener("myMember", onSnapshot(myMemRef, (snap) => {
      handlers.onMyMember(snap.exists() ? snap.data() : null);
    }, handlers.onError));

    const ordersQ = query(collection(this.db, "workspaces", wsId, "orders"), orderBy("order_date", "desc"), limit(500));
    this.setListener("orders", onSnapshot(ordersQ, { includeMetadataChanges: true }, (snap) => {
      const list = snap.docs.map(d => ({
        id: d.id, ...d.data(), _pending: d.metadata.hasPendingWrites, _fromCache: d.metadata.fromCache
      }));
      handlers.onOrders(list, { fromCache: snap.metadata.fromCache, hasPendingWrites: snap.metadata.hasPendingWrites });
    }, handlers.onError));

    this.setListener("members", onSnapshot(collection(this.db, "workspaces", wsId, "members"), (snap) => {
      handlers.onMembers(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, handlers.onError));

    this.setListener("customers", onSnapshot(query(collection(this.db, "workspaces", wsId, "customers"), limit(300)), (snap) => {
      handlers.onCustomers(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, handlers.onError));

    this.setListener("tasks", onSnapshot(query(collection(this.db, "workspaces", wsId, "tasks"), limit(200)), (snap) => {
      if (handlers.onTasks) handlers.onTasks(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, handlers.onError));

    const actQ = query(collection(this.db, "workspaces", wsId, "activities"), orderBy("created_at", "desc"), limit(120));
    this.setListener("activities", onSnapshot(actQ, (snap) => {
      handlers.onActivities(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, handlers.onError));
  }

  _buildOrderDoc(wsId, actorUser, rawOrder, sigKey, isDup) {
    const phoneObj = normalizeEgyptPhone(rawOrder.phone_raw || "");
    const { gov, autoFixed } = normalizeGovernorate(rawOrder.governorate || "");
    const qty = Math.max(1, Math.round(parseNum(rawOrder.quantity, 1)));
    const val = parseNum(rawOrder.order_value, 999 * qty);
    const today = rawOrder.order_date || new Date().toISOString().slice(0, 10);
    const issues = validateOrderFields({
      customer_name: rawOrder.customer_name, phone_raw: rawOrder.phone_raw,
      governorate: gov, address: rawOrder.address, quantity: qty, order_value: val
    });
    const statusCode = isDup ? "duplicate" : (rawOrder.status_code || "new");
    return {
      phoneObj, gov, statusCode,
      orderDoc: {
        workspace_id: wsId,
        external_order_id: rawOrder.external_order_id || "",
        customer_name: String(rawOrder.customer_name || "").trim(),
        phone_raw: String(rawOrder.phone_raw || "").trim(),
        phone_normalized: phoneObj.display,
        governorate: gov,
        governorate_orig: autoFixed ? String(rawOrder.governorate || "") : "",
        address: String(rawOrder.address || "").trim(),
        offer_name: String(rawOrder.offer_name || "بوكس أيام").trim(),
        quantity: qty,
        order_value: val,
        source: rawOrder.source || "cloud_web",
        order_date: today,
        status_code: statusCode,
        assigned_uid: rawOrder.assigned_uid || actorUser.uid,
        assigned_name: rawOrder.assigned_name || actorUser.displayName || actorUser.email,
        priority: Number(rawOrder.priority || 2),
        notes: String(rawOrder.notes || "").trim(),
        attempts_count: 0,
        is_duplicate_locked: isDup,
        duplicate_signature: sigKey,
        has_data_issues: !isDup && issues.length > 0,
        data_issues: issues,
        locked_by_uid: null,
        locked_by_name: "",
        lock_expires_at: null,
        version: 1,
        created_at: serverTimestamp(),
        updated_at: serverTimestamp()
      }
    };
  }

  // ---------- Offline-Safe Atomic Order Creation ----------
  async createOrderAtomic(wsId, actorUser, rawOrder, sourcePlatform = "web") {
    const qty = Math.max(1, Math.round(parseNum(rawOrder.quantity, 1)));
    const val = parseNum(rawOrder.order_value, 999 * qty);
    const today = rawOrder.order_date || new Date().toISOString().slice(0, 10);
    const sigKey = duplicateSignatureKey(rawOrder.phone_raw, rawOrder.offer_name, qty, val, today);
    const dedupRef = doc(this.db, "workspaces", wsId, "dedup_keys", sigKey);
    const orderRef = doc(collection(this.db, "workspaces", wsId, "orders"));
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));

    const commitViaBatchOffline = async () => {
      let localDup = false;
      try { localDup = (await getDoc(dedupRef)).exists(); } catch (_) {}
      const { phoneObj, gov, statusCode, orderDoc } = this._buildOrderDoc(wsId, actorUser, rawOrder, sigKey, localDup);
      const custRef = phoneObj.display ? doc(this.db, "workspaces", wsId, "customers", phoneObj.display) : null;
      const batch = writeBatch(this.db);
      batch.set(orderRef, orderDoc);
      if (!localDup) batch.set(dedupRef, { workspace_id: wsId, order_id: orderRef.id, created_at: serverTimestamp() });
      if (custRef) {
        batch.set(custRef, {
          workspace_id: wsId, phone_normalized: phoneObj.display, display_name: orderDoc.customer_name, governorate: gov,
          total_orders: increment(1), confirmed_orders: increment(statusCode === "confirmed" ? 1 : 0),
          rejected_orders: increment(statusCode === "rejected" ? 1 : 0), last_order_at: serverTimestamp()
        }, { merge: true });
      }
      batch.set(actRef, buildOperationalEvent({
        wsId, actorUser,
        eventType: localDup ? "order.create_duplicate_locked" : "order.create",
        entityType: "order", entityId: orderRef.id,
        newState: { customer_name: orderDoc.customer_name, status_code: statusCode, order_value: val },
        changedFields: ["customer_name", "phone_normalized", "status_code", "order_value"],
        sourcePlatform: "web_offline", operationStatus: "queued_offline"
      }));
      batch.commit().catch(() => {});
      return { id: orderRef.id, isDuplicate: localDup, queuedOffline: true, order: { id: orderRef.id, ...orderDoc } };
    };

    if (!navigator.onLine) return commitViaBatchOffline();

    try {
      return await runTransaction(this.db, async (tx) => {
        const isDup = (await tx.get(dedupRef)).exists();
        const { phoneObj, gov, statusCode, orderDoc } = this._buildOrderDoc(wsId, actorUser, rawOrder, sigKey, isDup);
        const custRef = phoneObj.display ? doc(this.db, "workspaces", wsId, "customers", phoneObj.display) : null;
        tx.set(orderRef, orderDoc);
        if (!isDup) tx.set(dedupRef, { workspace_id: wsId, order_id: orderRef.id, created_at: serverTimestamp() });
        if (custRef) {
          tx.set(custRef, {
            workspace_id: wsId, phone_normalized: phoneObj.display, display_name: orderDoc.customer_name, governorate: gov,
            total_orders: increment(1), confirmed_orders: increment(statusCode === "confirmed" ? 1 : 0),
            rejected_orders: increment(statusCode === "rejected" ? 1 : 0), last_order_at: serverTimestamp()
          }, { merge: true });
        }
        tx.set(actRef, buildOperationalEvent({
          wsId, actorUser,
          eventType: isDup ? "order.create_duplicate_locked" : "order.create",
          entityType: "order", entityId: orderRef.id,
          newState: { customer_name: orderDoc.customer_name, status_code: statusCode, order_value: val },
          changedFields: ["customer_name", "phone_normalized", "status_code", "order_value"],
          sourcePlatform, operationStatus: "success"
        }));
        return { id: orderRef.id, isDuplicate: isDup, queuedOffline: false, order: { id: orderRef.id, ...orderDoc } };
      });
    } catch (err) {
      if (isOfflineError(err)) return commitViaBatchOffline();
      throw err;
    }
  }

  // ---------- Offline-Safe Order Update & Assignment ----------
  async updateOrderTransactional(wsId, orderId, actorUser, updates, expectedVersion, cachedOrder = null, sourcePlatform = "web") {
    const orderRef = doc(this.db, "workspaces", wsId, "orders", orderId);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));

    const buildMutation = (cur) => {
      if (cur.is_duplicate_locked) throw new Error("الأوردر مقفل تلقائيًا كمكرر");
      const nowMs = Date.now();
      const expMs = cur.lock_expires_at?.toMillis ? cur.lock_expires_at.toMillis() : 0;
      if (cur.locked_by_uid && cur.locked_by_uid !== actorUser.uid && expMs > nowMs) {
        throw new Error(`تعارض تعديل: الأوردر محجوز بواسطة ${cur.locked_by_name || "موظف آخر"}`);
      }
      if (expectedVersion !== undefined && Number(expectedVersion) !== Number(cur.version)) {
        throw new Error("تعارض نسخة (Conflict): تم تعديل هذا الأوردر من جهاز آخر.");
      }

      const nextStatus = updates.status_code ?? cur.status_code;
      const nextNotes = updates.notes !== undefined ? String(updates.notes).trim() : (cur.notes || "");
      const nextAddr = updates.address !== undefined ? String(updates.address).trim() : (cur.address || "");
      const nextGovObj = updates.governorate !== undefined ? normalizeGovernorate(updates.governorate) : { gov: cur.governorate || "" };
      const nextQty = updates.quantity !== undefined ? Math.max(1, Math.round(parseNum(updates.quantity, cur.quantity))) : (cur.quantity || 1);
      const nextVal = updates.order_value !== undefined ? parseNum(updates.order_value, cur.order_value) : (cur.order_value || 0);
      const nextAssignedUid = updates.assigned_uid !== undefined ? updates.assigned_uid : (cur.assigned_uid || null);
      const nextAssignedName = updates.assigned_name !== undefined ? updates.assigned_name : (cur.assigned_name || "");
      const issues = validateOrderFields({
        customer_name: cur.customer_name, phone_raw: cur.phone_raw,
        governorate: nextGovObj.gov, address: nextAddr, quantity: nextQty, order_value: nextVal
      });

      const changedFields = [];
      if (nextStatus !== cur.status_code) changedFields.push("status_code");
      if (nextNotes !== (cur.notes || "")) changedFields.push("notes");
      if (nextAddr !== (cur.address || "")) changedFields.push("address");
      if (nextGovObj.gov !== (cur.governorate || "")) changedFields.push("governorate");
      if (nextQty !== (cur.quantity || 1)) changedFields.push("quantity");
      if (nextVal !== (cur.order_value || 0)) changedFields.push("order_value");
      if (nextAssignedUid !== (cur.assigned_uid || null)) changedFields.push("assigned_uid");

      const eventType = changedFields.includes("assigned_uid") && changedFields.length === 1
        ? "order.assign"
        : (changedFields.includes("status_code") ? "order.status_change" : "order.update");

      const nextVersion = Number(cur.version || 1) + 1;
      const confDelta = (nextStatus === "confirmed" ? 1 : 0) - (cur.status_code === "confirmed" ? 1 : 0);
      const rejDelta = (nextStatus === "rejected" ? 1 : 0) - (cur.status_code === "rejected" ? 1 : 0);

      return {
        nextVersion,
        orderPatch: {
          status_code: nextStatus, notes: nextNotes, address: nextAddr, governorate: nextGovObj.gov,
          quantity: nextQty, order_value: nextVal, assigned_uid: nextAssignedUid, assigned_name: nextAssignedName,
          has_data_issues: issues.length > 0, data_issues: issues,
          locked_by_uid: null, locked_by_name: "", lock_expires_at: null,
          version: nextVersion, updated_at: serverTimestamp()
        },
        custDelta: cur.phone_normalized && (confDelta !== 0 || rejDelta !== 0)
          ? { phone: cur.phone_normalized, confDelta, rejDelta } : null,
        activityDoc: buildOperationalEvent({
          wsId, actorUser, eventType, entityType: "order", entityId: orderId,
          previousState: { status_code: cur.status_code, assigned_uid: cur.assigned_uid || null, version: cur.version },
          newState: { status_code: nextStatus, assigned_uid: nextAssignedUid, notes: nextNotes, version: nextVersion },
          changedFields: changedFields.length ? changedFields : ["updated_at"],
          sourcePlatform: navigator.onLine ? sourcePlatform : "web_offline",
          operationStatus: navigator.onLine ? "success" : "queued_offline"
        })
      };
    };

    const commitOfflineBatch = async () => {
      const cur = cachedOrder || (await getDoc(orderRef)).data();
      if (!cur) throw new Error("الأوردر غير متوفر في الكاش المحلي");
      const m = buildMutation(cur);
      const batch = writeBatch(this.db);
      batch.update(orderRef, m.orderPatch);
      if (m.custDelta) {
        batch.set(doc(this.db, "workspaces", wsId, "customers", m.custDelta.phone), {
          workspace_id: wsId, phone_normalized: m.custDelta.phone,
          confirmed_orders: increment(m.custDelta.confDelta), rejected_orders: increment(m.custDelta.rejDelta),
          last_order_at: serverTimestamp()
        }, { merge: true });
      }
      batch.set(actRef, m.activityDoc);
      batch.commit().catch(() => {});
      return { version: m.nextVersion, queuedOffline: true };
    };

    if (!navigator.onLine) return commitOfflineBatch();

    try {
      const ver = await runTransaction(this.db, async (tx) => {
        const snap = await tx.get(orderRef);
        if (!snap.exists()) throw new Error("الأوردر غير موجود");
        const m = buildMutation(snap.data());
        tx.update(orderRef, m.orderPatch);
        if (m.custDelta) {
          tx.set(doc(this.db, "workspaces", wsId, "customers", m.custDelta.phone), {
            workspace_id: wsId, phone_normalized: m.custDelta.phone,
            confirmed_orders: increment(m.custDelta.confDelta), rejected_orders: increment(m.custDelta.rejDelta),
            last_order_at: serverTimestamp()
          }, { merge: true });
        }
        tx.set(actRef, m.activityDoc);
        return m.nextVersion;
      });
      return { version: ver, queuedOffline: false };
    } catch (err) {
      if (isOfflineError(err)) return commitOfflineBatch();
      throw err;
    }
  }

  async deleteOrder(wsId, orderId, actorUser, sourcePlatform = "web") {
    const batch = writeBatch(this.db);
    batch.delete(doc(this.db, "workspaces", wsId, "orders", orderId));
    batch.set(doc(collection(this.db, "workspaces", wsId, "activities")), buildOperationalEvent({
      wsId, actorUser, eventType: "order.delete", entityType: "order", entityId: orderId,
      previousState: { order_id: orderId }, newState: null, changedFields: ["deleted"],
      sourcePlatform: navigator.onLine ? sourcePlatform : "web_offline",
      operationStatus: navigator.onLine ? "success" : "queued_offline"
    }));
    if (navigator.onLine) await batch.commit();
    else batch.commit().catch(() => {});
  }

  // ---------- Customers & Tasks CRUD (Used by UI & Taakeed AI Write Tools) ----------
  async createCustomer(wsId, actorUser, { display_name, phone_raw, governorate = "", notes = "" }, sourcePlatform = "web") {
    const phoneObj = normalizeEgyptPhone(phone_raw);
    if (!phoneObj.display) throw new Error("رقم الهاتف مطلوب لإنشاء العميل");
    const { gov } = normalizeGovernorate(governorate);
    const custRef = doc(this.db, "workspaces", wsId, "customers", phoneObj.display);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    const batch = writeBatch(this.db);
    const payload = {
      workspace_id: wsId,
      phone_normalized: phoneObj.display,
      display_name: String(display_name || "").trim(),
      governorate: gov,
      notes: String(notes || "").trim(),
      total_orders: increment(0),
      confirmed_orders: increment(0),
      rejected_orders: increment(0),
      last_order_at: serverTimestamp()
    };
    batch.set(custRef, payload, { merge: true });
    batch.set(actRef, buildOperationalEvent({
      wsId, actorUser, eventType: "customer.create", entityType: "customer", entityId: phoneObj.display,
      newState: { display_name: payload.display_name, governorate: gov },
      changedFields: ["display_name", "governorate"], sourcePlatform
    }));
    await batch.commit();
    return { phone_normalized: phoneObj.display, display_name: payload.display_name, governorate: gov };
  }

  async createTask(wsId, actorUser, { title, description = "", assigned_uid = "", assigned_name = "", due_date = "", order_id = "", priority = 2 }, sourcePlatform = "web") {
    const cleanTitle = String(title || "").trim();
    if (cleanTitle.length < 2) throw new Error("عنوان المهمة مطلوب");
    const taskRef = doc(collection(this.db, "workspaces", wsId, "tasks"));
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    const taskDoc = {
      workspace_id: wsId,
      title: cleanTitle,
      description: String(description || "").trim(),
      status: "open",
      priority: Number(priority || 2),
      assigned_uid: assigned_uid || actorUser.uid,
      assigned_name: assigned_name || actorUser.displayName || actorUser.email,
      order_id: String(order_id || ""),
      due_date: due_date || new Date().toISOString().slice(0, 10),
      created_by_uid: actorUser.uid,
      created_at: serverTimestamp(),
      updated_at: serverTimestamp()
    };
    const batch = writeBatch(this.db);
    batch.set(taskRef, taskDoc);
    batch.set(actRef, buildOperationalEvent({
      wsId, actorUser, eventType: "task.create", entityType: "task", entityId: taskRef.id,
      newState: { title: cleanTitle, status: "open", assigned_uid: taskDoc.assigned_uid },
      changedFields: ["title", "status", "assigned_uid"], sourcePlatform
    }));
    await batch.commit();
    return { id: taskRef.id, ...taskDoc };
  }

  async updateTask(wsId, taskId, actorUser, updates, sourcePlatform = "web") {
    const taskRef = doc(this.db, "workspaces", wsId, "tasks", taskId);
    const actRef = doc(collection(this.db, "workspaces", wsId, "activities"));
    const patch = { updated_at: serverTimestamp() };
    const changed = [];
    for (const k of ["title", "description", "status", "priority", "assigned_uid", "assigned_name", "due_date"]) {
      if (updates[k] !== undefined) { patch[k] = updates[k]; changed.push(k); }
    }
    const batch = writeBatch(this.db);
    batch.update(taskRef, patch);
    batch.set(actRef, buildOperationalEvent({
      wsId, actorUser, eventType: "task.update", entityType: "task", entityId: taskId,
      newState: patch, changedFields: changed.length ? changed : ["updated_at"], sourcePlatform
    }));
    await batch.commit();
    return { id: taskId, ...patch };
  }

  // ---------- Persistent Per-User AI Conversations ----------
  subscribeAiConversations(wsId, uid, onData, onError) {
    const q = query(
      collection(this.db, "workspaces", wsId, "ai_conversations"),
      where("user_uid", "==", uid),
      orderBy("updated_at", "desc"),
      limit(30)
    );
    const unsub = onSnapshot(q, (snap) => {
      onData(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, onError);
    this.setListener("aiConversations", unsub);
    return unsub;
  }

  subscribeAiMessages(wsId, convId, onData, onError) {
    const q = query(
      collection(this.db, "workspaces", wsId, "ai_conversations", convId, "messages"),
      orderBy("created_at", "asc"),
      limit(100)
    );
    const unsub = onSnapshot(q, (snap) => {
      onData(snap.docs.map(d => ({ id: d.id, ...d.data() })));
    }, onError);
    this.setListener("aiMessages", unsub);
    return unsub;
  }

  async createAiConversation(wsId, user, title = "محادثة جديدة") {
    const ref = doc(collection(this.db, "workspaces", wsId, "ai_conversations"));
    await setDoc(ref, {
      workspace_id: wsId,
      user_uid: user.uid,
      title: String(title || "محادثة جديدة").slice(0, 80),
      created_at: serverTimestamp(),
      updated_at: serverTimestamp()
    });
    return ref.id;
  }

  async appendAiMessage(wsId, convId, user, { role, text, references = [], pendingAction = null, titleIfFirst = "" }) {
    const convRef = doc(this.db, "workspaces", wsId, "ai_conversations", convId);
    const msgRef = doc(collection(this.db, "workspaces", wsId, "ai_conversations", convId, "messages"));
    const batch = writeBatch(this.db);
    batch.set(msgRef, {
      workspace_id: wsId,
      user_uid: user.uid,
      role,
      text: String(text || ""),
      references: Array.isArray(references) ? references.slice(0, 20) : [],
      pending_action: pendingAction,
      created_at: serverTimestamp()
    });
    const convPatch = { updated_at: serverTimestamp() };
    if (titleIfFirst) convPatch.title = String(titleIfFirst).slice(0, 60);
    batch.update(convRef, convPatch);
    await batch.commit();
    return msgRef.id;
  }

  async deleteAiConversation(wsId, convId) {
    const msgs = await getDocs(collection(this.db, "workspaces", wsId, "ai_conversations", convId, "messages"));
    const batch = writeBatch(this.db);
    msgs.docs.forEach(d => batch.delete(d.ref));
    batch.delete(doc(this.db, "workspaces", wsId, "ai_conversations", convId));
    await batch.commit();
  }

  // ---------- Free Spark Google Sheets Sync ----------
  async pullFromAppsScriptSheet(wsId, actorUser, appsScriptUrl, sharedSecret = "") {
    if (!appsScriptUrl || !appsScriptUrl.startsWith("https://script.google.com/")) {
      throw new Error("أدخل رابط Apps Script Web App صحيحًا ينتهي بـ /exec");
    }
    const resp = await fetch(appsScriptUrl, {
      method: "POST", redirect: "follow",
      body: JSON.stringify({ action: "pull", secret: sharedSecret })
    });
    const data = await resp.json();
    if (!data.ok) throw new Error(data.error || "فشل السحب من Google Sheet");
    let imported = 0, duplicates = 0;
    for (const r of (data.orders || [])) {
      const res = await this.createOrderAtomic(wsId, actorUser, {
        customer_name: r["الاسم"] || r.name || "",
        phone_raw: String(r["رقم الهاتف"] || r.phone || ""),
        governorate: r["المحافظة"] || r.governorate || "",
        address: r["العنوان"] || r.address || "",
        offer_name: r["اسم العرض"] || r.offer || "بوكس أيام",
        quantity: r["عدد العروض"] || r.quantity || 1,
        order_value: r["التكلفة"] || r.order_value || 999,
        notes: r["الملاحظات"] || r.notes || "",
        source: "google_sheets_free_bridge"
      });
      if (res.isDuplicate) duplicates++; else imported++;
    }
    return { total: (data.orders || []).length, imported, duplicates };
  }

  async fetchExecutiveMasterData(workspaces) {
    const allOrders = [];
    const byWorkspace = [];
    for (const w of workspaces) {
      const snap = await getDocs(query(collection(this.db, "workspaces", w.id, "orders"), limit(1000)));
      const wsOrders = snap.docs.map(d => ({ id: `${w.id}_${d.id}`, ...d.data() }));
      allOrders.push(...wsOrders);
      byWorkspace.push({ workspace: w, orders: wsOrders });
    }
    return { allOrders, byWorkspace };
  }
}
