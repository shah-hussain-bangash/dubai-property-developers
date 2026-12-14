import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicHome} from '@/features/portal/PublicHome';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('presents the requested sections in order and clearly separates reference content from documented portfolio case studies',()=>{
 const {container}=render(<PublicHome/>);
 expect([...container.querySelectorAll('main > section')].map(section=>section.id)).toEqual(['home','','about','offers','approach','process','testimonials','faq','enquiry']);
 fireEvent.click(screen.getByText('Explore the eight reference projects and investor checklist'));
 expect(screen.getAllByRole('link',{name:/Official details for/})).toHaveLength(8);
 expect(screen.getByRole('link',{name:'Official details for Zenith A3'})).toHaveAttribute('href','https://www.zenithupdate.com/projects/a3');
 expect(screen.getByText(/not confirmed investment offers/)).toBeVisible();
 expect(screen.getByRole('heading',{name:'PORTFOLIO CASE STUDIES'})).toBeVisible();
 expect(screen.getByRole('link',{name:'Enquiry journey evidence'})).toHaveAttribute('href','/case-study');
 expect(screen.getByText(/not customer testimonials or company achievements/)).toBeVisible();
});
it('uses the real intake component inline and submits only after explicit consent and action',async()=>{
 const fetch=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({ticket:'t'.repeat(43)})}).mockResolvedValueOnce({ok:true,status:201,json:async()=>({reference:'DPD-E-BBBBBBBB'})});
 vi.stubGlobal('fetch',fetch);render(<PublicHome/>);
 const button=await screen.findByRole('button',{name:'Send'});
 expect(fetch.mock.calls.every(call=>call[1]?.method!=='POST')).toBe(true);
 fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Fictional phase visitor'}});
 fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional.phase@example.test'}});
 fireEvent.change(screen.getByLabelText('Community, project or area of interest'),{target:{value:'Fictional Dubai Marina brief'}});
 fireEvent.change(screen.getByLabelText('Your enquiry'),{target:{value:'Synthetic phase acceptance only.'}});
 fireEvent.click(screen.getByRole('checkbox',{name:/I agree that the property team/}));
 fireEvent.submit(button.closest('form')!);
 expect(await screen.findByText('DPD-E-BBBBBBBB')).toBeVisible();
 const body=JSON.parse(fetch.mock.calls[1][1].body);
 expect(body.page).toBe('home');expect(body.consent).toBe(true);expect(body.interest).toBe('Fictional Dubai Marina brief');
 expect(screen.getByText(/no email or message has been sent/)).toBeVisible();
});
