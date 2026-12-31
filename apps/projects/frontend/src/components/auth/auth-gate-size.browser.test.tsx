/** The sign-in gate's screen under the UI's size, with no app behind it: it fills the window. */

import { expect, test } from 'vitest';
import { AuthForbidden } from '@/components/auth/auth-gate';
import { FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

test('the sign-in gate’s screen fills the window at a step', async () => {
  pickSize(4);
  const screen = await mount(<AuthForbidden onLogout={() => undefined} />);
  await expect.element(screen.getByTestId('auth.gate.forbidden')).toBeVisible();
  expect(Number(getComputedStyle(document.documentElement).zoom)).toBeCloseTo(33 / 30, 5);
  expect(fromTheWindow(screen.getByTestId('auth.gate.forbidden'))).toEqual(FILLED);
});
