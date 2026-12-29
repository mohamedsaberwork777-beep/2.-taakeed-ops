#!/usr/bin/env bash
# Taakeed Ops v2.2.1 — Automated Firebase Provisioning & Deployment Script (Linux / macOS / Git Bash)
set -euo pipefail
PROJECT_ID="taakeed-ops-1ac06"

echo "=== Taakeed Ops Automated Firebase Setup ($PROJECT_ID) ==="
command -v node >/dev/null 2>&1 || { echo "Node.js is required."; exit 1; }
command -v firebase >/dev/null 2>&1 || npm install -g firebase-tools

firebase projects:list >/dev/null 2>&1 || firebase login
firebase use "$PROJECT_ID"

echo "[1/3] Provisioning/verifying Web App & Android App (com.taakeed.ops)..."
WEB_APP_ID=$(firebase apps:list WEB --project "$PROJECT_ID" --json | python3 -c "import sys,json; r=json.load(sys.stdin).get('result',[]); print(r[0]['appId'] if r else '')")
if [[ -z "$WEB_APP_ID" ]]; then
  firebase apps:create WEB "Taakeed Ops Web" --project "$PROJECT_ID" >/dev/null
  WEB_APP_ID=$(firebase apps:list WEB --project "$PROJECT_ID" --json | python3 -c "import sys,json; r=json.load(sys.stdin).get('result',[]); print(r[0]['appId'])")
fi

AND_APP_ID=$(firebase apps:list ANDROID --project "$PROJECT_ID" --json | python3 -c "import sys,json; r=[a for a in json.load(sys.stdin).get('result',[]) if a.get('packageName')=='com.taakeed.ops']; print(r[0]['appId'] if r else '')")
if [[ -z "$AND_APP_ID" ]]; then
  firebase apps:create ANDROID "Taakeed Ops Android" --package-name com.taakeed.ops --project "$PROJECT_ID" >/dev/null
  AND_APP_ID=$(firebase apps:list ANDROID --project "$PROJECT_ID" --json | python3 -c "import sys,json; r=[a for a in json.load(sys.stdin).get('result',[]) if a.get('packageName')=='com.taakeed.ops']; print(r[0]['appId'])")
fi

echo "[2/3] Downloading android/app/google-services.json (gitignored)..."
firebase apps:sdkconfig ANDROID "$AND_APP_ID" --project "$PROJECT_ID" --out android/app/google-services.json

echo "[3/3] Deploying Firestore Security Rules, Composite Indexes & Firebase Hosting..."
firebase deploy --project "$PROJECT_ID" --only firestore:rules,firestore:indexes,hosting

echo "=== LIVE URL: https://${PROJECT_ID}.web.app ==="
echo "Note: Firebase Hosting serves /__/firebase/init.json automatically for the Web app."
