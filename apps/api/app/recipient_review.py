"""Self-contained, mock-only invitation review page; no public/runtime mounting."""

import base64
import hashlib

from fastapi.responses import HTMLResponse

STYLE = """
:root{color-scheme:dark;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#091321;color:#f3f6fc}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(ellipse at top right,#173655,transparent 65%),#091321}
main{max-width:680px;margin:auto;padding:48px 20px}header{display:flex;align-items:center;gap:12px;margin-bottom:32px}
.mark{display:grid;place-items:center;width:44px;height:44px;border:1px solid #f6bc58;border-radius:12px;color:#ffcd75;font-size:24px}
.brand{font-weight:700;letter-spacing:.03em}.sub{color:#bacbde;font-size:13px;margin-top:4px}.badge{display:inline-block;background:#3b2d14;color:#ffe0a2;border:1px solid #b58b47;border-radius:20px;padding:6px 12px;font-size:13px;font-weight:650}
h1{font-size:clamp(27px,5vw,36px);line-height:1.2;margin:20px 0 12px}p{color:#ccdaea;line-height:1.65}section{background:#112238;border:1px solid #3b536e;border-radius:18px;padding:28px;box-shadow:0 18px 60px #0003}
ol{display:flex;gap:16px;list-style:none;padding:0;margin:28px 0;color:#b9cde4;font-size:13px;flex-wrap:wrap}li{display:flex;gap:7px;align-items:center}li span{border:1px solid #63809f;border-radius:50%;width:24px;height:24px;display:grid;place-items:center}
.status{background:#091725;border-left:3px solid #e9b85c;border-radius:6px;padding:16px;color:#f4f7fc;line-height:1.6;margin:20px 0;overflow-wrap:anywhere}
label{display:block;font-weight:650;margin:20px 0 9px}input{width:100%;background:#081624;color:#fff;border:1px solid #7590ac;border-radius:9px;padding:14px;font-size:16px;min-width:0}
.hint{font-size:13px;color:#bccde0;margin:8px 0 18px}button{border:1px solid transparent;border-radius:9px;padding:13px 18px;min-height:46px;font:inherit;font-weight:650;cursor:pointer}
.primary{width:100%;background:#ffd07c;color:#182333}.secondary{background:#182e47;border-color:#7793b1;color:#f4f7fb;margin-top:12px}
button:disabled{cursor:default;opacity:.5}button:focus-visible,input:focus-visible{outline:3px solid #80d8ff;outline-offset:4px}button:hover:enabled{filter:brightness(1.1)}
footer{font-size:13px;color:#b8cce3;line-height:1.7;margin:24px 0}hr{border:0;border-top:1px solid #344c65;margin:24px 0}[hidden]{display:none!important}
@media(max-width:480px){main{padding:24px 14px}section{padding:22px 18px}ol{gap:10px}.brand{font-size:14px}}
"""

SCRIPT = """
'use strict';
(() => {
 const status = document.getElementById('status');
 const form = document.getElementById('accept-form');
 const token = document.getElementById('token');
 const accept = document.getElementById('accept');
 const refresh = document.getElementById('refresh');
 const expiry = document.getElementById('expiry');
 let phase = 'loading', csrf = null, deadline = 0, attempted = false, loading = false;
 const base = '/api/v1/membership-recipient';
 function say(message) { status.textContent = message; }
 function clear() { token.value = ''; csrf = null; accept.disabled = true; }
 function available() { accept.disabled = phase !== 'ready' || attempted || !/^[A-Za-z0-9_-]{43}$/.test(token.value) || Date.now() >= deadline; }
 function expired() {
  if (phase === 'ready' && Date.now() >= deadline) {
   phase = 'expired'; clear(); form.hidden = true; refresh.hidden = true;
   say('This invitation review has expired. Ask your operator for a new reviewed invitation.');
  }
 }
 async function request(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
   const response = await fetch(base + path, {credentials:'same-origin', cache:'no-store', redirect:'error', ...options, signal:controller.signal});
   if (!response.ok || response.redirected || !(response.headers.get('content-type') || '').startsWith('application/json')) throw new Error('unavailable');
   const value = await response.json();
   if (!value || value.mode !== 'mock') throw new Error('unavailable');
   return value;
  } finally { clearTimeout(timer); }
 }
 async function load() {
  if (attempted || loading) return;
  loading = true; phase = 'loading'; clear(); form.hidden = true; refresh.disabled = true;
  say('Checking the reviewed invitation...'); expiry.textContent = '';
  try {
   if (location.search || location.hash) throw new Error('unexpected URL');
   const data = await request('/intent');
   deadline = Date.parse(data.expires_at);
   if (!Number.isFinite(deadline) || deadline <= Date.now() || deadline > Date.now() + 300000 || !/^[0-9a-f]{64}$/.test(data.csrf_token)) throw new Error('unavailable');
   if (data.status === 'ready') {
    phase = 'ready'; csrf = data.csrf_token; form.hidden = false;
    expiry.textContent = 'Review expires at ' + new Date(deadline).toLocaleTimeString() + '.';
    say('Your fictional identity check is ready. Enter the invitation token supplied by your operator, then confirm acceptance.');
   } else if (data.status === 'pending') {
    phase = 'pending'; say('The fictional identity check is not finished. Complete the reviewed mock callback, then check the status.');
   } else if (data.status === 'accepted') {
    phase = 'accepted'; refresh.hidden = true;
    say('Invitation already accepted. Use the separately reviewed member sign-in. This page has not created a session.');
   } else {
    phase = 'blocked'; refresh.hidden = true;
    say('This review cannot be submitted. Ask your operator to reconcile its recorded outcome before starting again.');
   }
  } catch {
   phase = 'unavailable';
   say('No active reviewed invitation is available in this browser. Ask your operator to start a new local mock review.');
  } finally { loading = false; refresh.disabled = false; available(); }
 }
 token.addEventListener('input', available);
 refresh.addEventListener('click', () => { void load(); });
 form.addEventListener('submit', async event => {
  event.preventDefault(); expired(); available();
  if (phase !== 'ready' || accept.disabled || attempted || !csrf) return;
  attempted = true; phase = 'accepting'; accept.disabled = true; refresh.hidden = true;
  const body = JSON.stringify({token:token.value}); const proof = csrf; clear(); token.disabled = true;
  say('Confirming acceptance once. Keep this page open while the result is checked.');
  try {
   const data = await request('/accept', {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':proof}, body});
   if (data.status !== 'accepted' || data.next !== 'fresh_member_sign_in') throw new Error('uncertain');
   phase = 'accepted'; form.hidden = true; expiry.textContent = '';
   say('Invitation accepted. Use the separately reviewed member sign-in to continue. No member session was created here.');
  } catch {
   phase = 'uncertain'; form.hidden = true; expiry.textContent = '';
   say('Acceptance could not be confirmed. Do not submit again. Ask your operator to review the invitation and identity audit, then use a fresh member sign-in when confirmed.');
  }
 });
 window.addEventListener('pagehide', () => { clear(); form.hidden = true; phase = 'blocked'; });
 window.addEventListener('pageshow', event => { if (event.persisted) { clear(); form.hidden = true; say('This page was restored. Reopen the reviewed invitation to check its current status.'); } });
 setInterval(expired, 250);
 void load();
})();
"""

HTML = (
    """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>Review fictional invitation | Dubai Property Developers</title><style>"""
    + STYLE
    + """</style></head>
<body><main><header><span class="mark" aria-hidden="true">&#9671;</span><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub">Local invitation workspace</div></div></header>
<section aria-labelledby="title"><span class="badge">Local mock only &middot; Fictional data</span>
<h1 id="title">Review your invitation</h1><p>Confirm access only after the reviewed identity check. Your operator must approve this fictional invitation.</p>
<ol aria-label="Invitation steps"><li><span>1</span>Identity check</li><li><span>2</span>Confirm invitation</li><li><span>3</span>Fresh sign-in</li></ol>
<div class="status" id="status" role="status" aria-live="polite" aria-atomic="true">Checking the reviewed invitation...</div>
<p id="expiry" class="hint"></p><form id="accept-form" hidden autocomplete="off">
<label for="token">Invitation token</label><input id="token" type="password" required minlength="43" maxlength="43" pattern="[A-Za-z0-9_-]{43}" autocomplete="off" spellcheck="false" autocapitalize="none" aria-describedby="token-help">
<p id="token-help" class="hint">Paste the fictional token supplied by your operator. It stays out of links and browser storage.</p>
<button class="primary" id="accept" type="submit" disabled>Confirm fictional invitation</button></form>
<button class="secondary" id="refresh" type="button">Check invitation status</button>
<hr><p class="hint">This local exercise uses mock identity and invitation services. It sends no customer messages and does not enable public onboarding.</p>
<noscript><p>JavaScript is required for this protected local review. No invitation has been submitted.</p></noscript></section>
<footer>Accepting an invitation does not sign you in. A separate member sign-in is required. If the result is uncertain, ask your operator to check the audit before continuing.</footer>
</main><script>"""
    + SCRIPT
    + """</script></body></html>"""
)


def review_response() -> HTMLResponse:
    def digest(value: str) -> str:
        return base64.b64encode(hashlib.sha256(value.encode("utf-8")).digest()).decode("ascii")

    return HTMLResponse(
        HTML,
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'sha256-"
                + digest(SCRIPT)
                + "'; style-src 'sha256-"
                + digest(STYLE)
                + "'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        },
    )
