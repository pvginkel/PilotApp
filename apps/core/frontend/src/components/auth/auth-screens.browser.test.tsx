/**
 * The sign-in's screens in the page's place: their message at the base size, what the error screen says of each
 * status that Core may answer with, and of no answer, their one button, and that each fills the window at a size
 * picked. When each stands is auth-state.test.ts's and tests/shell/auth-gate.spec.ts's.
 */

import { FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { AuthError, AuthForbidden, AuthLoading } from '@/components/auth/auth-screens';
import { SIZE } from '@/lib/look';

test('the sign-in gate says the server failed at the base size', async () => {
  const onRetry = vi.fn();
  const screen = await render(<AuthError status={500} onRetry={onRetry} />);
  const message = screen.getByTestId('auth.gate.error').css('p');
  await expect.element(message).toHaveTextContent('The server encountered an error. Please try again later.');
  expect(getComputedStyle(message.element()).fontSize).toBe('15px');
  await screen.getByRole('button', { name: 'Retry' }).click();
  expect(onRetry).toHaveBeenCalledOnce();
});

test('the sign-in gate says the account has no access at the base size', async () => {
  const onLogout = vi.fn();
  const screen = await render(<AuthForbidden onLogout={onLogout} />);
  const message = screen.getByTestId('auth.gate.forbidden').css('p');
  await expect.element(message).toMatchTextContent(/^Your account is not authorized to use this application\./);
  expect(getComputedStyle(message.element()).fontSize).toBe('15px');
  await screen.getByRole('button', { name: 'Log Out' }).click();
  expect(onLogout).toHaveBeenCalledOnce();
});

test.each<[what: string, status: number | undefined, title: string, message: string]>([
  ['a 502', 502, 'Server Unavailable', 'The server is currently unavailable. Please try again shortly.'],
  ['a 503', 503, 'Service Unavailable', 'The service is temporarily unavailable. Please try again shortly.'],
  ['a 504', 504, 'Server Timeout', 'The server took too long to respond. Please try again.'],
  ['a network failure', undefined, 'Connection Error', 'Unable to connect to the server. Please check your network connection.'],
])('on %s the sign-in gate names what failed, in its title and its text', async (_, status, title, message) => {
  const gate = (await render(<AuthError status={status} onRetry={vi.fn()} />)).getByTestId('auth.gate.error');
  await expect.element(gate.css('h2')).toHaveTextContent(title);
  await expect.element(gate.css('p')).toHaveTextContent(message);
});

test.each([
  { screen: 'blank', drawn: <AuthLoading />, testId: 'auth.gate.loading' },
  { screen: 'no access', drawn: <AuthForbidden onLogout={vi.fn()} />, testId: 'auth.gate.forbidden' },
  { screen: 'error', drawn: <AuthError status={500} onRetry={vi.fn()} />, testId: 'auth.gate.error' },
])('the sign-in gate’s $screen screen fills the window at a size picked', async ({ drawn, testId }) => {
  SIZE.keep(4);
  const screen = await render(drawn);
  expect(document.documentElement.style.getPropertyValue('--zoom')).toBe('1.1');
  expect(fromTheWindow(screen.getByTestId(testId))).toEqual(FILLED);
});
