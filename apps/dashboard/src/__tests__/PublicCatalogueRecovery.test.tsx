import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {PublicCatalogue} from '@/features/publications/PublicCatalogue';
import type {PublicListing} from '@/lib/propertyPublication';
import {readPublicCatalogue} from '@/services/publicCatalogue';

const listing:PublicListing={id:'a'.repeat(32),reference:'DPD-AAAAAAAA',version:2,sourceVersion:2,title:'Fictional Marina apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2300000,beds:2,baths:2,area:1200,description:'Fictional public property.',photoIds:['b'.repeat(32)],publishedAt:1,updatedAt:1};
const response=(data:unknown)=>({ok:true,json:async()=>data});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it('retains displayed listings and filters when a refresh contains an invalid property',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response({listings:[{...listing,price:-1}]})));
  render(<PublicCatalogue initial={[listing]}/>);
  fireEvent.change(screen.getByLabelText('Search location or property'),{target:{value:'Marina'}});
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  expect(await screen.findByRole('alert')).toHaveTextContent(/could not be refreshed/);
  expect(screen.getByRole('heading',{name:listing.title})).toBeVisible();
  expect(screen.getByText('AED 2,300,000')).toBeVisible();
  expect(screen.getByLabelText('Search location or property')).toHaveValue('Marina');
  expect(screen.getByRole('button',{name:'Refresh availability'})).toBeEnabled();
});

it.each([
  ['missing list',{}],['null response',null],['non-array list',{listings:{}}],
  ['null record',{listings:[null]}],['missing fields',{listings:[{id:listing.id}]}],
  ['invalid title',{listings:[{...listing,title:4}]}],
  ['invalid location',{listings:[{...listing,location:null}]}],
  ['wrong numeric type',{listings:[{...listing,price:'2300000'}]}],
  ['non-finite area',{listings:[{...listing,area:Infinity}]}],
  ['fractional bedrooms',{listings:[{...listing,beds:1.5}]}],
  ['negative bathrooms',{listings:[{...listing,baths:-1}]}],
  ['invalid purpose',{listings:[{...listing,purpose:'Lease'}]}],
  ['invalid type',{listings:[{...listing,type:'Unknown'}]}],
  ['invalid route identity',{listings:[{...listing,id:'../private'}]}],
  ['invalid reference',{listings:[{...listing,reference:'invalid'}]}],
  ['invalid version',{listings:[{...listing,version:0}]}],
  ['invalid publication time',{listings:[{...listing,publishedAt:null}]}],
  ['missing photos',{listings:[{...listing,photoIds:[]}]}],
  ['invalid photo route',{listings:[{...listing,photoIds:['../private']}]}],
  ['duplicate photos',{listings:[{...listing,photoIds:[listing.photoIds[0],listing.photoIds[0]]}]}],
  ['duplicate properties',{listings:[listing,listing]}],
  ['partially valid response',{listings:[listing,{...listing,id:'c'.repeat(32),price:-1}]}],
  ['oversized response',{listings:Array(501).fill(listing)}],
])('rejects a %s before replacing displayed data',(_name,value)=>{
  expect(()=>readPublicCatalogue(value)).toThrow('Invalid catalogue response.');
});

it('accepts valid sale/rental records and an explicitly empty catalogue',()=>{
  const rental={...listing,id:'c'.repeat(32),purpose:'Rent',beds:0,price:125000.5};
  expect(readPublicCatalogue({listings:[listing,rental]})).toEqual([listing,rental]);
  expect(readPublicCatalogue({listings:[]})).toEqual([]);
});

it.each(['malformed','invalid-json','http-error','network-error'])('recovers from %s and accepts a later successful refresh',async mode=>{
  const fetch=vi.fn();
  if(mode==='malformed')fetch.mockResolvedValueOnce(response({}));
  if(mode==='invalid-json')fetch.mockResolvedValueOnce({ok:true,json:async()=>{throw new SyntaxError('Unexpected token');}});
  if(mode==='http-error')fetch.mockResolvedValueOnce({ok:false});
  if(mode==='network-error')fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  fetch.mockResolvedValueOnce(response({listings:[]}));vi.stubGlobal('fetch',fetch);
  render(<PublicCatalogue initial={[listing]}/>);
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  expect(await screen.findByRole('alert')).toHaveTextContent(/availability has not been updated/);
  expect(screen.getByRole('heading',{name:listing.title})).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Refresh availability'}));
  expect(await screen.findByText('0 published properties')).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.queryByRole('heading',{name:listing.title})).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch).toHaveBeenLastCalledWith('/api/public/listings',{cache:'no-store',credentials:'omit',signal:expect.any(AbortSignal)});
});
