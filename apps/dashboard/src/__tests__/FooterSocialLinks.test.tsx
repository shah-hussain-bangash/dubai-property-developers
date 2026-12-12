import {cleanup,render,screen,within} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import {PublicWebsiteFooter} from '@/features/portal/PublicWebsiteFooter';

afterEach(cleanup);

it('keeps the two reference brands separate and gives every external icon a safe named link',()=>{
 render(<PublicWebsiteFooter/>);
 const development=screen.getByRole('navigation',{name:'Dubai Property Development social profiles'});
 const group=screen.getByRole('navigation',{name:'Zenith Group social profiles'});
 expect(within(development).getAllByRole('link')).toHaveLength(4);
 expect(within(group).getAllByRole('link')).toHaveLength(4);
 const expected=[
  ['Dubai Property Development','Facebook','https://www.facebook.com/people/Dubai-Property-Development/61579149105127/'],
  ['Dubai Property Development','Instagram','https://www.instagram.com/dubaipropertydevelopment/'],
  ['Dubai Property Development','LinkedIn','https://www.linkedin.com/company/dubaipropertydevelopment/'],
  ['Dubai Property Development','YouTube','https://www.youtube.com/channel/UC1AaI7cu5Kym5M-4qyQVbLg'],
  ['Zenith Group','Facebook','https://www.facebook.com/zenithgroupuae'],
  ['Zenith Group','Instagram','https://www.instagram.com/zenith.developers/'],
  ['Zenith Group','LinkedIn','https://www.linkedin.com/company/zenith.group/'],
  ['Zenith Group','YouTube','https://www.youtube.com/channel/UCjQkM8VZwICO0K_b13GVg2Q'],
 ];
 for(const [brand,network,url] of expected){
  const link=screen.getByRole('link',{name:`${brand} on ${network} (opens in a new tab)`});
  expect(link).toHaveAttribute('href',url);
  expect(link).toHaveAttribute('target','_blank');
  expect(link).toHaveAttribute('rel','noopener noreferrer');
  expect(link.querySelector('svg')).toHaveAttribute('aria-hidden','true');
 }
});

it('retains enquiry, account, case study and policy navigation beside the social links',()=>{
 render(<PublicWebsiteFooter/>);
 for(const [name,href] of [['Start an enquiry','/enquire?source=home&interest=Investor%20brief'],['Project case studies','/case-study'],['Join our network','/signup'],['Admin sign in','/admin/login'],['Privacy and data use','/privacy']]){
  expect(screen.getByRole('link',{name})).toHaveAttribute('href',href);
 }
});
