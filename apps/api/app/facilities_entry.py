"""Local member-entry shell; no credential fields, role bridge or automatic sign-in."""

import base64
import hashlib
from html import escape

from fastapi.responses import HTMLResponse

from apps.api.app.recipient_review import STYLE

STYLE += "\n#continue{display:block;min-height:46px;padding:14px;text-align:center;background:#ffd07c;color:#182333;text-decoration:none;border-radius:9px}a:focus-visible{outline:3px solid #80d8ff;outline-offset:4px}\n"

SCRIPT = """
'use strict';
(()=>{
 const base='/api/v1/membership-auth', status=document.getElementById('status'), start=document.getElementById('start'), next=document.getElementById('continue');
 const provider=new URL(document.getElementById('entry').dataset.provider);let busy=false;
 function say(text){status.textContent=text;}
 async function request(path,options={}){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000);try{return await fetch(base+path,{...options,credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});}finally{clearTimeout(timer);}}
 async function inspect(){if(busy)return;busy=true;start.disabled=true;start.hidden=true;next.hidden=true;say('Checking the member session...');try{const response=await request('/session/me');if(response.status===401){start.hidden=false;say('A member sign-in is required. Your portal session does not grant Facilities access.');}else if(response.ok){const data=await response.json();if(data.mode!=='mock')throw Error('mode');next.hidden=false;say('Member session verified. Continue to view records within your permitted locations.');}else say('This browser session cannot be used here. Keep the portal and Facilities member site in their configured separate contexts.');}catch(error){say('The member session could not be checked. Refresh before continuing.');}finally{busy=false;start.disabled=false;}}
 start.addEventListener('click',async()=>{if(busy)return;busy=true;start.disabled=true;next.hidden=true;say('Starting the configured local test sign-in…');try{const response=await request('/start',{method:'POST',headers:{'X-DPD-Login':'1'}});if(!response.ok)throw Error('start');const data=await response.json();const target=new URL(data.authorization_url);if(data.mode!=='mock'||target.protocol!=='https:'||target.username||target.password||target.hash||target.origin!==provider.origin||target.pathname!==provider.pathname)throw Error('target');window.location.assign(target.href);}catch(error){say('Sign-in could not be started. Refresh and try again; no access was granted.');busy=false;start.disabled=false;}});
 document.getElementById('refresh').addEventListener('click',inspect);inspect();
})();
"""


def entry_page(authorization_endpoint: str) -> HTMLResponse:
    html = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Facilities access · Dubai Property Developers</title><style>STYLE_VALUE</style></head><body><main id="entry" data-provider="PROVIDER_VALUE"><header><div class="mark" aria-hidden="true">▥</div><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub">Facilities · Member access</div></div></header><span class="badge">Local mock sign-in</span><h1>Continue to your saved Facilities reports.</h1><p>Use the configured member sign-in to reach saved reports within your authorized locations. Your existing portal account and the preview personas do not grant access here.</p><section aria-labelledby="access-title"><h2 id="access-title">Your member session</h2><div id="status" class="status" role="status" aria-live="polite">Checking the member session...</div><button id="start" class="primary" type="button" hidden disabled>Start local test sign-in</button><p><a id="continue" href="/api/v1/membership-auth/facilities/workspace" class="badge" hidden>Continue to saved reports →</a></p><button id="refresh" class="secondary" type="button">Refresh session check</button><p class="hint">This sign-in provider is configured for local synthetic testing. Interactive external-provider acceptance is pending. Do not enter real customer credentials into a mock provider.</p></section><footer>No password is collected on this page. A successful provider callback still requires an approved existing membership and explicit Facilities location access.</footer></main><script>SCRIPT_VALUE</script></body></html>"""
    html = (
        html.replace("STYLE_VALUE", STYLE)
        .replace("SCRIPT_VALUE", SCRIPT)
        .replace("PROVIDER_VALUE", escape(authorization_endpoint, quote=True))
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
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        },
    )
