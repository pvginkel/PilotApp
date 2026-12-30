/**
 * A button that starts Pilot's work (F59.3; ui-conventions, "Buttons that write or start work"):
 * under the mouse its icon gives way to Pilot's mark without the avatar's circle, Lucide's play at
 * its foot, and comes back off it; that a phone, with no hover, shows none is
 * src/components/shared/busy-icon.touch.test.tsx's. Which buttons is the item's own
 * `close_starts_work`: of a one-ask item its Send, a question's carrying Lucide's send, and none of
 * its options; a document's Send answers and its dialog's Confirm; a review's Reviewed; never a
 * notice's Read, an answer inside a document before its Send answers, nor an item a worker's run
 * added. A stopped work item's Resume always, its Close never, nor Stop. Pressed, the spinner takes
 * the icon's place, the mark's with it.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';
import { blockIn, boxOfItem } from '@/testing/item-box';
import { own } from '@/testing/own';
import { block, item, option, prose, work } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const MARK = '.job-glyph';
const TENT = block({ options: [option('Dome', { text: 'up in five minutes' }), option('Tunnel')] });
const LAKE = block({ id: 'Q1', kind: 'question' });

/** The mouse off `button`. */
async function away(button: Locator) {
  await userEvent.unhover(button);
  await expect.poll(() => button.element().matches(':hover')).toBe(false);
}

/** Under the mouse `button` shows the job's mark in its icon's place, `icon`; off it, its icon. */
async function expectMarked(button: Locator, icon: string) {
  await away(button);
  await expect.element(button.css(icon)).toBeVisible();
  await expect.element(button.css(MARK)).not.toBeVisible();
  await button.hover();
  await expect.element(button.css(MARK)).toBeVisible();
  await expect.element(button.css(icon)).not.toBeVisible();
  await away(button);
  await expect.element(button.css(icon)).toBeVisible();
  await expect.element(button.css(MARK)).not.toBeVisible();
}

/** `button` carries no mark: under the mouse it keeps what it shows. */
async function expectUnmarked(button: Locator) {
  await button.hover();
  expect(button.css(MARK).query()).toBeNull();
}

describe('A button that starts Pilot’s work has the mark of Pilot’s job under the mouse:', () => {
  /** An item of Pilot's own, whose close starts Pilot's work as the server reads it. */
  const pilots = (name: string, over: Partial<TimelineItem>) => item({ id: own(name), close_starts_work: true, ...over });

  test('a decision’s Send, and none of its options', async () => {
    const { block: tent } = await boxOfItem(pilots('decision', { body: [{ type: 'block', block: TENT }] }));
    await tent.option('Tunnel').click();
    await expectMarked(tent.send, '.lucide-send');
    await expect.element(tent.options).toHaveLength(2);
    for (const row of tent.options.all()) await expectUnmarked(row);
  });

  test('a question’s Send, over Lucide’s send; pressed, the spinner in the mark’s place', async () => {
    stopClock();
    const write = held();
    const answer = vi.fn<TimelineWrites['answer']>(() => write.promise.then(() => kept()));
    const asked = pilots('question', { kind: 'question', body: [{ type: 'block', block: LAKE }] });
    const { block: lake } = await boxOfItem(asked, { writes: writes({ answer }) });
    await lake.field.fill('The north shore');
    await expectMarked(lake.send, '.lucide-send');

    await lake.send.hover();
    await lake.send.click();
    expect(answer).toHaveBeenCalledOnce();
    await advance(333);
    await expect.element(lake.send.css('.lucide-loader-circle')).toBeVisible();
    expect(lake.send.css(MARK).query()).toBeNull();
    expect(lake.send.css('.lucide-send').query()).toBeNull();
  });

  test('a review’s Reviewed', async () => {
    const survey = pilots('review', { kind: 'review', title: 'The survey', body: [prose('The lake and the forest compared.')], word_count: 6, read_minutes: 1 });
    const { root } = await boxOfItem(survey);
    await expectMarked(root.getByTestId('timeline.item.reviewed'), '.lucide-check');
  });

  test('a document’s Send answers and its dialog’s Confirm, never the dialog’s Cancel', async () => {
    const asks = [TENT, block({ id: 'D2', options: [option('Gas'), option('Wood')] })].map((each) => ({
      type: 'block' as const,
      // Each recommended: Send answers takes them as they stand, through its dialog.
      block: { ...each, options: each.options.map((one, index) => ({ ...one, recommended: index === 0 })) },
    }));
    const { screen, root } = await boxOfItem(pilots('document', { kind: 'document', title: 'The trip', body: asks, word_count: 8 }));
    const send = root.getByTestId('timeline.item.send');
    await expectMarked(send, '.lucide-check');
    await send.click();
    await expectMarked(screen.getByTestId('timeline.send-dialog.confirm'), '.lucide-check');
    const cancel = screen.getByTestId('timeline.send-dialog.cancel');
    await expectUnmarked(cancel);
    await cancel.click();
    await expect.element(cancel).not.toBeInTheDocument();
  });

  test('a stopped work item’s Resume, never its Close; once resumed, not its Stop', async () => {
    const resume = vi.fn<TimelineWrites['resume']>(() => Promise.resolve(work()));
    const survey = (state: 'stopped' | 'running') =>
      item({ id: own('work'), kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ state, stopped_at: state === 'stopped' ? '2026-10-20T09:20:00Z' : null }) });
    const { root, redraw } = await boxOfItem(survey('stopped'), { writes: writes({ resume }) });
    const button = (name: string) => root.getByTestId(`timeline.work.${name}`);
    await expectMarked(button('resume'), '.lucide-play');
    await expectUnmarked(button('close'));

    await button('resume').click();
    expect(resume).toHaveBeenCalledOnce();
    await redraw(survey('running'));
    await expect.element(button('stop')).toBeVisible();
    await expectUnmarked(button('stop'));
  });
});

describe('A button that starts none keeps its icon under the mouse:', () => {
  test('a notice’s Read, whose close starts nothing', async () => {
    const { read } = await boxOfItem(item({ id: own('notice'), kind: 'notice', title: 'News', body: [prose('The site opens in May.')] }));
    await expectUnmarked(read);
    await expect.element(read.css('.lucide-check')).toBeVisible();
  });

  test('an answer inside a document of Pilot’s own, its question’s Send and its action’s Done, the document’s close being its Send answers', async () => {
    const body: TimelineItem['body'] = [
      { type: 'block', block: LAKE },
      { type: 'block', block: block({ id: 'A1', kind: 'action' }) },
    ];
    const kit = item({ id: own('inside'), kind: 'document', title: 'The kit', body, word_count: 8, close_starts_work: true });
    const { root } = await boxOfItem(kit);
    const [where, stove] = ['Q1', 'A1'].map((id) => blockIn(root.css(`[data-testid="timeline.block"][data-block-id="${id}"]`)));

    await where.field.fill('The north shore');
    await expect.element(where.send).toBeEnabled();
    await expectUnmarked(where.send);
    await expect.element(where.send.css('.lucide-send')).toBeVisible();
    await expect.element(stove.done).toBeEnabled();
    await expectUnmarked(stove.done);
    await expect.element(stove.done.css('.lucide-check')).toBeVisible();
  });

  test('the Send of an item a worker’s run added', async () => {
    const { block: tent } = await boxOfItem(item({ id: own('worker’s'), body: [{ type: 'block', block: TENT }], close_starts_work: false }));
    await tent.option('Tunnel').click();
    await expectUnmarked(tent.send);
    await expect.element(tent.send.css('.lucide-send')).toBeVisible();
  });
});
