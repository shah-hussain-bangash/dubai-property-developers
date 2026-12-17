import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import {MaintenanceCalendar,scheduledDays} from '@/features/facilities/MaintenanceCalendar';
import type {Resource} from '@/features/facilities/previewCatalog';

afterEach(cleanup);
const row:Resource={id:'SAMPLE-01',values:{name:'Fictional inspection',due:'2026-12-15',cadence:'Weekly',scope:'Cedar A / 101',owner:'TECH-01'},history:[]};
it('expands synthetic schedules without creating or implying completed jobs',()=>{
 expect(scheduledDays(row,'2026-12')).toEqual(['2026-12-15','2026-12-22','2026-12-29']);
 expect(scheduledDays({...row,values:{...row.values,due:'2026-01-31',cadence:'Monthly'}},'2026-02')).toEqual(['2026-02-28']);
 expect(scheduledDays({...row,values:{...row.values,due:'2026-01-31',cadence:'Quarterly'}},'2026-02')).toEqual([]);
});
it('opens the selected date and source assignment while explaining the disconnected worker',()=>{
 render(<MaintenanceCalendar rows={[row]} arabic={false}/>);
 fireEvent.click(screen.getByRole('button',{name:'Inspect 2026-12-22: 1 scheduled samples'}));
 expect(screen.getByText('SAMPLE-01 · Fictional inspection · Cedar A / 101 · TECH-01')).toBeVisible();
 expect(screen.getByText('Inspect the source schedule and its history below. Individual occurrence outcomes remain unconnected.')).toBeVisible();
 fireEvent.change(screen.getByLabelText('Calendar month'),{target:{value:'2026-11'}});
 expect(screen.getByRole('status')).toHaveTextContent('0 scheduled sample dates');
});
