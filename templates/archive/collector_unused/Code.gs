/**
 * Stockizen Daily - vote collector (free: Google Sheet + Apps Script web app)
 *
 * Every rating / poll tap in the email opens this web app for a moment:
 *   <WEB_APP_URL>?t=rate&issue=2026-11-30&v=4
 *   <WEB_APP_URL>?t=poll&issue=2026-11-30&v=2&l=GIFT%20Nifty
 *
 * The vote is saved by JavaScript on the thank-you page (google.script.run), NOT on
 * page load on the server. Email security scanners (Outlook Safe Links, corporate
 * gateways) open links automatically but do not run page scripts, so they cannot
 * cast fake votes. One vote per browser per issue is kept via a random id.
 *
 * Setup: see collector/README.md
 */
const TYPES = { rate: [1, 5], poll: [1, 4], comment: [0, 0] };

function doGet(e) {
  const p = (e && e.parameter) || {};
  const t = HtmlService.createTemplateFromFile('Thanks');
  t.data = JSON.stringify({
    t: TYPES[p.t] ? p.t : 'rate', issue: String(p.issue || '').slice(0, 10),
    v: parseInt(p.v, 10) || 0, l: String(p.l || '').slice(0, 60)
  });
  return t.evaluate().setTitle('Stockizen Daily')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.DEFAULT);
}

function sheet_(name, header) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) { sh = ss.insertSheet(name); sh.appendRow(header); sh.setFrozenRows(1); }
  return sh;
}

/** Called from the thank-you page. Returns the tally for this issue so the reader sees results. */
function record(p) {
  if (!p || !TYPES[p.t] || !/^\d{4}-\d{2}-\d{2}$/.test(p.issue || '')) return { ok: false };
  const sh = sheet_('Responses', ['Time', 'Issue', 'Type', 'Value', 'Label', 'Comment', 'Voter']);
  const sid = String(p.sid || '').slice(0, 40);
  if (p.t === 'comment') {
    const c = String(p.c || '').trim().slice(0, 500);
    if (c) sh.appendRow([new Date(), p.issue, 'comment', '', '', c, sid]);
    return { ok: true };
  }
  const [lo, hi] = TYPES[p.t];
  const v = parseInt(p.v, 10);
  if (!(v >= lo && v <= hi)) return { ok: false };
  const lock = LockService.getScriptLock(); lock.waitLock(5000);
  try {
    const rows = sh.getDataRange().getValues();
    // one vote per browser per issue per type: a second tap updates the first
    let done = false;
    for (let i = rows.length - 1; i > 0 && sid; i--) {
      if (rows[i][1] === p.issue || String(rows[i][1]).slice(0, 10) === p.issue) {
        if (rows[i][2] === p.t && rows[i][6] === sid) {
          sh.getRange(i + 1, 4, 1, 2).setValues([[v, String(p.l || '').slice(0, 60)]]);
          done = true; break;
        }
      }
    }
    if (!done) sh.appendRow([new Date(), p.issue, p.t, v, String(p.l || '').slice(0, 60), '', sid]);
  } finally { lock.releaseLock(); }
  return tally_(p.issue, p.t);
}

function tally_(issue, type) {
  const rows = sheet_('Responses', []).getDataRange().getValues().slice(1)
    .filter(r => String(r[1]).slice(0, 10) === issue && r[2] === type);
  const counts = {}, labels = {};
  rows.forEach(r => { counts[r[3]] = (counts[r[3]] || 0) + 1; if (r[4]) labels[r[3]] = r[4]; });
  const n = rows.length;
  const avg = n ? rows.reduce((s, r) => s + Number(r[3]), 0) / n : 0;
  return { ok: true, n: n, avg: Math.round(avg * 10) / 10, counts: counts, labels: labels };
}

/** Run once from the editor: creates the Responses and Summary tabs. */
function setup() {
  sheet_('Responses', ['Time', 'Issue', 'Type', 'Value', 'Label', 'Comment', 'Voter']);
  const s = sheet_('Summary', ['Ratings by issue']);
  s.getRange('A2').setFormula("=QUERY(Responses!A:G,\"select B, avg(D), count(D) where C='rate' group by B order by B desc label B 'Issue', avg(D) 'Avg rating (1-5)', count(D) 'Ratings'\",1)");
  s.getRange('E1').setValue('Poll votes by issue');
  s.getRange('E2').setFormula("=QUERY(Responses!A:G,\"select B, E, count(D) where C='poll' group by B, E order by B desc label B 'Issue', E 'Option', count(D) 'Votes'\",1)");
  s.getRange('I1').setValue('Latest comments');
  s.getRange('I2').setFormula("=QUERY(Responses!A:G,\"select A, B, F where C='comment' order by A desc limit 50\",1)");
}
