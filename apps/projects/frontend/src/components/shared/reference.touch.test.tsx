/** A link of Pilot's own on a phone (F98.8): no popover, and a tap goes straight to the thing. Off a phone it is reference.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { Reference } from '@/components/shared/reference';
import { pathOf } from '@/lib/permalinks';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { readOf, TENT } from '@/testing/things';
import { tap } from 'pilot-ui/testing/touch';

test('A link of Pilot’s own on a phone has no popover, and a tap goes straight to the thing', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <OnTimeline>
      <article className="item open">
        <div className="prose">
          <p>
            Read <Reference href={TENT.link} words={TENT.link} read={readOf(TENT)} brokenAt={() => true} />.
          </p>
        </div>
      </article>
    </OnTimeline>,
  );
  const drawn = screen.getByTestId('reference');
  const pop = screen.getByTestId('reference.popover');
  await expect.element(drawn).toHaveAttribute('data-named', 'true');

  await drawn.hover();
  await expect.poll(() => drawn.element().matches(':hover')).toBe(true);
  expect(pop.query()).toBeNull();
  (drawn.element() as HTMLElement).focus();
  await expect.element(drawn).toHaveFocus();
  expect(pop.query()).toBeNull();

  const { left, top, height } = boxOf(drawn.css('.ref-lead'));
  await tap({ x: left + 4, y: top + height / 2 });
  await expect.element(screen.getByTestId('address')).toHaveTextContent(pathOf(TENT.link));
  expect(pop.query()).toBeNull();
});
