import {cleanup,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PropertyManager} from '@/features/agent-portal/PropertyManager';
import {photoUrl,PhotoEditor} from '@/features/agent-portal/PortfolioTools';
import type {AgentProperty} from '@/lib/agentPropertyStore';

const property:AgentProperty={id:'a'.repeat(32),agentId:'b'.repeat(32),reference:'DPD-AAAAAAAA',version:2,title:'Fictional photo apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2000000,beds:2,baths:2,area:1200,description:'Fictional test only.',cover:'marina',status:'Available',createdAt:1,updatedAt:1,deletedAt:null,photos:[{id:'c'.repeat(32),mime:'image/webp',size:1000}]};
afterEach(cleanup);
it('loads portfolio previews directly through the private route rather than the public optimizer',()=>{
  render(<PropertyManager properties={[property]} onReload={vi.fn()}/>);
  const images=screen.getAllByRole('img',{name:property.title});
  for(const image of images){
    expect(image).toHaveAttribute('src',photoUrl(property,0,640));
    expect(image.getAttribute('src')).toMatch(/^\/api\/agent-portal\//);
    expect(image.getAttribute('src')).not.toContain('/_next/image');
    expect(image).toHaveAttribute('loading','lazy');expect(image).toHaveAttribute('decoding','async');
  }
  expect(photoUrl(property)).not.toContain('?');
});
it('uses a bounded preview in the photo studio while leaving illustrative fallback URLs unchanged',()=>{
  render(<PhotoEditor property={property} onReload={vi.fn()}/>);
  expect(screen.getByRole('img',{name:'Property photo 1'})).toHaveAttribute('src',photoUrl(property,0,640));
  expect(photoUrl({...property,photos:[]},0,640)).toBe('/images/developers/marina.webp');
});
