/** A block of a project's own document, read only (D1): what its panel shows of an answer, and that nothing in it can be pressed. */

import { expect, test } from 'vitest';
import { DocumentBlock } from '@/components/timeline/block';
import { mount } from '@/testing/mount';
import { ADA } from '@/testing/on-timeline';
import { block } from '@/testing/timeline';

test('A confirmation answered in a project’s own document reads closed under its proposal, the answer and who gave it, with no chevron to open it', async () => {
  const answered = block({
    id: 'C1',
    confirmation: true,
    proposal: 'Book the night train',
    because: { code: 'auto-pilot-off', name: 'Auto pilot off', description: 'Auto pilot is off.', asks_under_autopilot: false },
    answer: 'Yes',
    by: ADA,
    at: '2026-10-20T09:00:00Z',
  });
  const screen = await mount(<DocumentBlock document="project.md" block={answered} />);
  const panel = screen.getByTestId('timeline.block');
  await expect.element(panel).toHaveAttribute('data-closed', 'true');
  await expect.element(screen.getByTestId('timeline.block.kind')).toHaveTextContent('Confirm');
  await expect.element(screen.getByTestId('timeline.confirm.proposal')).toHaveTextContent('Book the night train');
  await expect.element(screen.getByTestId('timeline.block.said').css('.said')).toHaveTextContent('Yes');
  await expect.element(screen.getByTestId('timeline.block.who').css('.avatar')).toHaveAttribute('title', ADA.name);
  await expect.element(screen.getByTestId('timeline.block.time')).toHaveTextContent('11:00');
  expect(screen.getByTestId('timeline.block.toggle').query()).toBeNull();
  expect(screen.getByTestId('timeline.confirm.yes').query()).toBeNull();
  expect(screen.css('button:enabled, a[href]').query()).toBeNull();
});
