/**
 * Stop and Resume on an open work item (F67, F26.8): Stop, while its session runs, starts or is held,
 * or idle with its nudge owed, a red icon in the head after Session log's, asks first in the app's one
 * question under it (F67.1; src/components/shared/ask.browser.test.tsx), its act's words telling a
 * running item alone that its turn ends where it is; Resume, in the row under the line, Close beside
 * it, on a stopped item, a failed start and a turn ended in error, both disabled while the project is
 * archived. The keyboard focus on the button this browser's act takes away goes to the other, unless
 * it was moved meanwhile; one swapped by another browser's act moves none; a refused act has it back
 * on the button pressed (W7). That the server stops, resumes and refuses, and the page follows, is
 * tests/work/stop-resume.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Work = NonNullable<TimelineItem['work']>;

const ID = '00000000-0000-4000-8000-0000000000b1';
/** The words of Stop's act, its tooltip, on an item that runs, and on one that runs no turn. */
const WORDS = 'Stop the session: its turn ends where it is; Resume sends it on';
const WORDS_NO_TURN = 'Stop the session: Resume sends it on';

const RUNNING = work();
const STOPPED = work({ state: 'stopped', stopped_at: '2026-10-20T09:20:00Z', stopped_by: ADA });

const surveying = (session: Work) => item({ id: ID, kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: session });

/** The work item's parts under `screen`. */
function partsIn(screen: Pick<Locator, 'getByTestId'>) {
  const part = (name: string) => screen.getByTestId(`timeline.work.${name}`);
  return {
    line: part('line'),
    cue: screen.getByTestId('chat.cue'),
    environment: part('environment'),
    sessionLog: part('session-log'),
    row: part('row'),
    stop: part('stop'),
    resume: part('resume'),
    close: part('close'),
    ask: { root: part('stop-ask'), yes: part('stop-ask.yes'), cancel: part('stop-ask.cancel') },
  };
}

/** A work item on its timeline, `given` its writes, redrawn as its session next stands. */
async function opened(session: Work, given: Partial<TimelineWrites> = {}) {
  const { screen, root, redraw } = await boxOfItem(surveying(session), { writes: writes(given) });
  return { ...partsIn(screen), root, now: (next: Work) => redraw(surveying(next)) };
}

/** Presses the button from the keyboard. */
async function enter(button: Locator) {
  (button.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
}

/** The test ids of the head's last five parts, in order, the pair's two buttons each a part. */
const headEnd = (root: Locator) =>
  [...root.getByTestId('timeline.item.head').element().querySelectorAll(':scope > *, :scope > .pair > *')]
    .flatMap((part) => (part.matches('.pair') ? [] : [part.getAttribute('data-testid')]))
    .slice(-5);

/** The classes of the item body's parts, in order. */
const bodyParts = (root: Locator) => [...root.element().querySelectorAll('.item-body > *')].map((part) => part.className);

const onNothing = () => document.activeElement === document.body;

describe('Stop', () => {
  test('is a red icon in the head after Session log’s, the item no row; asks first in the one question under it, its act Stop in the danger’s colour, Cancel taking the focus; Esc, Cancel and Stop pressed again dismiss the question, the focus back on Stop, and nothing stops', async () => {
    // Given no write: one that stopped the session would fail the test.
    const { root, sessionLog, row, stop, resume, ask } = await opened(RUNNING);
    expect(headEnd(root)).toEqual(['timeline.work.live', 'timeline.item.link', 'timeline.item.discuss', 'timeline.work.session-log', 'timeline.work.stop']);
    for (const [icon, name] of [
      [stop, 'Stop'],
      [sessionLog, 'Session log'],
    ] as const) {
      await expect.element(icon).toHaveTextContent('');
      await expect.element(icon).toHaveAttribute('title', name);
      await expect.element(icon).toHaveAccessibleName(name);
    }
    expect(getComputedStyle(stop.css('svg').element()).color).toBe(cssColour('hsl(var(--destructive-text))'));
    expect(resume.query()).toBeNull();
    expect(row.query()).toBeNull();

    await stop.click();
    await expect.element(ask.root).toHaveTextContent('StopCancel');
    await expect.element(ask.yes).toHaveTextContent('Stop');
    await expect.element(ask.yes).toHaveAttribute('title', WORDS);
    await expect.element(ask.yes).toHaveClass('btn-danger');
    await expect.element(ask.yes.css('svg')).toHaveClass('lucide-square');
    await expect.element(ask.cancel).toHaveTextContent('Cancel');
    await expect.element(ask.cancel).toHaveFocus();
    await expect.element(stop).toHaveAttribute('aria-expanded', 'true');
    // The question stands over the page, nothing of it in the tile.
    expect(bodyParts(root)).toEqual(['item-head', 'item-title', 'work-line']);
    await expect.element(sessionLog).toBeVisible();
    await expect.element(stop).toBeVisible();

    const dismissed = async () => {
      await expect.element(ask.root).not.toBeInTheDocument();
      await expect.element(stop).toHaveFocus();
      await expect.element(stop).toHaveAttribute('aria-expanded', 'false');
      expect(row.query()).toBeNull();
    };
    await userEvent.keyboard('{Escape}');
    await dismissed();

    await stop.click();
    await ask.cancel.click();
    await dismissed();

    // Stop pressed again, by the mouse, which the layer over the page takes, or by its key.
    await stop.click();
    await stop.click({ force: true });
    await dismissed();
    await enter(stop);
    await expect.element(ask.cancel).toHaveFocus();
    await enter(stop);
    await dismissed();
  });

  test.each<{ what: string; session: Work; words: string; cue: string }>([
    { what: 'one that runs', session: RUNNING, words: WORDS, cue: 'Waiting for Pilot' },
    { what: 'a start under way', session: work({ state: 'starting', started_at: null }), words: WORDS_NO_TURN, cue: 'Starting' },
    {
      what: 'a held start',
      session: work({ state: 'held', environment: null, started_at: null, held_reason: 'paused' }),
      words: WORDS_NO_TURN,
      cue: 'Paused',
    },
    {
      what: 'a run halted at its turn’s end',
      session: work({ state: 'idle', nudge_owed: true, held_reason: 'week_halt' }),
      words: WORDS_NO_TURN,
      cue: 'Halted at the week’s limit',
    },
  ])('ends $what, its words by whether a turn runs, the item “Stopped · <time>” with Resume and Close; resumed, it is as it was', async ({ session, words, cue: standing }) => {
    const [stopping, resuming] = [vi.fn(() => Promise.resolve(STOPPED)), vi.fn(() => Promise.resolve(session))];
    const { line, cue, row, stop, resume, ask, now } = await opened(session, { stop: stopping, resume: resuming });
    await expect.element(cue).toHaveTextContent(standing);
    expect(row.query()).toBeNull();

    await stop.click();
    await expect.element(ask.yes).toHaveAttribute('title', words);
    await ask.yes.click();
    expect(stopping.mock.calls).toEqual([[ID]]);
    await now(STOPPED);
    await expect.element(line).toHaveAttribute('data-state', 'stopped');
    await expect.element(line).toHaveTextContent('Stopped · 11:20');
    await expect.element(row).toHaveTextContent('ResumeClose');
    expect(ask.root.query()).toBeNull();
    expect(stop.query()).toBeNull();

    await resume.click();
    expect(resuming.mock.calls).toEqual([[ID]]);
    await now(session);
    await expect.element(line).toHaveAttribute('data-state', session.state);
    await expect.element(cue).toHaveTextContent(standing);
    await expect.element(stop).toBeVisible();
    expect(row.query()).toBeNull();
  });
});

describe('The keyboard focus', () => {
  test('stays where the person moved it while this browser’s Stop was on its way, and goes from Resume to Stop where nothing moved it', async () => {
    const [stopping, resuming] = [held(), held()];
    const menu = (await mount(<button type="button">Menu</button>)).getByRole('button', { name: 'Menu' });
    const { stop, resume, ask, now } = await opened(RUNNING, {
      stop: () => stopping.promise.then(() => STOPPED),
      resume: () => resuming.promise.then(() => RUNNING),
    });

    await stop.click();
    await ask.yes.click();
    await expect.element(ask.yes).toBeDisabled();
    (menu.element() as HTMLElement).focus();
    await now(STOPPED);
    stopping.resolve();
    await expect.element(resume).toBeEnabled();
    await expect.element(menu).toHaveFocus();

    await enter(resume);
    await expect.element(resume).toBeDisabled();
    await now(RUNNING);
    resuming.resolve();
    await expect.element(stop).toHaveFocus();
  });

  test('goes back to the button a refused act was pressed on, the question’s Stop and Resume, each offered again', async () => {
    const [first, second, resuming] = [held(), held(), held()];
    const stopping = vi.fn<TimelineWrites['stop']>(() => second.promise.then(() => STOPPED));
    stopping.mockImplementationOnce(() => first.promise.then(() => STOPPED));
    const { line, stop, resume, ask, now } = await opened(RUNNING, { stop: stopping, resume: () => resuming.promise.then(() => RUNNING) });

    await stop.click();
    await enter(ask.yes);
    await expect.element(ask.yes).toBeDisabled();
    first.reject(new Error('Refused'));
    await expect.element(ask.yes).toBeEnabled();
    await expect.element(ask.yes).toHaveFocus();
    await expect.element(line).toHaveAttribute('data-state', 'running');

    await userEvent.keyboard('{Enter}');
    expect(stopping).toHaveBeenCalledTimes(2);
    await now(STOPPED);
    second.resolve();
    await expect.element(resume).toHaveFocus();
    await expect.element(resume).toBeEnabled();
    await userEvent.keyboard('{Enter}');
    await expect.element(resume).toBeDisabled();
    resuming.reject(new Error('Refused'));
    await expect.element(resume).toBeEnabled();
    await expect.element(resume).toHaveFocus();
    await expect.element(line).toHaveAttribute('data-state', 'stopped');
  });

  test('moves nowhere when a Stop or a Resume made elsewhere swaps the two', async () => {
    const { stop, resume, now } = await opened(RUNNING);

    (stop.element() as HTMLElement).focus();
    await now(STOPPED);
    await expect.element(resume).toBeVisible();
    expect(onNothing()).toBe(true);

    (resume.element() as HTMLElement).focus();
    await now(RUNNING);
    await expect.element(stop).toBeVisible();
    expect(onNothing()).toBe(true);
  });
});

describe('Resume', () => {
  test.each<{ what: string; session: Work }>([
    { what: 'a failed start, which has no environment', session: work({ state: 'failed', environment: null, started_at: null, error: 'The node is at its cap.' }) },
    { what: 'a turn ended in error', session: work({ state: 'failed', error: 'The model is overloaded.' }) },
  ])('shows on $what, with no Stop, and starts it again', async ({ session }) => {
    const resuming = vi.fn(() => Promise.resolve(work({ state: 'starting' })));
    const { line, cue, environment, row, stop, resume, now } = await opened(session, { resume: resuming });
    await expect.element(line).toHaveTextContent(`Failed · ${session.error!}`);
    expect(environment.query() === null).toBe(session.environment === null);
    expect(stop.query()).toBeNull();
    await expect.element(row).toHaveTextContent('ResumeClose');

    await resume.click();
    expect(resuming.mock.calls).toEqual([[ID]]);
    await now(work({ state: 'starting' }));
    await expect.element(cue).toBeVisible();
    expect(resume.query()).toBeNull();
  });

  test('and Close beside it stand disabled while the project is archived, until Bring back', async () => {
    const on = (archived: boolean) => <OnTimeline archived={archived}>{drawn(surveying(STOPPED))}</OnTimeline>;
    const screen = await mount(on(true));
    const { line, resume, close } = partsIn(screen);
    await expect.element(line).toHaveAttribute('data-state', 'stopped');
    await expect.element(resume).toHaveTextContent('Resume');
    await expect.element(close).toHaveTextContent('Close');
    for (const act of [resume, close]) await expect.element(act).toBeDisabled();

    await screen.rerender(on(false));
    for (const act of [resume, close]) await expect.element(act).toBeEnabled();
  });
});
