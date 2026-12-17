(()=>{'use strict';
 const base='/api/v1/membership-auth',api=base+'/facilities',el=id=>document.getElementById(id);
 let ar=false,member=null,view=null,busy=false,epoch=0,pending=null,verdict=null,writeReady=false;
 let assignedAfter=null,assignedEpoch=0;
 let reviewAfter=null,reviewEpoch=0;
 const t=(en,arabic)=>ar?arabic:en;
 const uuid=x=>typeof x==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(x)&&x!=='00000000-0000-0000-0000-000000000000';
 const say=(id,en,arabic)=>{el(id).dataset.en=en;el(id).dataset.ar=arabic;el(id).textContent=t(en,arabic);};
 function language(){document.documentElement.lang=ar?'ar':'en';document.documentElement.dir=ar?'rtl':'ltr';document.querySelectorAll('[data-en][data-ar]').forEach(n=>n.textContent=t(n.dataset.en,n.dataset.ar));el('repair-language').textContent=ar?'English':'العربية';}
 function actions(){
  el('assigned-load').disabled=busy||!member;el('assigned-more').disabled=busy||!member;
  el('assigned-list').querySelectorAll('button').forEach(b=>b.disabled=busy||!member);
  el('review-queue-load').disabled=busy||!member;el('review-queue-more').disabled=busy||!member;
  el('review-queue-list').querySelectorAll('button').forEach(b=>b.disabled=busy||!member);
  el('repair-load').disabled=busy||!member;el('repair-refresh').disabled=busy;el('repair-incident').disabled=busy;
  el('repair-submit-fields').disabled=busy||!writeReady;el('repair-review-fields').disabled=busy||!writeReady;
  for(const id of ['repair-note-input','repair-evidence-input'])el(id).disabled=busy||Boolean(pending);
  el('repair-choice').disabled=busy||Boolean(verdict);el('repair-reason-input').disabled=busy||Boolean(verdict);
  el('repair-submit').disabled=busy||!writeReady||!view?.may_submit||!el('repair-submit-confirm').checked;
  el('repair-review').disabled=busy||!writeReady||!view?.may_verify||!el('repair-review-confirm').checked;
 }
 function hide(){view=null;writeReady=false;epoch++;for(const id of ['repair-record','repair-submit-section','repair-review-section'])el(id).hidden=true;for(const id of ['repair-notes','repair-evidence','repair-verdict','repair-binding'])el(id).textContent='';el('repair-submit-confirm').checked=false;el('repair-review-confirm').checked=false;actions();}
 function clear(){pending=null;verdict=null;el('repair-submit-form').reset();el('repair-review-form').reset();hide();}
 function clearAssigned(){assignedAfter=null;assignedEpoch++;el('assigned-list').replaceChildren();el('assigned-more').hidden=true;el('assigned-status').textContent='';}
 function clearReviews(){reviewAfter=null;reviewEpoch++;el('review-queue-list').replaceChildren();el('review-queue-more').hidden=true;el('review-queue-status').textContent='';}
 function denied(){member=null;clear();clearAssigned();clearReviews();say('repair-session','Access is unavailable. Sign in again or refresh current access.','الوصول غير متاح. سجّل الدخول مجدداً أو حدّث صلاحياتك.');}
 async function request(path,body){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
  try{let headers={},method='GET';if(body){const response=await fetch(base+'/session/csrf',{credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});if(!response.ok)throw Object.assign(Error(),{status:response.status});const token=await response.json();if(typeof token.csrf_token!=='string')throw Error('csrf');headers={'Content-Type':'application/json','X-CSRF-Token':token.csrf_token};method='POST';}
   const response=await fetch(path,{method,headers,body:body?JSON.stringify(body):undefined,credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});if(!response.ok)throw Object.assign(Error(),{status:response.status});return await response.json();
  }finally{clearTimeout(timer);}
 }
 function flags(data){if(data.actor_id!==member?.user_id||data.mode!=='mock'||data.reference_only!==true||data.operational_dispatch!==false||data.incident_closed!==false)throw Error('mode');}
 function submission(row,v){
  if(!row||!uuid(row.id)||row.organization_id!==member.organization_id||row.work_order_id!==v.work_order_id||row.incident_version!==v.current_version||row.receipt_id!==v.receipt_id||!Number.isInteger(row.sequence)||row.sequence<1||row.sequence>50||!uuid(row.submitted_by)||!['submitted','rejected','verified'].includes(row.status)||typeof row.notes!=='string'||row.notes.length>3000||typeof row.evidence_note!=='string'||row.evidence_note.length>1000||!Number.isFinite(Date.parse(row.submitted_at)))throw Error('submission');
  if(row.status==='submitted'){if(row.reviewed_by!==null||row.reviewed_at!==null||row.reason!==null)throw Error('verdict');}
  else if(!uuid(row.reviewed_by)||row.reviewed_by===row.submitted_by||!Number.isFinite(Date.parse(row.reviewed_at))||typeof row.reason!=='string'||row.reason.length<1||row.reason.length>1000)throw Error('verdict');
  return row;
 }
 function show(data,id){
  flags(data);const v=data.view;
  if(!v||v.incident_id!==id||v.organization_id!==member.organization_id||!uuid(v.work_order_id)||!uuid(v.receipt_id)||!Number.isInteger(v.current_version)||v.current_version<1||typeof v.may_submit!=='boolean'||typeof v.may_verify!=='boolean'||(v.may_submit&&v.may_verify))throw Error('binding');
  if(v.latest!==null)submission(v.latest,v);
  if(v.may_verify&&v.latest?.status!=='submitted')throw Error('review');
  if(v.may_submit&&v.latest!==null&&v.latest.status!=='rejected')throw Error('submit');
  if(pending&&(pending.work_order_id!==v.work_order_id||pending.version!==v.current_version||pending.receipt_id!==v.receipt_id))pending=null;
  if(verdict&&(verdict.work_order_id!==v.work_order_id||verdict.version!==v.current_version||verdict.submission_id!==v.latest?.id))verdict=null;
  view=v;writeReady=true;
  if(v.latest&&v.latest.status!=='rejected')pending=null;
  if(v.latest&&v.latest.status!=='submitted')verdict=null;
  el('repair-record').hidden=false;el('repair-binding').textContent=id+' · v'+v.current_version+' · '+v.receipt_id;
  const row=v.latest;
  const names={submitted:['Submitted — awaiting independent review','تم التسليم — بانتظار مراجعة مستقلة'],rejected:['Rejected — a new submission is required','مرفوض — يلزم تسليم جديد'],verified:['Fictional notes verified — incident remains open','تم توثيق الملاحظات التجريبية — البلاغ لا يزال مفتوحاً']};
  say('repair-state',...(row?names[row.status]:['No saved repair notes','لا توجد ملاحظات إصلاح محفوظة']));
  el('repair-notes').textContent=row?.notes||'';el('repair-evidence').textContent=row?.evidence_note||'';el('repair-verdict').textContent=row?.reason||'';
  say('repair-access','Only actions allowed by current server checks appear. Expired approval can leave this record read-only.','تظهر فقط الإجراءات المسموحة بفحوص الخادم الحالية. قد يجعل انتهاء الاعتماد السجل للقراءة فقط.');
  el('repair-submit-section').hidden=!v.may_submit;el('repair-review-section').hidden=!v.may_verify;
  el('repair-submit-confirm').checked=false;el('repair-review-confirm').checked=false;actions();
 }
 async function assigned(reset){
  if(busy||!member)return;if(reset)clearAssigned();
  const generation=assignedEpoch,org=member.organization_id,user=member.user_id,after=assignedAfter;
  busy=true;actions();say('assigned-status','Reading current assignments…','جارٍ قراءة التكليفات الحالية…');
  try{const data=await request(api+'/repairs/assigned?limit=10'+(!reset&&after?'&after='+after:''));if(generation!==assignedEpoch||member?.organization_id!==org||member?.user_id!==user)return;if(data.actor_id!==user||data.page?.organization_id!==org)throw Object.assign(Error('assignment context'),{status:403});flags(data);const page=data.page;
   if(!page||page.organization_id!==org||!Array.isArray(page.items)||page.items.length>10||(page.next_after!==null&&!uuid(page.next_after))||(after&&page.next_after!==null&&page.next_after<=after))throw Error('assigned page');
   const seen=new Set();for(const row of page.items){if(!uuid(row.incident_id)||!uuid(row.work_order_id)||seen.has(row.work_order_id)||!Number.isInteger(row.current_version)||row.current_version<1||!['not_submitted','submitted','rejected','verified'].includes(row.repair_state)||typeof row.may_submit!=='boolean'||(row.may_submit&&['submitted','verified'].includes(row.repair_state)))throw Error('assignment');seen.add(row.work_order_id);}
   for(const row of page.items){if(el('assigned-list').querySelector('[data-assigned-order="'+row.work_order_id+'"]'))continue;const li=document.createElement('li'),button=document.createElement('button');button.type='button';button.dataset.assignedIncident=row.incident_id;button.dataset.assignedOrder=row.work_order_id;
    const names={not_submitted:['Ready for fictional notes','جاهز للملاحظات التجريبية'],submitted:['Awaiting supervisor','بانتظار المشرف'],rejected:['New submission requested','مطلوب تسليم جديد'],verified:['Fictional notes verified','تم توثيق الملاحظات التجريبية']};
    sayLabel(button,names[row.repair_state][0]+(row.may_submit?'':' · Read only')+' · v'+row.current_version+' · '+row.incident_id,names[row.repair_state][1]+(row.may_submit?'':' · للقراءة فقط')+' · v'+row.current_version+' · '+row.incident_id);
    button.addEventListener('click',()=>openRepair(row.incident_id));li.append(button);el('assigned-list').append(li);}
   assignedAfter=page.next_after;el('assigned-more').hidden=!assignedAfter;
   if(el('assigned-list').children.length)say('assigned-status','Current receipt-backed assignments. Opening a record rechecks access.','تكليفات حالية ذات إيصالات موثّقة. يُفحص الوصول مجدداً عند فتح السجل.');
   else if(assignedAfter)say('assigned-status','No eligible repairs on this page. Read the next page to continue.','لا توجد إصلاحات مؤهلة في هذه الصفحة. اقرأ الصفحة التالية للمتابعة.');
   else say('assigned-status','No eligible assigned repairs are available. Current work permission and a fictional receipt are required.','لا توجد إصلاحات مكلّف بها مؤهلة. تلزم صلاحية عمل حالية وإيصال تجريبي.');
  }catch(error){if(generation!==assignedEpoch)return;clearAssigned();if([401,403].includes(error.status))denied();else say('assigned-status','Assignments are unavailable or changed. Refresh this read; no repair was submitted.','التكليفات غير متاحة أو تغيّرت. حدّث القراءة؛ لم يتم تسليم إصلاح.');}
  finally{busy=false;actions();}
 }
 function sayLabel(node,en,arabic){node.dataset.en=en;node.dataset.ar=arabic;node.textContent=t(en,arabic);}
 function openRepair(id){if(busy)return;if((pending||verdict||el('repair-note-input').value||el('repair-evidence-input').value||el('repair-reason-input').value)&&!confirm(t('Replace unsaved or pending repair notes? Read saved state before starting a new submission.','استبدال الملاحظات غير المحفوظة أو المعلّقة؟ اقرأ الحالة المحفوظة قبل بدء تسليم جديد.')))return;clear();el('repair-incident').value=id;load(true);}
 async function reviews(reset){
  if(busy||!member)return;if(reset)clearReviews();const generation=reviewEpoch,org=member.organization_id,user=member.user_id,after=reviewAfter;
  busy=true;actions();say('review-queue-status','Reading submissions awaiting review…','جارٍ قراءة التسليمات بانتظار المراجعة…');
  try{const data=await request(api+'/repairs/pending-reviews?limit=10'+(!reset&&after?'&after='+after:''));if(generation!==reviewEpoch||member?.organization_id!==org||member?.user_id!==user)return;if(data.actor_id!==user||data.page?.organization_id!==org)throw Object.assign(Error('review context'),{status:403});flags(data);const page=data.page;
   if(!Array.isArray(page.items)||page.items.length>10||(page.next_after!==null&&!uuid(page.next_after))||(after&&page.next_after!==null&&page.next_after<=after))throw Error('review page');
   const seen=new Set();for(const row of page.items){if(!uuid(row.incident_id)||!uuid(row.work_order_id)||!uuid(row.submission_id)||seen.has(row.submission_id)||!Number.isInteger(row.current_version)||row.current_version<1||!Number.isInteger(row.sequence)||row.sequence<1||row.sequence>50)throw Error('review item');seen.add(row.submission_id);}
   for(const row of page.items){if(el('review-queue-list').querySelector('[data-review-submission="'+row.submission_id+'"]'))continue;const li=document.createElement('li'),button=document.createElement('button');button.type='button';button.dataset.reviewSubmission=row.submission_id;
    sayLabel(button,'Open submission '+row.sequence+' for review · v'+row.current_version+' · '+row.incident_id,'فتح التسليم '+row.sequence+' للمراجعة · v'+row.current_version+' · '+row.incident_id);button.addEventListener('click',()=>openRepair(row.incident_id));li.append(button);el('review-queue-list').append(li);}
   reviewAfter=page.next_after;el('review-queue-more').hidden=!reviewAfter;
   if(el('review-queue-list').children.length)say('review-queue-status','Current submissions ready for independent review. Opening rechecks the latest record.','تسليمات حالية جاهزة لمراجعة مستقلة. يُفحص أحدث سجل عند الفتح.');
   else if(reviewAfter)say('review-queue-status','No eligible submissions on this page. Read the next page to continue.','لا توجد تسليمات مؤهلة في هذه الصفحة. اقرأ الصفحة التالية للمتابعة.');
   else say('review-queue-status','No submissions are currently ready within your review scope.','لا توجد تسليمات جاهزة حالياً ضمن صلاحية مراجعتك.');
  }catch(error){if(generation!==reviewEpoch)return;clearReviews();if([401,403].includes(error.status))denied();else say('review-queue-status','Review list is unavailable or changed. Refresh the read; no verdict was saved.','قائمة المراجعة غير متاحة أو تغيّرت. حدّث القراءة؛ لم يُحفظ قرار.');}
  finally{busy=false;actions();}
 }
 async function refresh(){if(busy)return;busy=true;member=null;clear();clearAssigned();clearReviews();actions();try{const data=await request(base+'/session/me');if(!uuid(data.user_id)||!uuid(data.organization_id))throw Error('member');member=data;say('repair-session','Current member access confirmed. Fictional local work only.','تم تأكيد صلاحيات العضو الحالية. عمل محلي تجريبي فقط.');}catch{denied();}finally{busy=false;actions();}if(member){await assigned(true);if(member)await reviews(true);}}
 async function load(focusRecord=false){if(busy||!member)return;const id=el('repair-incident').value.trim();if(!uuid(id)){say('repair-status','Enter the canonical saved report reference.','أدخل مرجع البلاغ المحفوظ الصحيح.');return;}
  if(view&&view.incident_id!==id)clear();hide();const generation=epoch,org=member.organization_id;busy=true;actions();say('repair-status','Reading saved repair…','جارٍ قراءة الإصلاح المحفوظ…');
  try{const data=await request(api+'/incidents/'+id+'/repair-view');if(generation!==epoch||member?.organization_id!==org)return;show(data,id);if(focusRecord){el('repair-record-title').tabIndex=-1;el('repair-record-title').focus({preventScroll:true});el('repair-record-title').scrollIntoView({block:'start'});}say('repair-status','Saved repair read. No repair was submitted or verified.','تمت قراءة الإصلاح المحفوظ. لم يتم تسليم إصلاح أو توثيقه.');}
  catch(error){if(generation!==epoch)return;hide();if([401,403].includes(error.status))denied();else say('repair-status','Repair is unavailable, denied or changed. Check the reference and read again. No write was attempted.','الإصلاح غير متاح أو ممنوع أو تغيّر. تحقق من المرجع واقرأ مجدداً. لم تتم محاولة كتابة.');}
  finally{busy=false;actions();}
 }
 async function save(review){if(busy||!writeReady||!view||!member)return;const form=el(review?'repair-review-form':'repair-submit-form');if(!form.reportValidity()||!el(review?'repair-review-confirm':'repair-submit-confirm').checked||!(review?view.may_verify:view.may_submit))return;
  const captured=view,id=view.incident_id,generation=epoch,org=member.organization_id;
  const binding={work_order_id:view.work_order_id,version:view.current_version,receipt_id:view.receipt_id,reference_only_confirmed:true};
  if(review&&!verdict)verdict={...binding,submission_id:view.latest.id,decision:el('repair-choice').value,reason:el('repair-reason-input').value};
  if(!review&&!pending)pending={...binding,request_id:crypto.randomUUID(),notes:el('repair-note-input').value,evidence_note:el('repair-evidence-input').value};
  const body=review?verdict:pending;busy=true;writeReady=false;actions();say('repair-status','Saving fictional repair record…','جارٍ حفظ سجل الإصلاح التجريبي…');
  try{const data=await request(api+'/incidents/'+id+(review?'/repair-verdicts':'/repair-submissions'),body);if(generation!==epoch||member?.organization_id!==org)return;flags(data);if(data.organization_id!==org||data.incident_id!==id)throw Error('context');const row=submission(data.submission,captured);
   if(review&&(row.id!==body.submission_id||row.status!==body.decision||row.reason!==body.reason))throw Error('verdict binding');
   if(!review&&(row.submitted_by!==member.user_id||row.notes!==body.notes.trim()||row.evidence_note!==body.evidence_note.trim()))throw Error('note binding');
   pending=null;verdict=null;el('repair-submit-form').reset();el('repair-review-form').reset();hide();say('repair-status','Record saved. Read saved repair to inspect its current state. The incident remains open.','تم حفظ السجل. اقرأ الإصلاح المحفوظ للاطلاع على حالته الحالية. يبقى البلاغ مفتوحاً.');
  }catch(error){if(generation!==epoch)return;hide();if([401,403].includes(error.status))denied();else if([400,422].includes(error.status)){pending=null;verdict=null;say('repair-status','The fields were rejected. Read saved repair, then correct the notes before saving again.','رُفضت الحقول. اقرأ الإصلاح المحفوظ ثم صحّح الملاحظات قبل الحفظ مجدداً.');}else say('repair-status','Save outcome is unconfirmed. Read saved repair before any retry. The exact pending command is retained; no automatic retry occurs.','نتيجة الحفظ غير مؤكدة. اقرأ الإصلاح المحفوظ قبل إعادة المحاولة. تم الاحتفاظ بالأمر المعلّق نفسه؛ لا توجد إعادة محاولة تلقائية.');}
  finally{busy=false;el('repair-submit-confirm').checked=false;el('repair-review-confirm').checked=false;actions();}
 }
 el('repair-language').addEventListener('click',()=>{ar=!ar;language();});
 el('repair-refresh').addEventListener('click',refresh);el('repair-load-form').addEventListener('submit',e=>{e.preventDefault();load();});
 el('assigned-load').addEventListener('click',()=>assigned(true));el('assigned-more').addEventListener('click',()=>assigned(false));
 el('review-queue-load').addEventListener('click',()=>reviews(true));el('review-queue-more').addEventListener('click',()=>reviews(false));
 el('repair-submit-form').addEventListener('submit',e=>{e.preventDefault();save(false);});el('repair-review-form').addEventListener('submit',e=>{e.preventDefault();save(true);});
 for(const id of ['repair-submit-confirm','repair-review-confirm'])el(id).addEventListener('change',actions);
 el('repair-incident').addEventListener('input',()=>{clear();say('repair-status','Read the selected report before editing repair notes.','اقرأ البلاغ المحدد قبل تحرير ملاحظات الإصلاح.');});
 window.addEventListener('pagehide',()=>{member=null;clear();clearAssigned();clearReviews();});window.addEventListener('pageshow',e=>{if(e.persisted)refresh();});
 language();refresh();
})();
