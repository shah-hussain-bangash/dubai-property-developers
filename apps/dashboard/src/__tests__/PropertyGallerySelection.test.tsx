import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import {PropertyGallery,photoUrl} from '@/features/publications/PublicCatalogue';
import type {PublicListing} from '@/lib/propertyPublication';

const first='b'.repeat(32),second='c'.repeat(32),third='d'.repeat(32);
const listing:PublicListing={id:'a'.repeat(32),reference:'DPD-AAAAAAAA',version:2,sourceVersion:2,title:'Fictional Marina apartment',location:'Dubai Marina',type:'Apartment',purpose:'Sale',price:2300000,beds:2,baths:2,area:1200,description:'Fictional public property.',photoIds:[first,second,third],publishedAt:1,updatedAt:1};
const selectedPhoto=()=>screen.getByRole('img',{name:/selected property photo/});
afterEach(cleanup);

it('falls back to a current photo when the selected photo is removed from the listing',()=>{
  const view=render(<PropertyGallery listing={listing}/>);
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 2'}));
  const changed={...listing,version:3,photoIds:[first,third]};
  view.rerender(<PropertyGallery listing={changed}/>);
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(changed,first));
  expect(screen.getByRole('button',{name:'Show property photo 1'})).toHaveAttribute('aria-pressed','true');
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 2'}));
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(changed,third));
});

it('starts a different property at its first photo even if both lists contain the old selection',()=>{
  const view=render(<PropertyGallery listing={listing}/>);
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 2'}));
  const other={...listing,id:'e'.repeat(32),title:'Fictional Hills villa',photoIds:[third,second]};
  view.rerender(<PropertyGallery listing={other}/>);
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(other,third));
  expect(selectedPhoto()).toHaveAttribute('alt',other.title+' — selected property photo');
  expect(screen.getByRole('button',{name:'Show property photo 1'})).toHaveAttribute('aria-pressed','true');
  expect(screen.getByRole('button',{name:'Show property photo 2'})).toHaveAttribute('aria-pressed','false');
});

it('retains a still-current selected photo when photos are reordered',()=>{
  const view=render(<PropertyGallery listing={listing}/>);
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 2'}));
  const reordered={...listing,version:3,photoIds:[second,third,first]};
  view.rerender(<PropertyGallery listing={reordered}/>);
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(reordered,second));
  expect(screen.getByRole('button',{name:'Show property photo 1'})).toHaveAttribute('aria-pressed','true');
});

it('does not revive a removed selection if that photo is later added back',()=>{
  const view=render(<PropertyGallery listing={listing}/>);
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 2'}));
  view.rerender(<PropertyGallery listing={{...listing,version:3,photoIds:[first,third]}}/>);
  view.rerender(<PropertyGallery listing={{...listing,version:4}}/>);
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(listing,first));
  expect(screen.getByRole('button',{name:'Show property photo 2'})).toHaveAttribute('aria-pressed','false');
});

it('retains a valid selection while updating the same property title and version',()=>{
  const view=render(<PropertyGallery listing={listing}/>);
  fireEvent.click(screen.getByRole('button',{name:'Show property photo 3'}));
  const updated={...listing,version:3,title:'Updated fictional apartment',photoIds:[...listing.photoIds]};
  view.rerender(<PropertyGallery listing={updated}/>);
  expect(selectedPhoto()).toHaveAttribute('src',photoUrl(updated,third));
  expect(selectedPhoto()).toHaveAttribute('alt',updated.title+' — selected property photo');
  expect(screen.getByRole('button',{name:'Show property photo 3'})).toHaveAttribute('aria-pressed','true');
});
