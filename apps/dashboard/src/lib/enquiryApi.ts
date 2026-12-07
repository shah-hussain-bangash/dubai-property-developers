import {enquiryTicketOriginAllowed} from './portalOrigin';
import {sameLocalOrigin,privateJson} from './portalAuth';import {portalActor} from './agentPortalApi';import {memberSession,memberCookie,listMemberProfiles} from './portalMembers';import {AgentError,readPilotViewings,changePilotViewing,readPilotFollowUp,changePilotFollowUp,issueEnquiryTicket,submitWebsiteEnquiry,adminEnquiryWorkspace,memberEnquiryHistory,updatePortalEnquiry,convertPortalEnquiry,createIntakeConnector,disableIntakeConnector,receiveConnectorEnquiry,rotateIntakeConnector} from './agentPropertyStore';
async function jsonBody(r:Request,origin=true){if(origin&&!sameLocalOrigin(r))throw new AgentError('Request origin is not allowed.',403);if(!r.headers.get('content-type')?.startsWith('application/json'))throw new AgentError('Use a JSON request.',415);const reader=r.body?.getReader();if(!reader)throw new AgentError('Invalid request.',400);let size=0;const chunks:Uint8Array[]=[];while(true){const {value,done}=await reader.read();if(done)break;size+=value.length;if(size>12000){await reader.cancel();throw new AgentError('Request is too large.',413);}chunks.push(value);}let b;try{b=JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{throw new AgentError('Invalid JSON request.',400);}if(!b||typeof b!=='object'||Array.isArray(b))throw new AgentError('Invalid request.',400);return b as Record<string,unknown>;}
function only(b:Record<string,unknown>,fields:string[]){if(Object.keys(b).some(k=>!fields.includes(k)))throw new AgentError('Unexpected request fields.',400);}
const error=(e:unknown)=>privateJson({error:e instanceof AgentError?e.message:'Enquiry services are temporarily unavailable. Please try again.'},e instanceof AgentError?e.status:503);
export async function publicEnquiryApi(r:Request){try{if(r.method==='GET'){if(!enquiryTicketOriginAllowed(r))throw new AgentError('Request origin is not allowed.',403);return privateJson({ticket:await issueEnquiryTicket()});}const b=await jsonBody(r);only(b,['ticket','consent','website','name','email','phone','interest','message','purpose','budgetMax','preference','page','listingId','listingVersion']);if(b.consent!==true||b.website!=='')throw new AgentError('Confirm contact about this enquiry and check the form.',400);const {ticket,consent,website,listingId,listingVersion,...fields}=b;if((listingId===undefined)!==(listingVersion===undefined))throw new AgentError('Choose the current website listing.',400);const member=await memberSession(memberCookie(r)).catch(()=>null);const result=await submitWebsiteEnquiry({...fields,permission:'enquiry'},ticket,member?.id,listingId===undefined?undefined:{listingId,listingVersion});return privateJson(result,result.duplicate?200:201);}catch(e){return error(e);}}
export async function enquiryApi(r:Request,action:'admin'|'mine'|'update'|'convert'|'createConnector'|'disableConnector'|'rotateConnector',id?:string){try{if(action==='mine'){const m=await memberSession(memberCookie(r)).catch(()=>null);if(!m)throw new AgentError('Sign in to your member account.',401);return privateJson({enquiries:await memberEnquiryHistory(m.id)});}const actor=await portalActor(r);if(id&&!/^[a-f0-9]{32}$/.test(id))throw new AgentError('Record not found.',404);if(action==='admin'){const data=await adminEnquiryWorkspace(actor);const members=await listMemberProfiles();const {adminAgentWorkspace}=await import('./agentPropertyStore');const access=(await adminAgentWorkspace(actor)).access;return privateJson({...data,memberCount:members.length,agents:members.filter(m=>access.some(a=>a.memberId===m.id&&a.status==='approved')).map(m=>({id:m.id,name:m.name,email:m.email}))});}const b=await jsonBody(r);if(action==='update'){only(b,['version','enquiry']);return privateJson({enquiry:await updatePortalEnquiry(actor,id!,b.version,b.enquiry)});}if(action==='convert'){only(b,['version','client']);return privateJson(await convertPortalEnquiry(actor,id!,b.version,b.client));}if(action==='createConnector')return privateJson(await createIntakeConnector(actor,b),201);if(action==='rotateConnector'){only(b,[]);return privateJson(await rotateIntakeConnector(actor,id!));}only(b,[]);return privateJson(await disableIntakeConnector(actor,id!));}catch(e){return error(e);}}
export async function bridgeEnquiryApi(r:Request,id:string){try{const auth=r.headers.get('authorization')||'';if(!/^Bearer [A-Za-z0-9_-]{43}$/.test(auth))throw new AgentError('Bridge authentication failed.',401);const b=await jsonBody(r,false);only(b,['eventId','lead']);const result=await receiveConnectorEnquiry(id,auth.slice(7),b.eventId,b.lead);return privateJson(result,result.duplicate?200:201);}catch(e){return error(e);}}

export async function pilotFollowUpApi(request:Request,id:string){
  try {
    const actor=await portalActor(request);
    if(request.method==='GET')return privateJson(await readPilotFollowUp(actor,id));
    const body=await jsonBody(request);
    const {action,version,message}=body;
    if(action==='draft')only(body,['action','version','message']);
    else if(action==='opt-out')only(body,['action']);
    else if(action==='approve'||action==='decline'||action==='capture')only(body,['action','version']);
    else throw new AgentError('Choose a valid follow-up action.',400);
    return privateJson(await changePilotFollowUp(actor,id,action,version,message));
  }catch(e){return error(e);}
}

export async function pilotViewingApi(request:Request,id:string){
  try {
    const actor=await portalActor(request);
    if(request.method==='GET')return privateJson(await readPilotViewings(actor,id));
    const body=await jsonBody(request);
    const {action}=body;
    if(action==='propose')only(body,['action','start','location']);
    else if(action==='confirm'||action==='cancel')only(body,['action','bookingId']);
    else throw new AgentError('Choose a valid viewing action.',400);
    return privateJson(await changePilotViewing(actor,id,action,body));
  }catch(e){return error(e);}
}
