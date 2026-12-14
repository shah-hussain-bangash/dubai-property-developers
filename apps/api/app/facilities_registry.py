"""Opt-in read-only organization-admin registry under existing member authority."""

import base64
import hashlib

from fastapi.responses import HTMLResponse

from apps.api.app.recipient_review import STYLE as SHARED_STYLE

STYLE = (
    SHARED_STYLE
    + """
main{max-width:1100px}header{justify-content:space-between;flex-wrap:wrap}.tools{display:flex;gap:16px;flex-wrap:wrap;margin:20px 0}
.locations{padding:0;list-style:none}.locations li{display:block;border:1px solid #56738e;border-radius:10px;padding:16px;margin:12px 0;overflow-wrap:anywhere}
.locations h3{margin:0 0 10px}.locations p{margin:8px 0;display:block}.reference{font-family:monospace;font-size:.85rem}a{color:#ffda8a}a{display:inline-flex;align-items:center;padding:8px}a,button{min-height:44px}
a:focus-visible,button:focus-visible{outline:3px solid #ffda8a;outline-offset:4px}
"""
)
SCRIPT = r"""'use strict';
(()=>{
 const root='/api/v1/membership-auth',el=id=>document.getElementById(id);
 let arabic=false,busy=false,ready=false,after=null,organization=null,rows=new Map();
 const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v);
 const t=(en,ar)=>arabic?ar:en;
 function say(en,ar){el('status').dataset.en=en;el('status').dataset.ar=ar;el('status').textContent=t(en,ar);}
 function render(){el('locations').replaceChildren();for(const row of rows.values()){
  const li=document.createElement('li'),title=document.createElement('h3'),kind=document.createElement('p'),id=document.createElement('p'),parent=document.createElement('p');
  title.dir='auto';title.textContent=row.code;kind.textContent=t('Type: ','النوع: ')+({building:t('Building','مبنى'),unit:t('Unit','وحدة'),asset:t('Asset','أصل')})[row.kind];
  id.className='reference';id.dir='ltr';id.textContent=row.id;parent.textContent=row.parent_id?t('Parent reference: ','مرجع الموقع الأعلى: ')+row.parent_id:t('Root building','مبنى رئيسي');
  li.append(title,kind,id,parent);el('locations').append(li);
 }el('empty').hidden=!ready||rows.size>0;el('more').hidden=!after;}
 async function request(path){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000);try{const response=await fetch(root+path,{credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});if(!response.ok){const error=new Error('read');error.status=response.status;throw error;}return await response.json();}finally{clearTimeout(timer);}}
 async function load(reset){if(busy)return;busy=true;el('refresh').disabled=true;el('more').disabled=true;say('Loading the current organization registry…','جارٍ تحميل سجل المؤسسة الحالي…');
 try{
  const member=await request('/session/me');if(member.mode!=='mock'||member.role!=='owner'||!uuid(member.organization_id))throw Error('member');
  if(organization&&organization!==member.organization_id)throw Error('organization');organization=member.organization_id;
  const data=await request('/facilities/setup/locations?limit=25'+(!reset&&after?'&after='+after:''));
  if(data.mode!=='mock'||!data.page||!Array.isArray(data.page.items)||data.page.items.length>25||(data.page.next_after!==null&&!uuid(data.page.next_after)))throw Error('page');
  const incoming=new Map();for(const row of data.page.items){if(!uuid(row.id)||row.organization_id!==organization||!['building','unit','asset'].includes(row.kind)||typeof row.code!=='string'||(row.parent_id!==null&&!uuid(row.parent_id))||incoming.has(row.id)||(!reset&&rows.has(row.id)))throw Error('row');incoming.set(row.id,row);}
  if(reset)rows.clear();for(const [id,row]of incoming)rows.set(id,row);after=data.page.next_after;ready=true;render();say('Current registry loaded. This screen is read-only.','تم تحميل السجل الحالي. هذه الشاشة للقراءة فقط.');
 }catch(error){ready=false;rows.clear();after=null;organization=null;render();el('empty').hidden=true;say([401,403].includes(error.status)?'Access is unavailable. Return to member entry or ask your organization administrator.':'The registry could not be confirmed. Refresh to retry this read.',[401,403].includes(error.status)?'الوصول غير متاح. ارجع إلى تسجيل العضو أو تواصل مع مسؤول المؤسسة.':'تعذّر تأكيد السجل. حدّث لإعادة محاولة القراءة.');}
 finally{busy=false;el('refresh').disabled=false;el('more').disabled=false;}}
 el('refresh').addEventListener('click',()=>load(true));el('more').addEventListener('click',()=>load(false));
 el('language').addEventListener('click',()=>{arabic=!arabic;document.documentElement.lang=arabic?'ar':'en';document.documentElement.dir=arabic?'rtl':'ltr';for(const node of document.querySelectorAll('[data-en]'))node.textContent=t(node.dataset.en,node.dataset.ar);el('language').textContent=arabic?'English':'العربية';el('language').lang=arabic?'en':'ar';render();});
 load(true);
})();"""


def registry_page() -> HTMLResponse:
    html = """<!doctype html><html lang="en" dir="ltr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Facilities · Organization registry</title><style>STYLE_VALUE</style></head><body><main>
<header><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub" data-en="Facilities · Organization administration" data-ar="المرافق · إدارة المؤسسة">Facilities · Organization administration</div></div><button id="language" type="button" class="secondary" lang="ar">العربية</button></header>
<span class="badge" data-en="Local fictional workspace · Read-only" data-ar="مساحة عمل محلية تجريبية · للقراءة فقط">Local fictional workspace · Read-only</span>
<h1 data-en="Your buildings, units and assets." data-ar="مبانيك ووحداتك وأصولك.">Your buildings, units and assets.</h1>
<p data-en="Review the active location registry for your current SaaS organization. This is separate from resident occupancy and does not grant reporting or review permission." data-ar="راجع سجل المواقع النشطة لمؤسستك الحالية. هذا منفصل عن إشغال السكان ولا يمنح إذن الإبلاغ أو المراجعة.">Review the active location registry for your current SaaS organization. This is separate from resident occupancy and does not grant reporting or review permission.</p>
<nav class="tools" aria-label="Facilities"><a id="manage-permissions" href="/api/v1/membership-auth/facilities/setup/permissions" data-en="Manage permissions" data-ar="إدارة الأذونات">Manage permissions</a><a id="add-location" href="/api/v1/membership-auth/facilities/setup/locations/new" data-en="Add location" data-ar="إضافة موقع">Add location</a><a href="/api/v1/membership-auth/facilities/workspace" data-en="Saved reports" data-ar="البلاغات المحفوظة">Saved reports</a><a href="/api/v1/membership-auth/facilities/entry" data-en="Member entry" data-ar="دخول العضو">Member entry</a></nav>
<section aria-labelledby="registry-title"><h2 id="registry-title" data-en="Active locations" data-ar="المواقع النشطة">Active locations</h2><p id="status" class="status" role="status" aria-live="polite">Loading the current organization registry…</p><button id="refresh" class="secondary" type="button" data-en="Refresh registry" data-ar="تحديث السجل">Refresh registry</button><p id="empty" hidden data-en="No active locations are recorded for this organization." data-ar="لا توجد مواقع نشطة مسجلة لهذه المؤسسة.">No active locations are recorded for this organization.</p><ul id="locations" class="locations"></ul><button id="more" class="secondary" type="button" hidden data-en="Load more locations" data-ar="تحميل المزيد من المواقع">Load more locations</button></section>
<footer data-en="Location creation, permission changes and technician assignments are outside this read-only screen. No dispatch or external messages are sent." data-ar="إنشاء المواقع وتغيير الأذونات وتعيين الفنيين خارج نطاق هذه الشاشة. لا يتم إرسال أوامر صيانة أو رسائل خارجية.">Location creation, permission changes and technician assignments are outside this read-only screen. No dispatch or external messages are sent.</footer>
</main><script>SCRIPT_VALUE</script></body></html>"""
    html = html.replace("STYLE_VALUE", STYLE).replace("SCRIPT_VALUE", SCRIPT)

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
