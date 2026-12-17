import {cleanup,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {OffersPage} from '@/features/portal/OffersPage';
import Enquire from '@/app/enquire/page';

const store=vi.hoisted(()=>({get:vi.fn()}));
vi.mock('@/lib/agentPropertyStore',()=>({getPublicListing:store.get}));
vi.mock('@/features/enquiries/PublicEnquiryForm',()=>({PublicEnquiryForm:(props:{listingPurpose?:string;interest:string;page:string})=><div data-testid="intake" data-purpose={props.listingPurpose} data-interest={props.interest} data-source={props.page}/>}));
afterEach(()=>{cleanup();vi.clearAllMocks();});

it('keeps concept enquiries separate from published inventory',()=>{
 render(<OffersPage/>);
 expect(screen.getByRole('link',{name:/Browse published properties/})).toHaveAttribute('href','/catalogue');
 const link=screen.getByRole('link',{name:'Discuss development partnership'});
 const url=new URL(link.getAttribute('href')!,'http://localhost');
 expect(url.searchParams.get('source')).toBe('current-offers');
 expect(url.searchParams.get('purpose')).toBe('Partnership');
 expect(url.searchParams.get('interest')).toBe('Investor brief: development partnership');
 expect(screen.getByText(/not available units, funded projects or partnership offers/)).toBeVisible();
});
it.each(['Sale','Rent','Partnership'])('accepts the explicit %s enquiry purpose',async purpose=>{
 render(await Enquire({searchParams:Promise.resolve({purpose,source:'current-offers',interest:'Fictional investor brief'})}));
 expect(screen.getByTestId('intake')).toHaveAttribute('data-purpose',purpose);
 expect(screen.getByTestId('intake')).toHaveAttribute('data-source','current-offers');
});
it('uses the default for an unsupported enquiry purpose',async()=>{
 render(await Enquire({searchParams:Promise.resolve({purpose:'Unsupported'})}));
 expect(screen.getByTestId('intake')).toHaveAttribute('data-purpose','Sale');
});
it('retains the actual listing purpose over a conflicting query hint',async()=>{
 store.get.mockResolvedValue({id:'fictional-listing',purpose:'Rent',title:'Fictional rental',reference:'DEMO-ONLY',version:3});
 render(await Enquire({searchParams:Promise.resolve({listing:'fictional-listing',purpose:'Partnership'})}));
 expect(screen.getByTestId('intake')).toHaveAttribute('data-purpose','Rent');
 expect(screen.getByTestId('intake')).toHaveAttribute('data-interest','Fictional rental · DEMO-ONLY');
});
