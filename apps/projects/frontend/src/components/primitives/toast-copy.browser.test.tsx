/**
 * The copy button of an exception's toast (toast.tsx), where the backend allows internal detail: it
 * stands in the icon's place, and a press puts the toast's words and the error's diagnostics on the
 * clipboard. That the app's own toast has it, by what GET /api/projects/ui/ui-setup answers, is
 * tests/infrastructure/toast/toast-diagnostics.spec.ts's.
 */

import { expect, test } from 'vitest';
import { ToastComponent, ToastStack } from '@/components/primitives/toast';
import { serializeErrorDiagnostics } from '@/lib/utils/error-diagnostics';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';

test('an exception toast copies its diagnostics', async () => {
  // The button says for a moment only that it has copied.
  stopClock();
  const diagnostics = serializeErrorDiagnostics(new Error('the tent is torn'));
  const screen = await mount(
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
