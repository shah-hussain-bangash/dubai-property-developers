import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {FacilitiesCapabilities} from '@/features/facilities/FacilitiesCapabilities';
import {FacilitiesWorkspace} from '@/features/facilities/FacilitiesWorkspace';

afterEach(()=>cleanup());

it('distinguishes saved foundations from previews and exposes the remaining acceptance work',()=>{
 render(<FacilitiesCapabilities arabic={false} allowedScreens={['orders']} onOpen={vi.fn()}/>);
 expect(screen.getAllByRole('article')).toHaveLength(13);
 expect(screen.getByText(/Held intents cannot dispatch/)).toBeVisible();
 fireEvent.change(screen.getByLabelText('Filter capabilities'),{target:{value:'partial'}});
 expect(screen.getAllByRole('article')).toHaveLength(3);
 expect(screen.queryByRole('heading',{name:'Contractor performance'})).not.toBeInTheDocument();
 fireEvent.click(screen.getByText('Acceptance still pending'));
 expect(screen.getByText(/Optional hosted sales pilot/)).toBeVisible();
 expect(screen.getByText(/Optional website reliability rollout/)).toBeVisible();
});

it('keeps preview navigation scoped and supplies Arabic labels',()=>{
 const open=vi.fn();
 render(<FacilitiesCapabilities arabic={true} allowedScreens={['orders']} onOpen={open}/>);
 const allowed=screen.getByRole('button',{name:/استعرض المعاينة: أوامر العمل/});
 fireEvent.click(allowed);expect(open).toHaveBeenCalledWith('orders');
 const denied=screen.getByRole('button',{name:/استعرض المعاينة: تقييم تسرب المياه/});
 expect(denied).toBeDisabled();fireEvent.click(denied);expect(open).toHaveBeenCalledTimes(1);
 fireEvent.change(screen.getByLabelText('تصفية القدرات'),{target:{value:'preview'}});
 expect(screen.getAllByRole('article')).toHaveLength(10);
});

it('opens the actual preview section and moves focus without sending requests',()=>{
 const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
 try{
  render(<FacilitiesWorkspace/>);
  fireEvent.click(screen.getByRole('button',{name:'Explore preview: Work orders & delivery'}));
  expect(screen.getByRole('heading',{name:'Work orders & delivery',level:2})).toHaveFocus();
  expect(screen.queryByRole('button',{name:'Simulate dispatch'})).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
 }finally{vi.unstubAllGlobals();}
});
