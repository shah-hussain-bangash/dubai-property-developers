import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it} from 'vitest';
import {InvestorGuide} from '@/features/portal/InvestorGuide';

it('switches the investment route and carries its context to the enquiry',()=>{
 render(<InvestorGuide/>);
 fireEvent.click(screen.getByRole('button',{name:'Off-plan property',exact:true}));
 expect(screen.getByRole('button',{name:'Off-plan property',exact:true})).toHaveAttribute('aria-pressed','true');
 expect(screen.getByRole('heading',{name:'Understand the project. Plan beyond the first payment.'})).toBeVisible();
 expect(screen.getByRole('link',{name:/Discuss this investment route/})).toHaveAttribute('href','/enquire?source=home&interest=Investor%20brief%3A%20off-plan%20property');
 fireEvent.click(screen.getByRole('button',{name:'Development partnership',exact:true}));
 expect(screen.getByRole('link',{name:/Discuss this investment route/})).toHaveAttribute('href','/enquire?source=home&interest=Investor%20brief%3A%20development%20partnership&purpose=Partnership');
});
it('updates the personal review list without presenting a recommendation and can reset it',()=>{
 render(<InvestorGuide/>);
 expect(screen.getByRole('button',{name:'Reset review list'})).toBeDisabled();
 const checks=screen.getAllByRole('checkbox');
 fireEvent.click(checks[0]);fireEvent.click(checks[3]);
 expect(screen.getByText('2 of 5 topics reviewed')).toBeVisible();
 fireEvent.click(screen.getByRole('button',{name:'Reset review list'}));
 expect(checks.every(input=>!(input as HTMLInputElement).checked)).toBe(true);
 expect(screen.getByText('0 of 5 topics reviewed')).toBeVisible();
 expect(screen.getByText(/not an investment assessment/)).toBeVisible();
});
it('provides the local checklist and identifies official outbound resources',()=>{
 render(<InvestorGuide/>);
 expect(screen.getByRole('link',{name:/Download investor checklist/})).toHaveAttribute('href','/guides/dubai-property-investor-checklist.txt');
 expect(screen.getByRole('link',{name:/Download investor checklist/})).toHaveAttribute('download');
 const source=screen.getByRole('link',{name:/Dubai REST/});
 expect(source).toHaveAttribute('href','https://dubailand.gov.ae/en/eservices/dubai-rest/');
 expect(source).toHaveAttribute('rel','noopener noreferrer');
 expect(screen.getByText(/independent of these authorities/)).toBeVisible();
});
