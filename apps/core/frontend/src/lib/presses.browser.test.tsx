/** This page's own presses among those of the apps' pages (presses.ts; F148), a button's as any that writes on it. */

import { usePress } from 'pilot-ui';
import { held } from 'pilot-ui/testing/held';
import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { joinPresses, startPresses } from '@/lib/presses';

test('a press here does nothing while one is under way in an app, and an app hears of one here', async () => {
  startPresses();
  const harbour = joinPresses();
  const waiting = held();
  const write = vi.fn(() => waiting.promise);
  function Resume() {
    const press = usePress();
    return (
      <button type="button" disabled={press.held !== null} onClick={() => press.run(write)}>
        Resume
      </button>
    );
  }
  const button = (await render(<Resume />)).getByRole('button');

  harbour.tell(true);
  await button.click();
  expect(write).not.toHaveBeenCalled();
  harbour.tell(false);
  await button.click();
  expect(write).toHaveBeenCalledOnce();
  expect(harbour.elsewhere.read()).toBe(true);
  waiting.resolve();
  await expect.element(button).toBeEnabled();
  expect(harbour.elsewhere.read()).toBe(false);
});
