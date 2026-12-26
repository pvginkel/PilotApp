/**
 * The switch's question while auto pilot turns on (F4.2): its answer on its way, its two answers are
 * disabled and Esc sends nothing more; before that, Esc is its No. What the dialog says and what each
 * answer turns is autopilot-switch.browser.test.tsx's, what Yes answers on the record
 * tests/projects/autopilot.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { AutopilotDialog } from '@/components/projects/autopilot-dialog';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

test('The question holds while auto pilot turns on: its answers disabled, and Esc sends nothing more', async () => {
  const answer = vi.fn();
  const drawn = (answering: boolean | null) => (
    <>
      <ShellKeys />
      <AutopilotDialog question={{ count: 1, answering, onAnswer: answer }} />
    </>
  );
  const screen = await mount(drawn(null));
  const [dialog, yes, no] = ['', '.yes', '.no'].map((part) => page.getByTestId(`project.autopilot-dialog${part}`));
  await yes!.click();
  expect(answer.mock.calls).toEqual([[true]]);

  await screen.rerender(drawn(true));
  await expect.element(yes!).toBeDisabled();
  await expect.element(no!).toBeDisabled();
  await userEvent.keyboard('{Escape}');
  await expect.element(dialog!).toBeVisible();
  expect(answer.mock.calls).toEqual([[true]]);

  await screen.rerender(drawn(null));
  await userEvent.keyboard('{Escape}');
  await expect.poll(() => answer.mock.calls).toEqual([[true], [false]]);
});
