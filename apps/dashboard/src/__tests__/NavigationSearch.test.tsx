import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {Sidebar} from '@/components/layout/Sidebar';
afterEach(cleanup);
it('finds the correct workspace and restores all destinations when cleared',()=>{
  render(<Sidebar id="test-nav" pathname="/overview" open onClose={vi.fn()}/>);
  fireEvent.change(screen.getByRole('searchbox',{name:'Find a workspace'}),{target:{value:'security'}});
  expect(screen.getByRole('link',{name:'Account security'})).toHaveAttribute('href','/security');
  expect(screen.queryByRole('link',{name:'Knowledge'})).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'Clear navigation search'}));
  expect(screen.getByRole('link',{name:'Knowledge'})).toBeVisible();
});
it('announces an empty search without changing routes or hiding the clear control',()=>{
  render(<Sidebar id="test-nav" pathname="/overview" open onClose={vi.fn()}/>);
  fireEvent.change(screen.getByRole('searchbox',{name:'Find a workspace'}),{target:{value:'does-not-exist'}});
  expect(screen.getByRole('status')).toHaveTextContent('No matching workspaces');
  expect(screen.getByRole('button',{name:'Clear navigation search'})).toBeVisible();
  expect(screen.queryByRole('link',{name:'Account security'})).not.toBeInTheDocument();
});
