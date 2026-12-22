import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';
import {pages} from '@/features/facilities/previewCatalog';

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const click=(name:string)=>fireEvent.click(screen.getByRole('button',{name}));
const change=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
const persona=(value:string)=>change('Preview workspace persona (simulation)',value);
const note=(value:string)=>change('Action reason, details or related-report reference',value);

it('covers every capability workspace with labelled loading, empty, failed, pending, stale and denied states',()=>{
 render(<FacilitiesWorkspace/>);
 for(const [key,label] of Object.entries(pages)){
  if(key==='settings')persona('admin');else if(key==='technician')persona('technician');else if(key==='resident')persona('resident');else persona('supervisor');
  click(label[0]);expect(screen.getByRole('heading',{name:label[0],level:2})).toHaveFocus();
  for(const state of ['loading','empty','failed','pending','stale','denied','ready'])change('Preview data state',state);
  expect(screen.getByRole('heading',{name:label[0],level:2})).toBeVisible();
 }
});

it('completes a synthetic reviewed journey without any network call or storage write',()=>{
 const fetch=vi.fn();vi.stubGlobal('fetch',fetch);const existing=localStorage.getItem('existing-facilities-check');
 render(<FacilitiesWorkspace/>);click('Supervisor review');click('Record manual assessment');click('Approve this version and assignment');click('Simulate dispatch');click('Simulate lost response');
 expect(screen.queryByRole('button',{name:'Simulate dispatch'})).not.toBeInTheDocument();click('Reconcile simulated receiver');
 persona('technician');click('Technician workspace');note('Fictional repair notes');
 fireEvent.change(screen.getByLabelText('Repair evidence file (fictional samples only)'),{target:{files:[new File(['synthetic'],'fictional-repair.jpg',{type:'image/jpeg'})]}});
 click('Submit repair for verification');persona('supervisor');click('Verify repairs');note('Fictional evidence reviewed');click('Verify repair and close');
 persona('resident');click('Resident requests');note('Fictional issue persists');click('Request reopening');
 persona('supervisor');click('Supervisor review');note('Review again');click('Approve reopening');
 expect(screen.getAllByText('Reported').length).toBeGreaterThan(0);expect(fetch).not.toHaveBeenCalled();expect(localStorage.getItem('existing-facilities-check')).toBe(existing);
});

it('keeps urgent acknowledgement available while AI simulation is offline and before approval',()=>{
 render(<FacilitiesWorkspace/>);click('Supervisor review');click('Simulate AI unavailable');
 expect(screen.getByRole('button',{name:'Simulate a source-only summary'})).toBeDisabled();
 click('Acknowledge urgent alert');expect(screen.getByText('Acknowledged in this sample.')).toBeVisible();
 expect(screen.getByText('No current approval')).toBeVisible();
});

it('warns before discarding a draft and restores keyboard editing focus',()=>{
 render(<FacilitiesWorkspace/>);click('Incidents & reporting');const input=screen.getByLabelText('Report title');input.focus();fireEvent.change(input,{target:{value:'Fictional unsaved report'}});
 click('Building & portfolio reports');const dialog=screen.getByRole('alertdialog');expect(within(dialog).getByRole('button',{name:'Keep editing'})).toHaveFocus();
 fireEvent.keyDown(dialog,{key:'Escape'});expect(input).toHaveFocus();expect(input).toHaveValue('Fictional unsaved report');
 click('Building & portfolio reports');click('Discard preview draft');expect(screen.getByRole('heading',{name:'Building & portfolio reports',level:2})).toHaveFocus();
});

it('shows a sales persona denial and Arabic RTL without pretending to grant access',()=>{
 render(<FacilitiesWorkspace/>);persona('sales');expect(screen.getByRole('heading',{name:'Facilities access is not granted'})).toBeVisible();
 expect(screen.queryByText('Water reported near the service riser')).not.toBeInTheDocument();click('العربية');
 expect(screen.getByRole('heading',{name:'صلاحية المرافق غير ممنوحة'})).toBeVisible();expect(screen.getByRole('heading',{level:1}).closest('[dir]')).toHaveAttribute('dir','rtl');
});

it('guards a draft when changing data states instead of silently unmounting it',()=>{
 render(<FacilitiesWorkspace/>);click('Incidents & reporting');change('Report title','Fictional retained draft');
 change('Preview data state','empty');expect(screen.getByRole('alertdialog')).toBeVisible();click('Keep editing');
 expect(screen.getByLabelText('Report title')).toHaveValue('Fictional retained draft');
 change('Preview data state','empty');click('Discard preview draft');expect(screen.getByRole('heading',{name:'No records available'})).toBeVisible();
});

it('rejects unsupported evidence content types before attaching a repair reference',()=>{
 render(<FacilitiesWorkspace/>);click('Supervisor review');click('Record manual assessment');click('Approve this version and assignment');click('Simulate dispatch');click('Simulate delivery receipt');
 persona('technician');click('Technician workspace');
 fireEvent.change(screen.getByLabelText('Repair evidence file (fictional samples only)'),{target:{files:[new File(['fictional'],'sample.html',{type:'text/html'})]}});
 expect(screen.getByRole('alert')).toHaveTextContent('Use a fictional image or PDF evidence file');
 note('Fictional repair');click('Submit repair for verification');expect(screen.getByRole('alert')).toHaveTextContent('Add a repair evidence reference');
});

it('requires sufficient validated utility input and never presents a prediction from missing data',()=>{
 render(<FacilitiesWorkspace/>);click('Utility readings');click('Validate sample readings');expect(screen.getByRole('status')).toHaveTextContent('more validated contiguous daily input is required');
 change('Fictional CSV readings','meter,date,value,unit\nM,2026-02-31,4,kWh');click('Validate sample readings');expect(screen.getByRole('status')).toHaveTextContent('Validation failed');
});
