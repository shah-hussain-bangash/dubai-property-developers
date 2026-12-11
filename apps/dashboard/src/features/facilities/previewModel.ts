/** Synthetic UI model only. It performs no fetch, persistence or authorization. */
export type Role = 'admin' | 'supervisor' | 'technician' | 'resident' | 'sales';
export type Stage = 'reported' | 'details' | 'assessed' | 'rejected' | 'approved' | 'pending' | 'uncertain' | 'delivered' | 'working' | 'completed' | 'closed' | 'reopen';
export type Action = 'assess' | 'details' | 'reject' | 'reply' | 'approve' | 'dispatch' | 'timeout' | 'receipt' | 'reconcile' | 'start' | 'complete' | 'incomplete' | 'close' | 'reopen' | 'acceptReopen' | 'edit' | 'expire' | 'reassign' | 'duplicate' | 'urgent' | 'ack' | 'missed';
export type Incident = {id:string; title:string; arabic:string; category:'water'|'ac'; building:string; unit:string; asset:string; reporter:string; details:string; version:number; stage:Stage; urgent:boolean; acknowledged:boolean; assignee:string; approval?:{version:number;scope:string;assignee:string;expired:boolean}; order?:string; receipt?:string; repair?:string; evidence?:string; related?:string; note:string; events:string[]};
export const technicians = [{id:'TECH-01',name:'Fictional Alex / أليكس تجريبي',category:'water',available:true},{id:'TECH-02',name:'Fictional Amal / أمل تجريبية',category:'ac',available:true},{id:'TECH-03',name:'Fictional Samir / سمير تجريبي',category:'water',available:false}];
export function fixtures():Incident[]{return [
 {id:'FAC-101',title:'Water reported near the service riser',arabic:'بلاغ مياه قرب عمود الخدمات',category:'water',building:'Cedar A',unit:'101',asset:'PIPE-101',reporter:'RES-01',details:'Fictional resident reports visible water. Source and safety have not been established.',version:1,stage:'reported',urgent:true,acknowledged:false,assignee:'TECH-01',note:'',events:['Synthetic report received · v1']},
 {id:'FAC-102',title:'AC cooling complaint',arabic:'بلاغ ضعف التبريد',category:'ac',building:'Cedar A',unit:'202',asset:'AC-202',reporter:'RES-02',details:'Fictional cooling complaint. Duration and operating conditions requested.',version:1,stage:'reported',urgent:false,acknowledged:false,assignee:'TECH-02',note:'',events:['Synthetic report received · v1']},
 {id:'FAC-090',title:'Earlier AC complaint',arabic:'بلاغ سابق للتكييف',category:'ac',building:'Cedar A',unit:'202',asset:'AC-202',reporter:'RES-02',details:'Historical fictional sample, not a measured operational outcome.',version:1,stage:'closed',urgent:false,acknowledged:true,assignee:'TECH-02',repair:'Synthetic historical repair record',evidence:'Fixture evidence reference',note:'Sample closure',events:['Synthetic historical closure · no real job']},
 ];}
export const scope=(i:Incident)=>`${i.building}/${i.unit}/${i.asset}/repair`;
export const canSee=(i:Incident,role:Role,actor:string)=>role==='admin'||role==='supervisor'||(role==='resident'&&i.reporter===actor)||(role==='technician'&&i.assignee===actor&&['delivered','working','completed','closed'].includes(i.stage));
export function transition(i:Incident,action:Action,role:Role,actor:string,note:string,assignee:string,available:boolean):Incident{
 const supervisor=role==='supervisor', reporter=role==='resident'&&i.reporter===actor, tech=role==='technician'&&i.assignee===actor;
 if(!canSee(i,role,actor))throw Error('scope');
 const require=(value:boolean,reason='transition')=>{if(!value)throw Error(reason);};
 const out={...i,events:[...i.events]};
 const reason=()=>require(Boolean(note.trim()),'reason');
 const change=()=>{out.version++;out.approval=undefined;};
 switch(action){
 case 'urgent':out.urgent=true;out.acknowledged=false;break;
 case 'ack':require(supervisor);out.acknowledged=true;break;
 case 'missed':require(supervisor&&i.urgent&&!i.acknowledged);out.note='Simulated acknowledgement deadline missed; escalation requires an approved policy.';break;
 case 'assess':require(supervisor&&['reported','assessed'].includes(i.stage));out.stage='assessed';break;
 case 'details':require(supervisor&&['reported','assessed'].includes(i.stage));reason();out.stage='details';break;
 case 'reject':require(supervisor&&['reported','assessed','details'].includes(i.stage));reason();out.stage='rejected';break;
 case 'reply':require(reporter&&i.stage==='details');reason();change();out.details=note;out.stage='reported';break;
 case 'edit':require((supervisor||reporter)&&!['pending','uncertain','delivered','working','completed','closed'].includes(i.stage));reason();change();out.details=note;out.stage='reported';break;
 case 'duplicate':require(supervisor&&['reported','assessed'].includes(i.stage));reason();require(note.trim()!==i.id,'reason');out.related=note.trim();break;
 case 'approve':require(supervisor&&i.stage==='assessed');require(available,'unavailable');out.assignee=assignee;out.approval={version:i.version,scope:scope(i),assignee,expired:false};out.stage='approved';break;
 case 'expire':require(supervisor&&i.stage==='approved'&&Boolean(i.approval));out.approval={...i.approval!,expired:true};break;
 case 'dispatch':require(supervisor&&i.stage==='approved');require(Boolean(i.approval)&&i.approval!.version===i.version&&i.approval!.scope===scope(i)&&i.approval!.assignee===i.assignee&&!i.approval!.expired,'approval');require(available,'unavailable');out.order=i.order||`WO-${i.id}`;out.stage='pending';break;
 case 'timeout':require(supervisor&&i.stage==='pending');out.stage='uncertain';break;
 case 'receipt':require(supervisor&&i.stage==='pending');out.receipt=`DEMO-RECEIPT-${i.id}`;out.stage='delivered';break;
 case 'reconcile':require(supervisor&&i.stage==='uncertain');out.receipt=`DEMO-RECEIPT-${i.id}`;out.stage='delivered';break;
 case 'reassign':require(supervisor&&['approved','delivered','working'].includes(i.stage));reason();require(available&&assignee!==i.assignee,'unavailable');change();out.assignee=assignee;out.stage='assessed';out.receipt=undefined;break;
 case 'start':require(tech&&i.stage==='delivered');out.stage='working';break;
 case 'complete':require(tech&&['delivered','working'].includes(i.stage));reason();require(Boolean(i.evidence),'evidence');out.repair=note;out.stage='completed';break;
 case 'incomplete':require(supervisor&&i.stage==='completed');reason();out.stage='delivered';out.repair=undefined;out.evidence=undefined;break;
 case 'close':require(supervisor&&i.stage==='completed'&&Boolean(i.repair)&&Boolean(i.evidence));reason();out.stage='closed';break;
 case 'reopen':require(reporter&&i.stage==='closed');reason();out.stage='reopen';break;
 case 'acceptReopen':require(supervisor&&i.stage==='reopen');reason();change();out.stage='reported';out.repair=undefined;out.evidence=undefined;out.receipt=undefined;break;
 }
 if(note.trim())out.note=note.trim();
 out.events.push(`${action} · ${role}/${actor} · v${out.version}${note.trim()?' · '+note.trim():''}`);
 return out;
}
export function validateReadings(csv:string):{errors:string[];count:number;baseline?:number;latest?:number;deviation?:boolean}{
 const lines=csv.trim().split(/\r?\n/);const errors:string[]=[];
 if(lines[0]!=='meter,date,value,unit')return {errors:['header'],count:0};
 if(lines.length>201)return {errors:['limit'],count:0};
 const rows=lines.slice(1).filter(Boolean).map(line=>line.split(','));
 const seen=new Set<string>();
 rows.forEach((r,index)=>{if(r.length!==4||!r[0].trim()||!/^\d{4}-\d{2}-\d{2}$/.test(r[1])||Number.isNaN(Date.parse(r[1]))||new Date(r[1]).toISOString().slice(0,10)!==r[1]||!/^\d+(\.\d+)?$/.test(r[2])||!Number.isFinite(Number(r[2]))||!['kWh','m3'].includes(r[3]))errors.push(`row ${index+2}`);if(seen.has(r[0]+'/'+r[1]))errors.push('duplicate');seen.add(r[0]+'/'+r[1]);});
 if(new Set(rows.map(r=>r[0])).size>1||new Set(rows.map(r=>r[3])).size>1)errors.push('mixed');
 rows.sort((a,b)=>a[1].localeCompare(b[1]));
 for(let n=1;n<rows.length;n++)if(Date.parse(rows[n][1])-Date.parse(rows[n-1][1])!==86400000)errors.push('interval');
 if(errors.length||rows.length<15)return {errors,count:rows.length};
 const prior=rows.slice(-15,-1).map(r=>Number(r[2])).sort((a,b)=>a-b);const baseline=(prior[6]+prior[7])/2;const latest=Number(rows.at(-1)![2]);
 return {errors,count:rows.length,baseline,latest,deviation:baseline>0&&latest>baseline*1.5};
}
