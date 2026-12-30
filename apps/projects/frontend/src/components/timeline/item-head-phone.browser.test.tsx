/**
 * An open item's head on a phone (F98.3, F187.2), each kind's drawn in its item: the link icon and
 * Discuss stay at the end of its first line however the rest wraps, the icons it shows always, a
 * wait's request and a work item's Session log and Stop, beside them, touching, and "for <user>" takes
 * a line of its own under the rest, led by its icon. Where its dots stand and Urgent's triangle are
 * item-head.browser.test.tsx's.
 */

import { beforeEach, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { inline } from '@/testing/document';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { BEN, OnTimeline } from '@/testing/on-timeline';
import { because, block, confirmation, item, option, prose, work } from '@/testing/timeline';

beforeEach(async () => {
  await page.viewport(390, 844);
});

/** The items open on one timeline, each head by its parts, in the items' order. */
async function headsOf(items: TimelineItem[]) {
  const screen = await mount(
    <OnTimeline>
      {items.map((each) => (
        <div key={each.id}>{drawn(each)}</div>
      ))}
    </OnTimeline>,
  );
  await expect.element(screen.getByTestId('timeline.item')).toHaveLength(items.length);
  return items.map(({ id }) => {
    const root = screen.css(`[data-item-id="${id}"]`);
    const part = (name: string) => root.getByTestId(`timeline.item.${name}`);
    return { root, head: part('head'), kind: part('kind'), forUser: part('for'), urgent: part('urgent'), why: part('why'), link: part('link'), discuss: part('discuss') };
  });
}

type Head = Awaited<ReturnType<typeof headsOf>>[number];

/** The link icon and Discuss stand side by side at the end of the head's first line, the line the kind's on. */
function pairOnFirstLine(at: Head) {
  const [head, kind, link, discuss] = [at.head, at.kind, at.link, at.discuss].map(boxOf) as [DOMRect, DOMRect, DOMRect, DOMRect];
  expect(discuss.top).toBeCloseTo(head.top, 0);
  expect(link.top).toBeCloseTo(discuss.top, 0);
  expect(link.right).toBeCloseTo(discuss.left, 0);
  expect(discuss.right).toBeCloseTo(head.right, 0);
  expect(Math.abs(discuss.top + discuss.height / 2 - (kind.top + kind.height / 2))).toBeLessThan(2);
}

/** Each button of the row ends where the next one starts, level with it. */
function touching(...row: Locator[]) {
  const boxes = row.map(boxOf);
  for (const [index, box] of boxes.slice(1).entries()) {
    expect(boxes[index]!.right).toBeCloseTo(box.left, 0);
    expect(boxes[index]!.top).toBeCloseTo(box.top, 0);
  }
}

const ask = (over: Parameters<typeof block>[0]) => ({ type: 'block' as const, block: block(over) });

test('puts “for <user>” on a line of its own under the rest, led by its icon, and keeps the pair at the end of its first line however the rest wraps, on every kind, a wait’s request touching it', async () => {
  const [plug, pack] = [ask({ id: 'A1', kind: 'action' }), ask({ id: 'A2', kind: 'action' })];
  const his: Partial<TimelineItem>[] = [
    { kind: 'decision', body: [ask({ options: [option('Dome'), option('Tunnel')] })] },
    // A reason long enough that the head wraps before it.
    { kind: 'confirmation', body: [{ type: 'block', block: confirmation({ proposal: 'Grant the deploy key', because: because('standing-grant', true) }) }] },
    { kind: 'question', body: [ask({ id: 'Q1', kind: 'question' })] },
    { kind: 'action', body: [prose('Plug it in.'), plug] },
    { kind: 'notice', body: [prose('Blue and green.')] },
    { kind: 'review', body: [prose('Read it through.')], word_count: 3, read_minutes: 1 },
    inline({ body: [prose('The camp, in two asks.'), plug, pack] }),
    // Long enough to leave a card.
    { kind: 'document', body: [prose('Where we go.'), plug, pack], summary: 'Where we go.', word_count: 170, read_minutes: 1 },
  ];
  const placed = his.map((over, index) => item({ ...over, id: `placed-${index}`, urgent: true, for_user: BEN }));
  const wait = item({
    id: 'wait',
    kind: 'card_wait',
    form: 'wait',
    title: 'The night shift takes the cards',
    wait: { cards: ['PL-1'], states: ['Done'], due_at: null, firings: [], note: null, request: { label: 'Check now', open: true, refusal: null } },
  });
  const heads = await headsOf([...placed, wait]);
  const waits = heads.pop()!;

  for (const at of heads) {
    await expect.element(at.root).toHaveAttribute('data-state', 'open');
    await expect.element(at.forUser).toHaveTextContent('for Ben Example');
    await expect.element(at.forUser.css('svg')).toBeVisible();
    await expect.element(at.urgent).toBeVisible();
    expect(boxOf(at.forUser).top).toBeGreaterThanOrEqual(boxOf(at.kind).bottom);
    expect(boxOf(at.forUser).left).toBeCloseTo(boxOf(at.head).left, 0);
    pairOnFirstLine(at);
  }
  const confirm = heads[1]!;
  expect(boxOf(confirm.why).top).toBeGreaterThanOrEqual(boxOf(confirm.kind).bottom);

  expect(waits.forUser.query()).toBeNull();
  pairOnFirstLine(waits);
  touching(waits.root.getByTestId('timeline.wait.request'), waits.link);
});

test('of a work item keeps the link icon and Discuss at the end of its first line, Session log and Stop beside them, touching', async () => {
  stopClock('2026-10-20T09:00:30Z');
  const [survey] = await headsOf([item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work() })]);
  const button = (name: string) => survey!.root.getByTestId(`timeline.work.${name}`);

  await expect.element(button('running')).toBeVisible();
  pairOnFirstLine(survey!);
  touching(button('session-log'), button('stop'), survey!.link);
});
