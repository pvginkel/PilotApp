/**
 * A toast (F112), the template's in the mockup's look and place: on the page's background, its words at
 * the base size and its action at a small button's, 24px from the window's corner; it stands at once
 * under reduced motion and slides in under no preference. That the app draws one on what it is told is
 * tests/people/handle-step.spec.ts's, and its copy button toast-copy.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { ToastComponent, ToastStack, type Toast } from '@/components/primitives/toast';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

/** A toast in the app's place for them, as an exception's stands there. */
async function toastOf(over: Partial<Toast> = {}) {
  const screen = await mount(
    <ToastStack>
      <ToastComponent toast={{ id: 'refused', type: 'error', message: 'Cannot save the trip', ...over }} onRemove={() => undefined} exposeInternals={false} data-testid="toast" />
    </ToastStack>,
  );
  const toast = screen.getByTestId('toast');
  await expect.element(toast).toBeVisible();
  return { screen, toast, style: () => getComputedStyle(toast.element()) };
}

test('a toast has the mockup’s look, 24px from the corner', async () => {
  const { screen, toast, style } = await toastOf();
  expect(style().backgroundColor).toBe(getComputedStyle(document.body).backgroundColor);
  expect(style().borderRadius).toBe('8px');
  expect(style().maxWidth).toBe('380px');
  // Its words at the base size, as the mockup's.
  expect(getComputedStyle(screen.getByText('Cannot save the trip').first().element()).fontSize).toBe('15px');
  const box = boxOf(toast);
  expect([Math.round(innerWidth - box.right), Math.round(innerHeight - box.bottom)]).toEqual([24, 24]);
});

test('a toast’s action is a small button’s size', async () => {
  const { toast } = await toastOf({ action: { id: 'again', label: 'Again' } });
  expect(getComputedStyle(toast.getByRole('button', { name: 'Again' }).element()).fontSize).toBe('13.5px');
});

test('a toast stands at once under reduced motion, and slides in under no preference', async () => {
  const { style } = await toastOf();
  expect([style().animationDuration, style().transitionDuration]).toEqual(['0s', '0s']);
  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  await expect.poll(() => [style().animationDuration, style().transitionDuration]).toEqual(['0.15s', '0.15s']);
});
