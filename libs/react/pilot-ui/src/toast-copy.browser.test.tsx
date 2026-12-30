/**
 * The copy button of an exception's toast (toast.tsx), where it may show the error's detail: it stands in
 * the icon's place, and a press puts the toast's words and the error's diagnostics on the clipboard.
 */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { copies } from './testing/clipboard';
import { stopClock } from './testing/clock';
import { ToastComponent, ToastStack } from './toast';

test('an exception toast copies its diagnostics', async () => {
  // The button says for a moment only that it has copied.
  stopClock();
  const diagnostics = 'Error: the tent is torn';
  const screen = await render(
    <ToastStack>
      <ToastComponent toast={{ id: 'torn', type: 'error', message: 'Cannot save the trip', diagnostics }} onRemove={() => undefined} exposeInternals />
    </ToastStack>,
  );
  const copyButton = screen.getByTestId('app-shell.toast.copy-button');
  await expect.element(copyButton).toBeVisible();

  const copied = copies();
  await copyButton.click();
  await expect.element(copyButton).toHaveAttribute('data-copy-state', 'success');

  const text = await copied.text();
  expect(text).toContain('[ERROR] Cannot save the trip');
  expect(text).toContain('--- Diagnostics ---');
  expect(text).toContain('Error: the tent is torn');
});

test.each([
  { which: 'where it may not show an error’s detail', exposeInternals: false, diagnostics: 'Error: the tent is torn' },
  { which: 'where the error has no detail', exposeInternals: true, diagnostics: undefined },
])('there is none $which, but the icon alone', async ({ exposeInternals, diagnostics }) => {
  const screen = await render(
    <ToastStack>
      <ToastComponent toast={{ id: 'torn', type: 'error', message: 'Cannot save the trip', diagnostics }} onRemove={() => undefined} exposeInternals={exposeInternals} />
    </ToastStack>,
  );
  await expect.element(screen.getByText('✕')).toBeVisible();
  // Looked at once: the toast goes by itself, and its button with it.
  expect(screen.getByTestId('app-shell.toast.copy-button').query()).toBeNull();
});
