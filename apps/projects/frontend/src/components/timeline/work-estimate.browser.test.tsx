/**
 * The badge of the time a running work item still takes, in the item's head (F156.8): in its row after
 * the running time, 4 px past the head's gap, before Session log, alone; on a line of its own under the
 * row where the row would cut it, the row as it was. On a phone "Work" gives way first, its icon and its
 * name to a screen reader staying, where that alone keeps the badge in the row. That it follows the
 * window's width, and that the run's steps move it, is tests/work/estimate.spec.ts's, and the badge
 * itself src/components/shared/eta-badge.browser.test.tsx's.
 */

import type { ComponentProps } from 'react';
import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { estimate, item, work } from '@/testing/timeline';

type Work = NonNullable<TimelineItem['work']>;

const STARTED = '2026-10-20T09:00:00Z';
/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;

/** The timeline's folds, which make the kind its button. */
const FOLDS: ComponentProps<typeof OnTimeline>['folds'] = { fold: () => undefined, unfold: () => undefined, archived: false, pressedOn: () => false, busy: () => false };

/** A work item just begun, on a timeline `width` pixels wide. */
const on = (session: Work, width: number | string) => (
  <div className="flex h-window flex-col" style={{ width }}>
    <OnTimeline folds={FOLDS}>{drawn(item({ kind: 'work', form: 'work', title: 'Running slice 049', work: session }))}</OnTimeline>
  </div>
);

async function running(session: Work, width: number | string = '100%') {
  stopClock(Date.parse(STARTED));
  const screen = await mount(on(session, width));
  const part = (name: string) => screen.getByTestId(`timeline.work.${name}`);
  return {
    redraw: (next: Work) => screen.rerender(on(next, width)),
    head: screen.getByTestId('timeline.item.head'),
    kind: screen.getByTestId('timeline.item.kind'),
    link: screen.getByTestId('timeline.item.link'),
    discuss: screen.getByTestId('timeline.item.discuss'),
    dot: part('live').css('.pulse'),
    time: part('running'),
    eta: part('eta'),
    log: part('session-log'),
    stop: part('stop'),
  };
}

const height = (locator: Locator) => boxOf(locator).height;

test('stands in the head’s row after the running time and before Session log, alone in its place; none, and nothing in its place, without an estimate', async () => {
  const { redraw, head, kind, time, eta, log } = await running(work({ estimate: estimate() }));
  await expect.element(eta).toHaveTextContent('20 min');
  expect(height(head)).toBe(height(kind));
  expect(boxOf(eta).left).toBeGreaterThanOrEqual(boxOf(time).right);
  expect(boxOf(log).left).toBeGreaterThanOrEqual(boxOf(eta).right);
  expect(eta.element().closest('.work-eta')!.childElementCount).toBe(1);

  await redraw(work());
  await expect.element(time).toBeVisible();
  expect(eta.query()).toBeNull();
  expect(head.css('.work-eta').query()).toBeNull();
});

test('stands in the row 4 px past the head’s gap, the running time 4 px from its dot', async () => {
  const { head, kind, dot, time, eta } = await running(work({ estimate: estimate({ minutes: 10 }) }), 700);
  await expect.element(eta).toHaveTextContent('10 min');
  expect(height(head)).toBe(height(kind));
  expect(boxOf(eta).top).toBeLessThan(boxOf(kind).bottom);
  expect(boxOf(time).left - boxOf(dot).right).toBeCloseTo(4, 0);
  expect(boxOf(eta).left - boxOf(time).right).toBeCloseTo(8 + 4, 0);
});

test('stands on a line of its own under the head where its row would cut it, the link icon, Discuss, Session log and Stop staying in the row, at its end', async () => {
  const { head, kind, link, discuss, eta, log, stop } = await running(work({ estimate: estimate({ minutes: 10 }) }), 470);
  await expect.element(eta).toHaveTextContent('10 min');
  await head.hover();
  await expect.poll(() => height(head)).toBe(2 * height(kind));
  const [whole, first] = [boxOf(head), boxOf(kind)];
  expect(boxOf(eta).top).toBeGreaterThanOrEqual(first.bottom);
  expect(boxOf(eta).left).toBeCloseTo(whole.left, 0);
  for (const button of [link, discuss, log, stop]) expect(boxOf(button).top).toBeLessThan(first.bottom);
  expect(boxOf(stop).right).toBeCloseTo(whole.right, 0);
});

for (const [width, what, expected] of [
  [540, 'stands in the head’s row beside “Work”', { row: true, work: true }],
  [412, 'stands in the row, “Work” giving way to it', { row: true, work: false }],
  [375, 'takes a line of its own from the head’s left, “Work” back', { row: false, work: true }],
  [320, 'takes a line of its own, “Work” giving way to the row’s buttons', { row: false, work: false }],
] as const) {
  test(`on a phone ${width}px wide it ${what}, the kind’s icon and its name to a screen reader staying`, async () => {
    await page.viewport(width, 844);
    const { head, kind, dot, time, eta } = await running(work({ estimate: estimate() }));
    await expect.element(eta).toHaveTextContent('20 min');
    expect({ row: boxOf(eta).top < boxOf(kind).bottom, work: boxOf(kind.css('.kind-label')).width > PHONE_ZOOM }).toEqual(expected);
    await expect.element(kind.css('svg')).toBeVisible();
    await expect.element(kind).toHaveAccessibleName('Work');
    expect(Math.abs(boxOf(time).left - boxOf(dot).right - 4 * PHONE_ZOOM)).toBeLessThanOrEqual(0.5);
    if (expected.row) {
      // The head's gap, 4px on a phone this narrow, and the badge's own 4px.
      expect(Math.abs(boxOf(eta).left - boxOf(time).right - 8 * PHONE_ZOOM)).toBeLessThanOrEqual(0.5);
    } else {
      expect(boxOf(eta).top).toBeGreaterThanOrEqual(boxOf(kind).bottom - 1);
      expect(Math.abs(boxOf(eta).left - boxOf(head).left)).toBeLessThanOrEqual(0.5);
    }
  });
}
