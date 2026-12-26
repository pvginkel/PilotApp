/** The card's head's Items toggle (card-head.tsx; F165.1): pressed while the drawer is open, and what a press on it does. */

import { expect, test, vi } from 'vitest';
import { CardHeadFrame } from '@/components/dashboard/card-head';
import { readState } from '@/lib/dashboard/state';
import { Dash } from '@/testing/dash';
import { answered, answerOf, row, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const ROWS = answerOf([answered('cost.sum', 'Cost')], [row('r1', 'Recipes', [1.11])]);

test('The Items toggle is pressed while the drawer is open', async () => {
  const onItems = vi.fn();
  const head = (state: string) => (
    <Dash
      head={
        <CardHeadFrame state={readState(state)} rows={ROWS} words={WORDS} tools={null} options={null} addMeasure={null} byPanel={() => null} colorPanel={() => null} onItems={onItems} onState={() => undefined} />
      }
    >
      {null}
    </Dash>
  );
  const screen = await mount(head('t=all&by=project&m=cost.sum&col=none'));
  const items = screen.getByRole('button', { name: 'Items' });
  await expect.element(items).toHaveAttribute('aria-pressed', 'false');
  await items.click();
  expect(onItems).toHaveBeenCalledTimes(1);

  await screen.rerender(head('t=all&by=project&m=cost.sum&col=none&d=items'));

  await expect.element(items).toHaveAttribute('aria-pressed', 'true');
});
