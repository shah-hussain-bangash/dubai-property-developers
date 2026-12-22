"""Explicit local owner location creation; existing audited command API only."""

import base64
import hashlib

from fastapi.responses import HTMLResponse

from apps.api.app.facilities_registry import STYLE as REGISTRY_STYLE

STYLE = (
    REGISTRY_STYLE
    + """
main{max-width:850px}fieldset{border:0;padding:0;margin:0;min-width:0}fieldset:disabled{opacity:.65}
input,select{width:100%;min-height:46px;min-width:0;background:#081624;color:#fff;border:1px solid #7590ac;border-radius:9px;padding:12px;font:inherit;margin:8px 0 18px}label{display:block;font-weight:650}
input:focus-visible,select:focus-visible{outline:3px solid #80d8ff;outline-offset:4px}.receipt{margin:18px 0;border:1px solid #72c6a4;padding:16px;border-radius:10px;overflow-wrap:anywhere}
"""
)
SCRIPT = r"""'use strict';
(()=>{
 const root='/api/v1/membership-auth',el=id=>document.getElementById(id),parents=new Map();
 let arabic=false,busy=false,member=null,pending=null,settled=false,retry=false,after=null;
 const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v),t=(en,ar)=>arabic?ar:en;
 function say(en,ar){el('status').dataset.en=en;el('status').dataset.ar=ar;el('status').textContent=t(en,ar);}
 function sync(){el('fields').disabled=busy||!member||!!pending||settled;el('retry').hidden=!pending||!retry;el('retry').disabled=busy;el('another').hidden=!settled;el('more').hidden=!after;el('more').disabled=busy||!!pending||settled;el('refresh').disabled=busy||!!pending||settled;}
 function options(){const prior=el('parent').value,kind=el('kind').value;el('parent-group').hidden=kind==='building';el('parent').required=kind!=='building';el('parent').replaceChildren();const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent=t('Choose an active parent location','اختر موقعاً أعلى نشطاً');el('parent').append(placeholder);for(const row of parents.values()){if((kind==='unit'&&row.kind==='building')||(kind==='asset'&&['building','unit'].includes(row.kind))){const option=document.createElement('option');option.value=row.id;option.textContent=row.code+' · '+row.id;el('parent').append(option);}}if(kind!=='building'&&parents.has(prior)&&Array.from(el('parent').options).some(o=>o.value===prior))el('parent').value=prior;}
 async function request(path,options={}){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000);try{const response=await fetch(root+path,{...options,credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});if(!response.ok){const error=new Error('request');error.status=response.status;throw error;}return await response.json();}finally{clearTimeout(timer);}}
 async function load(reset){if(busy||pending||settled)return;busy=true;sync();say('Checking your organization and parent locations…','جارٍ التحقق من مؤسستك والمواقع الأعلى…');try{const checked=await request('/session/me');if(checked.mode!=='mock'||checked.role!=='owner'||!uuid(checked.organization_id)||(member&&member.organization_id!==checked.organization_id))throw Error('member');member=checked;const data=await request('/facilities/setup/locations?limit=25'+(!reset&&after?'&after='+after:''));if(data.mode!=='mock'||!data.page||!Array.isArray(data.page.items)||data.page.items.length>25||(data.page.next_after!==null&&!uuid(data.page.next_after)))throw Error('page');const incoming=new Map();for(const row of data.page.items){if(!uuid(row.id)||row.organization_id!==member.organization_id||!['building','unit','asset'].includes(row.kind)||typeof row.code!=='string'||incoming.has(row.id)||(!reset&&parents.has(row.id)))throw Error('parent');incoming.set(row.id,row);}if(reset)parents.clear();for(const [id,row]of incoming)parents.set(id,row);after=data.page.next_after;options();say('Ready. Saving creates one location; it does not grant member access.','جاهز. ينشئ الحفظ موقعاً واحداً ولا يمنح صلاحيات للأعضاء.');}catch(error){member=null;parents.clear();after=null;options();say('Parent locations or access could not be confirmed. Refresh to retry this read.','تعذّر تأكيد المواقع الأعلى أو الصلاحيات. حدّث لإعادة محاولة القراءة.');}finally{busy=false;sync();}}
 async function save(){if(busy||!member||settled)return;if(!pending){if(!el('form').reportValidity())return;pending={id:crypto.randomUUID(),kind:el('kind').value,code:el('code').value.trim(),parent_id:el('kind').value==='building'?null:el('parent').value};}busy=true;retry=false;sync();say('Saving the location…','جارٍ حفظ الموقع…');try{const csrf=await request('/session/csrf');if(typeof csrf.csrf_token!=='string'||!/^[0-9a-f]{64}$/.test(csrf.csrf_token))throw Error('csrf');const data=await request('/facilities/setup/locations',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf.csrf_token},body:JSON.stringify(pending)});const row=data.location;if(data.mode!=='mock'||!row||row.organization_id!==member.organization_id||row.id!==pending.id||row.kind!==pending.kind||row.code!==pending.code||row.parent_id!==pending.parent_id)throw Error('receipt');el('saved-reference').textContent=row.id;el('saved-code').textContent=row.code;el('receipt').hidden=false;pending=null;settled=true;say('Location saved. Keep the reference; member permissions are unchanged.','تم حفظ الموقع. احتفظ بالمرجع؛ صلاحيات الأعضاء لم تتغير.');}catch(error){if([400,422].includes(error.status)){pending=null;say('The location was rejected. Review its name, kind and parent before submitting again.','تم رفض الموقع. راجع الاسم والنوع والموقع الأعلى قبل الإرسال مجدداً.');}else if([401,403].includes(error.status)){member=null;say('Access or the parent location is unavailable. Return to the registry for review.','الصلاحيات أو الموقع الأعلى غير متاح. ارجع إلى السجل للمراجعة.');}else if(error.status===409){say('This reference conflicts with a saved location. Review the registry before another action.','يتعارض هذا المرجع مع موقع محفوظ. راجع السجل قبل إجراء آخر.');}else{retry=true;say('The save could not be confirmed. Keep this page open and retry the same location; its reference and details are retained.','تعذّر تأكيد الحفظ. أبقِ الصفحة مفتوحة وأعد محاولة الموقع نفسه؛ تم الاحتفاظ بالمرجع والتفاصيل.');}}finally{busy=false;sync();}}
 el('form').addEventListener('submit',event=>{event.preventDefault();save();});el('retry').addEventListener('click',save);el('kind').addEventListener('change',options);el('refresh').addEventListener('click',()=>load(true));el('more').addEventListener('click',()=>load(false));el('another').addEventListener('click',()=>{settled=false;el('receipt').hidden=true;el('saved-reference').textContent='';el('saved-code').textContent='';el('form').reset();load(true);});
 el('language').addEventListener('click',()=>{arabic=!arabic;document.documentElement.lang=arabic?'ar':'en';document.documentElement.dir=arabic?'rtl':'ltr';for(const node of document.querySelectorAll('[data-en]'))node.textContent=t(node.dataset.en,node.dataset.ar);el('language').textContent=arabic?'English':'العربية';el('language').lang=arabic?'en':'ar';options();});
 window.addEventListener('beforeunload',event=>{if(pending||(!settled&&el('code').value)){event.preventDefault();event.returnValue='';}});load(true);
})();"""


def location_form_page() -> HTMLResponse:
    html = """<!doctype html><html lang="en" dir="ltr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Facilities · Add location</title><style>STYLE_VALUE</style></head><body><main>
<header><div><div class="brand">DUBAI PROPERTY DEVELOPERS</div><div class="sub" data-en="Facilities · Organization administration" data-ar="المرافق · إدارة المؤسسة">Facilities · Organization administration</div></div><button id="language" type="button" class="secondary" lang="ar">العربية</button></header><span class="badge" data-en="Local fictional data only" data-ar="بيانات محلية تجريبية فقط">Local fictional data only</span>
<h1 data-en="Add an operational location." data-ar="أضف موقعاً تشغيلياً.">Add an operational location.</h1><p data-en="Create a building, unit or asset within your current organization. This does not create an account, grant access or dispatch maintenance." data-ar="أنشئ مبنى أو وحدة أو أصلاً ضمن مؤسستك الحالية. لا ينشئ هذا حساباً ولا يمنح صلاحيات ولا يرسل صيانة.">Create a building, unit or asset within your current organization. This does not create an account, grant access or dispatch maintenance.</p>
<nav class="tools" aria-label="Facilities"><a href="/api/v1/membership-auth/facilities/setup/workspace" data-en="Location registry" data-ar="سجل المواقع">Location registry</a></nav>
<section aria-labelledby="form-title"><h2 id="form-title" data-en="Location details" data-ar="تفاصيل الموقع">Location details</h2><p id="status" class="status" role="status" aria-live="polite">Checking your organization…</p>
<form id="form"><fieldset id="fields" disabled><label for="kind" data-en="Location type" data-ar="نوع الموقع">Location type</label><select id="kind"><option value="building" data-en="Building" data-ar="مبنى">Building</option><option value="unit" data-en="Unit" data-ar="وحدة">Unit</option><option value="asset" data-en="Asset" data-ar="أصل">Asset</option></select><label for="code" data-en="Name or reference" data-ar="الاسم أو المرجع">Name or reference</label><input id="code" required maxlength="80" autocomplete="off" dir="auto"><div id="parent-group" hidden><label for="parent" data-en="Active parent location" data-ar="الموقع الأعلى النشط">Active parent location</label><select id="parent"></select><p data-en="Units require a building; assets require a building or unit. Load more parent locations if needed." data-ar="تتطلب الوحدات مبنى، وتتطلب الأصول مبنى أو وحدة. حمّل المزيد من المواقع الأعلى عند الحاجة.">Units require a building; assets require a building or unit. Load more parent locations if needed.</p></div><button id="save" type="submit" class="primary" data-en="Save location" data-ar="حفظ الموقع">Save location</button></fieldset></form>
<div class="tools"><button id="refresh" type="button" class="secondary" data-en="Refresh parent locations" data-ar="تحديث المواقع الأعلى">Refresh parent locations</button><button id="more" type="button" class="secondary" hidden data-en="Load more parent locations" data-ar="تحميل المزيد من المواقع الأعلى">Load more parent locations</button></div>
<button id="retry" type="button" class="secondary" hidden data-en="Retry the same location" data-ar="إعادة محاولة الموقع نفسه">Retry the same location</button><div id="receipt" class="receipt" role="status" hidden><strong id="saved-code" dir="auto"></strong><p id="saved-reference" class="reference" dir="ltr"></p></div><button id="another" type="button" class="secondary" hidden data-en="Add another location" data-ar="إضافة موقع آخر">Add another location</button>
</section><footer data-en="If a save is unconfirmed, keep this tab open. Reloading discards the retained request; inspect the registry before creating a replacement. External maintenance dispatch is not connected." data-ar="إذا لم يتم تأكيد الحفظ، أبقِ علامة التبويب مفتوحة. التحديث يفقد الطلب المحتفظ به؛ افحص السجل قبل إنشاء بديل. لم يتم ربط إرسال الصيانة الخارجية.">If a save is unconfirmed, keep this tab open. Reloading discards the retained request; inspect the registry before creating a replacement. External maintenance dispatch is not connected.</footer></main><script>SCRIPT_VALUE</script></body></html>"""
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
