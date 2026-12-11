import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';

afterEach(cleanup);
it('uses newly created directory relationships for intake while retaining a resident scope',()=>{
 render(<FacilitiesWorkspace/>);
 const click=(name:string)=>fireEvent.click(screen.getByRole('button',{name}));
 const change=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
 const add=(values:Record<string,string>)=>{fireEvent.click(screen.getByText('Add fictional record',{selector:'summary'}));Object.entries(values).forEach(([name,value])=>change(name,value));click('Add to fictional sample');};
 change('Preview workspace persona (simulation)','admin');click('Buildings, units & assets');
 add({'Building name':'Fictional Cedar B','Portfolio reference':'DEMO','Accountable owner':'Fictional manager','Location and access notes':'No real access codes'});
 click('Units');add({'Unit reference':'303','Building reference':'Fictional Cedar B','Permitted occupant / owner reference':'RES-03','Access restrictions':'Fictional access only'});
 click('Assets');add({'Asset work category':'water','Asset reference':'PIPE-303','Building / unit':'Fictional Cedar B / 303','Maintenance owner':'Fictional plumbing team','Asset type and service context':'Fictional water asset'});
 change('Preview workspace persona (simulation)','supervisor');click('Incidents & reporting');
 expect(screen.getByRole('option',{name:'Fictional Cedar B / 303 / PIPE-303'})).toBeInTheDocument();
 change('Permitted location and asset','SAMPLE-assets-3');change('Report title','Fictional Cedar B leak');change('Observed details; do not infer cause or safety','Fictional water observed; no cause inferred');click('Create sample report');
 expect(screen.getByText('Fictional Cedar B / 303 / PIPE-303',{selector:'bdi'})).toBeVisible();
 change('Preview workspace persona (simulation)','resident');click('Incidents & reporting');
 expect(screen.queryByRole('option',{name:'Fictional Cedar B / 303 / PIPE-303'})).not.toBeInTheDocument();
 expect(screen.queryByText('Fictional Cedar B leak')).not.toBeInTheDocument();
});
