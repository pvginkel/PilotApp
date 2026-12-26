/**
 * The sign-in gate's screens, the template's: their message at the base size, as the mockup's text
 * is, and what the error screen says of each status the server may answer with, and of no answer.
 */

import { expect, test, vi } from 'vitest';
import { AuthError, AuthForbidden } from '@/components/auth/auth-gate';
import { mount } from '@/testing/mount';

test('the sign-in gate says the server failed at the base size', async () => {
  const screen = await mount(<AuthError status={500} onRetry={vi.fn()} />);
  const message = screen.getByTestId('auth.gate.error').css('p');
  await expect.element(message).toHaveTextContent('The server encountered an error. Please try again later.');
  expect(getComputedStyle(message.element()).fontSize).toBe('15px');
});

test('the sign-in gate says the account has no access at the base size', async () => {
  const screen = await mount(<AuthForbidden onLogout={vi.fn()} />);
  const message = screen.getByTestId('auth.gate.forbidden').css('p');
  await expect.element(message).toMatchTextContent(/^Your account is not authorized to use this application\./);
  expect(getComputedStyle(message.element()).fontSize).toBe('15px');
});

test.each<[what: string, status: number | undefined, title: string, message: string]>([
  ['a 502', 502, 'Server Unavailable', 'The server is currently unavailable. Please try again shortly.'],
  ['a 503', 503, 'Service Unavailable', 'The service is temporarily unavailable. Please try again shortly.'],
  ['a 504', 504, 'Server Timeout', 'The server took too long to respond. Please try again.'],
  ['a network failure', undefined, 'Connection Error', 'Unable to connect to the server. Please check your network connection.'],
])('on %s the sign-in gate names what failed, in its title and its text', async (_, status, title, message) => {
  const gate = (await mount(<AuthError status={status} onRetry={vi.fn()} />)).getByTestId('auth.gate.error');
  await expect.element(gate.css('h2')).toHaveTextContent(title);
  await expect.element(gate.css('p')).toHaveTextContent(message);
});
