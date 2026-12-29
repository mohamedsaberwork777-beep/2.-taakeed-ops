"""
Official Google OAuth 2.0 & Google Sheets API v4 Client for Taakeed Ops.
Uses zero unofficial libraries — pure HTTPS calls to Google OAuth2 & Sheets v4 endpoints
with built-in Truncated Exponential Backoff for HTTP 429 / 503 quotas.
"""
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from backend.config import GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, GOOGLE_OAUTH_REDIRECT_URI

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
GOOGLE_DRIVE_API = "https://www.googleapis.com/drive/v3/files"

OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.metadata.readonly",
    "openid",
    "email",
]


class GoogleApiError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def is_oauth_configured() -> bool:
    return bool(GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET and GOOGLE_OAUTH_REDIRECT_URI)


def build_oauth_authorize_url(signed_state: str) -> str:
    if not is_oauth_configured():
        raise GoogleApiError(
            "إعدادات Google OAuth غير مكتملة على الخادم (GOOGLE_OAUTH_CLIENT_ID / SECRET / REDIRECT_URI)",
            503,
        )
    params = {
        "client_id": GOOGLE_OAUTH_CLIENT_ID,
        "redirect_uri": GOOGLE_OAUTH_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(OAUTH_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": signed_state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def _http_json(
    method: str,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    body_bytes: Optional[bytes] = None,
    max_retries: int = 4,
) -> Dict[str, Any]:
    req_headers = dict(headers or {})
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            if e.code in (429, 500, 502, 503) and attempt < max_retries:
                delay = min((2 ** (attempt + 1)) + random.uniform(0.05, 0.75), 64.0)
                time.sleep(delay)
                continue
            raise GoogleApiError(f"Google API HTTP {e.code}: {err_body}", e.code)
        except urllib.error.URLError as ue:
            if attempt < max_retries:
                time.sleep(min((2 ** (attempt + 1)), 16.0))
                continue
            raise GoogleApiError(f"تعذر الاتصال بخوادم Google: {ue.reason}", 503)
    raise GoogleApiError("تجاوز عدد محاولات الاتصال بـ Google API", 503)


def exchange_code_for_tokens(code: str) -> Dict[str, Any]:
    if not is_oauth_configured():
        raise GoogleApiError("إعدادات Google OAuth غير مكتملة على الخادم", 503)
    form = urllib.parse.urlencode({
        "code": code,
        "client_id": GOOGLE_OAUTH_CLIENT_ID,
        "client_secret": GOOGLE_OAUTH_CLIENT_SECRET,
        "redirect_uri": GOOGLE_OAUTH_REDIRECT_URI,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    tokens = _http_json("POST", GOOGLE_TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
    if not tokens.get("access_token"):
        raise GoogleApiError("فشل استلام access_token من Google", 400)
    userinfo = _http_json("GET", GOOGLE_USERINFO_URL, {"Authorization": f"Bearer {tokens['access_token']}"})
    tokens["account_email"] = userinfo.get("email", "")
    tokens["obtained_at"] = int(time.time())
    return tokens


def refresh_access_token(refresh_token: str) -> Dict[str, Any]:
    if not is_oauth_configured():
        raise GoogleApiError("إعدادات Google OAuth غير مكتملة على الخادم", 503)
    form = urllib.parse.urlencode({
        "refresh_token": refresh_token,
        "client_id": GOOGLE_OAUTH_CLIENT_ID,
        "client_secret": GOOGLE_OAUTH_CLIENT_SECRET,
        "grant_type": "refresh_token",
    }).encode("utf-8")
    data = _http_json("POST", GOOGLE_TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
    data["obtained_at"] = int(time.time())
    return data


def list_spreadsheets(access_token: str, page_size: int = 50) -> List[Dict[str, str]]:
    qs = urllib.parse.urlencode({
        "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
        "fields": "files(id,name,modifiedTime)",
        "pageSize": page_size,
        "orderBy": "modifiedTime desc",
    })
    data = _http_json("GET", f"{GOOGLE_DRIVE_API}?{qs}", {"Authorization": f"Bearer {access_token}"})
    return data.get("files", [])


def get_spreadsheet_tabs(access_token: str, spreadsheet_id: str) -> Dict[str, Any]:
    url = f"{GOOGLE_SHEETS_API}/{urllib.parse.quote(spreadsheet_id)}?fields=properties.title,sheets.properties(sheetId,title,gridProperties)"
    data = _http_json("GET", url, {"Authorization": f"Bearer {access_token}"})
    return {
        "title": data.get("properties", {}).get("title", ""),
        "sheets": [s.get("properties", {}).get("title", "") for s in data.get("sheets", [])],
    }


def fetch_sheet_rows(access_token: str, spreadsheet_id: str, sheet_name: str) -> Tuple[List[str], List[Dict[str, Any]]]:
    rng = urllib.parse.quote(f"{sheet_name}!A1:Z50000")
    url = f"{GOOGLE_SHEETS_API}/{urllib.parse.quote(spreadsheet_id)}/values/{rng}?majorDimension=ROWS"
    data = _http_json("GET", url, {"Authorization": f"Bearer {access_token}"})
    values = data.get("values", [])
    if not values:
        return [], []
    headers = [str(h or "").strip() for h in values[0]]
    rows = []
    for idx, row in enumerate(values[1:], start=2):
        if not any(str(c or "").strip() for c in row):
            continue
        obj = {"_sheet_row": idx}
        for c_idx, h in enumerate(headers):
            if h:
                obj[h] = str(row[c_idx]).strip() if c_idx < len(row) else ""
        rows.append(obj)
    return headers, rows
