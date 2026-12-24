/**
 * An item as the timeline draws it where nothing of it writes: a done line, its actions under the
 * mouse (F13.8), what its title and a tap open (F13.3, F13.9) and Pilot's job on it (F13.7, F59.1);
 * the line of an item Pilot is working on, on a phone; and a flash, an arrival's or a jump's
 * (F185.7), under either motion (D175). An open ask, a notice's Read and an Undo write, and are the
 * timeline's specs'.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, page, userEvent, type Locator } from 'vitest/browser';
import { Item } from '@/components/timeline/item';
import type { BodyPart, PilotsWork, TimelineItem } from '@/hooks/use-timeline';
import { boxOf, textsOf } from '@/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, ADA, OnTimeline } from '@/testing/on-timeline';
import { attachment, block, done, item, work } from '@/testing/timeline';

const JOB = '00000000-0000-4000-8000-0000000000b1';
const NEXT = 'Deciding what is next';

/** A decision answered Tunnel, its document behind its line. */
const TENT = item({
  body: [{ type: 'block', block: block({ answer: 'Tunnel', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
  done: done({ by: ADA }),
});
/** A work item whose turn ended, its session log behind its line. */
const surveyed = (over: Partial<NonNullable<TimelineItem['work']>> = {}) =>
  item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ state: 'idle', ...over }), done: done({ cause: 'turn_ended' }) });

const job = (state: 'running' | 'idle'): TimelineItem['job'] => ({ id: JOB, title: NEXT, work: work({ state, pilots_own: true, environment: null }) });

const drawn = (which: TimelineItem, over: { fresh?: boolean; flash?: boolean; onFlashed?: () => void } = {}) => (
  <Item item={which} fresh={over.fresh ?? false} flash={over.flash ?? false} onFlashed={over.onFlashed ?? (() => undefined)} />
);

/** The item on the timeline, by the parts of its line. */
async function lineOf(which: TimelineItem, discuss?: (link: string) => void) {
  const screen = await mount(<OnTimeline discuss={discuss}>{drawn(which)}</OnTimeline>);
  const line = screen.getByTestId('timeline.line');
  return {
    redraw: (next: TimelineItem) => screen.rerender(<OnTimeline discuss={discuss}>{drawn(next)}</OnTimeline>),
    root: screen.getByTestId('timeline.item'),
    line,
    icon: screen.getByTestId('timeline.line.kind'),
    title: screen.getByTestId('timeline.line.title'),
    time: screen.getByTestId('timeline.line.time'),
    said: screen.getByTestId('timeline.line.said'),
    open: screen.getByTestId('timeline.line.open'),
    undo: screen.getByTestId('timeline.line.undo'),
    link: screen.getByTestId('timeline.line.link'),
    discuss: screen.getByTestId('timeline.line.discuss'),
    debrief: screen.getByTestId('timeline.line.debrief'),
    attachment: screen.getByTestId('timeline.line.attachment'),
    job: screen.getByTestId('timeline.job'),
    pulse: screen.getByTestId('timeline.job.pulse'),
    pilots: screen.getByTestId('timeline.line.pilots'),
    menu: screen.getByTestId('timeline.line.menu'),
    address: screen.getByTestId('address'),
  };
}

const heightOf = (locator: Locator) => boxOf(locator).height;

/** The mouse off every line. */
async function away(line: Locator) {
  await userEvent.unhover(line);
  await expect.poll(() => line.element().matches(':hover')).toBe(false);
}

describe('A done work item', () => {
  test('is a quieter line: the time its turn ended, its attachments’ indicator, its title and Open the session log, and no Undo', async () => {
    const survey = attachment('The survey');
    const at = await lineOf({ ...surveyed(), attachments: [survey] });

    await expect.element(at.root).toHaveAttribute('data-state', 'done');
    await expect.element(at.root).toHaveClass('quiet');
    await expect.element(at.title).toHaveTextContent('Surveying the stylesheets');
    await expect.element(at.time).toHaveTextContent('11:20');
    await expect.element(at.attachment).toHaveAttribute('data-attachment-id', survey.id);
    await expect.element(at.undo).not.toBeInTheDocument();
    await expect.element(at.debrief).not.toBeInTheDocument();
    const log = `${AT_PROJECT}/sessions/${surveyed().id}`;
    await expect.element(at.open).toHaveAttribute('href', log);

    await at.line.hover();
    await at.open.click();
    await expect.element(at.address).toHaveTextContent(log);
  });

  test('opens its session log from its title', async () => {
    const at = await lineOf(surveyed());
    const log = `${AT_PROJECT}/sessions/${surveyed().id}`;

    await expect.element(at.title).toHaveAttribute('href', log);
    await at.title.click();
    await expect.element(at.address).toHaveTextContent(log);
  });
});

describe('A done line’s actions', () => {
  test('add no height to a work item’s quiet line', async () => {
    const at = await lineOf(surveyed());

    await expect.element(at.root).toHaveClass('quiet');
    await expect.element(at.open).not.toBeVisible();
    const rest = heightOf(at.line);
    await at.line.hover();
    for (const action of [at.open, at.link, at.discuss]) await expect.element(action).toBeVisible();
    expect(heightOf(at.line)).toBe(rest);
  });

  test('leave a done work item’s Debrief shown always, right of them and before the time, where it never moves as they show and touches them while they do; the focus reaches it after them', async () => {
    const at = await lineOf(surveyed({ debriefed: true }));

    for (const action of [at.open, at.discuss]) await expect.element(action).not.toBeVisible();
    await expect.element(at.debrief).toBeVisible();
    const [line, debrief] = [heightOf(at.line), boxOf(at.debrief)];
    expect(debrief.right).toBeLessThanOrEqual(boxOf(at.time).left);

    await at.line.hover();
    for (const action of [at.open, at.link, at.discuss]) await expect.element(action).toBeVisible();
    expect(boxOf(at.debrief)).toEqual(debrief);
    expect(boxOf(at.discuss).right).toBeCloseTo(debrief.left, 0);
    expect(heightOf(at.line)).toBe(line);

    await away(at.line);
    await expect.element(at.discuss).not.toBeVisible();
    expect(boxOf(at.debrief)).toEqual(debrief);

    (at.title.element() as HTMLElement).focus();
    for (const next of [at.open, at.link, at.discuss, at.debrief]) {
      await userEvent.tab();
      await expect.element(next).toHaveFocus();
    }
    expect(boxOf(at.debrief)).toEqual(debrief);
  });

  test('are Open and Discuss under the mouse off a phone, and a click on the line off its title opens nothing', async () => {
    const at = await lineOf(TENT);

    await at.line.hover();
    await expect.element(at.open).toBeVisible();
    await expect.element(at.discuss).toBeVisible();
    await expect.element(at.said).toHaveTextContent('Tunnel');
    await at.said.click();
    await at.icon.click();
    await expect.element(at.address).toHaveTextContent('/');
  });
});

describe('Pilot’s job', () => {
  test('stands on a work item’s quiet line after its run’s turn, adding no height to it, running or ended', async () => {
    const at = await lineOf({ ...surveyed(), job: job('running') });

    await expect.element(at.root).toHaveClass('quiet');
    await expect.element(at.job).toHaveAttribute('data-form', 'running');
    await expect.element(at.job).toHaveTextContent(NEXT);
    await expect.element(at.job).toBeVisible();
    const running = heightOf(at.line);

    await at.redraw({ ...surveyed(), job: job('idle') });
    await expect.element(at.job).toHaveAttribute('data-form', 'ended');
    await expect.element(at.job).not.toBeVisible();
    expect(heightOf(at.line)).toBe(running);
    await at.line.hover();
    await expect.element(at.job).toBeVisible();
    expect(heightOf(at.line)).toBe(running);
  });

  test('running, takes a row of its own under the line’s title on a phone, its dot near the title’s left edge; ended, leaves the line', async () => {
    await page.viewport(390, 844);
    const at = await lineOf({ ...TENT, job: job('running') });

    await expect.element(at.job).toHaveAttribute('data-form', 'running');
    expect(boxOf(at.job).top).toBeGreaterThanOrEqual(boxOf(at.title).bottom - 1);
    const dot = boxOf(at.pulse).left - boxOf(at.title).left;
    expect(dot).toBeGreaterThanOrEqual(0);
    expect(dot).toBeLessThanOrEqual(8);

    await at.redraw({ ...TENT, job: job('idle') });
    await expect.element(at.job).not.toBeInTheDocument();
  });

  test('is offered beside Discuss in the menu of a wait’s done line on a phone, opening its session log', async () => {
    await page.viewport(390, 844);
    const wait = item({
      kind: 'card_wait',
      form: 'wait',
      title: 'The card is done',
      wait: { cards: ['PL-1'], states: ['Done'], due_at: null, firings: [], note: 'The card read Done', request: { label: 'Check now', open: false, refusal: 'the wait is closed' } },
      done: done({ cause: 'marked' }),
      job: { ...job('idle')!, title: 'Checking the card' },
    });
    const at = await lineOf(wait);

    await at.title.click();
    expect(textsOf(at.menu.getByRole('menuitem'))).toEqual(['Checking the card', 'Copy link', 'Discuss']);
    await at.menu.getByRole('menuitem', { name: 'Checking the card' }).click();
    await expect.element(at.address).toHaveTextContent(`${AT_PROJECT}/sessions/${JOB}`);
    await expect.element(at.menu).not.toBeInTheDocument();
  });
});

describe('A done line’s title on a phone', () => {
  test.each([
    { behind: 'its document', which: TENT, name: 'Which tent?', address: `${AT_PROJECT}/documents/${TENT.id}` },
    { behind: 'a work item’s session log', which: surveyed(), name: 'Surveying the stylesheets', address: `${AT_PROJECT}/sessions/${surveyed().id}` },
  ])('is the way in from the keyboard and a screen reader, a link named by the title that opens $behind', async ({ which, name, address }) => {
    await page.viewport(390, 844);
    const at = await lineOf(which);

    await expect.element(at.line.getByRole('link', { name })).toHaveAttribute('href', address);
    (at.title.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(at.address).toHaveTextContent(address);
  });
});

describe('An item Pilot is working on', () => {
  const awaiting: PilotsWork = { doing: 'awaiting_run', work: { id: JOB, title: 'Surveying the camp' }, pulse: true, asked_in: null };
  const reading: PilotsWork = { ...awaiting, doing: 'pre_ruling' };
  const registered = item({ kind: 'review', title: null, file_name: 'survey.md', body: null, awaiting_read: true, pilots_work: awaiting });
  const text: BodyPart[] = [{ type: 'prose', markdown: 'Nine of ten want the lake.', section: null }];

  test('is Pilot’s line as a done line is on a phone: no Open or Discuss on it, a tap on it before its read opening the menu of its Discuss, and once read its document', async () => {
    await page.viewport(390, 844);
    const discuss = vi.fn();
    const at = await lineOf(registered, discuss);

    await expect.element(at.root).toHaveAttribute('data-state', 'pilots');
    await expect.element(at.title).toHaveTextContent('survey.md');
    for (const absent of [at.open, at.link, at.discuss]) await expect.element(absent).not.toBeInTheDocument();
    await at.icon.click();
    expect(textsOf(at.menu.getByRole('menuitem'))).toEqual(['Copy link', 'Discuss']);
    await expect.element(at.address).toHaveTextContent('/');
    await at.icon.click();
    await expect.element(at.menu).not.toBeInTheDocument();
    await at.icon.click();
    await at.menu.getByRole('menuitem', { name: 'Discuss' }).click();
    expect(discuss.mock.calls).toEqual([[registered.link]]);
    await expect.element(at.menu).not.toBeInTheDocument();

    await at.redraw({ ...registered, title: 'The survey', body: text, awaiting_read: false, pilots_work: reading });
    await expect.element(at.title).toHaveTextContent('The survey');
    for (const absent of [at.open, at.discuss]) await expect.element(absent).not.toBeInTheDocument();
    await at.icon.click();
    await expect.element(at.address).toHaveTextContent(`${AT_PROJECT}/documents/${registered.id}`);
    await expect.element(at.menu).not.toBeInTheDocument();
  });

  test('has what Pilot does on a row of its own under the title on a phone', async () => {
    await page.viewport(390, 844);
    const at = await lineOf(registered);

    await expect.element(at.pilots).toHaveTextContent('Awaiting the run');
    expect(boxOf(at.pilots).top).toBeGreaterThanOrEqual(boxOf(at.title).bottom - 1);
    expect(boxOf(at.pilots).left).toBeLessThan(boxOf(at.title).left + 10);
  });
});

describe('A flash', () => {
  // Pilot's setup while it runs, the one open item with nothing in it that writes.
  const SETUP = item({ kind: 'work', form: 'work', title: 'Setting up the project', work: work({ pilots_own: true, setup: true, environment: null }) });

  /** The item's ring at each of the `times` of its flash, in milliseconds, the flash then ended. */
  async function ringOf(flash: 'fresh' | 'jump', times: number[]) {
    const flashed = vi.fn();
    const screen = await mount(<OnTimeline>{drawn(SETUP, { [flash === 'jump' ? 'flash' : 'fresh']: true, onFlashed: flashed })}</OnTimeline>);
    const box = screen.getByTestId('timeline.item').element();
    const animation = box.getAnimations().find((each) => (each as CSSAnimation).animationName === flash)!;
    animation.pause();
    const rings = times.map((time) => {
      animation.currentTime = time;
      return getComputedStyle(box).boxShadow;
    });
    const { duration } = animation.effect!.getComputedTiming();
    expect(flashed).not.toHaveBeenCalled();
    // Its end tells the timeline, which clears it.
    animation.finish();
    await expect.poll(() => flashed.mock.calls.length).toBe(1);
    await screen.unmount();
    return { rings, duration };
  }

  test('of an arrival holds its ring for its time under reduced motion, with no fade, and else fades', async () => {
    const still = await ringOf('fresh', [0, 800, 1500]);
    expect(still.duration).toBe(1600);
    expect(still.rings[0]).toMatch(/ 4px$/);
    expect(still.rings).toEqual([still.rings[0], still.rings[0], still.rings[0]]);

    await commands.emulateMedia({ reducedMotion: 'no-preference' });
    // Faded towards the item's own shadow, a list padded to the ring's length.
    const [from, halfway] = (await ringOf('fresh', [0, 800])).rings;
    expect(from).toContain(still.rings[0]);
    expect(halfway).not.toContain(still.rings[0]);
  });

  test('of a jump holds its 2px ring for its time under reduced motion', async () => {
    const { rings, duration } = await ringOf('jump', [0, 400, 1000, 1900]);
    expect(duration).toBe(2000);
    expect(rings[0]).toMatch(/ 0px 0px 0px 2px$/);
    expect(new Set(rings)).toHaveLength(1);
  });

  test.each([
    { theme: 'light', alpha: '0.35' },
    { theme: 'dark', alpha: '0.9' },
  ] as const)('of a jump holds its 2px ring half a second, then fades over 1.5 s, starting a light blue at $alpha on the $theme theme', async ({ theme, alpha }) => {
    await commands.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' });
    await expect.poll(() => document.documentElement.dataset.theme).toBe(theme);

    const { rings: [start, holding, fading], duration } = await ringOf('jump', [0, 400, 1000]);
    expect(duration).toBe(2000);
    expect(start).toMatch(new RegExp(`^rgba\\(\\d+, \\d+, \\d+, ${alpha}\\) 0px 0px 0px 2px$`));
    expect(holding).toBe(start);
    expect(fading).not.toBe(start);
    expect(fading).toMatch(/ 0px 0px 0px 2px$/);
  });
});
