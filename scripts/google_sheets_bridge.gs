/**
 * Taakeed Ops v2.0.0 — 100% Free Google Sheets Bridge (Apps Script Web App)
 * Replaces paid Firebase Cloud Functions (Blaze) with Google's free Apps Script runtime.
 *
 * Deployment steps inside your Google Sheet:
 *   1. Open your Google Sheet -> Extensions -> Apps Script.
 *   2. Paste this file and set SHARED_SECRET in Script Properties (Project Settings -> Script Properties).
 *   3. Deploy -> New deployment -> Web app -> Execute as: Me -> Who has access: Anyone.
 *   4. Copy the /exec URL into Taakeed Ops Workspace -> Google Sheets Sync.
 */

function getSecret_() {
  return PropertiesService.getScriptProperties().getProperty('SHARED_SECRET') || '';
}

function doPost(e) {
  try {
    var payload = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    var expected = getSecret_();
    if (expected && payload.secret !== expected) {
      return jsonOut_({ ok: false, error: 'Unauthorized: invalid secret' });
    }

    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var sheet = payload.sheetName ? ss.getSheetByName(payload.sheetName) : ss.getSheets()[0];
    if (!sheet) return jsonOut_({ ok: false, error: 'Sheet tab not found' });

    if (payload.action === 'ping') {
      return jsonOut_({ ok: true, spreadsheet: ss.getName(), sheet: sheet.getName() });
    }

    if (payload.action === 'pull') {
      var values = sheet.getDataRange().getValues();
      if (values.length < 2) return jsonOut_({ ok: true, headers: values[0] || [], orders: [] });
      var headers = values[0].map(function (h) { return String(h || '').trim(); });
      var orders = [];
      for (var r = 1; r < values.length; r++) {
        var row = values[r];
        var obj = { _sheetRow: r + 1 };
        var hasData = false;
        for (var c = 0; c < headers.length; c++) {
          if (!headers[c]) continue;
          var val = row[c] === null || row[c] === undefined ? '' : String(row[c]).trim();
          if (val) hasData = true;
          obj[headers[c]] = val;
        }
        if (hasData) orders.push(obj);
      }
      return jsonOut_({ ok: true, headers: headers, orders: orders });
    }

    if (payload.action === 'push_status' && payload.sheetRow) {
      var headersRow = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
      var statusCol = -1, notesCol = -1;
      for (var i = 0; i < headersRow.length; i++) {
        var h = String(headersRow[i] || '').trim();
        if (h === 'الحالة' || h.toLowerCase() === 'status') statusCol = i + 1;
        if (h === 'الملاحظات' || h.toLowerCase() === 'notes') notesCol = i + 1;
      }
      var targetRow = Number(payload.sheetRow);
      if (statusCol > 0 && targetRow >= 2) sheet.getRange(targetRow, statusCol).setValue(payload.status || '');
      if (notesCol > 0 && targetRow >= 2) sheet.getRange(targetRow, notesCol).setValue(payload.notes || '');
      return jsonOut_({ ok: true, updatedRow: targetRow });
    }

    return jsonOut_({ ok: false, error: 'Unknown action' });
  } catch (err) {
    return jsonOut_({ ok: false, error: String(err) });
  }
}

function jsonOut_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
