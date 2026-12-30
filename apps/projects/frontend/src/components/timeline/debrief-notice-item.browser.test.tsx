/**
 * The debrief's notice as its item on the timeline (F26.13): its box on a phone; and read, its line,
 * its title and the time it was read with nothing behind it, its actions off a phone and on one
 * (F13.8, F13.9), and the box again once its Undo has reopened it. The box as it is drawn off a phone
 * is debrief-notice.browser.test.tsx's; that Read and Undo reach the server, and the views its links
 * push, are tests/timeline/debrief-notice.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { boxOfItem } from '@/testing/item-box';
import { done, item } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Carried = NonNullable<TimelineItem['debriefs']>[number];

const PLANNING: Carried = {
  id: '00000000-0000-4000-8000-0000000000d1',
  title: 'Planning slice 058 · The search page',
  debrief: 'A clear slice to plan.\n\nThe **review** asked one question.',
  ended_at: '2026-10-20T08:10:00Z',
  stage_time: 31,
  notable: null,
};
const RUN: Carried = {
  id: '00000000-0000-4000-8000-0000000000d2',
  title: 'Running slice 058 · The search page',
  debrief: 'It went well, if slowly.',
  ended_at: '2026-10-20T08:55:00Z',
  stage_time: 1380,
  notable: 'The phone’s layout cost a round **again**, as it did in slice 057.\n\n- The review sent the page back once.\n- The plan left the layout open.',
};
const OPEN = item({ kind: 'debrief_notice', form: 'debrief_notice', title: 'Debrief · Slice 058 · The search page', debriefs: [PLANNING, RUN] });
const READ: TimelineItem = { ...OPEN, done: done({ cause: 'marked', undo: true }) };

/** The notice open on its timeline, by the parts of its box and of its line, `press` what it writes. */
async function opened() {
  const press = { read: vi.fn(() => Promise.resolve()), undo: vi.fn(() => Promise.resolve()) };
  const { screen, root, title, kind, read, redraw } = await boxOfItem(OPEN, { writes: writes(press) });
  const line = (name: string) => root.getByTestId(`timeline.line.${name}`);
  const carried = root.css(`[data-testid="timeline.debrief"][data-item-id="${RUN.id}"]`);
  return {
    press,
    redraw,
    root,
    kind,
    title,
    read,
    stages: root.getByTestId('timeline.debrief.stage'),
    details: root.getByTestId('timeline.debrief.details'),
    debriefs: root.getByTestId('timeline.debrief'),
    notable: root.getByTestId('timeline.debrief.notable'),
    carried: { root: carried, title: carried.getByTestId('timeline.debrief.title'), text: carried.getByTestId('timeline.debrief.text') },
    line: {
      root: root.getByTestId('timeline.line'),
      kind: line('kind'),
      title: line('title'),
      time: line('time'),
      open: line('open'),
      undo: line('undo'),
      discuss: line('discuss'),
      menu: line('menu'),
    },
    address: screen.getByTestId('address'),
  };
}

const sizeOf = (locator: Locator) => parseFloat(getComputedStyle(locator.element()).fontSize);

describe('The debrief’s notice', () => {
  test('on a phone is the same box within the screen’s width: the times, Pilot’s lines and Details; under it no line left of a work item’s part, its title line between the body’s text and the box’s title', async () => {
    await page.viewport(390, 844);
    const at = await opened();

    await expect.element(at.kind).toHaveTextContent('Notice');
    await expect.element(at.title).toHaveTextContent(OPEN.title!);
    await expect.element(at.stages).toHaveLength(2);
    await expect.element(at.stages.last().getByTestId('timeline.debrief.stage.title')).toHaveTextContent(RUN.title);
    const time = at.stages.last().getByTestId('timeline.debrief.stage.time');
    await expect.element(time).toHaveTextContent('23m');
    await expect.element(at.notable.css('li')).toHaveLength(2);
    await expect.element(at.details).toHaveTextContent('Details');
    await expect.element(at.debriefs).not.toBeInTheDocument();
    await at.details.click();
    await expect.element(at.details).toHaveTextContent('Less');
    await expect.element(at.debriefs).toHaveLength(2);
    await expect.element(at.read).toBeVisible();

    // A stage's time stands whole beside its title.
    const box = boxOf(at.root);
    expect(box.right).toBeLessThanOrEqual(390);
    expect(boxOf(time).right).toBeLessThanOrEqual(box.right);
    const { borderLeftWidth, paddingLeft } = getComputedStyle(at.carried.root.element());
    expect({ borderLeftWidth, paddingLeft }).toEqual({ borderLeftWidth: '0px', paddingLeft: '0px' });
    expect(sizeOf(at.carried.title)).toBeGreaterThan(sizeOf(at.carried.text.css('p').first()));
    expect(sizeOf(at.carried.title)).toBeLessThan(sizeOf(at.title));
  });

  test('read, is its line, its title and the time it was read with nothing behind it, Undo and Discuss under the mouse; reopened, it is its box, its Details closed', async () => {
    const at = await opened();
    await at.details.click();
    await expect.element(at.debriefs).toHaveLength(2);

    await at.read.click();
    expect(at.press.read.mock.calls).toEqual([[OPEN.id]]);
    await at.redraw(READ);
    await expect.element(at.root).toHaveAttribute('data-state', 'done');
    await expect.element(at.line.title).toHaveTextContent(OPEN.title!);
    await expect.element(at.line.title).not.toHaveAttribute('href');
    await expect.element(at.line.kind.css('svg.lucide-notebook-pen')).toBeVisible();
    await expect.element(at.line.time).toHaveAttribute('datetime', READ.done!.at);
    await expect.element(at.stages).not.toBeInTheDocument();
    await expect.element(at.debriefs).not.toBeInTheDocument();
    await at.line.root.hover();
    await expect.element(at.line.open).not.toBeInTheDocument();
    await expect.element(at.line.undo).toBeVisible();
    await expect.element(at.line.discuss).toBeVisible();
    // A click on its title opens nothing.
    await at.line.title.click();
    await expect.element(at.address).toHaveTextContent('/');
    await expect.element(at.line.menu).not.toBeInTheDocument();

    await at.line.undo.click();
    expect(at.press.undo.mock.calls).toEqual([[OPEN.id]]);
    await at.redraw(OPEN);
    await expect.element(at.root).toHaveAttribute('data-state', 'open');
    await expect.element(at.stages).toHaveLength(2);
    await expect.element(at.details).toHaveAttribute('aria-expanded', 'false');
    await expect.element(at.debriefs).not.toBeInTheDocument();
    await expect.element(at.read).toBeEnabled();
  });

  test('read, on a phone keeps Undo alone among its line’s actions, and a tap on it opens the menu of its Discuss, nothing being behind it', async () => {
    await page.viewport(390, 844);
    const at = await opened();
    await at.redraw(READ);

    await expect.element(at.line.undo).toBeVisible();
    await expect.element(at.line.open).not.toBeInTheDocument();
    await expect.element(at.line.discuss).not.toBeInTheDocument();
    await at.line.title.click();
    expect(textsOf(at.line.menu.getByRole('menuitem'))).toEqual(['Copy link', 'Discuss']);
    await expect.element(at.address).toHaveTextContent('/');
    await at.line.title.click();
    await expect.element(at.line.menu).not.toBeInTheDocument();

    await at.line.undo.click();
    expect(at.press.undo.mock.calls).toEqual([[OPEN.id]]);
    await at.redraw(OPEN);
    await expect.element(at.root).toHaveAttribute('data-state', 'open');
    await expect.element(at.read).toBeVisible();
  });
});
