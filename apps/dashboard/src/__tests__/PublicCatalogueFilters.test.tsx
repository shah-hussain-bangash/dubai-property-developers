import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicCatalogue} from '@/features/publications/PublicCatalogue';
import type {PublicListing} from '@/lib/propertyPublication';

const apartment:PublicListing={id:'a'.repeat(32),reference:'DPD-AAAAAAAA',version:2,sourceVersion:2,title:'Fictional Marina apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2300000,beds:2,baths:2,area:1200,description:'Fictional public property.',photoIds:['b'.repeat(32)],publishedAt:1,updatedAt:1};
const villa:PublicListing={...apartment,id:'c'.repeat(32),reference:'DPD-CCCCCCCC',title:'Fictional Hills villa',location:'Dubai Hills',type:'Villa',purpose:'Rent',price:200000};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('keeps an active property type visible when refreshed availability no longer includes it',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({listings:[apartment]})}));
  render(<PublicCatalogue initial={[apartment,villa]}/>);
  fireEvent.change(screen.getByLabelText('Property type'),{target:{value:'Villa'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  await screen.findByText('0 published properties');
  expect(screen.getByLabelText('Property type')).toHaveValue('Villa');
  expect(screen.getByRole('option',{name:'Villa (no current listings)'})).toBeVisible();
});

it('clears an unavailable type and immediately shows the remaining listings without another request',async()=>{
  const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({listings:[apartment]})});vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[apartment,villa]}/>);
  fireEvent.change(screen.getByLabelText('Property type'),{target:{value:'Villa'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  await screen.findByText('0 published properties');
  fireEvent.click(screen.getByRole('button',{name:'Clear filters'}));
  expect(screen.getByRole('heading',{name:apartment.title})).toBeVisible();
  expect(screen.getByLabelText('Property type')).toHaveValue('');
  expect(screen.queryByRole('option',{name:/no current listings/})).toBeNull();
  expect(screen.getByLabelText('Search location or property')).toHaveFocus();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it('clears all four filters while retaining the selected sort and focusing search',()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[apartment,villa]}/>);
  expect(screen.queryByRole('button',{name:'Clear filters'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Hills'}});
  fireEvent.change(screen.getByLabelText('Looking to'),{target:{value:'Rent'}});
  fireEvent.change(screen.getByLabelText('Property type'),{target:{value:'Villa'}});
  fireEvent.change(screen.getByLabelText('Maximum asking price (AED)'),{target:{value:'100000'}});
  fireEvent.change(screen.getByLabelText('Sort properties'),{target:{value:'high'}});
  expect(screen.getByText('0 published properties')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Clear filters'}));
  expect(screen.getByText('2 published properties')).toBeVisible();
  expect(screen.getByLabelText('Search location or property')).toHaveValue('');
  expect(screen.getByLabelText('Looking to')).toHaveValue('');
  expect(screen.getByLabelText('Property type')).toHaveValue('');
  expect(screen.getByLabelText('Maximum asking price (AED)')).toHaveValue(null);
  expect(screen.getByLabelText('Sort properties')).toHaveValue('high');
  expect(screen.getByLabelText('Search location or property')).toHaveFocus();
  expect(screen.queryByRole('button',{name:'Clear filters'})).toBeNull();
  expect(fetch).not.toHaveBeenCalled();
});

it('returns to page one when clearing filters from a later results page',()=>{
  const rows=Array.from({length:25},(_,i)=>({...apartment,id:i.toString(16).padStart(32,'0'),title:'Fictional apartment '+i,publishedAt:25-i}));
  render(<PublicCatalogue initial={rows}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Fictional'}});
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  expect(screen.getByText('Page 2 of 3')).toBeVisible();
  expect(screen.queryByRole('heading',{name:'Fictional apartment 0'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Clear filters'}));
  expect(screen.getByText('Page 1 of 3')).toBeVisible();
  expect(screen.getByRole('heading',{name:'Fictional apartment 0'})).toBeVisible();
});

it('clearing an empty catalogue does not invent availability or request new data',()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[]}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Clear filters'}));
  expect(screen.getByText('0 published properties')).toBeVisible();
  expect(screen.getByText('No properties are currently approved for public display.')).toBeVisible();
  expect(screen.getByRole('link',{name:/Tell us what you are looking for/})).toHaveAttribute('href','/enquire');
  expect(fetch).not.toHaveBeenCalled();
});

it('preserves the availability warning when clearing filters after a failed refresh',async()=>{
  const fetch=vi.fn().mockRejectedValue(new Error('Network unavailable'));vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[apartment]}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'unmatched'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button',{name:'Clear filters'}));
  expect(screen.getByRole('heading',{name:apartment.title})).toBeVisible();
  expect(screen.getByRole('alert')).toHaveTextContent(/availability has not been updated/);
  expect(fetch).toHaveBeenCalledTimes(1);
});

it('removes the unavailable label if a later valid refresh restores that property type',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({listings:[apartment]})}).mockResolvedValueOnce({ok:true,json:async()=>({listings:[apartment,villa]})}));
  render(<PublicCatalogue initial={[apartment,villa]}/>);
  fireEvent.change(screen.getByLabelText('Property type'),{target:{value:'Villa'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  await screen.findByRole('option',{name:'Villa (no current listings)'});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  expect(await screen.findByRole('heading',{name:villa.title})).toBeVisible();
  expect(screen.getByLabelText('Property type')).toHaveValue('Villa');
  expect(screen.getByRole('option',{name:'Villa'})).toBeVisible();
  expect(screen.queryByRole('option',{name:/no current listings/})).toBeNull();
});
