import {fireEvent,render,screen,within} from '@testing-library/react';
import {expect,it} from 'vitest';
import {PublicHome} from '@/features/portal/PublicHome';

it('updates the selected architectural scene and its enquiry destination together',()=>{
 render(<PublicHome/>);
 fireEvent.click(screen.getByRole('button',{name:'Show Downtown Dubai',exact:true}));
 expect(screen.getByRole('button',{name:'Show Downtown Dubai',exact:true})).toHaveAttribute('aria-pressed','true');
 expect(screen.getByRole('heading',{name:'Closer to the extraordinary.'})).toBeVisible();
 expect(screen.getByRole('link',{name:'Downtown Dubai',exact:true})).toHaveAttribute('href','/enquire?source=home&interest=Downtown%20Dubai');
 expect(screen.getByText(/Not a live listing/)).toBeVisible();
});
it('combines project location and category filters and recovers from an empty result',()=>{
 render(<PublicHome/>);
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
 expect(within(nav).getByRole('link',{name:/Make an enquiry/})).toHaveAttribute('href','/enquire?source=home');
 fireEvent.keyDown(toggle,{key:'Escape'});
 expect(toggle).toHaveAttribute('aria-expanded','false');
 expect(toggle).toHaveFocus();
});
