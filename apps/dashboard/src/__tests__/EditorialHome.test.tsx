import {fireEvent,render,screen,within} from '@testing-library/react';
import {expect,it} from 'vitest';
import {PublicHome} from '@/features/portal/PublicHome';
import {WebsiteProperties} from '@/features/portal/WebsitePhases';

it('opens and closes FAQ answers with accurate accessible state',()=>{
 render(<PublicHome/>);
 const first=screen.getByRole('button',{name:'Which property route should I explore?'});
 const second=screen.getByRole('button',{name:'Are the reference projects live listings?'});
 expect(first).toHaveAttribute('aria-expanded','true');
 fireEvent.click(second);
 expect(first).toHaveAttribute('aria-expanded','false');
 expect(second).toHaveAttribute('aria-expanded','true');
 expect(screen.getByRole('region',{name:'Are the reference projects live listings?'})).toBeVisible();
 fireEvent.click(second);
 expect(second).toHaveAttribute('aria-expanded','false');
 expect(screen.queryByRole('region',{name:'Are the reference projects live listings?'})).not.toBeInTheDocument();
});
it('combines project location and category filters and recovers from an empty result',()=>{
 render(<WebsiteProperties/>);
 fireEvent.click(screen.getByRole('button',{name:'Partnership',exact:true}));
 fireEvent.change(screen.getByRole('combobox',{name:'Project location',exact:true}),{target:{value:'JVC'}});
 expect(screen.getByRole('status')).toHaveTextContent('0 reference projects');
 expect(screen.getByRole('heading',{name:'No reference projects match'})).toBeVisible();
 expect(screen.queryByRole('heading',{name:'Zenith J1',exact:true})).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole('button',{name:/Reset project filters/}));
 expect(screen.getByRole('status')).toHaveTextContent('8 reference projects');
 expect(screen.getByRole('combobox',{name:'Project location',exact:true})).toHaveValue('All locations');
 expect(screen.getByRole('button',{name:'All projects',exact:true})).toHaveAttribute('aria-pressed','true');
});
it('retains both account and enquiry routes in the mobile menu and restores focus on Escape',()=>{
 render(<PublicHome/>);
 const toggle=screen.getByRole('button',{name:'Toggle navigation'});
 fireEvent.click(toggle);
 const nav=screen.getByRole('navigation',{name:'Website navigation'});
 expect(within(nav).getByRole('link',{name:/Agent sign in/})).toHaveAttribute('href','/login');
 expect(within(nav).getByRole('link',{name:'Admin sign in',exact:true})).toHaveAttribute('href','/admin/login');
 expect(within(nav).getByRole('link',{name:/Make an enquiry/})).toHaveAttribute('href','/enquire?source=home&interest=Investor%20brief');
 fireEvent.keyDown(toggle,{key:'Escape'});
 expect(toggle).toHaveAttribute('aria-expanded','false');
 expect(toggle).toHaveFocus();
});
