import {describe,expect,it} from 'vitest';
import {canSee,fixtures,transition,validateReadings,type Incident} from '@/features/facilities/previewModel';

function step(i:Incident,action:Parameters<typeof transition>[1],role:Parameters<typeof transition>[2]='supervisor',note='',actor='SUP-01'){
 return transition(i,action,role,actor,note,'TECH-01',true);
}
function approved(){return step(step(fixtures()[0],'assess'),'approve');}
describe('synthetic facilities journey',()=>{
 it('binds approval to version and prevents expired or edited approval dispatch',()=>{
  const initial=approved();expect(initial.approval?.version).toBe(1);
  expect(()=>step(step(initial,'expire'),'dispatch')).toThrow('approval');
  const edited=step(initial,'edit','supervisor','Changed observed details');expect(edited.version).toBe(2);expect(edited.approval).toBeUndefined();expect(()=>step(edited,'dispatch')).toThrow();
 });
 it('separates uncertain delivery, technician completion and supervisor closure',()=>{
  let i=step(approved(),'dispatch');const order=i.order;i=step(i,'timeout');expect(()=>step(i,'dispatch')).toThrow();
  i=step(i,'reconcile');expect(i.order).toBe(order);expect(i.stage).toBe('delivered');
  expect(()=>step(i,'close','technician','Done','TECH-01')).toThrow();
  expect(()=>step(i,'complete','technician','Repaired','TECH-01')).toThrow('evidence');
  i={...i,evidence:'fictional-photo.jpg'};i=step(i,'complete','technician','Fictional repair','TECH-01');expect(i.stage).toBe('completed');
  expect(()=>step(i,'close','resident','Close','RES-01')).toThrow();i=step(i,'close','supervisor','Verified fixture evidence');expect(i.stage).toBe('closed');
  i=step(i,'reopen','resident','Issue persists','RES-01');i=step(i,'acceptReopen','supervisor','Reassess');expect(i.version).toBe(2);expect(i.stage).toBe('reported');
 });
 it('keeps missing details, reasons and scope separate from a UI role switch',()=>{
  let i=fixtures()[0];expect(canSee(i,'sales','SALES-01')).toBe(false);expect(canSee(i,'resident','RES-02')).toBe(false);
  expect(()=>step(i,'details')).toThrow('reason');i=step(i,'details','supervisor','Duration required');
  expect(()=>step(i,'reply','resident','Details','RES-02')).toThrow('scope');i=step(i,'reply','resident','Observed duration supplied','RES-01');expect(i.version).toBe(2);
 });
 it('keeps urgent acknowledgement independent of assessment and approval',()=>{
  let i=step(fixtures()[0],'urgent','resident','','RES-01');expect(i.stage).toBe('reported');expect(i.approval).toBeUndefined();
  i=step(i,'ack');expect(i.acknowledged).toBe(true);expect(i.stage).toBe('reported');
 });
 it('invalidates reassignment approval and immediately removes the old technician preview scope',()=>{
  const i=step(approved(),'dispatch');const delivered=step(i,'receipt');
  const changed=transition(delivered,'reassign','supervisor','SUP','Contractor unavailable','TECH-03',true);
  expect(changed.version).toBe(2);expect(changed.approval).toBeUndefined();expect(canSee(changed,'technician','TECH-01')).toBe(false);
 });
});
describe('fictional utility input',()=>{
 it('requires valid units, unique contiguous dates and enough history before any comparison',()=>{
  expect(validateReadings('meter,date,value,unit\nM,2026-01-01,4,kWh').baseline).toBeUndefined();
  expect(validateReadings('meter,date,value,unit\nM,2026-02-31,4,kWh').errors.length).toBeGreaterThan(0);
  expect(validateReadings('meter,date,value,unit\nM,2026-01-01,4,kWh\nM,2026-01-01,4,kWh').errors).toContain('duplicate');
  const rows=Array.from({length:15},(_,i)=>`M,2026-01-${String(i+1).padStart(2,'0')},${i===14?20:10},kWh`).join('\n');
  expect(validateReadings('meter,date,value,unit\n'+rows)).toMatchObject({errors:[],count:15,baseline:10,latest:20,deviation:true});
 });
});
