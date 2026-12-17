"""Private operator outcome page. No acceptance, role change or member sign-in actions."""

import base64
import hashlib
import re
from uuid import UUID

from fastapi.responses import HTMLResponse

from apps.api.app.recipient_review import STYLE

SCRIPT = """
'use strict';
(() => {
 const root=document.getElementById('review');
 const status=document.getElementById('status');
 const button=document.getElementById('inspect');
 const result=document.getElementById('result');
 const labels={accepted_recorded:'Acceptance recorded',pending:'No acceptance recorded',revoked:'Invitation revoked',expired:'Invitation expired',unconfirmed:'Outcome unconfirmed'};
 let loading=false;
 async function inspect(){
  if(loading)return;loading=true;button.disabled=true;result.hidden=true;
  status.textContent='Checking the reviewed records...';
  const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),8000);
  try{
   const response=await fetch('/api/v1/membership-operator/reviews/'+root.dataset.review+'/inspect',{
    method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal,
    headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name="review-csrf"]').content},body:'{}'});
   if(!response.ok||response.redirected||!(response.headers.get('content-type')||'').startsWith('application/json'))throw Error('unavailable');
   const data=await response.json();
   if(data.mode!=='mock'||data.review_id!==root.dataset.review||data.organization_id!==root.dataset.organization||!Object.hasOwn(labels,data.outcome)||data.acceptance_retry_allowed!==false||data.member_session_created!==false)throw Error('unavailable');
   document.getElementById('outcome').textContent=labels[data.outcome];
   document.getElementById('invitation').textContent=data.invitation_status||'Not found';
   document.getElementById('membership').textContent=data.membership_status?data.membership_status+' / '+data.membership_role+' / version '+data.membership_version:'No membership recorded';
   document.getElementById('time').textContent=new Date(data.inspected_at).toLocaleString();
   document.getElementById('attempts').textContent=Object.entries(data.intent_counts).map(([key,value])=>key+': '+value).join(', ')||'No recipient intents recorded';
   document.getElementById('reference').textContent=data.inspection_audit_id;
   document.getElementById('evidence').textContent='Review: '+data.review_id+' | Invitation: '+data.invitation_id+' | Account: '+data.target_user_id+' | Identity: '+(data.identity_id||'none')+' | Acceptance audit: '+(data.redemption_audit_id||'none');
   status.textContent=data.outcome==='accepted_recorded'?'The invitation, identity and acceptance audit agree. Separate member sign-in and current access rules still apply.':'These records do not authorize access. Arrange a separate review; do not retry acceptance from this page.';
   if(data.intent_sample_limited)status.textContent='The bounded record sample is incomplete. Arrange a separate review.';
   result.hidden=false;
  }catch{
   result.hidden=true;status.textContent='Outcome review unavailable. Reload this reviewed link after fresh operator authentication or obtain a current approved review.';
  }finally{clearTimeout(timer);loading=false;button.disabled=false;}
 }
 button.addEventListener('click',()=>{void inspect();});
 window.addEventListener('pagehide',()=>{result.hidden=true;});
 void inspect();
})();
"""


def operator_page(review_id: UUID, organization_id: UUID, csrf: str) -> HTMLResponse:
    if re.fullmatch(r"[0-9a-f]{64}", csrf) is None:
        raise ValueError("Bound operator CSRF required")
    html = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="review-csrf" content="CSRF_VALUE"><title>Invitation outcome review</title><style>STYLE_VALUE</style></head><body>
<main id="review" data-review="REVIEW_ID" data-organization="ORGANIZATION_ID"><header><span class="mark" aria-hidden="true">&#9671;</span><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub">Operator workspace</div></div></header>
<section aria-labelledby="title"><span class="badge">Local mock only &middot; Reviewed operator access</span><h1 id="title">Invitation outcome review</h1><p>Inspect the recorded outcome for this approved review. Every successful inspection is recorded in the audit trail.</p>
<div id="status" class="status" role="status" aria-live="polite" aria-atomic="true">Checking the reviewed records...</div>
<div id="result" hidden><h2 id="outcome"></h2><dl><dt>Invitation</dt><dd id="invitation"></dd><dt>Current membership</dt><dd id="membership"></dd><dt>Recorded recipient intents</dt><dd id="attempts"></dd><dt>Inspected at</dt><dd id="time"></dd><dt>Inspection audit reference</dt><dd id="reference"></dd></dl>
<details><summary>Recorded evidence references</summary><p id="evidence" class="hint"></p></details></div>
<button id="inspect" class="secondary" type="button">Refresh recorded outcome</button><hr><p class="hint">This page does not retry acceptance, alter permissions or sign in a member. If records conflict, arrange a separate approved review.</p></section><footer>Only the configured invitation review is available here. Provider authentication and operator MFA remain synthetic in this local exercise.</footer></main><script>SCRIPT_VALUE</script></body></html>"""
    html = (
        html.replace("CSRF_VALUE", csrf)
        .replace("REVIEW_ID", str(review_id))
        .replace("ORGANIZATION_ID", str(organization_id))
        .replace("STYLE_VALUE", STYLE)
        .replace("SCRIPT_VALUE", SCRIPT)
    )

    def digest(value: str) -> str:
        return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()

    return HTMLResponse(
        html,
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'sha256-"
            + digest(SCRIPT)
            + "'; style-src 'sha256-"
            + digest(STYLE)
            + "'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        },
    )
