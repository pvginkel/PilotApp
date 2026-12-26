/** The sign-in gate's screens, the template's: their message at the base size, as the mockup's text is. */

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
