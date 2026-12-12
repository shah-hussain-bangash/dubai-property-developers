import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicHome} from '@/features/portal/PublicHome';
import {PublicEnquiryForm} from '@/features/enquiries/PublicEnquiryForm';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('connects reference-style opportunity and consultation actions to working routes',()=>{
 render(<PublicHome/>);
 expect(screen.getByRole('link',{name:'Book consultation'})).toHaveAttribute('href','/enquire?source=home&interest=Investor%20brief');
 expect(screen.getByRole('link',{name:'Explore opportunities →'})).toHaveAttribute('href','#offers');
 expect(screen.getByRole('link',{name:'Browse properties'})).toHaveAttribute('href','/catalogue');
 expect(screen.getByText(/No account needed/)).toBeVisible();
 expect(screen.getByRole('link',{name:'Start an enquiry'})).toHaveAttribute('href','/enquire?source=home&interest=Investor%20brief');
 expect(screen.getByRole('link',{name:'Explore Development partnership'})).toHaveAttribute('href','/enquire?source=home&purpose=Partnership&interest=Development%20partnership');
});
it('requires the selected contact channel while preserving entered contact details',async()=>{
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({ticket:'t'.repeat(43)})}));
 render(<PublicEnquiryForm/>);
 await screen.findByRole('button',{name:/Submit property enquiry/});
 const email=screen.getByLabelText('Email address'),phone=screen.getByLabelText('Phone / WhatsApp number');
 fireEvent.change(email,{target:{value:'fictional@example.test'}});
 expect(email).toBeRequired();expect(phone).not.toBeRequired();
 fireEvent.change(screen.getByLabelText('Preferred contact method'),{target:{value:'Phone'}});
 expect(phone).toBeRequired();expect(email).not.toBeRequired();
 expect(email).toHaveValue('fictional@example.test');
 expect(screen.getByLabelText('Maximum budget (AED, optional)')).not.toBeRequired();
 expect(screen.getByRole('checkbox')).not.toBeChecked();
});
