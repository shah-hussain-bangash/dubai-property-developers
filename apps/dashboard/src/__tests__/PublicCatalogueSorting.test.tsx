import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicCatalogue} from '@/features/publications/PublicCatalogue';
import type {PublicListing} from '@/lib/propertyPublication';

const rows:PublicListing[]=Array.from({length:25},(_,i)=>({id:i.toString(16).padStart(32,'0'),reference:'DPD-'+i.toString(16).toUpperCase().padStart(8,'0'),version:1,sourceVersion:1,title:'Fictional property '+String(i).padStart(2,'0'),location:'Dubai Marina',type:'Apartment',purpose:'Rent',price:100000+i*1000,beds:2,baths:2,area:1200,description:'Fictional sorting fixture.',photoIds:['a'.repeat(32)],publishedAt:100+i,updatedAt:100+i}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it.each([['low',0],['high',24],['newest',24]])('returns to page one when sorting by %s from a later page', (sort,index)=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={rows}/>);
  if(sort==='newest')fireEvent.change(screen.getByLabelText('Sort properties'),{target:{value:'low'}});
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  expect(screen.getByText('Page 3 of 3')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Sort properties'),{target:{value:sort}});
  expect(screen.getByText('Page 1 of 3')).toBeVisible();
  expect(screen.getAllByRole('heading',{level:2})[0]).toHaveTextContent(rows[Number(index)].title);
  expect(screen.getByRole('button',{name:'Previous'})).toBeDisabled();
  expect(fetch).not.toHaveBeenCalled();
});

it('retains active filters and sort focus when starting the new order at page one',()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={rows}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Fictional'}});
  fireEvent.change(screen.getByLabelText('Looking to'),{target:{value:'Rent'}});
  fireEvent.change(screen.getByLabelText('Property type'),{target:{value:'Apartment'}});
  fireEvent.change(screen.getByLabelText('Maximum asking price (AED)'),{target:{value:'200000'}});
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  const sort=screen.getByLabelText('Sort properties');sort.focus();
  fireEvent.change(sort,{target:{value:'high'}});
  expect(screen.getByRole('status')).toHaveTextContent('Page 1 of 3');
  expect(screen.getByText('25 published properties')).toBeVisible();
  expect(screen.getByLabelText('Search location or property')).toHaveValue('Fictional');
  expect(screen.getByLabelText('Looking to')).toHaveValue('Rent');
  expect(screen.getByLabelText('Property type')).toHaveValue('Apartment');
  expect(screen.getByLabelText('Maximum asking price (AED)')).toHaveValue(200000);
  expect(sort).toHaveValue('high');expect(sort).toHaveFocus();
  expect(fetch).not.toHaveBeenCalled();
});

it('exposes current page changes through an atomic polite status without changing pagination limits',()=>{
  render(<PublicCatalogue initial={rows}/>);
  const status=screen.getByRole('status');
  expect(status).toHaveAttribute('aria-live','polite');
  expect(status).toHaveAttribute('aria-atomic','true');
  expect(status).toHaveTextContent('Page 1 of 3');
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  expect(status).toHaveTextContent('Page 2 of 3');
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  expect(status).toHaveTextContent('Page 3 of 3');
  expect(screen.getByRole('button',{name:'Next'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'Previous'}));
  expect(status).toHaveTextContent('Page 2 of 3');
});
