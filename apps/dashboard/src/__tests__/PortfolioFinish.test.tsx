import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import DemoGuide from '@/app/demo-guide/page';
import {LoginForm} from '@/features/auth/LoginForm';
import {AdminEnquiryInbox} from '@/features/enquiries/LiveOperations';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('provides distinct owner and operator entry points without publishing passwords',()=>{
  render(<DemoGuide/>);
  expect(screen.getByRole('link',{name:'Open Admin sign-in'})).toHaveAttribute('href','/admin/login');
  expect(screen.getByRole('link',{name:'Open Agent sign-in'})).toHaveAttribute('href','/login');
  expect(screen.getByText(/Passwords are never included/)).toBeVisible();
  expect(screen.getByRole('link',{name:'Open the fictional enquiry journey'})).toHaveAttribute('href','/enquire');
});
it('explains Admin account setup before a failed sign-in and links the walkthrough',()=>{
  render(<LoginForm portal="admin"/>);
  expect(screen.getByText(/Agent registration does not create an Admin account/)).toBeVisible();
  expect(screen.getByRole('link',{name:'Read the demo sign-in and walkthrough guide'})).toHaveAttribute('href','/demo-guide');
});
it('recovers a failed enquiry read through an explicit retry without creating records',async()=>{
  const fetch=vi.fn().mockRejectedValueOnce(new Error('Workspace unavailable')).mockResolvedValueOnce(new Response(JSON.stringify({enquiries:[],agents:[],connectors:[],revision:1,memberCount:0,summary:{approvedAgents:0,pendingAgents:0,properties:0,activeClients:0,plannedTasks:0,overdueTasks:0}})));
  vi.stubGlobal('fetch',fetch);render(<AdminEnquiryInbox/>);
  await screen.findByRole('alert');fireEvent.click(screen.getByRole('button',{name:'Retry enquiries'}));
  await waitFor(()=>expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(fetch).toHaveBeenCalledTimes(2);
  for(const call of fetch.mock.calls)expect(call[1].method).toBe('GET');
});
it('preserves the base branch pilot login callback without normal portal guidance',async()=>{
  const completed=vi.fn();const fetch=vi.fn().mockResolvedValue(new Response('{}'));
  vi.stubGlobal('fetch',fetch);render(<LoginForm onPilotSignIn={completed}/>);
  expect(screen.queryByRole('link',{name:'Read the demo sign-in and walkthrough guide'})).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'fictional@example.test'}});
  fireEvent.change(screen.getByLabelText('Password'),{target:{value:'demo'.repeat(4)}});
  fireEvent.submit(screen.getByRole('button',{name:'Sign in to your workspace'}).closest('form')!);
  await waitFor(()=>expect(completed).toHaveBeenCalledOnce());
  expect(fetch.mock.calls[0][0]).toBe('/api/saas-pilot/login');
});
