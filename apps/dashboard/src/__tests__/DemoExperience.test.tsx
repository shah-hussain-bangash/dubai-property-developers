import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {DemoExperience} from '@/features/overview/DemoExperience';

afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();sessionStorage.clear();});
const click=(name:string)=>fireEvent.click(screen.getByRole('button',{name,exact:true}));
function capture(){fireEvent.click(screen.getByLabelText('I consent to this fictional enquiry practice.'));click('Capture practice enquiry');}
function complete(){capture();click('Approve practice operator');click('Assign practice enquiry');click('Create practice brief');}

it('keeps tour navigation bounded and moves keyboard focus to the new step',()=>{
  render(<DemoExperience/>);
  expect(screen.getByRole('button',{name:'Previous step'})).toBeDisabled();
  click('Next step');expect(screen.getByRole('heading',{name:'Capture with consent'})).toHaveFocus();
  expect(screen.getByRole('progressbar',{name:'Tour progress'})).toHaveAttribute('value','2');
  for(let i=0;i<3;i++)click('Next step');
  expect(screen.getByRole('button',{name:'Next step'})).toBeDisabled();
  click('Restart tour');expect(screen.getByRole('heading',{name:'Choose the right workspace'})).toHaveFocus();
  expect(screen.getByText('Step 1 of 5')).toBeVisible();
});
it('requires consent and an invented name before capture, and approval before assignment',()=>{
  render(<DemoExperience/>);
  expect(screen.getByRole('button',{name:'Capture practice enquiry'})).toBeDisabled();
  expect(screen.getByRole('button',{name:'Create practice brief'})).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Fictional visitor name'),{target:{value:'  '}});
  fireEvent.click(screen.getByLabelText('I consent to this fictional enquiry practice.'));
  expect(screen.getByRole('button',{name:'Capture practice enquiry'})).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Fictional visitor name'),{target:{value:'Invented Visitor'}});
  click('Capture practice enquiry');
  expect(screen.getByRole('button',{name:'Assign practice enquiry'})).toBeDisabled();
  click('Approve practice operator');click('Assign practice enquiry');click('Create practice brief');
  const brief=screen.getByRole('heading',{name:'3. Retain the brief'}).closest('article')!;
  expect(within(brief).getByText('Invented Visitor')).toBeVisible();
  expect(within(brief).getByText('PRACTICE-001')).toBeVisible();
  expect(within(brief).getByText('Fictional Operator A')).toBeVisible();
  expect(screen.getByLabelText('Fictional visitor name')).toBeDisabled();
});
it('restores only fictional practice data with one reset and never calls workspace APIs or clears storage',()=>{
  const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
  localStorage.setItem('existing-workspace-preference','keep');sessionStorage.setItem('existing-draft','keep');
  render(<DemoExperience/>);complete();click('Reset practice sample');
  expect(screen.getByLabelText('Fictional visitor name')).toHaveValue('Fictional Demo Visitor');
  expect(screen.getByLabelText('I consent to this fictional enquiry practice.')).not.toBeChecked();
  expect(screen.getByRole('button',{name:'Approve practice operator'})).toBeDisabled();
  expect(screen.getByRole('button',{name:'Assign practice enquiry'})).toBeDisabled();
  expect(screen.getByRole('button',{name:'Create practice brief'})).toBeDisabled();
  expect(screen.getByRole('status')).toHaveTextContent('saved workspace data is unchanged');
  expect(localStorage.getItem('existing-workspace-preference')).toBe('keep');
  expect(sessionStorage.getItem('existing-draft')).toBe('keep');
  expect(fetch).not.toHaveBeenCalled();
});
it('starts fresh after leaving and remounting, with no false completion',()=>{
  const first=render(<DemoExperience/>);complete();first.unmount();render(<DemoExperience/>);
  expect(screen.getByRole('status')).toHaveTextContent('Ready to practise');
  expect(screen.getByRole('button',{name:'Create practice brief'})).toBeDisabled();
});
