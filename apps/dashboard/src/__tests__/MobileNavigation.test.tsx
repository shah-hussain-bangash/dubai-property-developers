import {act,cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {AppShell} from '@/components/layout/AppShell';

vi.mock('next/navigation',()=>({usePathname:()=>'/knowledge'}));
vi.mock('@/components/layout/ApiStatusIndicator',()=>({ApiStatusIndicator:()=> <span>API status fixture</span>}));
vi.mock('@/features/auth/PortalSignOut',()=>({PortalSignOut:()=> <button>Sign out</button>}));
let narrow:boolean;
const listeners=new Set<()=>void>();
beforeEach(()=>{
  narrow=true;listeners.clear();
  vi.stubGlobal('matchMedia',vi.fn(()=>({get matches(){return narrow;},addEventListener:(_type:string,listener:()=>void)=>listeners.add(listener),removeEventListener:(_type:string,listener:()=>void)=>listeners.delete(listener)})));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();document.body.style.overflow='';});
function start(){
  const view=render(<AppShell><button>Knowledge form control</button></AppShell>);
  const trigger=screen.getByRole('button',{name:'Open navigation'});trigger.focus();fireEvent.click(trigger);
  const dialog=screen.getByRole('dialog',{name:'Main navigation menu'});
  return {...view,trigger,dialog};
}

it('moves focus into the mobile menu and makes the covered page inert',()=>{
  const {dialog}=start();
  expect(within(dialog).getByRole('button',{name:'Close navigation'})).toHaveFocus();
  expect(dialog).toHaveAttribute('aria-modal','true');
  expect(screen.queryByRole('button',{name:'Sign out'})).not.toBeInTheDocument();
  expect(screen.getByRole('button',{name:'Sign out',hidden:true}).parentElement!.parentElement!.parentElement!.inert).toBe(true);
  expect(document.body.style.overflow).toBe('hidden');
});
it('wraps Tab and Shift+Tab inside the open menu',()=>{
  const {dialog}=start();const items=dialog.querySelectorAll<HTMLElement>('a[href],button');
  const first=items[0],last=items[items.length-1];
  last.focus();fireEvent.keyDown(last,{key:'Tab'});expect(first).toHaveFocus();
  fireEvent.keyDown(first,{key:'Tab',shiftKey:true});expect(last).toHaveFocus();
});
it('Escape closes the menu, releases the page and restores the trigger',()=>{
  const {trigger}=start();fireEvent.keyDown(document.activeElement!,{key:'Escape'});
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();expect(trigger).toHaveFocus();
  expect(screen.getByRole('button',{name:'Sign out'})).toBeVisible();expect(document.body.style.overflow).toBe('');
});
it.each(['button','backdrop','current-link'])('closes via %s and restores the menu button',method=>{
  const {trigger,dialog}=start();
  if(method==='button')fireEvent.click(within(dialog).getByRole('button',{name:'Close navigation'}));
  else if(method==='backdrop')fireEvent.click(dialog.nextElementSibling!);
  else {
    const link=within(dialog).getByRole('link',{name:'Knowledge'});
    link.addEventListener('click',event=>event.preventDefault(),{once:true});
    fireEvent.click(link);
  }
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();expect(trigger).toHaveFocus();
});
it('releases the trap and focuses page content when resized to desktop',()=>{
  start();act(()=>{narrow=false;for(const listener of listeners)listener();});
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();expect(screen.getByRole('main')).toHaveFocus();
  expect(document.body.style.overflow).toBe('');expect(screen.getByRole('button',{name:'Sign out'})).toBeVisible();
});
it('leaves desktop navigation non-modal',()=>{
  narrow=false;render(<AppShell><button>Knowledge form control</button></AppShell>);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();expect(screen.getByRole('complementary',{name:'Primary'})).toBeVisible();
  expect(screen.getByRole('button',{name:'Knowledge form control'})).toBeVisible();
});
it('cleans up scroll locking and media listeners on unmount',()=>{
  document.body.style.overflow='auto';const {unmount}=start();unmount();
  expect(document.body.style.overflow).toBe('auto');expect(listeners.size).toBe(0);
});
