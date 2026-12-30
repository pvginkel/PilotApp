/**
 * A toast (F112) in the mockup's look and place: on the page's background, its words at
 * the base size and its action at a small button's, 24px from the window's corner; it stands at once
 * under reduced motion and slides in under no preference; and it is told
 * apart by its edge in both themes, and goes on its cross. Its copy button is toast-copy.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { boxOf } from './testing/boxes';
import { cssColour } from './testing/colours';
import { ToastComponent, ToastStack, type Toast } from './toast';

/** A toast in the place for them, as an exception's stands there. */
async function toastOf(over: Partial<Toast> = {}) {
  const screen = await render(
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

test.each(['light', 'dark'] as const)('in the %s theme an error and a warning are told apart by their edge, on the page’s ground', async (theme) => {
  await commands.emulateMedia({ colorScheme: theme });
  const screen = await render(
    <ToastStack>
      {(['error', 'warning', 'success', 'info'] as const).map((type) => (
        <ToastComponent key={type} toast={{ id: type, type, message: 'Rain at noon' }} onRemove={() => undefined} exposeInternals={false} data-testid={type} />
      ))}
    </ToastStack>,
  );
  const mixed = (token: string) => cssColour(`color-mix(in oklab, hsl(var(${token})) 60%, transparent)`);
  for (const [type, edge] of [
    ['error', mixed('--destructive')],
    ['warning', mixed('--warning')],
    ['success', cssColour('hsl(var(--border))')],
    ['info', cssColour('hsl(var(--border))')],
  ]) {
    await expect.element(screen.getByTestId(type)).toHaveStyle({ backgroundColor: cssColour('hsl(var(--background))'), color: cssColour('hsl(var(--foreground))'), borderTopColor: edge });
  }
});

test('a toast says which it is, and its cross and its action are its page’s to act on', async () => {
  const [onRemove, onClick] = [vi.fn(), vi.fn()];
  const screen = await render(
    <ToastStack>
      <ToastComponent toast={{ id: 'rain', type: 'warning', message: 'Rain at noon', action: { id: 'map', label: 'Map', onClick } }} onRemove={onRemove} exposeInternals />
    </ToastStack>,
  );
  const toast = screen.getByTestId('app-shell.toast.item');
  await expect.element(toast).toHaveAttribute('data-toast-id', 'rain');
  await expect.element(toast).toHaveAttribute('data-toast-level', 'warning');
  await toast.getByRole('button', { name: 'Map' }).click();
  expect(onClick).toHaveBeenCalledOnce();
  expect(onRemove).not.toHaveBeenCalled();
  await toast.getByRole('button', { name: 'Close' }).click();
  await expect.poll(() => onRemove.mock.calls).toEqual([['rain']]);
});
