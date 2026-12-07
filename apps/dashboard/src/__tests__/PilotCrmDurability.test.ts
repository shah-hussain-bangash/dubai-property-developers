// @vitest-environment node
import {afterEach,beforeEach,expect,it,vi} from 'vitest';

const mocks=vi.hoisted(()=>({mkdir:vi.fn(),open:vi.fn(),workspace:vi.fn()}));
vi.mock('node:fs/promises',async original=>({...await original<typeof import('node:fs/promises')>(),mkdir:mocks.mkdir,open:mocks.open}));
vi.mock('@/lib/agentPropertyStore',async original=>({...await original<typeof import('@/lib/agentPropertyStore')>(),adminEnquiryWorkspace:mocks.workspace}));
vi.mock('@/lib/portalOrganization',()=>({pilotOrganizationId:()=> 'cedar',portalDataDirectory:()=> '/fictional-pilot/cedar'}));
import {reconcilePilotCrm} from '@/lib/pilotCrm';

const enquiryId='a'.repeat(32),key='dpd-cedar-'+enquiryId;
const handle=()=>({sync:vi.fn().mockResolvedValue(undefined),close:vi.fn().mockResolvedValue(undefined)});
let provider:ReturnType<typeof vi.fn>;
beforeEach(()=>{
  vi.resetAllMocks();
  vi.stubEnv('DUBAI_PORTAL_SAAS_CRM',JSON.stringify({cedar:{origin:'https://cedar-crm.example',apiKey:'fictional-test-key'}}));
  mocks.mkdir.mockResolvedValue(undefined);
  mocks.workspace.mockResolvedValue({enquiries:[{id:enquiryId,source:'website',permission:'enquiry',assignedTo:'b'.repeat(32),status:'Assigned',name:'Fictional Buyer',preference:'Email',email:'fictional@example.com'}]});
  provider=vi.fn(async(_url,options)=>options.method==='POST'?Response.json({id:'cedar-lead',cPilotEnquiryKey:key},{status:201}):Response.json({total:0,list:[]}));
  vi.stubGlobal('fetch',provider);
});

it('refuses a create when opening the storage directory fails',async()=>{
  mocks.open.mockRejectedValue(Object.assign(new Error('Cannot open directory'),{code:'EACCES'}));
  await expect(reconcilePilotCrm({kind:'admin',id:'admin'},enquiryId)).rejects.toMatchObject({status:503,message:expect.stringContaining('No CRM create request was sent')});
  expect(provider.mock.calls.every(call=>call[1].method==='GET')).toBe(true);
});

it('retains an attempt after a directory flush fails and never creates on a later lookup-only retry',async()=>{
  const root=handle(),marker=handle(),directory=handle();
  directory.sync.mockRejectedValue(Object.assign(new Error('Cannot flush new entry'),{code:'EIO'}));
  mocks.open.mockResolvedValueOnce(root).mockResolvedValueOnce(marker).mockResolvedValueOnce(directory);
  await expect(reconcilePilotCrm({kind:'admin',id:'admin'},enquiryId)).rejects.toMatchObject({status:503});
  expect(marker.sync).toHaveBeenCalledOnce();expect(marker.close).toHaveBeenCalledOnce();expect(directory.close).toHaveBeenCalledOnce();
  mocks.open.mockResolvedValueOnce(handle()).mockRejectedValueOnce(Object.assign(new Error('Attempt already exists'),{code:'EEXIST'}));
  await expect(reconcilePilotCrm({kind:'admin',id:'admin'},enquiryId)).rejects.toMatchObject({status:409,message:expect.stringContaining('pending')});
  expect(provider.mock.calls.every(call=>call[1].method==='GET')).toBe(true);
});

it('sends the create only after every required durability barrier succeeds',async()=>{
  const events:string[]=[];
  const root=handle(),marker=handle(),directory=handle();
  root.sync.mockImplementation(async()=>{events.push('root');});
  marker.sync.mockImplementation(async()=>{events.push('marker');});
  directory.sync.mockImplementation(async()=>{events.push('directory');});
  mocks.open.mockResolvedValueOnce(root).mockResolvedValueOnce(marker).mockResolvedValueOnce(directory);
  provider.mockImplementation(async(_url,options)=>{
    if(options.method==='POST'){events.push('create');return Response.json({id:'cedar-lead',cPilotEnquiryKey:key},{status:201});}
    return Response.json({total:0,list:[]});
  });
  await expect(reconcilePilotCrm({kind:'admin',id:'admin'},enquiryId)).resolves.toMatchObject({status:'created',crmLeadId:'cedar-lead'});
  expect(events).toEqual(['root','marker','directory','create']);
  expect(provider.mock.calls.filter(call=>call[1].method==='POST')).toHaveLength(1);
});
afterEach(()=>{vi.unstubAllGlobals();vi.unstubAllEnvs();});

it('returns an explicit storage error and closes the directory handle before any provider create',async()=>{
  const root=handle();root.sync.mockRejectedValue(Object.assign(new Error('Directory synchronization unavailable'),{code:'EPERM'}));
  mocks.open.mockResolvedValue(root);
  await expect(reconcilePilotCrm({kind:'admin',id:'admin'},enquiryId)).rejects.toMatchObject({status:503,message:expect.stringMatching(/storage.*durable directory writes/)});
  expect(root.close).toHaveBeenCalledOnce();
  expect(provider.mock.calls.every(call=>call[1].method==='GET')).toBe(true);
  expect(mocks.open).toHaveBeenCalledTimes(1);
});
