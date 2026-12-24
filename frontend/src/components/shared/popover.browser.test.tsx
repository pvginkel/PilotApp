/**
 * How a popover closes (F3, F2.7): on a press outside it, on Esc and on its button, a press inside it
 * leaving it open. What else a closing press does, nothing, is tests/projects/project-head/project-head.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Popover } from '@/components/shared/popover';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

test('A popover closes on a press outside it, on Esc and on its button', async () => {
  const screen = await mount(
    <div className="feed-head">
      <ShellKeys />
      <h1>Camping</h1>
      <Popover
        label="The plan"
        className="plan-pop"
        testId="plan"
        trigger={({ open, toggle }) => (
          <button type="button" className="btn" aria-expanded={open} onClick={toggle}>
            Step a
          </button>
        )}
      >
        <h3>The steps</h3>
      </Popover>
    </div>,
  );
  const button = screen.getByRole('button', { name: 'Step a' });
  const pop = screen.getByRole('dialog', { name: 'The plan' });
  const open = async () => {
    await button.click();
    await expect.element(pop).toBeVisible();
    await expect.element(button).toHaveAttribute('aria-expanded', 'true');
  };
  const closed = async () => {
    await expect.element(pop).not.toBeInTheDocument();
    await expect.element(button).toHaveAttribute('aria-expanded', 'false');
  };
  await closed();

  await open();
  await screen.getByText('The steps').click();
  await expect.element(pop).toBeVisible();
  await screen.getByText('Camping').click();
  await closed();

  await open();
  await userEvent.keyboard('{Escape}');
  await closed();

  await open();
  await button.click();
  await closed();
});
