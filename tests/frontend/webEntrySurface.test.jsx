import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import { WebEntry } from '@src/WebEntry';
import { forgetDeviceCredential } from '@src/shared/api/deviceTransport';
import { realAppServer } from './integration-app/appFixture';

let fixture, project;
function navigate(hash) {
 act(() => { window.history.replaceState(null, '', hash); window.dispatchEvent(new Event('hashchange')); });
}
const completedFrame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
beforeAll(async () => {
 fixture = await realAppServer(); project = await fixture.write('projects', { name: '入口真实样例' }, 'POST');
}, 180000);
beforeEach(() => { localStorage.clear(); forgetDeviceCredential(); navigate('/#view=workbench&project_id=' + project.id); });
afterEach(async () => { cleanup(); await fixture?.settle(); navigate('/'); });
afterAll(async () => { await fixture?.close(); }, 30000);

it('opens the actual workbench and library within one shared shell', async () => {
 render(<WebEntry/>); await screen.findByRole('textbox', { name: '输入' });
 navigate('#view=recognition&project_id=' + project.id); await screen.findByText('生效', { exact: true });
 expect(document.querySelectorAll('.ui-shell')).toHaveLength(1);
 expect(screen.getAllByRole('navigation', { name: '主导航' })).toHaveLength(1);
 expect(new URLSearchParams(location.hash.slice(1)).get('view')).toBe('library');
});
it('loads actual settings and returns to the selected library', async () => {
 navigate('#view=rebuild-settings&project_id=' + project.id); render(<WebEntry/>);
 await waitFor(() => expect(document.querySelector('.settings-page-home')).toBeInTheDocument());
 navigate('#view=recognition&project_id=' + project.id); await screen.findByText('生效', { exact: true });
 expect(document.querySelector('.settings-page')).not.toBeInTheDocument();
 expect(new URLSearchParams(location.hash.slice(1)).get('project_id')).toBe(project.id);
});
it('does not convert an initial main renderer into the actual pet component', async () => {
 render(<WebEntry/>); await screen.findByRole('textbox', { name: '输入' });
 navigate('#view=rebuild-pet');
 await waitFor(() => expect(new URLSearchParams(location.hash.slice(1)).get('view')).toBe('workbench'));
 expect(screen.getByRole('textbox', { name: '输入' })).toBeInTheDocument();
 expect(document.querySelector('.desktop-pet-shell')).not.toBeInTheDocument();
});
it('keeps an initial actual pet renderer isolated after hash changes', async () => {
 navigate('#view=rebuild-pet'); render(<WebEntry/>);
 await screen.findByRole('button', { name: /^桌面宠物/ });
 navigate('#view=recognition&project_id=' + project.id);
 expect(screen.getByRole('button', { name: /^桌面宠物/ })).toBeInTheDocument();
 expect(screen.queryByRole('navigation', { name: '主导航' })).not.toBeInTheDocument();
 await fixture.settle(); expect(document.querySelector('.ui-shell')).not.toBeInTheDocument();
});
it('preserves actual mobile capture and main transitions without entering the pet surface', async () => {
 render(<WebEntry/>); await screen.findByRole('textbox', { name: '输入' });
 navigate('#capture-error=credentials');
 expect(await screen.findByRole('alert')).toHaveTextContent('含登录凭据 · 改用设置');
 expect(document.querySelector('.capture-page')).toBeInTheDocument();
 navigate('#view=workbench&project_id=' + project.id); await screen.findByRole('textbox', { name: '输入' });
 expect(document.querySelector('.capture-page')).not.toBeInTheDocument();
 expect(document.querySelector('.desktop-pet-shell')).not.toBeInTheDocument();
});

it.each(['capture=pending', 'capture-error=credentials'])('keeps the actual %s surface after a main-window hash navigation', async target => {
  render(<WebEntry/>);
  await screen.findByRole('textbox', { name: '输入', exact: true });
  act(() => { location.hash = target; });
  await screen.findByRole('heading', { name: '记住', exact: true });
  await fixture.settle();
  await act(completedFrame);
  expect(screen.getByRole('heading', { name: '记住', exact: true })).toBeInTheDocument();
  expect(new URLSearchParams(location.hash.slice(1)).has(target.split('=')[0])).toBe(true);
  if (target.startsWith('capture-error')) expect(screen.getByRole('alert')).toHaveTextContent('含登录凭据 · 改用设置');
  fireEvent.click(screen.getByRole('link', { name: '工作台', exact: true }));
  await screen.findByRole('textbox', { name: '输入', exact: true });
  expect(document.querySelector('main.capture-page')).not.toBeInTheDocument();
});

it('preserves actual workbench and library history across capture entry and return', async () => {
  render(<WebEntry/>);
  await screen.findByRole('textbox', { name: '输入', exact: true });
  fireEvent.click(within(screen.getByRole('navigation', { name: '主导航' })).getByRole('button', { name: '资料库', exact: true }));
  await screen.findByText('生效', { exact: true });
  const libraryHash = location.hash;
  act(() => { location.hash = 'capture=pending'; });
  await screen.findByRole('heading', { name: '记住', exact: true });
  await fixture.settle(); await act(completedFrame);
  fireEvent.click(screen.getByRole('link', { name: '工作台', exact: true }));
  await screen.findByRole('textbox', { name: '输入', exact: true });
  act(() => history.back());
  await screen.findByRole('heading', { name: '记住', exact: true });
  act(() => history.back());
  await screen.findByText('生效', { exact: true });
  await waitFor(() => expect(location.hash).toBe(libraryHash));
  act(() => history.back());
  await screen.findByRole('textbox', { name: '输入', exact: true });
  act(() => history.forward());
  await screen.findByText('生效', { exact: true });
  expect(location.hash).toBe(libraryHash);
});
