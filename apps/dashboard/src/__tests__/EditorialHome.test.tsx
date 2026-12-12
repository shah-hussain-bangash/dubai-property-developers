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
it('combines community and type filters and recovers from an empty result',()=>{
 render(<PublicHome/>);
 fireEvent.click(screen.getByRole('button',{name:'Villas',exact:true}));
 fireEvent.change(screen.getByRole('combobox',{name:'Community',exact:true}),{target:{value:'Dubai Marina'}});
 expect(screen.getByRole('status')).toHaveTextContent('0 communities to explore');
 expect(screen.getByRole('heading',{name:'No matching communities'})).toBeVisible();
 expect(screen.queryByRole('heading',{name:'Dubai Marina',exact:true})).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole('button',{name:/Reset collection filters/}));
 expect(screen.getByRole('status')).toHaveTextContent('3 communities to explore');
 expect(screen.getByRole('combobox',{name:'Community',exact:true})).toHaveValue('All communities');
 expect(screen.getByRole('button',{name:'All',exact:true})).toHaveAttribute('aria-pressed','true');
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
