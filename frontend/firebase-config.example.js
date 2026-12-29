// Taakeed Ops v2.2.1 — Firebase Web Configuration (Bound to Project: taakeed-ops-1ac06)
// When deployed on Firebase Hosting (https://taakeed-ops-1ac06.web.app), the app AUTOMATICALLY
// fetches live apiKey & appId from Firebase's reserved endpoint `/__/firebase/init.json`
// with ZERO manual key editing required!
// For local development outside Firebase Hosting, run `scripts/deploy_firebase_online.ps1`
// (or `.sh`) which uses `firebase apps:sdkconfig web` to populate apiKey & appId automatically.

export const FIREBASE_PROJECT_ID = "taakeed-ops-1ac06";

export const FIREBASE_CONFIG = {
  apiKey: "REPLACE_WITH_FIREBASE_API_KEY",
  authDomain: "taakeed-ops-1ac06.firebaseapp.com",
  projectId: "taakeed-ops-1ac06",
  appId: "REPLACE_WITH_FIREBASE_APP_ID"
};

// Optional Firebase App Check (reCAPTCHA v3 Site Key from Firebase App Check Console)
export const APP_CHECK_CONFIG = {
  recaptchaV3SiteKey: "REPLACE_WITH_RECAPTCHA_V3_SITE_KEY"
};

// Firebase AI Logic Configuration (Gemini Developer API — Spark free-tier eligible model)
export const AI_CONFIG = {
  model: "gemini-2.5-flash",
  maxHistoryMessages: 14,
  maxContextOrders: 60,
  maxContextActivities: 40,
  minRequestIntervalMs: 1500,
  dailyUserSoftQuota: 80
};

export function isFirebaseConfigured(cfg = FIREBASE_CONFIG) {
  return Boolean(
    cfg &&
    cfg.apiKey && !String(cfg.apiKey).startsWith("REPLACE_") &&
    cfg.projectId && !String(cfg.projectId).startsWith("REPLACE_") &&
    cfg.authDomain && !String(cfg.authDomain).startsWith("REPLACE_") &&
    cfg.appId && !String(cfg.appId).startsWith("REPLACE_")
  );
}

export function isAppCheckConfigured(cfg = APP_CHECK_CONFIG) {
  return Boolean(cfg && cfg.recaptchaV3SiteKey && !String(cfg.recaptchaV3SiteKey).startsWith("REPLACE_"));
}

/**
 * Resolves live Firebase Web config automatically:
 * 1. If manual/CLI-generated values are present in FIREBASE_CONFIG, uses them immediately.
 * 2. Otherwise attempts Firebase Hosting's official reserved auto-config endpoint `/__/firebase/init.json`.
 */
export async function resolveFirebaseConfig() {
  if (isFirebaseConfigured(FIREBASE_CONFIG)) {
    return { config: FIREBASE_CONFIG, source: "static_config" };
  }
  if (typeof window !== "undefined" && typeof fetch === "function") {
    try {
      const res = await fetch("/__/firebase/init.json", { cache: "no-store" });
      if (res.ok) {
        const autoCfg = await res.json();
        if (autoCfg && autoCfg.apiKey && autoCfg.projectId) {
          return { config: autoCfg, source: "firebase_hosting_auto_init" };
        }
      }
    } catch (_) {}
  }
  return { config: null, source: "unconfigured" };
}
