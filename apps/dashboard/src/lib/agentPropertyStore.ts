import {parseDubaiViewingTime,validPilotViewings,viewingDurationMs,type PilotViewing,type ViewingAction} from './pilotViewing';
import {validPilotFollowUp,type PilotFollowUp,type FollowUpAction} from './pilotFollowUp';
import {portalDataDirectory} from './portalOrganization';
import {metaId,metaStatus,metaSettings,assertReplyWindow,sendMetaText,type Delivery,type parseMetaMessages} from './metaMessaging';
import {publicPhoto} from './publicPhoto';import type {Publication,PublicListing} from './propertyPublication';
import {previewTemplate,emptyOutreach,validateOutreach,objectFields,outreachText,channelValue,audienceInput,templateInput,inboundInput,type OutreachState,type Conversation} from './outreachWorkflow';
import type {EnquiryInput,PortalEnquiry,EnquiryRecord,ConnectorRecord} from './enquiryWorkflow';
import type {AgentClient,ClientInput,AgentTask,TaskInput} from './agentWorkflow';
/** Private agent property records. Permission checks and mutations share one lock. */
import {randomBytes,createHash,timingSafeEqual} from 'node:crypto';import {mkdir,open,readFile,rename,stat,unlink} from 'node:fs/promises';import path from 'node:path';
export type Actor={kind:'admin';id:'admin'}|{kind:'member';id:string};
export type AccessStatus='not_requested'|'pending'|'approved'|'revoked';
export type PropertyInput={title:string;location:string;type:string;purpose:string;price:number;beds:number;baths:number;area:number;description:string;cover:string;status:string};
export type AgentProperty=PropertyInput&{id:string;agentId:string;reference:string;version:number;createdAt:number;updatedAt:number;deletedAt:number|null;photos?:PropertyPhoto[]};
export type PropertyPhoto={id:string;mime:string;size:number};
export type SavedView={id:string;memberId:string;name:string;search:string;status:string;purpose:string;sort:string};
type Access={memberId:string;status:Exclude<AccessStatus,'not_requested'>;updatedAt:number};
export type Audit={id:string;actor:string;action:string;subject:string;at:number};
type Store={pilotViewings?:PilotViewing[];pilotFollowUps?:PilotFollowUp[];outreach?:OutreachState;publications?:Publication[];schema:1;revision:number;access:Access[];properties:AgentProperty[];audit:Audit[];views?:SavedView[];clients?:AgentClient[];tasks?:AgentTask[];enquiries?:EnquiryRecord[];connectors?:ConnectorRecord[];tickets?:{digest:string;at:number}[];intake?:{at:number;source:string}[]};
export class AgentError extends Error{constructor(public code:string,public status:number){super(code);}}
const fail=(code:string,status=400):never=>{throw new AgentError(code,status);};
const idOk=(v:unknown):v is string=>typeof v==='string'&&/^[a-f0-9]{32}$/.test(v);
const text=(v:unknown,max:number,required=false)=>{if(typeof v!=='string'||v.trim().length>max||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(v)||required&&!v.trim())return fail('Check the property details.');return v.trim();};
const number=(v:unknown,min:number,max:number)=>{if(typeof v!=='number'||!Number.isFinite(v)||v<min||v>max)return fail('Check the property numbers.');return v;};
const count=(v:unknown)=>Number.isInteger(v)?number(v,0,30):fail('Bedrooms and bathrooms must be whole numbers.');
const one=(v:unknown,allowed:string[])=>typeof v==='string'&&allowed.includes(v)?v:fail('Choose a valid property option.');
const fields=['title','location','type','purpose','price','beds','baths','area','description','cover','status'];
export function propertyInput(input:unknown):PropertyInput{if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).some(k=>!fields.includes(k)))return fail('Invalid property fields.');const b=input as Record<string,unknown>;return {title:text(b.title,120,true),location:text(b.location,120,true),type:one(b.type,['Apartment','Villa','Townhouse','Penthouse','Commercial','Land']),purpose:one(b.purpose,['Sale','Rent']),price:number(b.price,1,10000000000),beds:count(b.beds),baths:count(b.baths),area:number(b.area,1,10000000),description:text(b.description,4000),cover:one(b.cover,['marina','villa','skyline']),status:one(b.status,['Draft','Available','Under offer','Closed'])};}
async function storage<T>(action:(s:Store)=>T|Promise<T>,write=false):Promise<T>{
 const dir=portalDataDirectory();await mkdir(dir,{recursive:true,mode:0o700});const lock=path.join(dir,'agent-portal.lock');let handle;
 for(let i=0;i<80;i++){try{handle=await open(lock,'wx',0o600);break;}catch(e){if((e as NodeJS.ErrnoException).code!=='EEXIST')throw new AgentError('Property storage is unavailable.',503);try{if(Date.now()-(await stat(lock)).mtimeMs>60000)await unlink(lock);}catch{}await new Promise(r=>setTimeout(r,25));}}
 if(!handle)throw new AgentError('Property storage is busy. Please try again.',503);const file=path.join(dir,'agent-portal.json');
 try{let s:Store;try{s=decodePortalStore(await readFile(file,'utf8'));
 }catch(e){if((e as NodeJS.ErrnoException).code==='ENOENT')s={schema:1,revision:0,access:[],properties:[],audit:[]};else throw new AgentError('Property storage could not be read safely.',503);}
 const result=await action(s);if(write){s.revision++;if(JSON.stringify(s).length>6000000)return fail('The local workspace capacity has been reached.',409);const tmp=file+'.'+randomBytes(8).toString('hex')+'.tmp';const writer=await open(tmp,'wx',0o600);try{await writer.writeFile(JSON.stringify(s),'utf8');await writer.sync();}finally{await writer.close();}try{await rename(tmp,file);}finally{await unlink(tmp).catch(()=>undefined);}}return result;
 }finally{await handle.close();await unlink(lock).catch(()=>undefined);}
}

function decodePortalStore(raw:string):Store{if(raw.length>6000000)throw Error();const s=JSON.parse(raw) as Store;
 if(s.outreach!==undefined)validateOutreach(s.outreach);
 if(s.pilotViewings!==undefined&&!validPilotViewings(s.pilotViewings))throw Error();
 if(s.pilotFollowUps!==undefined&&(!Array.isArray(s.pilotFollowUps)||s.pilotFollowUps.length>1000||!s.pilotFollowUps.every(validPilotFollowUp)||new Set(s.pilotFollowUps.map(row=>row.enquiryId)).size!==s.pilotFollowUps.length))throw Error();
 if(s.schema!==1||!Number.isSafeInteger(s.revision)||s.revision<0||!Array.isArray(s.access)||s.access.length>200||!Array.isArray(s.properties)||s.properties.length>500||!Array.isArray(s.audit)||s.audit.length>1000)throw Error();
 if(!s.access.every(a=>idOk(a.memberId)&&['pending','approved','revoked'].includes(a.status)&&Number.isFinite(a.updatedAt))||new Set(s.access.map(a=>a.memberId)).size!==s.access.length)throw Error();
 if(s.publications!==undefined&&(!Array.isArray(s.publications)||s.publications.length>500||new Set(s.publications.map(p=>p.propertyId)).size!==s.publications.length||!s.publications.every(p=>validPublication(p))))throw Error();
 if(s.enquiries!==undefined&&(!Array.isArray(s.enquiries)||s.enquiries.length>1000||new Set(s.enquiries.map(e=>e.id)).size!==s.enquiries.length||!s.enquiries.every(e=>validEnquiry(e))))throw Error();
 if(s.connectors!==undefined&&(!Array.isArray(s.connectors)||s.connectors.length>8||!s.connectors.every(c=>idOk(c.id)&&['n8n','crm','whatsapp','email'].includes(c.kind)&&typeof c.name==='string'&&c.name.length<=60&&/^[a-f0-9]{64}$/.test(c.digest)&&typeof c.enabled==='boolean'&&Number.isFinite(c.createdAt)&&(c.lastReceivedAt===null||Number.isFinite(c.lastReceivedAt))&&Number.isSafeInteger(c.received)&&c.received>=0)))throw Error();
 if(s.tickets!==undefined&&(!Array.isArray(s.tickets)||s.tickets.length>100||!s.tickets.every(t=>/^[a-f0-9]{64}$/.test(t.digest)&&Number.isFinite(t.at))))throw Error();
 if(s.intake!==undefined&&(!Array.isArray(s.intake)||s.intake.length>1000||!s.intake.every(t=>Number.isFinite(t.at)&&typeof t.source==='string'&&t.source.length<=40)))throw Error();
 if(s.clients!==undefined&&(!Array.isArray(s.clients)||s.clients.length>500||new Set(s.clients.map(c=>c.id)).size!==s.clients.length||!s.clients.every(c=>validRecord(c)&&Array.isArray(c.shortlist)&&c.shortlist.length<=4&&c.shortlist.every(idOk)&&new Set(c.shortlist).size===c.shortlist.length&&(c.archivedAt===null||Number.isFinite(c.archivedAt))&&clientInput(Object.fromEntries(clientFields.map(k=>[k,c[k as keyof AgentClient]]))))))throw Error();
 if(s.tasks!==undefined&&(!Array.isArray(s.tasks)||s.tasks.length>1000||new Set(s.tasks.map(t=>t.id)).size!==s.tasks.length||!s.tasks.every(t=>validRecord(t)&&taskInput(Object.fromEntries(taskFields.map(k=>[k,t[k as keyof AgentTask]]))))))throw Error();
 if(s.views!==undefined&&(!Array.isArray(s.views)||s.views.length>1000||!s.views.every(v=>idOk(v.id)&&idOk(v.memberId)&&validView(v))))throw Error();
 for(const p of s.properties){if(p.photos!==undefined&&(!Array.isArray(p.photos)||p.photos.length>6||!p.photos.every(f=>idOk(f.id)&&['image/jpeg','image/png','image/webp'].includes(f.mime)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=2097152)||new Set(p.photos.map(f=>f.id)).size!==p.photos.length))throw Error();if(!idOk(p.id)||!idOk(p.agentId)||!/^DPD-[A-F0-9]{8}$/.test(p.reference)||!Number.isSafeInteger(p.version)||p.version<1||!Number.isFinite(p.createdAt)||!Number.isFinite(p.updatedAt)||(p.deletedAt!==null&&!Number.isFinite(p.deletedAt)))throw Error();propertyInput(Object.fromEntries(fields.map(k=>[k,p[k as keyof AgentProperty]])));}
 if(new Set(s.properties.map(p=>p.id)).size!==s.properties.length||!s.audit.every(a=>idOk(a.id)&&(a.actor==='admin'||idOk(a.actor))&&typeof a.action==='string'&&a.action.length<40&&idOk(a.subject)&&Number.isFinite(a.at)))throw Error();
 return s;}
export function validatePortalRecoveryState(raw:string){const s=decodePortalStore(raw);return {properties:s.properties.length,membersWithAccess:s.access.length,enquiries:(s.enquiries||[]).length,clients:(s.clients||[]).length,tasks:(s.tasks||[]).length};}
const status=(s:Store,id:string):AccessStatus=>s.access.find(a=>a.memberId===id)?.status||'not_requested';
function approved(s:Store,actor:Actor){if(actor.kind!=='admin'&&status(s,actor.id)!=='approved')fail('Admin approval is required for agent property access.',403);}
function audit(s:Store,a:Actor,action:string,subject:string){s.audit.push({id:randomBytes(16).toString('hex'),actor:a.id,action,subject,at:Date.now()});s.audit=s.audit.slice(-1000);}
export async function agentAccess(id:string){if(!idOk(id))return fail('Invalid member.',400);return storage(s=>status(s,id));}
export async function requestAgentAccess(actor:Actor){if(actor.kind!=='member')return fail('Use an agent account to request access.',403);return storage(s=>{const current=status(s,actor.id);if(current==='approved'||current==='pending')return current;const row=s.access.find(a=>a.memberId===actor.id);if(row){row.status='pending';row.updatedAt=Date.now();}else s.access.push({memberId:actor.id,status:'pending',updatedAt:Date.now()});audit(s,actor,'access_requested',actor.id);return 'pending' as const;},true);}
export async function setAgentAccess(actor:Actor,id:string,value:unknown){if(actor.kind!=='admin')return fail('Admin access is required.',403);if(!idOk(id)||!['approved','revoked'].includes(String(value)))return fail('Invalid access decision.');return storage(s=>{const row=s.access.find(a=>a.memberId===id);if(row){row.status=value as Access['status'];row.updatedAt=Date.now();}else s.access.push({memberId:id,status:value as Access['status'],updatedAt:Date.now()});if(value==='revoked')for(const p of s.publications||[])if(p.agentId===id&&['requested','published'].includes(p.state)){p.state='withdrawn';p.version++;p.updatedAt=Date.now();audit(s,actor,'publication_withdrawn',p.propertyId);}audit(s,actor,'access_'+value,id);return value;},true);}
export async function agentWorkspace(actor:Actor){return storage(s=>{const access=actor.kind==='admin'?'approved':status(s,actor.id);return {revision:s.revision,access,properties:access==='approved'?s.properties.filter(p=>actor.kind==='admin'||p.agentId===actor.id):[],enquiries:access==='approved'?(s.enquiries||[]).filter(e=>e.assignedTo===actor.id).map(enquiryProfile):[],clients:access==='approved'?(s.clients||[]).filter(c=>c.agentId===actor.id):[],tasks:access==='approved'?(s.tasks||[]).filter(t=>t.agentId===actor.id):[],views:access==='approved'?(s.views||[]).filter(v=>v.memberId===actor.id):[],activity:access==='approved'?s.audit.filter(e=>e.subject===actor.id||s.properties.some(p=>p.id===e.subject&&p.agentId===actor.id)||(s.enquiries||[]).some(q=>q.id===e.subject&&q.assignedTo===actor.id)||(s.clients||[]).some(c=>c.id===e.subject&&c.agentId===actor.id)||(s.tasks||[]).some(t=>t.id===e.subject&&t.agentId===actor.id)).slice(-100).reverse():[]};});}
export async function adminAgentWorkspace(actor:Actor){if(actor.kind!=='admin')return fail('Admin access is required.',403);return storage(s=>({revision:s.revision,access:s.access,properties:s.properties,audit:s.audit.slice(-20)}));}
export async function createAgentProperty(actor:Actor,input:unknown){const values=propertyInput(input);if(actor.kind!=='member')return fail('Create properties from an approved agent account.',403);return storage(s=>{approved(s,actor);if(s.properties.length>=500)return fail('The local property capacity has been reached.',409);const id=randomBytes(16).toString('hex'),now=Date.now();const p:AgentProperty={...values,id,agentId:actor.id,reference:'DPD-'+id.slice(0,8).toUpperCase(),version:1,createdAt:now,updatedAt:now,deletedAt:null};s.properties.push(p);audit(s,actor,'property_created',id);return p;},true);}
function owned(s:Store,a:Actor,id:string,version:unknown){approved(s,a);const p=s.properties.find(p=>p.id===id&&(a.kind==='admin'||p.agentId===a.id));if(!p)return fail('Property not found.',404);if(!Number.isSafeInteger(version)||p.version!==version)return fail('This property changed in another window. Reload and try again.',409);return p;}
export async function updateAgentProperty(a:Actor,id:string,version:unknown,input:unknown){const values=propertyInput(input);return storage(s=>{const p=owned(s,a,id,version);if(p.deletedAt!==null)return fail('Restore this property before editing it.',409);Object.assign(p,values,{version:p.version+1,updatedAt:Date.now()});audit(s,a,'property_updated',id);return p;},true);}
export async function deleteAgentProperty(a:Actor,id:string,version:unknown){return storage(s=>{const p=owned(s,a,id,version);if(p.deletedAt!==null)return fail('This property is already in Trash.',409);p.deletedAt=Date.now();p.updatedAt=Date.now();p.version++;audit(s,a,'property_trashed',id);return p;},true);}
export async function restoreAgentProperty(a:Actor,id:string,version:unknown){return storage(s=>{const p=owned(s,a,id,version);if(p.deletedAt===null)return fail('This property is not in Trash.',409);p.deletedAt=null;p.status='Draft';p.updatedAt=Date.now();p.version++;audit(s,a,'property_restored',id);return p;},true);}

function validView(v:SavedView){return typeof v.name==='string'&&v.name.trim().length>0&&v.name.length<=40&&typeof v.search==='string'&&v.search.length<=120&&['All statuses','Draft','Available','Under offer','Closed'].includes(v.status)&&['All purposes','Sale','Rent'].includes(v.purpose)&&['Newest','Price: low to high','Price: high to low'].includes(v.sort);}
export async function saveAgentView(a:Actor,input:unknown){if(a.kind!=='member')return fail('Use your agent workspace.',403);const b=input as SavedView;if(!b||Object.keys(b).some(k=>!['name','search','status','purpose','sort'].includes(k))||!validView(b))return fail('Check the saved view.');return storage(s=>{approved(s,a);s.views=s.views||[];if(s.views.length>=1000||s.views.filter(v=>v.memberId===a.id).length>=10)return fail('Keep up to ten saved views. Remove a view first.',409);const v={id:randomBytes(16).toString('hex'),memberId:a.id,name:b.name.trim(),search:b.search,status:b.status,purpose:b.purpose,sort:b.sort};s.views.push(v);return v;},true);}
export async function deleteAgentView(a:Actor,id:string){return storage(s=>{approved(s,a);const row=(s.views||[]).find(v=>v.id===id&&v.memberId===a.id);if(!row)return fail('Saved view not found.',404);s.views=(s.views||[]).filter(v=>v!==row);return {deleted:true};},true);}
export async function bulkAgentProperties(a:Actor,input:unknown){const b=input as {action:string;status?:string;items:{id:string;version:number}[]};if(!b||Object.keys(b).some(k=>!['action','status','items'].includes(k))||!['status','trash','restore'].includes(b.action)||!Array.isArray(b.items)||b.items.length<1||b.items.length>50||b.items.some(i=>!i||!idOk(i.id)||Object.keys(i).some(k=>!['id','version'].includes(k)))||new Set(b.items.map(i=>i.id)).size!==b.items.length)return fail('Select between one and fifty unique properties.');if(b.action==='status')one(b.status,['Draft','Available','Under offer','Closed']);return storage(s=>{const rows=b.items.map(i=>owned(s,a,i.id,i.version));if(rows.some(p=>b.action==='restore'?p.deletedAt===null:p.deletedAt!==null))return fail('Some selected properties changed. Refresh the portfolio.',409);for(const p of rows){if(b.action==='status')p.status=b.status!;else if(b.action==='trash')p.deletedAt=Date.now();else{p.deletedAt=null;p.status='Draft';}p.updatedAt=Date.now();p.version++;audit(s,a,b.action==='trash'?'property_trashed':b.action==='restore'?'property_restored':'property_updated',p.id);}return {count:rows.length};},true);}
// Accept raster formats only. A private, fixed MIME response prevents active document uploads.
export function rasterMime(bytes:Buffer){
 if(bytes.length<20||bytes.length>2097152)return fail('Choose a JPEG, PNG or WebP image up to 2 MB.',413);
 const valid=(w:number,h:number)=>w>0&&h>0&&w<=16384&&h<=16384&&w*h<=40000000;
 if(bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))&&bytes.subarray(12,16).toString()==='IHDR'&&bytes.length>=33&&valid(bytes.readUInt32BE(16),bytes.readUInt32BE(20)))return 'image/png';
 if(bytes[0]===255&&bytes[1]===216&&bytes[2]===255&&bytes[bytes.length-2]===255&&bytes[bytes.length-1]===217){let offset=2;while(offset+4<bytes.length){if(bytes[offset++]!==255)break;while(bytes[offset]===255)offset++;const marker=bytes[offset++];if(marker===218||marker===217)break;const length=bytes.readUInt16BE(offset);if(length<2||offset+length>bytes.length)break;if([192,193,194,195,197,198,199,201,202,203,205,206,207].includes(marker)&&length>=8&&valid(bytes.readUInt16BE(offset+5),bytes.readUInt16BE(offset+3)))return 'image/jpeg';offset+=length;}}
 if(bytes.subarray(0,4).toString()==='RIFF'&&bytes.subarray(8,12).toString()==='WEBP'&&bytes.length>=30){const type=bytes.subarray(12,16).toString();let w=0,h=0;if(type==='VP8X'){w=1+bytes.readUIntLE(24,3);h=1+bytes.readUIntLE(27,3);}else if(type==='VP8 '&&bytes.subarray(23,26).equals(Buffer.from([157,1,42]))){w=bytes.readUInt16LE(26)&16383;h=bytes.readUInt16LE(28)&16383;}else if(type==='VP8L'&&bytes[20]===47){const bits=bytes.readUInt32LE(21);w=(bits&16383)+1;h=((bits>>>14)&16383)+1;}if(valid(w,h))return 'image/webp';}
 return fail('The file is not a supported raster image, or its dimensions are too large.');
}
const photoPath=(id:string)=>path.join(portalDataDirectory(),'property-photos',id);
export async function addPropertyPhoto(a:Actor,id:string,version:unknown,bytes:Buffer){const mime=rasterMime(bytes);return storage(async s=>{const p=owned(s,a,id,version);if(p.deletedAt!==null)return fail('Restore this listing before adding photos.',409);if((p.photos||[]).length>=6)return fail('A listing can have up to six photos.',409);const photo={id:randomBytes(16).toString('hex'),mime,size:bytes.length};await mkdir(path.dirname(photoPath(photo.id)),{recursive:true,mode:0o700});const f=await open(photoPath(photo.id),'wx',0o600);try{await f.writeFile(bytes);await f.sync();}finally{await f.close();}p.photos=[...(p.photos||[]),photo];p.version++;p.updatedAt=Date.now();audit(s,a,'photo_added',p.id);return p;},true);}
export async function readPropertyPhoto(a:Actor,id:string,photoId:string){if(!idOk(photoId))return fail('Photo not found.',404);return storage(async s=>{approved(s,a);const p=s.properties.find(p=>p.id===id&&(a.kind==='admin'||p.agentId===a.id));const photo=p?.photos?.find(f=>f.id===photoId);if(!photo)return fail('Photo not found.',404);return {bytes:await readFile(photoPath(photo.id)),mime:photo.mime};});}
export async function removePropertyPhoto(a:Actor,id:string,photoId:string,version:unknown){if(!idOk(photoId))return fail('Photo not found.',404);return storage(async s=>{const p=owned(s,a,id,version);if(p.deletedAt!==null)return fail('Restore this listing before editing photos.',409);if(!p.photos?.some(f=>f.id===photoId))return fail('Photo not found.',404);p.photos=p.photos.filter(f=>f.id!==photoId);p.version++;p.updatedAt=Date.now();audit(s,a,'photo_removed',id);return p;},true).then(async p=>{await unlink(photoPath(photoId)).catch(()=>undefined);return p;});}

const clientFields=['name','email','phone','purpose','budgetMin','budgetMax','community','type','minBeds','stage','notes'];
const taskFields=['title','kind','clientId','propertyId','startAt','endAt','notes','status'];
function plain(input:unknown,fields:string[]){if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).some(k=>!fields.includes(k)))return fail('Unexpected workflow fields.');return input as Record<string,unknown>;}
export function clientInput(input:unknown):ClientInput{const b=plain(input,clientFields);const email=text(b.email,254);if(email&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))return fail('Enter a valid email or leave it blank.');const min=number(b.budgetMin,0,1e10),max=number(b.budgetMax,1,1e10);if(min>max)return fail('Maximum budget must be at least the minimum.');return {name:text(b.name,100,true),email,phone:text(b.phone,40),purpose:one(b.purpose,['Sale','Rent']),budgetMin:min,budgetMax:max,community:text(b.community,120),type:one(b.type,['Any','Apartment','Villa','Townhouse','Penthouse','Commercial','Land']),minBeds:count(b.minBeds),stage:one(b.stage,['New','Qualified','Viewing','Offer','Won','Lost']),notes:text(b.notes,1500)};}
export function taskInput(input:unknown):TaskInput{const b=plain(input,taskFields);const start=number(b.startAt,0,4102444800000),end=number(b.endAt,0,4102444800000);if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||end<=start||end-start>24*3600000)return fail('Choose an end time after the start, within 24 hours.');const clientId=text(b.clientId,32),propertyId=text(b.propertyId,32);if(clientId&&!idOk(clientId)||propertyId&&!idOk(propertyId))return fail('Choose a valid client and property.');const kind=one(b.kind,['Viewing','Follow-up']);if(kind==='Viewing'&&!propertyId)return fail('Choose a property for the viewing.');return {title:text(b.title,120,true),kind,clientId,propertyId,startAt:start,endAt:end,notes:text(b.notes,1500),status:one(b.status,['Planned','Completed','Cancelled'])};}
function validRecord(v:{id:string;agentId:string;version:number;createdAt:number;updatedAt:number}){return idOk(v.id)&&idOk(v.agentId)&&Number.isSafeInteger(v.version)&&v.version>0&&Number.isFinite(v.createdAt)&&Number.isFinite(v.updatedAt);}
function workflowAgent(s:Store,a:Actor){if(a.kind!=='member')return fail('Use an approved agent account for client and planner records.',403);approved(s,a);}
function workflowOwned<T extends {id:string;agentId:string;version:number}>(rows:T[],a:Actor,id:string,version:unknown):T{const row=rows.find(v=>v.id===id&&v.agentId===a.id);if(!row)return fail('Workflow record not found.',404);if(!Number.isSafeInteger(version)||row.version!==version)return fail('This record changed in another window. Reload and try again.',409);return row;}
export async function saveAgentClient(a:Actor,input:unknown,id?:string,version?:unknown){const values=clientInput(input);return storage(s=>{workflowAgent(s,a);s.clients=s.clients||[];if(id){const c=workflowOwned(s.clients,a,id,version);if(c.archivedAt!==null)return fail('Restore the client before editing.',409);Object.assign(c,values,{version:c.version+1,updatedAt:Date.now()});audit(s,a,'client_updated',c.id);return c;}if(s.clients.length>=500)return fail('Local client capacity reached.',409);const now=Date.now(),c:AgentClient={...values,id:randomBytes(16).toString('hex'),agentId:a.id,version:1,createdAt:now,updatedAt:now,archivedAt:null,shortlist:[]};s.clients.push(c);audit(s,a,'client_created',c.id);return c;},true);}
export async function archiveAgentClient(a:Actor,id:string,version:unknown,restore=false){return storage(s=>{workflowAgent(s,a);const c=workflowOwned(s.clients||[],a,id,version);if(restore?(c.archivedAt===null):(c.archivedAt!==null))return fail('Client archive status changed. Reload first.',409);c.archivedAt=restore?null:Date.now();c.updatedAt=Date.now();c.version++;if(!restore)for(const t of s.tasks||[])if(t.clientId===c.id&&t.agentId===a.id&&t.status==='Planned'){t.status='Cancelled';t.version++;t.updatedAt=Date.now();audit(s,a,'task_cancelled',t.id);}audit(s,a,restore?'client_restored':'client_archived',c.id);return c;},true);}
export async function shortlistAgentProperties(a:Actor,id:string,version:unknown,ids:unknown){if(!Array.isArray(ids)||ids.length>4||ids.some(v=>!idOk(v))||new Set(ids).size!==ids.length)return fail('Choose up to four unique properties.');return storage(s=>{workflowAgent(s,a);const c=workflowOwned(s.clients||[],a,id,version);if(c.archivedAt!==null)return fail('Restore the client before changing their shortlist.',409);if(ids.some(id=>!s.properties.some(p=>p.id===id&&p.agentId===a.id&&p.deletedAt===null)))return fail('A shortlisted property is unavailable. Refresh first.',409);c.shortlist=ids;c.version++;c.updatedAt=Date.now();audit(s,a,'shortlist_updated',id);return c;},true);}
export async function saveAgentTask(a:Actor,input:unknown,id?:string,version?:unknown){const values=taskInput(input);return storage(s=>{workflowAgent(s,a);s.tasks=s.tasks||[];const old=id?workflowOwned(s.tasks,a,id,version):undefined;if(values.clientId&&!(s.clients||[]).some(c=>c.id===values.clientId&&c.agentId===a.id))return fail('Client record not found.',404);if(values.propertyId&&!s.properties.some(p=>p.id===values.propertyId&&p.agentId===a.id))return fail('Property record not found.',404);if(values.status==='Planned'){
 if(values.clientId&&!(s.clients||[]).some(c=>c.id===values.clientId&&c.agentId===a.id&&c.archivedAt===null))return fail('Choose an active client from your workspace.',409);
 if(values.propertyId&&!s.properties.some(p=>p.id===values.propertyId&&p.agentId===a.id&&p.deletedAt===null))return fail('Choose a current property from your portfolio.',409);
 if(values.kind==='Viewing'&&s.tasks.some(t=>t.id!==id&&t.agentId===a.id&&t.kind==='Viewing'&&t.status==='Planned'&&values.startAt<t.endAt&&values.endAt>t.startAt))return fail('This viewing overlaps another planned viewing. Choose a different time.',409);
 }if(old){Object.assign(old,values,{version:old.version+1,updatedAt:Date.now()});audit(s,a,'task_updated',old.id);return old;}if(s.tasks.length>=1000)return fail('Local planner capacity reached.',409);const now=Date.now(),t:AgentTask={...values,id:randomBytes(16).toString('hex'),agentId:a.id,version:1,createdAt:now,updatedAt:now};s.tasks.push(t);audit(s,a,'task_created',t.id);return t;},true);}

const enquiryFields=['name','email','phone','interest','message','purpose','budgetMax','preference','permission','page'];
const digestKey=(v:string)=>createHash('sha256').update(v).digest('hex');
export function enquiryInput(input:unknown):EnquiryInput{const b=plain(input,enquiryFields),email=text(b.email,254).toLowerCase(),phone=text(b.phone,40);if(email&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))return fail('Enter a valid email.');if(!email&&!phone)return fail('Provide an email address or phone number for this enquiry.');const preference=one(b.preference,['Email','Phone','WhatsApp']);if(preference==='Email'&&!email||preference!=='Email'&&!phone)return fail('Provide details for your preferred contact method.');return {name:text(b.name,100,true),email,phone,interest:text(b.interest,160,true),message:text(b.message,1500,true),purpose:one(b.purpose,['Sale','Rent','Partnership']),budgetMax:number(b.budgetMax,0,1e10),preference,permission:one(b.permission,['unknown','enquiry','opted_out']),page:one(b.page,['home','current-offers','enquire','member-account','integration','listing'])};}
function validEnquiry(e:EnquiryRecord){return idOk(e.id)&&/^DPD-E-[A-F0-9]{8}$/.test(e.reference)&&['website','n8n','crm','whatsapp','email'].includes(e.source)&&typeof e.sourceLabel==='string'&&e.sourceLabel.length<=60&&(!e.assignedTo||idOk(e.assignedTo))&&(!e.memberId||idOk(e.memberId))&&(!e.clientId||idOk(e.clientId))&&['New','Assigned','In progress','Closed','Spam'].includes(e.status)&&Number.isSafeInteger(e.version)&&e.version>0&&Number.isFinite(e.createdAt)&&Number.isFinite(e.updatedAt)&&typeof e.notes==='string'&&e.notes.length<=1500&&/^[a-f0-9]{64}$/.test(e.receipt)&&(!e.listing||idOk(e.listing.id)&&/^DPD-[A-F0-9]{8}$/.test(e.listing.reference)&&Number.isSafeInteger(e.listing.publicationVersion)&&e.listing.publicationVersion>0&&Number.isSafeInteger(e.listing.propertyVersion)&&e.listing.propertyVersion>0&&typeof e.listing.title==='string'&&e.listing.title.length<=120&&Number.isFinite(e.listing.askingPrice)&&e.listing.askingPrice>0&&['Sale','Rent'].includes(e.listing.purpose))&&enquiryInput(Object.fromEntries(enquiryFields.map(k=>[k,e[k as keyof EnquiryRecord]])));}
function enquiryProfile(e:EnquiryRecord):PortalEnquiry{const {memberId,receipt,...profile}=e;return profile;}
function adminOnly(a:Actor){if(a.kind!=='admin')return fail('Admin access is required.',403);}
function intakeRate(s:Store,source:string,now:number){s.intake=(s.intake||[]).filter(t=>t.at>now-86400000);const own=s.intake.filter(t=>t.source===source);if(s.intake.length>=1000||own.filter(t=>t.at>now-60000).length>=20||(source==='website'&&own.length>=100))return fail('Enquiry intake is temporarily limited. Please try again later.',429);s.intake.push({at:now,source});}
export async function issueEnquiryTicket(){return storage(s=>{const now=Date.now();s.tickets=(s.tickets||[]).filter(t=>t.at>now-3600000);if(s.tickets.length>=60)return fail('The enquiry form is busy. Please try again later.',429);const token=randomBytes(32).toString('base64url');s.tickets.push({digest:digestKey(token),at:now});return token;},true);}
function storeEnquiry(s:Store,input:EnquiryInput,source:string,label:string,receipt:string,memberId=''){s.enquiries=s.enquiries||[];const existing=s.enquiries.find(e=>e.receipt===receipt);if(existing)return {reference:existing.reference,duplicate:true};if(s.enquiries.length>=1000)return fail('The local enquiry capacity has been reached.',409);intakeRate(s,source,Date.now());const now=Date.now(),id=randomBytes(16).toString('hex'),e:EnquiryRecord={...input,id,reference:'DPD-E-'+id.slice(0,8).toUpperCase(),source,sourceLabel:label,assignedTo:'',clientId:'',status:'New',notes:'',version:1,createdAt:now,updatedAt:now,memberId,receipt};s.enquiries.push(e);return {reference:e.reference,duplicate:false};}
export async function submitWebsiteEnquiry(input:unknown,ticket:unknown,memberId='',context?:{listingId:unknown;listingVersion:unknown}){const values=enquiryInput(input);if(typeof ticket!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(ticket))return fail('Refresh the enquiry form and try again.');return storage(s=>{const hash=digestKey(ticket),receipt=digestKey('website:'+ticket);if((s.enquiries||[]).some(e=>e.receipt===receipt))return storeEnquiry(s,values,'website','Website enquiry',receipt,memberId);const issued=(s.tickets||[]).find(t=>t.digest===hash&&t.at>Date.now()-20*60000);if(!issued)return fail('Your enquiry form expired. Refresh it and try again.',409);let listing:PortalEnquiry['listing'];if(context){const pub=(s.publications||[]).find(p=>p.propertyId===context.listingId&&visiblePublication(s,p)&&p.version===context.listingVersion);if(!pub)return fail('This website listing changed or is no longer available. Refresh the property page.',409);listing={id:pub.propertyId,reference:pub.reference,publicationVersion:pub.version,propertyVersion:pub.sourceVersion,title:pub.title,askingPrice:pub.price,purpose:pub.purpose};}const result=storeEnquiry(s,{...values,page:listing?'listing':values.page,permission:'enquiry'},'website','Website enquiry',receipt,memberId);if(listing)s.enquiries!.find(e=>e.receipt===receipt)!.listing=listing;s.tickets=(s.tickets||[]).filter(t=>t!==issued);return result;},true);}
export async function adminEnquiryWorkspace(a:Actor){adminOnly(a);return storage(s=>({enquiries:(s.enquiries||[]).map(enquiryProfile).sort((a,b)=>b.createdAt-a.createdAt),connectors:(s.connectors||[]).map(({digest,...c})=>c),summary:{approvedAgents:s.access.filter(a=>a.status==='approved').length,pendingAgents:s.access.filter(a=>a.status==='pending').length,properties:s.properties.filter(p=>p.deletedAt===null).length,activeClients:(s.clients||[]).filter(c=>c.archivedAt===null).length,plannedTasks:(s.tasks||[]).filter(t=>t.status==='Planned').length,overdueTasks:(s.tasks||[]).filter(t=>t.status==='Planned'&&t.startAt<Date.now()).length},revision:s.revision}));}

function pilotStaffEnquiry(s: Store, actor: Actor, id: string): EnquiryRecord {
  if (!idOk(id)) return fail('Enquiry not found.', 404);
  if (actor.kind === 'member') approved(s, actor);
  const enquiry = (s.enquiries ?? []).find(row => row.id === id &&
    (actor.kind === 'admin' || row.assignedTo === actor.id));
  if (!enquiry) return fail('Enquiry not found.', 404);
  return enquiry;
}

function pilotEnquiryPermitted(s: Store, enquiry: EnquiryRecord): boolean {
  return enquiry.source === 'website' && enquiry.permission === 'enquiry' &&
    ['Assigned', 'In progress'].includes(enquiry.status) && status(s, enquiry.assignedTo) === 'approved' &&
    !(enquiry.email && (s.enquiries ?? []).some(row => row.permission === 'opted_out' &&
      row.email.toLowerCase() === enquiry.email.toLowerCase()));
}

function followUpPermitted(s: Store, enquiry: EnquiryRecord): boolean {
  return enquiry.preference === 'Email' && Boolean(enquiry.email) && pilotEnquiryPermitted(s, enquiry);
}

export async function readPilotFollowUp(actor: Actor, id: string) {
  return storage(s => {
    const enquiry = pilotStaffEnquiry(s, actor, id);
    const followUp = s.pilotFollowUps?.find(row => row.enquiryId === id) ?? null;
    const awaitingAction = followUp?.status === 'pending' || followUp?.status === 'approved';
    return { followUp, permitted: followUpPermitted(s, enquiry) && (!awaitingAction ||
      (enquiry.assignedTo === followUp.agentId && enquiry.email === followUp.recipient)) };
  });
}

export async function changePilotFollowUp(actor: Actor, id: string, action: FollowUpAction,
  version: unknown, message: unknown) {
  if (action === 'draft') {
    if (actor.kind !== 'member') return fail('The assigned agent must submit the draft.', 403);
  } else {
    adminOnly(actor);
  }
  return storage(s => {
    const enquiry = pilotStaffEnquiry(s, actor, id);
    const rows = s.pilotFollowUps ??= [];
    const index = rows.findIndex(row => row.enquiryId === id);
    const previous = rows[index];

    if (action === 'opt-out') {
      if (enquiry.permission !== 'opted_out') {
        enquiry.permission = 'opted_out';
        enquiry.version++;
        enquiry.updatedAt = Date.now();
        audit(s, actor, 'pilot_followup_opt_out', id);
      }
      return { followUp: previous ?? null, permitted: false };
    }
    if (action === 'capture' && previous?.status === 'captured') {
      return { followUp: previous, permitted: followUpPermitted(s, enquiry) };
    }
    if ((previous?.version ?? 0) !== version) return fail('Follow-up changed. Refresh and try again.', 409);
    if (action === 'draft') {
      if (!followUpPermitted(s, enquiry)) return fail('Email follow-up is blocked by the current permission or assignment.', 409);
      if (previous && previous.status !== 'declined') return fail('This enquiry already has a follow-up under review or captured.', 409);
      const draft: PilotFollowUp = {
        enquiryId: id, agentId: actor.id, recipient: enquiry.email, message: text(message, 1200, true),
        status: 'pending', version: (previous?.version ?? 0) + 1, draftedAt: Date.now(),
        reviewedAt: null, capturedAt: null, receipt: null,
      };
      if (index < 0) rows.push(draft);
      else rows[index] = draft;
      audit(s, actor, 'pilot_followup_drafted', id);
      return { followUp: draft, permitted: true };
    }
    if (!previous) return fail('Follow-up draft not found.', 404);
    const permitted = followUpPermitted(s, enquiry) &&
      enquiry.assignedTo === previous.agentId && enquiry.email === previous.recipient;
    if (action !== 'decline' && !permitted) {
      return fail('Email follow-up is blocked by the current permission or assignment.', 409);
    }
    if (action === 'capture') {
      if (previous.status !== 'approved') return fail('Owner approval is required before capture.', 409);
      previous.status = 'captured';
      previous.capturedAt = Date.now();
      previous.receipt = randomBytes(16).toString('hex');
    } else {
      if (previous.status !== 'pending' && !(action === 'decline' && previous.status === 'approved')) {
        return fail('This draft is no longer available for review.', 409);
      }
      previous.status = action === 'approve' ? 'approved' : 'declined';
      previous.reviewedAt = Date.now();
    }
    previous.version++;
    audit(s, actor, 'pilot_followup_' + previous.status, id);
    return { followUp: previous, permitted };
  }, true);
}


export async function readPilotViewings(actor: Actor, enquiryId: string) {
  return storage(s => {
    const enquiry = pilotStaffEnquiry(s, actor, enquiryId);
    return { viewings: (s.pilotViewings ?? []).filter(row => row.enquiryId === enquiryId),
      permitted: pilotEnquiryPermitted(s, enquiry) };
  });
}

export async function changePilotViewing(actor: Actor, enquiryId: string, action: ViewingAction,
  input: Record<string, unknown>) {
  if (action === 'propose') {
    if (actor.kind !== 'member') return fail('The assigned agent proposes the viewing.', 403);
  } else {
    adminOnly(actor);
  }
  return storage(s => {
    const enquiry = pilotStaffEnquiry(s, actor, enquiryId);
    const rows = s.pilotViewings ??= [];
    const history = () => ({ viewings: rows.filter(row => row.enquiryId === enquiryId),
      permitted: pilotEnquiryPermitted(s, enquiry) });
    if (action === 'propose') {
      if (!pilotEnquiryPermitted(s, enquiry)) return fail('The current enquiry permission or assignment blocks booking.', 409);
      const startsAt = parseDubaiViewingTime(input.start);
      if (startsAt === null || startsAt <= Date.now()) return fail('Choose a future viewing time in Dubai.');
      const location = text(input.location, 160, true);
      const existing = rows.find(row => row.enquiryId === enquiryId && row.status !== 'cancelled');
      if (existing) {
        if (existing.agentId === actor.id && existing.startsAt === startsAt && existing.location === location) return history();
        return fail('Cancel the current viewing before proposing a different time.', 409);
      }
      if (rows.length >= 1000) return fail('The local viewing capacity has been reached.', 409);
      rows.unshift({ id: randomBytes(16).toString('hex'), enquiryId, agentId: actor.id, location, startsAt,
        status: 'proposed', proposedAt: Date.now(), confirmedAt: null, cancelledAt: null });
      audit(s, actor, 'pilot_viewing_proposed', enquiryId);
      return history();
    }
    const booking = rows.find(row => row.id === input.bookingId && row.enquiryId === enquiryId);
    if (!booking) return fail('Viewing not found.', 404);
    if (action === 'cancel') {
      if (booking.status !== 'cancelled') {
        booking.status = 'cancelled';
        booking.cancelledAt = Date.now();
        audit(s, actor, 'pilot_viewing_cancelled', enquiryId);
      }
      return history();
    }
    if (booking.status === 'confirmed') return history();
    if (booking.status !== 'proposed' || !pilotEnquiryPermitted(s, enquiry) ||
        booking.agentId !== enquiry.assignedTo || booking.startsAt <= Date.now()) {
      return fail('This viewing cannot be confirmed with the current time, permission or assignment.', 409);
    }
    const clashes = rows.some(row => row.status === 'confirmed' && row.agentId === booking.agentId &&
      Math.abs(row.startsAt - booking.startsAt) < viewingDurationMs);
    if (clashes) return fail('This agent already has a confirmed viewing in that time slot.', 409);
    booking.status = 'confirmed';
    booking.confirmedAt = Date.now();
    audit(s, actor, 'pilot_viewing_confirmed', enquiryId);
    return history();
  }, true);
}

export async function memberEnquiryHistory(id:string){if(!idOk(id))return fail('Sign in to your member account.',401);return storage(s=>(s.enquiries||[]).filter(e=>e.memberId===id).map(e=>({reference:e.reference,interest:e.interest,status:e.status,createdAt:e.createdAt})));}
export async function updatePortalEnquiry(a:Actor,id:string,version:unknown,input:unknown){const b=plain(input,['assignedTo','status','notes']);return storage(s=>{if(a.kind!=='admin')approved(s,a);const e=(s.enquiries||[]).find(e=>e.id===id&&(a.kind==='admin'||e.assignedTo===a.id));if(!e)return fail('Enquiry not found.',404);if(e.version!==version||!Number.isSafeInteger(version))return fail('This enquiry changed. Refresh and try again.',409);const assigned=text(b.assignedTo,32),status=one(b.status,['New','Assigned','In progress','Closed','Spam']),notes=text(b.notes,1500);if(assigned&&!idOk(assigned))return fail('Choose an approved agent.');if(a.kind!=='admin'&&(assigned!==a.id||!['Assigned','In progress','Closed'].includes(status)))return fail('Admin manages assignment and spam review.',403);if(e.clientId&&assigned!==e.assignedTo)return fail('This enquiry is already linked to a client. Keep its current owner.',409);if(assigned&&!['Closed','Spam'].includes(status)&&s.access.find(x=>x.memberId===assigned)?.status!=='approved')return fail('The selected agent is not approved.',409);if(!assigned&&['Assigned','In progress'].includes(status))return fail('Assign an agent before using this status.');if(assigned&&status==='New')return fail('Use Assigned for an enquiry with an owner.');Object.assign(e,{assignedTo:assigned,status,notes,version:e.version+1,updatedAt:Date.now()});audit(s,a,'enquiry_updated',id);return enquiryProfile(e);},true);}
export async function convertPortalEnquiry(a:Actor,id:string,version:unknown,input:unknown){const values=clientInput(input);return storage(s=>{workflowAgent(s,a);const e=(s.enquiries||[]).find(e=>e.id===id&&e.assignedTo===a.id);if(!e)return fail('Enquiry not found.',404);if(e.version!==version)return fail('This enquiry changed. Refresh and try again.',409);if(e.clientId)return fail('This enquiry already has a client record.',409);if(['Closed','Spam'].includes(e.status)||e.permission==='opted_out')return fail('Review this enquiry before creating a client record.',409);s.clients=s.clients||[];if(s.clients.length>=500)return fail('Local client capacity reached.',409);const now=Date.now(),c:AgentClient={...values,id:randomBytes(16).toString('hex'),agentId:a.id,version:1,createdAt:now,updatedAt:now,archivedAt:null,shortlist:[]};s.clients.push(c);e.clientId=c.id;e.status='In progress';e.version++;e.updatedAt=now;audit(s,a,'client_created',c.id);audit(s,a,'enquiry_converted',id);return {enquiry:enquiryProfile(e),client:c};},true);}
export async function createIntakeConnector(a:Actor,input:unknown){adminOnly(a);const b=plain(input,['kind','name']),kind=one(b.kind,['n8n','crm','whatsapp','email']),name=text(b.name,60,true);return storage(s=>{s.connectors=s.connectors||[];if(s.connectors.length>=8)return fail('Keep up to eight source bridges.',409);const key=randomBytes(32).toString('base64url'),c:ConnectorRecord={id:randomBytes(16).toString('hex'),kind,name,digest:digestKey(key),enabled:true,createdAt:Date.now(),lastReceivedAt:null,received:0};s.connectors.push(c);audit(s,a,'bridge_created',c.id);const {digest,...profile}=c;return {connector:profile,key};},true);}
export async function disableIntakeConnector(a:Actor,id:string){adminOnly(a);return storage(s=>{const c=(s.connectors||[]).find(c=>c.id===id);if(!c)return fail('Source bridge not found.',404);c.enabled=false;audit(s,a,'bridge_disabled',id);return {disabled:true};},true);}
export async function receiveConnectorEnquiry(id:string,key:string,eventId:unknown,input:unknown){if(!idOk(id)||!/^[A-Za-z0-9_-]{43}$/.test(key))return fail('Bridge authentication failed.',401);if(typeof eventId!=='string'||!eventId.trim()||eventId.length>120||/[\r\n]/.test(eventId))return fail('Provide a stable event ID up to 120 characters.');const values=enquiryInput(input);return storage(s=>{const c=(s.connectors||[]).find(c=>c.id===id&&c.enabled);if(!c||!timingSafeEqual(Buffer.from(c.digest,'hex'),Buffer.from(digestKey(key),'hex')))return fail('Bridge authentication failed.',401);const result=storeEnquiry(s,{...values,page:'integration'},c.kind,c.name,digestKey(id+':'+eventId));if(!result.duplicate){c.received++;c.lastReceivedAt=Date.now();}return result;},true);}

export async function rotateIntakeConnector(a:Actor,id:string){adminOnly(a);return storage(s=>{const c=(s.connectors||[]).find(c=>c.id===id);if(!c)return fail('Source bridge not found.',404);const key=randomBytes(32).toString('base64url');c.digest=digestKey(key);c.enabled=true;audit(s,a,'bridge_rotated',id);const {digest,...profile}=c;return {connector:profile,key};},true);}

const publicationFields=['title','location','type','purpose','price','beds','baths','area','description'];
function validPublication(p:Publication){if(!p||!idOk(p.propertyId)||!idOk(p.agentId)||!/^DPD-[A-F0-9]{8}$/.test(p.reference)||!Number.isSafeInteger(p.version)||p.version<1||!Number.isSafeInteger(p.sourceVersion)||p.sourceVersion<1||!['requested','published','rejected','withdrawn'].includes(p.state)||!Array.isArray(p.photoIds)||p.photoIds.length<1||p.photoIds.length>6||new Set(p.photoIds).size!==p.photoIds.length||!p.photoIds.every(idOk)||!Number.isFinite(p.submittedAt)||!Number.isFinite(p.updatedAt)||(p.publishedAt!==null&&!Number.isFinite(p.publishedAt))||typeof p.reviewNote!=='string'||p.reviewNote.length>1000)return false;propertyInput({...Object.fromEntries(publicationFields.map(k=>[k,p[k as keyof Publication]])),status:'Available',cover:'marina'});return p.description.trim().length>=80;}
function visiblePublication(s:Store,p:Publication){const live=s.properties.find(v=>v.id===p.propertyId);return p.state==='published'&&p.publishedAt!==null&&live?.version===p.sourceVersion&&live.deletedAt===null&&live.status==='Available'&&status(s,p.agentId)==='approved';}
function publicListing(p:Publication):PublicListing{return {id:p.propertyId,reference:p.reference,version:p.version,sourceVersion:p.sourceVersion,title:p.title,location:p.location,type:p.type,purpose:p.purpose,price:p.price,beds:p.beds,baths:p.baths,area:p.area,description:p.description,photoIds:[...p.photoIds],publishedAt:p.publishedAt!,updatedAt:p.updatedAt};}
export async function publicationWorkspace(a:Actor){return storage(s=>{approved(s,a);return {properties:s.properties.filter(p=>a.kind==='admin'||p.agentId===a.id),publications:(s.publications||[]).filter(p=>a.kind==='admin'||p.agentId===a.id).map(p=>({...p,visible:visiblePublication(s,p)}))};});}
async function preparedPhoto(p:AgentProperty,id:string){const photo=p.photos?.find(v=>v.id===id);if(!photo)return fail('A selected photo is no longer available.',409);let bytes:Buffer;try{bytes=await readFile(photoPath(id));if(bytes.length!==photo.size||rasterMime(bytes)!==photo.mime)throw Error();return {bytes:publicPhoto(bytes,photo.mime),mime:photo.mime};}catch{return fail('A selected photo cannot be prepared. Check the file and upload a valid still photo.',409);}}
export async function submitPropertyPublication(a:Actor,id:string,input:unknown){if(a.kind!=='member')return fail('Use an approved agent account to submit a property.',403);const b=plain(input,['propertyVersion','publicationVersion','description','photoIds','rightsConfirmed']);if(b.rightsConfirmed!==true)return fail('Confirm accuracy and permission to publish the details and selected photos.');const description=text(b.description,4000,true);if(description.length<80)return fail('Write at least 80 characters of public property description.');if(!Array.isArray(b.photoIds)||b.photoIds.length<1||b.photoIds.length>6||!b.photoIds.every(idOk)||new Set(b.photoIds).size!==b.photoIds.length)return fail('Choose one to six property photos for the website.');return storage(async s=>{const live=owned(s,a,id,b.propertyVersion);if(live.deletedAt!==null||live.status!=='Available')return fail('Only a current Available property can be submitted.',409);s.publications=s.publications||[];const old=s.publications.find(p=>p.propertyId===id);if(!Number.isSafeInteger(b.publicationVersion)||(old?.version||0)!==b.publicationVersion)return fail('Publication changed. Refresh and try again.',409);for(const photo of b.photoIds as string[])await preparedPhoto(live,photo);const now=Date.now(),pub:Publication={propertyId:id,agentId:a.id,reference:live.reference,version:(old?.version||0)+1,sourceVersion:live.version,title:live.title,location:live.location,type:live.type,purpose:live.purpose,price:live.price,beds:live.beds,baths:live.baths,area:live.area,description,photoIds:b.photoIds as string[],state:'requested',submittedAt:now,updatedAt:now,publishedAt:null,reviewNote:''};if(old)Object.assign(old,pub);else s.publications.push(pub);audit(s,a,'publication_requested',id);return pub;},true);}
export async function reviewPropertyPublication(a:Actor,id:string,input:unknown){const b=plain(input,['publicationVersion','decision','note','confirmed']);if(!['publish','reject','withdraw'].includes(String(b.decision)))return fail('Choose a publication action.');if(b.decision!=='withdraw'&&a.kind!=='admin')return fail('Only Admin can approve or reject website publication.',403);const note=text(b.note,1000);return storage(async s=>{approved(s,a);const pub=(s.publications||[]).find(p=>p.propertyId===id&&(a.kind==='admin'||p.agentId===a.id));if(!pub)return fail('Publication not found.',404);if(!Number.isSafeInteger(b.publicationVersion)||pub.version!==b.publicationVersion)return fail('Publication changed. Refresh and try again.',409);if(b.decision==='publish'){if(pub.state!=='requested'||b.confirmed!==true)return fail('Review and confirm the submitted public details first.',409);const live=s.properties.find(p=>p.id===id);if(!live||live.version!==pub.sourceVersion||live.deletedAt!==null||live.status!=='Available'||status(s,pub.agentId)!=='approved')return fail('The property or agent access changed. Ask the agent to resubmit.',409);for(const photo of pub.photoIds)await preparedPhoto(live,photo);pub.state='published';pub.publishedAt=Date.now();}else if(b.decision==='reject'){if(pub.state!=='requested')return fail('Only a pending request can be rejected.',409);pub.state='rejected';}else pub.state='withdrawn';pub.version++;pub.updatedAt=Date.now();pub.reviewNote=note;audit(s,a,'publication_'+(b.decision==='publish'?'published':b.decision==='reject'?'rejected':'withdrawn'),id);return pub;},true);}
export async function listPublicListings(){return storage(s=>(s.publications||[]).filter(p=>visiblePublication(s,p)).map(publicListing).sort((a,b)=>b.publishedAt-a.publishedAt));}
export async function getPublicListing(id:string){if(!idOk(id))return null;return storage(s=>{const pub=(s.publications||[]).find(p=>p.propertyId===id&&visiblePublication(s,p));return pub?publicListing(pub):null;});}
export async function publishedPropertyPhoto(id:string,photoId:string){if(!idOk(id)||!idOk(photoId))return fail('Photo not found.',404);return storage(async s=>{const pub=(s.publications||[]).find(p=>p.propertyId===id&&visiblePublication(s,p)&&p.photoIds.includes(photoId));if(!pub)return fail('Photo not found.',404);return preparedPhoto(s.properties.find(p=>p.id===id)!,photoId);});}
export async function publicationPreviewPhoto(a:Actor,id:string,photoId:string){if(!idOk(id)||!idOk(photoId))return fail('Photo not found.',404);return storage(async s=>{approved(s,a);const pub=(s.publications||[]).find(p=>p.propertyId===id&&(a.kind==='admin'||p.agentId===a.id)&&p.photoIds.includes(photoId)),live=s.properties.find(p=>p.id===id);if(!pub||!live||live.deletedAt!==null||live.version!==pub.sourceVersion)return fail('Photo preview changed. Refresh first.',404);return preparedPhoto(live,photoId);});}

/** Outreach uses the existing portal lock: reply review and lead creation are atomic. */
export async function outreachWorkspace(a:Actor){adminOnly(a);return storage(s=>{const w=s.outreach||emptyOutreach();return {...w,accounts:w.accounts.map(({digest,...account})=>account),revision:s.revision};});}
export async function outreachMutation(a:Actor,action:string,input:unknown,revision:unknown):Promise<{id?:string;key?:string;reference?:string;duplicate?:boolean;disabled?:boolean;saved?:boolean;paused?:boolean;reviewed?:boolean}>{adminOnly(a);return storage(s=>{
 if(revision!==s.revision)return fail('Outreach changed. Reload before saving.',409);
 const w=s.outreach||(s.outreach=emptyOutreach()),now=Date.now(),id=()=>randomBytes(16).toString('hex');
 if(action==='account'){
  const b=objectFields(input,['channel','name','handle']),channel=channelValue(b.channel),name=outreachText(b.name,60,true),handle=outreachText(b.handle,160,true);
  if(w.accounts.length>=28)return fail('Keep up to 28 account adapters.',409);
  if(w.accounts.some(c=>c.channel===channel&&c.handle.toLowerCase()===handle.toLowerCase()))return fail('This account adapter already exists.',409);
  const key=randomBytes(32).toString('base64url'),account={id:id(),channel,name,handle,enabled:true,digest:digestKey(key),createdAt:now,received:0};w.accounts.push(account);audit(s,a,'outreach_adapter_created',account.id);return {id:account.id,key};
 }
 if(action==='rotate'||action==='disable'){
  const b=objectFields(input,['id']),c=w.accounts.find(c=>c.id===b.id);if(!c)return fail('Account adapter not found.',404);
  if(action==='disable'){c.enabled=false;audit(s,a,'outreach_adapter_disabled',c.id);return {disabled:true};}
  const key=randomBytes(32).toString('base64url');c.digest=digestKey(key);c.enabled=true;audit(s,a,'outreach_adapter_rotated',c.id);return {id:c.id,key};
 }
 if(action==='audience'){w.audience=audienceInput(input);audit(s,a,'outreach_audience_saved',id());return {saved:true};}
 if(action==='template'){
  const t=templateInput(input);if(w.templates.length>=100)return fail('Template capacity reached.',409);
  const item={...t,id:id(),version:1};w.templates.push(item);audit(s,a,'outreach_template_saved',item.id);return {id:item.id};
 }
 if(action==='campaign'){
  const b=objectFields(input,['name','templateId']),t=w.templates.find(t=>t.id===b.templateId);if(!t)return fail('Choose a saved template.');
  if(w.campaigns.length>=100)return fail('Campaign capacity reached.',409);
  const c={id:id(),name:outreachText(b.name,80,true),templateId:t.id,templateVersion:t.version,audience:{...w.audience},createdAt:now,status:'draft' as const};w.campaigns.push(c);audit(s,a,'outreach_campaign_drafted',c.id);return {id:c.id};
 }
 if(action==='pause'){const b=objectFields(input,['id']),c=w.campaigns.find(c=>c.id===b.id);if(!c)return fail('Campaign not found.',404);c.status='paused';audit(s,a,'outreach_campaign_paused',c.id);return {paused:true};}
 if(action==='reply'){
  const b=objectFields(input,['accountId','reply']);const c=w.accounts.find(c=>c.id===b.accountId&&c.enabled);if(!c)return fail('Choose an enabled account adapter.');return recordOutreachReply(s,c.id,inboundInput(b.reply),a);
 }
 if(action==='review'){
  const b=objectFields(input,['id','version','classification','note','confirmed']),c=w.conversations.find(c=>c.id===b.id);if(!c)return fail('Conversation not found.',404);
  if(c.version!==b.version)return fail('Reply changed. Reload before reviewing.',409);
  if(b.confirmed!==true)return fail('Confirm you checked the actual reply and opt-out.');
  if(!['interested','not_interested','opted_out'].includes(String(b.classification)))return fail('Choose a reply classification.');
  const note=outreachText(b.note,500,true);if(c.classification==='opted_out'&&b.classification!=='opted_out')return fail('An opt-out cannot be cleared by reply review.',409);
  c.classification=b.classification as Conversation['classification'];c.reviewNote=note;c.reviewedAt=now;c.version++;
  if(c.classification==='opted_out')suppressOutreach(s,c);
  audit(s,a,'outreach_reply_reviewed',c.id);return {reviewed:true};
 }
 if(action==='metaBind'){
  const b=objectFields(input,['id','businessId','confirmed']),account=w.accounts.find(a=>a.id===b.id);
  if(!account||!['instagram','facebook'].includes(account.channel))return fail('Choose an Instagram or Facebook account.');
  if(b.confirmed!==true||!metaId(b.businessId))return fail('Confirm the numeric business account ID belongs to your authorized app.');
  if(w.accounts.some(x=>x.id!==account.id&&x.channel===account.channel&&x.meta?.businessId===b.businessId))return fail('This provider account is already mapped.',409);
  account.meta={businessId:b.businessId,lastVerifiedAt:null};for(const c of w.conversations.filter(c=>c.accountId===account.id))delete c.provider;
  for(const d of w.deliveries||[])if(d.accountId===account.id&&d.status==='draft')d.status='cancelled';
  audit(s,a,'meta_account_mapped',account.id);return {saved:true};
 }
 if(action==='contact'){
  const b=objectFields(input,['id','version','name','email','phone','source','confirmed']),c=w.conversations.find(c=>c.id===b.id);
  if(!c)return fail('Conversation not found.',404);if(c.version!==b.version)return fail('Reply changed. Reload first.',409);if(b.confirmed!==true)return fail('Confirm the contact details belong to this conversation.');
  const checked=inboundInput({eventId:'contact-review',contactId:c.contactId,name:b.name,email:b.email,phone:b.phone,source:b.source,message:c.message,receivedAt:c.receivedAt,optOut:false});
  if(isOutreachSuppressed(w,c)&&((checked.email&&checked.email!==c.email)||(checked.phone&&checked.phone!==c.phone)))return fail('Do not replace contact identity on an opted-out conversation.',409);
  Object.assign(c,{name:checked.name,email:checked.email,phone:checked.phone,source:checked.source,version:c.version+1,reviewedAt:null});if(c.classification!=='opted_out')c.classification='pending';
  if(isOutreachSuppressed(w,c)){c.classification='opted_out';suppressOutreach(s,c);}audit(s,a,'outreach_contact_reviewed',c.id);return {saved:true};
 }
 if(action==='prepareDelivery'){
  const b=objectFields(input,['id','version','templateId','company','propertyInterest','confirmed']),c=w.conversations.find(c=>c.id===b.id);
  if(!c)return fail('Conversation not found.',404);if(c.version!==b.version)return fail('Reply changed. Reload before drafting.',409);
  const account=w.accounts.find(a=>a.id===c.accountId&&a.enabled),template=w.templates.find(t=>t.id===b.templateId);
  if(!account?.meta||!template||template.channel!==account.channel||!['instagram','facebook'].includes(account.channel))return fail('Choose a matching Meta account and template.');
  if(b.confirmed!==true||c.classification!=='interested'||!c.reviewedAt||isOutreachSuppressed(w,c))return fail('Confirm a reviewed interested conversation without an opt-out.',409);
  assertReplyWindow(c.provider,account.meta.businessId);const body=previewTemplate(template.body,{name:c.name,first_name:c.name.split(/\s+/)[0],company:outreachText(b.company,150),property_interest:outreachText(b.propertyInterest,160)});
  if(/\[(first_name|name|company|property_interest)\]/.test(body))return fail('Complete every template placeholder.');outreachText(body,1500,true);
  w.deliveries=w.deliveries||[];if(w.deliveries.length>=1000)return fail('Delivery capacity reached.',409);
  if(w.deliveries.some(d=>d.conversationId===c.id&&d.body===body&&d.status!=='cancelled'))return fail('This exact message already has a delivery record. Review it before creating another.',409);
  const delivery:Delivery={id:id(),conversationId:c.id,accountId:account.id,businessId:account.meta.businessId,recipientId:c.contactId,templateId:template.id,body,conversationVersion:c.version,createdAt:now,status:'draft',attemptAt:null,providerMessageId:'',finishedAt:null};w.deliveries.push(delivery);audit(s,a,'meta_reply_prepared',delivery.id);return {id:delivery.id};
 }
 if(action==='cancelDelivery'){
  const b=objectFields(input,['id']),d=w.deliveries?.find(d=>d.id===b.id);if(!d)return fail('Delivery not found.',404);if(d.status!=='draft')return fail('Only an unsent draft can be cancelled.',409);d.status='cancelled';audit(s,a,'meta_reply_cancelled',d.id);return {saved:true};
 }
 if(action==='promote'){
  const b=objectFields(input,['id','version','confirmed','interest','purpose']),c=w.conversations.find(c=>c.id===b.id);if(!c)return fail('Conversation not found.',404);
  if(c.reference)return {reference:c.reference,duplicate:true};
  if(c.version!==b.version)return fail('Reply changed. Reload before creating a lead.',409);
  if(b.confirmed!==true||c.classification!=='interested'||!c.reviewedAt||isOutreachSuppressed(w,c))return fail('Review an interested reply without an opt-out before creating a lead.',409);
  const account=w.accounts.find(a=>a.id===c.accountId&&a.enabled);if(!account)return fail('Account adapter is disabled.',409);
  const values=enquiryInput({name:c.name,email:c.email,phone:c.phone,interest:outreachText(b.interest,160,true),message:c.message,purpose:b.purpose,budgetMax:0,preference:c.email?'Email':'Phone',permission:'unknown',page:'integration'});
  const result=storeEnquiry(s,values,'n8n',account.channel+' · '+account.name,digestKey('outreach:'+ (c.email||c.phone||c.id)));
  c.reference=result.reference;c.version++;audit(s,a,'outreach_lead_created',c.id);return result;
 }
 return fail('Unsupported outreach action.');
 },true);}
function sameOutreachContact(a:Conversation,b:Conversation){return a.accountId===b.accountId&&a.contactId===b.contactId||!!a.email&&a.email===b.email||!!a.phone&&a.phone===b.phone;}
function isOutreachSuppressed(w:OutreachState,c:Conversation){return w.conversations.some(x=>x.classification==='opted_out'&&sameOutreachContact(x,c));}
function suppressOutreach(s:Store,c:Conversation){for(const other of s.outreach!.conversations)if(sameOutreachContact(c,other)){other.classification='opted_out';other.version++;}
 for(const e of s.enquiries||[])if(e.reference===c.reference||!!c.email&&e.email===c.email||!!c.phone&&e.phone===c.phone){e.permission='opted_out';e.version++;e.updatedAt=Date.now();}
}
function recordOutreachReply(s:Store,accountId:string,r:ReturnType<typeof inboundInput>,actor:Actor){const w=s.outreach!,account=w.accounts.find(a=>a.id===accountId)!;
 const receipt=w.receipts.find(x=>x.accountId===accountId&&x.eventId===r.eventId);if(receipt)return {id:receipt.conversationId,duplicate:true};
 if(w.receipts.length>=5000)return fail('Reply event capacity reached.',409);
 let c=w.conversations.find(c=>c.accountId===accountId&&c.contactId===r.contactId);
 if(c&&r.receivedAt<c.receivedAt&&!r.optOut)return fail('An older reply cannot replace the latest conversation.',409);
 if(!c){if(w.conversations.length>=1000)return fail('Conversation capacity reached.',409);c={id:randomBytes(16).toString('hex'),accountId,contactId:r.contactId,name:r.name,email:r.email,phone:r.phone,source:r.source,message:r.message,receivedAt:r.receivedAt,classification:'pending',reviewNote:'',reviewedAt:null,version:1,reference:''};w.conversations.push(c);}
 else {delete c.provider;Object.assign(c,{name:r.name,email:r.email||c.email,phone:r.phone||c.phone,source:r.source||c.source,message:r.message,receivedAt:Math.max(r.receivedAt,c.receivedAt),reviewNote:'',reviewedAt:null,version:c.version+1});if(c.classification!=='opted_out')c.classification='pending';}
 if(r.optOut||isOutreachSuppressed(w,c)){c.classification='opted_out';suppressOutreach(s,c);}
 w.receipts.push({accountId,eventId:r.eventId,conversationId:c.id});account.received++;audit(s,actor,'outreach_reply_recorded',c.id);return {id:c.id,duplicate:false};
}
export async function receiveOutreachReply(accountId:string,key:string,input:unknown){if(!idOk(accountId)||!/^[A-Za-z0-9_-]{43}$/.test(key))return fail('Reply adapter authentication failed.',401);return storage(s=>{const a=s.outreach?.accounts.find(a=>a.id===accountId&&a.enabled);if(!a||!timingSafeEqual(Buffer.from(a.digest,'hex'),Buffer.from(digestKey(key),'hex')))return fail('Reply adapter authentication failed.',401);const r=inboundInput(input);const receipt=s.outreach!.receipts.find(x=>x.accountId===accountId&&x.eventId===r.eventId);if(!receipt)intakeRate(s,'social-'+accountId,Date.now());return recordOutreachReply(s,accountId,r,{kind:'admin',id:'admin'});},true);}


export async function receiveMetaBatch(batch:ReturnType<typeof parseMetaMessages>){return storage(s=>{
 const w=s.outreach;if(!w)return {recorded:0,duplicates:0,ignored:batch.ignored+batch.messages.length};let recorded=0,duplicates=0,ignored=batch.ignored;
 for(const event of batch.messages){const account=w.accounts.find(a=>a.enabled&&a.channel===event.channel&&a.meta?.businessId===event.businessId);if(!account){ignored++;continue;}
  const current=w.conversations.find(c=>c.accountId===account.id&&c.contactId===event.reply.contactId);
  if(current&&event.reply.receivedAt<current.receivedAt&&!event.reply.optOut){ignored++;continue;}
  const duplicate=w.receipts.some(r=>r.accountId===account.id&&r.eventId===event.reply.eventId);if(!duplicate)intakeRate(s,'social-'+account.id,Date.now());
  const result=recordOutreachReply(s,account.id,event.reply,{kind:'admin',id:'admin'});
  if(result.duplicate){duplicates++;continue;}
  const c=w.conversations.find(c=>c.id===result.id)!;if(event.proof.receivedAt===c.receivedAt)c.provider=event.proof;else delete c.provider;account.meta!.lastVerifiedAt=Date.now();recorded++;
 }return {recorded,duplicates,ignored};
 },true);}
export async function dispatchMetaDelivery(a:Actor,input:unknown,revision:unknown){adminOnly(a);const b=objectFields(input,['id','confirmed']);if(b.confirmed!==true)return fail('Confirm the exact message and recipient before sending.');const settings=metaSettings();
 const delivery=await storage(s=>{if(s.revision!==revision)return fail('Outreach changed. Reload before sending.',409);const w=s.outreach,d=w?.deliveries?.find(d=>d.id===b.id);if(!w||!d)return fail('Delivery not found.',404);
  if(d.status!=='draft')return fail('This delivery was already attempted or cancelled. It will not be resent.',409);
  const c=w.conversations.find(c=>c.id===d.conversationId),account=w.accounts.find(a=>a.id===d.accountId&&a.enabled);
  if(!c||c.version!==d.conversationVersion||c.classification!=='interested'||!c.reviewedAt||isOutreachSuppressed(w,c)||!account?.meta||account.meta.businessId!==d.businessId||!metaId(c.contactId))return fail('The recipient, reply or account changed. Prepare a new reviewed draft.',409);
  assertReplyWindow(c.provider,d.businessId);if(!settings.tokens[d.businessId])return fail('Configure a private token for this business account first.',503);
  d.status='sending';d.attemptAt=Date.now();audit(s,a,'meta_send_attempted',d.id);return {...d};
 },true);
 let receipt:string|undefined;try{receipt=await sendMetaText(delivery);}catch{/* Provider details may contain private tokens; never expose or log them. */}
 return storage(s=>{const d=s.outreach?.deliveries?.find(d=>d.id===delivery.id);if(!d||d.status!=='sending')return fail('Delivery confirmation needs operator review.',409);d.status=receipt?'sent':'uncertain';d.providerMessageId=receipt||'';d.finishedAt=Date.now();audit(s,a,receipt?'meta_reply_sent':'meta_reply_uncertain',d.id);return {id:d.id,status:d.status,providerMessageId:d.providerMessageId};},true);
}

