/**
 * The line of an item Pilot is working on, off a phone (F13.7): a dashed circle in its kind's place,
 * what Pilot does on it going to the work that does it, its pulse, and its actions under the mouse
 * as a done line's (F13.8). A document a work item's session registered is that line from its
 * registration, under its file's name, through the pass that pre-rules it, and then its card, the
 * ended pass's mark in its head (F59.1); a claimed document is it while the work doing its last open
 * action runs, and one whose writer Pilot asks while it waits for the reply. A folded item's line
 * has no fold, which shows again once the item is the person's (F12.3). On a phone the line is
 * item.browser.test.tsx's; that each comes and goes live is tests/work/registered.spec.ts's,
 * clarification.spec.ts's and claimed.spec.ts's there.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { PilotsWork, TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOf } from 'pilot-ui/testing/boxes';
import { inline } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { CUT_OVER, cutOver, DAY, DOING, ROTATING, UNDONE } from '@/testing/pilots-work';
import { item, prose, timeline, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** The item on its timeline, by the parts of its line and of its card. */
async function onTimeline(which: TimelineItem) {
  const { screen, root, title, kind, redraw } = await boxOfItem(which);
  const [line, card] = [(name: string) => root.getByTestId(`timeline.line.${name}`), (name: string) => root.getByTestId(`timeline.item.${name}`)];
  return {
    root,
    redraw,
    address: screen.getByTestId('address'),
    line: root.getByTestId('timeline.line'),
    lineKind: line('kind'),
    lineTitle: line('title'),
    lineTime: line('time'),
    open: line('open'),
    link: line('link'),
    discuss: line('discuss'),
    pilots: line('pilots'),
    pulse: line('pilots.pulse'),
    job: root.getByTestId('timeline.job'),
    title,
    kind,
    card: card('card'),
    didNotLoad: card('did-not-load'),
    readTime: card('read-time'),
    reviewed: card('reviewed'),
    writing: root.getByTestId('timeline.writing'),
  };
}

/** The mouse off the line, on the page's empty foot. */
const away = () => userEvent.pointer({ coords: { x: 2, y: 718 } });

describe('A registered document', () => {
  const SURVEYING = { id: '00000000-0000-4000-8000-0000000000b4', title: 'Surveying the camp' };
  const PASS = { id: '00000000-0000-4000-8000-0000000000b5', title: 'Pre-ruling the survey' };
  const job = (state: 'running' | 'idle'): TimelineItem['job'] => ({ ...PASS, work: work({ state, pilots_own: true, environment: null }) });
  const awaiting: PilotsWork = { doing: 'awaiting_run', work: SURVEYING, pulse: false, asked_in: null };
  const registered = item({ kind: 'review', title: null, file_name: 'survey.md', body: null, awaiting_read: true, pilots_work: awaiting });
  /** Read at its run's end, the pass after it running. */
  const read: TimelineItem = {
    ...registered,
    title: 'The survey',
    body: [prose('Nine of ten want the lake.')],
    word_count: 6,
    read_minutes: 1,
    awaiting_read: false,
    pilots_work: { doing: 'pre_ruling', work: PASS, pulse: true, asked_in: null },
    job: job('running'),
  };

  test('is Pilot’s line until its run’s end reads it: its file’s name opening nothing, “Awaiting the run” going to the work item, no pulse and no Open, its link icon and Discuss under the mouse, touching', async () => {
    const at = await onTimeline(registered);

    await expect.element(at.root).toHaveAttribute('data-state', 'pilots');
    await expect.element(at.lineKind.css('svg')).toHaveClass('lucide-circle-dashed');
    await expect.element(at.lineTitle).toHaveTextContent('survey.md');
    await expect.element(at.lineTitle).not.toHaveAttribute('href');
    await expect.element(at.pilots).toHaveTextContent('Awaiting the run');
    await expect.element(at.pilots).toHaveAttribute('title', `Go to the work item: ${SURVEYING.title}`);
    for (const none of [at.pulse, at.open, at.card, at.writing]) expect(none.query()).toBeNull();

    await expect.element(at.link).not.toBeVisible();
    await expect.element(at.discuss).not.toBeVisible();
    await at.line.hover();
    await expect.element(at.link).toBeVisible();
    // The link icon immediately left of Discuss, touching it (F187.1).
    expect(boxOf(at.link).right).toBeCloseTo(boxOf(at.discuss).left, 0);
    await expect.element(at.lineTime).toBeVisible();
    await at.pilots.click();
    await expect.element(at.address).toHaveTextContent(`${AT_PROJECT}/items/${SURVEYING.id}`);
  });

  test('once read is Pilot’s line under its text’s title, which opens the document, Open under the mouse, “Pre-ruling” pulsing and opening the pass’s session log, with no job’s button beside it', async () => {
    const at = await onTimeline(read);

    await expect.element(at.root).toHaveAttribute('data-state', 'pilots');
    await expect.element(at.lineTitle).toHaveTextContent('The survey');
    await expect.element(at.lineTitle).toHaveAttribute('href', `${AT_PROJECT}/documents/${read.id}`);
    await expect.element(at.pilots).toHaveTextContent('Pre-ruling');
    await expect.element(at.pilots).toHaveAttribute('href', `${AT_PROJECT}/sessions/${PASS.id}`);
    await expect.element(at.pulse).toBeVisible();
    // Open, as Discuss, takes no room until the mouse is on the line.
    await expect.element(at.open).not.toBeVisible();
    await at.line.hover();
    await expect.element(at.open).toBeVisible();
    expect(at.job.query()).toBeNull();
  });

  test('once its pass ended is its card, its kind’s icon back and the pass’s mark in its head', async () => {
    const at = await onTimeline(read);
    await expect.element(at.line).toBeVisible();

    await at.redraw({ ...read, pilots_work: null, job: job('idle') });
    await away();
    await expect.element(at.root).toHaveAttribute('data-state', 'open');
    await expect.element(at.title).toHaveTextContent('The survey');
    await expect.element(at.kind.css('svg')).toHaveClass('lucide-book-open');
    for (const none of [at.line, at.writing, at.didNotLoad]) expect(none.query()).toBeNull();
    await expect.element(at.card).not.toHaveAttribute('data-read');
    await expect.element(at.readTime).toHaveTextContent('1 min read');
    await expect.element(at.reviewed).toBeVisible();
    await expect.element(at.job).toHaveAttribute('data-form', 'ended');
    await expect.element(at.job).toHaveAttribute('href', `${AT_PROJECT}/sessions/${PASS.id}`);
    await expect.element(at.job).toBeVisible();
  });
});

test('A claimed document is Pilot’s line once its other block is answered, “Doing it” pulsing and going to the work item that does it, Open under the mouse', async () => {
  const at = await onTimeline(inline({ ...CUT_OVER, body: cutOver({ day: { ...DAY, answer: 'Friday', by: ADA } }), pilots_work: DOING }));

  await expect.element(at.root).toHaveAttribute('data-state', 'pilots');
  await expect.element(at.pilots).toHaveTextContent('Doing it');
  await expect.element(at.pilots).toHaveAttribute('title', `Go to the work item: ${ROTATING.title}`);
  await expect.element(at.pulse).toBeVisible();
  await at.line.hover();
  await expect.element(at.open).toBeVisible();
});

test('A document whose writer Pilot asks is Pilot’s line, “Asking the writer” going nowhere under its pulse', async () => {
  const at = await onTimeline(inline({ pilots_work: { doing: 'asking_writer', work: null, pulse: true, asked_in: null } }));

  await expect.element(at.root).toHaveAttribute('data-state', 'pilots');
  await expect.element(at.pilots).toHaveTextContent('Asking the writer');
  await expect.element(at.pilots).not.toHaveAttribute('href');
  await expect.element(at.pulse).toBeVisible();
});

test('A folded document is Pilot’s line while Pilot works on it, with no fold, and folded again once the work doing it is stopped and it is the person’s', async () => {
  const unfold = vi.fn<TimelineWrites['unfold']>(() => Promise.resolve());
  const cut = (over: Partial<TimelineItem>) => ({ data: timeline([inline({ ...CUT_OVER, folded: true, ...over })]) });
  const day = { ...DAY, answer: 'Friday', by: ADA };
  const { item: box, redraw } = await feedOf({ ...cut({ body: cutOver() }), writes: writes({ unfold }) });
  const root = box(CUT_OVER.id);
  const fold = root.getByTestId('timeline.item.fold');
  await expect.element(root).toHaveAttribute('data-folded', 'true');

  await redraw(cut({ body: cutOver({ day }), pilots_work: DOING }));
  await expect.element(root).toHaveAttribute('data-state', 'pilots');
  await expect.element(root).toHaveAttribute('data-folded', 'false');
  await expect.element(root).not.toHaveAttribute('role');
  await expect.element(root.getByTestId('timeline.line.pilots')).toHaveTextContent('Doing it');
  expect(fold.query()).toBeNull();

  const back = { body: cutOver({ token: UNDONE, day }) };
  await redraw(cut(back));
  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(root).toHaveAttribute('data-folded', 'true');
  await expect.element(fold).toHaveAttribute('inert', '');
  await root.click();
  expect(unfold.mock.calls).toEqual([[CUT_OVER.id]]);
  await redraw(cut({ ...back, folded: false }));
  await expect.element(root).toHaveAttribute('data-folded', 'false');
  await expect.element(root.getByTestId('timeline.block.undone')).toHaveTextContent('Pilot’s work left it undone');
});
