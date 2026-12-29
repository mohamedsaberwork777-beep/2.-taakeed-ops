// Taakeed Ops v2.2.0 — Real Firebase Firestore Emulator Security Rules Verification Suite
// Run locally or in GitHub Actions:
//   cd firebase/tests && npm install && npm run test:rules
// Covers ALL 14 Mandatory Security Scenarios against the actual Firestore Rules Engine.

import test, { before, after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  initializeTestEnvironment,
  assertFails,
  assertSucceeds
} from '@firebase/rules-unit-testing';
import {
  doc,
  getDoc,
  setDoc,
  updateDoc,
  deleteDoc,
  serverTimestamp,
  writeBatch
} from 'firebase/firestore';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const RULES_PATH = path.resolve(__dirname, '../firestore.rules');
const PROJECT_ID = 'taakeed-ops-rules-test';

const OWNER_PERMS = [
  'workspace.view', 'workspace.create', 'workspace.edit', 'workspace.archive', 'workspace.delete', 'workspace.manage_all',
  'orders.view', 'orders.edit', 'orders.delete', 'orders.bulk', 'orders.assign', 'orders.import', 'orders.export',
  'reports.view', 'reports.view_master', 'reports.export', 'employees.view', 'employees.manage',
  'integrations.manage', 'whatsapp.manage', 'audit.view', 'backups.manage'
];
const ADMIN_PERMS = OWNER_PERMS.filter(p => p !== 'workspace.delete');
const SUPERVISOR_PERMS = [
  'workspace.view', 'workspace.edit', 'orders.view', 'orders.edit', 'orders.bulk', 'orders.assign',
  'orders.import', 'orders.export', 'reports.view', 'reports.view_master', 'reports.export',
  'employees.view', 'integrations.manage', 'whatsapp.manage', 'audit.view'
];
const AGENT_PERMS = ['workspace.view', 'orders.view', 'orders.edit', 'reports.view'];
const VIEWER_PERMS = ['workspace.view', 'reports.view', 'reports.export'];

let testEnv;

before(async () => {
  testEnv = await initializeTestEnvironment({
    projectId: PROJECT_ID,
    firestore: {
      rules: fs.readFileSync(RULES_PATH, 'utf8'),
      host: process.env.FIRESTORE_EMULATOR_HOST?.split(':')[0] || '127.0.0.1',
      port: Number(process.env.FIRESTORE_EMULATOR_HOST?.split(':')[1] || 8081)
    }
  });
});

after(async () => {
  await testEnv?.cleanup();
});

beforeEach(async () => {
  await testEnv.clearFirestore();
  await testEnv.withSecurityRulesDisabled(async (ctx) => {
    const db = ctx.firestore();
    // Workspace A (Owner, Admin, Supervisor, Agent, Viewer)
    await setDoc(doc(db, 'workspaces/ws_a'), {
      name: 'Workspace A', owner_uid: 'uid_owner',
      member_uids: ['uid_owner', 'uid_admin', 'uid_sup', 'uid_agent', 'uid_viewer'],
      is_archived: false
    });
    await setDoc(doc(db, 'workspaces/ws_a/members/uid_owner'), {
      uid: 'uid_owner', email: 'owner@gmail.com', role_code: 'owner', permissions: OWNER_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_a/members/uid_admin'), {
      uid: 'uid_admin', email: 'admin@gmail.com', role_code: 'admin', permissions: ADMIN_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_a/members/uid_sup'), {
      uid: 'uid_sup', email: 'sup@gmail.com', role_code: 'supervisor', permissions: SUPERVISOR_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_a/members/uid_agent'), {
      uid: 'uid_agent', email: 'agent@gmail.com', role_code: 'agent', permissions: AGENT_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_a/members/uid_viewer'), {
      uid: 'uid_viewer', email: 'viewer@gmail.com', role_code: 'viewer', permissions: VIEWER_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_a/orders/ord_1'), {
      workspace_id: 'ws_a', customer_name: 'Test Customer', status_code: 'new', version: 1, is_duplicate_locked: false
    });
    await setDoc(doc(db, 'workspaces/ws_a/ai_conversations/conv_owner'), {
      workspace_id: 'ws_a', user_uid: 'uid_owner', title: 'Owner Strategy Chat'
    });
    await setDoc(doc(db, 'workspaces/ws_a/ai_conversations/conv_owner/messages/m1'), {
      workspace_id: 'ws_a', user_uid: 'uid_owner', role: 'user', text: 'Confidential query'
    });

    // Workspace B (isolated tenant)
    await setDoc(doc(db, 'workspaces/ws_b'), {
      name: 'Workspace B', owner_uid: 'uid_other_owner', member_uids: ['uid_other_owner'], is_archived: false
    });
    await setDoc(doc(db, 'workspaces/ws_b/members/uid_other_owner'), {
      uid: 'uid_other_owner', email: 'other@gmail.com', role_code: 'owner', permissions: OWNER_PERMS, is_active: true
    });
    await setDoc(doc(db, 'workspaces/ws_b/orders/ord_b1'), {
      workspace_id: 'ws_b', customer_name: 'Secret B Client', status_code: 'new', version: 1, is_duplicate_locked: false
    });

    // Accepted invite for replay test
    await setDoc(doc(db, 'workspaces/ws_a/invites/invited@gmail.com'), {
      workspace_id: 'ws_a', email: 'invited@gmail.com', role_code: 'agent', permissions: AGENT_PERMS, status: 'accepted', invited_by: 'uid_owner'
    });
  });
});

function dbFor(uid, email) {
  return testEnv.authenticatedContext(uid, { email }).firestore();
}

test('1. Unauthenticated user cannot access workspace data', async () => {
  const unauthDb = testEnv.unauthenticatedContext().firestore();
  await assertFails(getDoc(doc(unauthDb, 'workspaces/ws_a')));
  await assertFails(getDoc(doc(unauthDb, 'workspaces/ws_a/orders/ord_1')));
});

test('2. Agent cannot access another workspace (ws_b)', async () => {
  const agentDb = dbFor('uid_agent', 'agent@gmail.com');
  await assertSucceeds(getDoc(doc(agentDb, 'workspaces/ws_a/orders/ord_1')));
  await assertFails(getDoc(doc(agentDb, 'workspaces/ws_b')));
  await assertFails(getDoc(doc(agentDb, 'workspaces/ws_b/orders/ord_b1')));
});

test('3. Viewer cannot modify orders', async () => {
  const viewerDb = dbFor('uid_viewer', 'viewer@gmail.com');
  await assertSucceeds(getDoc(doc(viewerDb, 'workspaces/ws_a/orders/ord_1')));
  await assertFails(updateDoc(doc(viewerDb, 'workspaces/ws_a/orders/ord_1'), { status_code: 'confirmed', version: 2 }));
});

test('4. Agent cannot delete protected orders', async () => {
  const agentDb = dbFor('uid_agent', 'agent@gmail.com');
  await assertFails(deleteDoc(doc(agentDb, 'workspaces/ws_a/orders/ord_1')));
});

test('5. Admin cannot promote themselves to Owner', async () => {
  const adminDb = dbFor('uid_admin', 'admin@gmail.com');
  await assertFails(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_admin'), {
    role_code: 'owner', permissions: OWNER_PERMS
  }));
});

test('6. Admin cannot promote another employee to Owner (or Admin)', async () => {
  const adminDb = dbFor('uid_admin', 'admin@gmail.com');
  await assertFails(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_agent'), {
    role_code: 'owner', permissions: OWNER_PERMS
  }));
  await assertFails(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_agent'), {
    role_code: 'admin', permissions: ADMIN_PERMS
  }));
  // Admin CAN promote agent -> supervisor (strictly below admin rank 50)
  await assertSucceeds(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_agent'), {
    role_code: 'supervisor', permissions: SUPERVISOR_PERMS
  }));
});

test('7. Admin cannot grant themselves additional permissions or invent arbitrary permissions', async () => {
  const adminDb = dbFor('uid_admin', 'admin@gmail.com');
  await assertFails(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_admin'), {
    permissions: [...ADMIN_PERMS, 'workspace.delete']
  }));
  // Cannot assign out-of-role permissions to an agent either
  await assertFails(updateDoc(doc(adminDb, 'workspaces/ws_a/members/uid_agent'), {
    role_code: 'agent', permissions: [...AGENT_PERMS, 'orders.delete']
  }));
});

test('8. Ordinary employee cannot modify another employee role', async () => {
  const agentDb = dbFor('uid_agent', 'agent@gmail.com');
  await assertFails(updateDoc(doc(agentDb, 'workspaces/ws_a/members/uid_viewer'), {
    role_code: 'admin', permissions: ADMIN_PERMS
  }));
});

test('9. Accepted invitation cannot be replayed', async () => {
  const invDb = dbFor('uid_invited', 'invited@gmail.com');
  await assertFails(setDoc(doc(invDb, 'workspaces/ws_a/members/uid_invited'), {
    uid: 'uid_invited', email: 'invited@gmail.com', role_code: 'agent', permissions: AGENT_PERMS, is_active: true
  }));
});

test('10. Owner cannot accidentally remove or demote the last Owner without atomic transfer', async () => {
  const ownerDb = dbFor('uid_owner', 'owner@gmail.com');
  await assertFails(deleteDoc(doc(ownerDb, 'workspaces/ws_a/members/uid_owner')));
  await assertFails(updateDoc(doc(ownerDb, 'workspaces/ws_a/members/uid_owner'), {
    role_code: 'admin', permissions: ADMIN_PERMS
  }));
  // Explicit atomic Ownership Transfer to uid_admin SUCCEEDS:
  const batch = writeBatch(ownerDb);
  batch.update(doc(ownerDb, 'workspaces/ws_a'), { owner_uid: 'uid_admin', updated_at: serverTimestamp() });
  batch.update(doc(ownerDb, 'workspaces/ws_a/members/uid_admin'), { role_code: 'owner', permissions: OWNER_PERMS, updated_at: serverTimestamp() });
  batch.update(doc(ownerDb, 'workspaces/ws_a/members/uid_owner'), { role_code: 'admin', permissions: ADMIN_PERMS, updated_at: serverTimestamp() });
  await assertSucceeds(batch.commit());
});

test('11. Workspace editor (Supervisor) cannot modify protected membership/owner/security fields', async () => {
  const supDb = dbFor('uid_sup', 'sup@gmail.com');
  await assertSucceeds(updateDoc(doc(supDb, 'workspaces/ws_a'), { name: 'Workspace A Renamed', updated_at: serverTimestamp() }));
  await assertFails(updateDoc(doc(supDb, 'workspaces/ws_a'), { owner_uid: 'uid_sup', updated_at: serverTimestamp() }));
  await assertFails(updateDoc(doc(supDb, 'workspaces/ws_a'), { member_uids: ['uid_sup'], updated_at: serverTimestamp() }));
  await assertFails(updateDoc(doc(supDb, 'workspaces/ws_a'), { security_config: { app_check: false }, updated_at: serverTimestamp() }));
});

test('12. Unauthorized users cannot forge protected administrative audit events', async () => {
  const agentDb = dbFor('uid_agent', 'agent@gmail.com');
  await assertFails(setDoc(doc(agentDb, 'workspaces/ws_a/activities/forged_1'), {
    workspace_id: 'ws_a', actor_uid: 'uid_agent', event_type: 'workspace.ownership_transfer',
    entity_type: 'workspace', entity_id: 'ws_a', changed_fields: ['owner_uid'],
    source_platform: 'web', operation_status: 'success', trust_level: 'client_attested',
    created_at: serverTimestamp()
  }));
  // Valid operational event by agent succeeds
  await assertSucceeds(setDoc(doc(agentDb, 'workspaces/ws_a/activities/valid_1'), {
    workspace_id: 'ws_a', actor_uid: 'uid_agent', event_type: 'order.status_change',
    entity_type: 'order', entity_id: 'ord_1', changed_fields: ['status_code'],
    source_platform: 'web', operation_status: 'success', trust_level: 'client_attested',
    created_at: serverTimestamp()
  }));
});

test('13. Users cannot access another user AI conversations (even Admin/Agent)', async () => {
  const adminDb = dbFor('uid_admin', 'admin@gmail.com');
  const ownerDb = dbFor('uid_owner', 'owner@gmail.com');
  await assertSucceeds(getDoc(doc(ownerDb, 'workspaces/ws_a/ai_conversations/conv_owner')));
  await assertSucceeds(getDoc(doc(ownerDb, 'workspaces/ws_a/ai_conversations/conv_owner/messages/m1')));
  await assertFails(getDoc(doc(adminDb, 'workspaces/ws_a/ai_conversations/conv_owner')));
  await assertFails(getDoc(doc(adminDb, 'workspaces/ws_a/ai_conversations/conv_owner/messages/m1')));
});

test('14. AI tools cannot bypass Firestore Security Rules (Viewer invoking AI write fails at DB)', async () => {
  const viewerDb = dbFor('uid_viewer', 'viewer@gmail.com');
  await assertFails(setDoc(doc(viewerDb, 'workspaces/ws_a/orders/ai_created'), {
    workspace_id: 'ws_a', customer_name: 'Bypass Attempt', status_code: 'new', version: 1
  }));
  await assertFails(setDoc(doc(viewerDb, 'workspaces/ws_a/tasks/ai_task'), {
    workspace_id: 'ws_a', created_by_uid: 'uid_viewer', title: 'Bypass Task', status: 'open'
  }));
});
