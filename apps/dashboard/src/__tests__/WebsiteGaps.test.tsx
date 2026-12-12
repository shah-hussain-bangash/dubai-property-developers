import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PortfolioExamples} from '@/features/portal/PortfolioExamples';
import {portfolioProperties,portfolioEnquiry} from '@/features/portal/portfolioProperties';
import {revealWebsiteSection} from '@/features/portal/revealWebsiteSection';
import {WebsiteHeader} from '@/features/portal/WebsiteHeader';
import {publicWebsiteOrigin,publicMetadata} from '@/lib/publicWebsiteMetadata';
import robots from '@/app/robots';
import sitemap from '@/app/sitemap';
afterEach(()=>{cleanup();vi.unstubAllEnvs();vi.restoreAllMocks();});
it('opens every disclosure enclosing a deep-linked target without opening unrelated disclosures',()=>{
 const {container}=render(<><details><summary>Collection</summary><details id="investor-guide"><summary>Guide</summary><p>Investor content</p></details></details><details><summary>Other</summary></details></>);
 revealWebsiteSection('#investor-guide');
 const details=container.querySelectorAll('details');expect(details[0].open).toBe(true);expect(details[1].open).toBe(true);expect(details[2].open).toBe(false);
 expect(()=>revealWebsiteSection('#%E0%A4%A')).not.toThrow();
});
it('reopens a collapsed guide from a same-page navigation click',()=>{
 render(<><WebsiteHeader/><details id="investor-guide"><summary>Review guide</summary>Content</details></>);
 fireEvent.click(screen.getByRole('link',{name:'Investor guide',exact:true}));expect(document.querySelector('details')?.open).toBe(true);
});
it('filters fictional examples by combined criteria and resets an empty result',()=>{
 render(<PortfolioExamples/>);
 expect(screen.getByRole('status')).toHaveTextContent('6 fictional property examples');
 fireEvent.change(screen.getByLabelText('Example purpose'),{target:{value:'Rent'}});
 fireEvent.change(screen.getByLabelText('Example property type'),{target:{value:'Villa'}});
 expect(screen.getByRole('status')).toHaveTextContent('0 fictional property examples');
 fireEvent.click(screen.getByRole('button',{name:'Reset example filters'}));
 expect(screen.getByRole('status')).toHaveTextContent('6 fictional property examples');
 fireEvent.change(screen.getByLabelText('Search portfolio examples'),{target:{value:'Dubai Marina'}});
 expect(screen.getByRole('status')).toHaveTextContent('2 fictional property examples');
 expect(screen.getAllByText('FICTIONAL EXAMPLE · NOT AVAILABLE')).toHaveLength(2);
});
it('carries a fictional title into an enquiry without inventing a publication listing id',()=>{
 const url=new URL(portfolioEnquiry(portfolioProperties[0]),'http://localhost');expect(url.pathname).toBe('/enquire');expect(url.searchParams.get('interest')).toBe('Fictional portfolio example: Cedar Marina Apartment');expect(url.searchParams.has('listing')).toBe(false);expect(url.searchParams.get('purpose')).toBe('Sale');
});
it('rejects non-origin canonical settings and retains local-only indexing boundaries',()=>{
 for(const value of ['https://user:secret@example.test','https://example.test/path','https://example.test?x=1','http://example.test','invalid'])expect(publicWebsiteOrigin(value)).toBe('http://localhost:3137');
 expect(publicWebsiteOrigin('https://example.test/')).toBe('https://example.test');
 vi.stubEnv('DUBAI_PUBLIC_SITE_URL','https://example.test');
 expect(robots().rules).toEqual({userAgent:'*',disallow:'/'});
 expect(sitemap().every(x=>!x.url.includes('/admin')&&!x.url.includes('/api/')&&!x.url.includes('/login'))).toBe(true);
 expect(publicMetadata('Privacy','Local notice','/privacy')).toMatchObject({alternates:{canonical:'/privacy'},robots:{index:false,follow:false},twitter:{card:'summary_large_image'}});
});
