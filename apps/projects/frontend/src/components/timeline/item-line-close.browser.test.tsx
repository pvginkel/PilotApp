/**
 * Close on the done line of a worker's run waiting on its documents (DB decisions 345, 651): among the
 * line's actions, an icon, which asks first in the app's one question under it, shown while it asks, its
 * act Close for good, its words its own, that answering its documents no longer carries the run on.
 * Closed, the line stands anew under the cancelled mark, the focus on its title and no Close on it; the
 * Close goes too, its question with it, once Pilot closed the run, his reason under the title, and once
 * no document of it is open. On a phone it stays on the line, as Undo does, and a tap on its question or
 * on the line under it opens nothing. That it comes to the page and goes with the run's documents is
 * tests/work/pause.spec.ts's, and that the server closes the run
 * backend/tests/api/sessions/test_sessions_stop.py's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { surveyed } from '@/testing/item-line';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { done, PILOT, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** The words of Close for good on a done line. */
const WORDS = 'Close it for good: what it put to you stays open, and answering it no longer carries this run on';
const REASON = 'Replaced by the survey that takes the print sheets in';

/** A run whose turn ended while a document it registered is open. */
const WAITING = surveyed({ waiting_on_documents: true });
/** The run closed for good, by whom and with what reason. */
const closed = (by = ADA, note: string | null = null) => ({ ...surveyed({ note }), done: done({ at: '2026-10-20T09:40:00Z', cause: 'cancelled', by }) });

async function lineOf(which: TimelineItem, close = writes().close) {
  const { screen, root, redraw } = await boxOfItem(which, { writes: writes({ close }) }, { at: AT_PROJECT });
  const part = (name: string) => root.getByTestId(`timeline.line.${name}`);
  const ask = (name = '') => screen.getByTestId(`timeline.work.close-ask${name}`);
  return {
    root,
    redraw,
    line: root.getByTestId('timeline.line'),
    kind: part('kind'),
    title: part('title'),
    open: part('open'),
    undo: part('undo'),
    close: part('close'),
    discuss: part('discuss'),
    note: part('close-note'),
    ask: { root: ask(), yes: ask('.yes'), cancel: ask('.cancel') },
    address: screen.getByTestId('address'),
  };
}

test('asks first in the one question under it, shown while it asks, Cancel taking the focus; Esc and Cancel dismiss the question, the focus back on Close, and nothing closes', async () => {
  // Given no write: one that closed the run would fail the test.
  const { root, line, close, ask } = await lineOf(WAITING);
  await expect.element(root).toHaveAttribute('data-state', 'done');
  await line.hover();
  await expect.element(close).toHaveAccessibleName('Close');
  await expect.element(close).toHaveAttribute('title', 'Close');
  await expect.element(close.css('svg')).toHaveClass('lucide-x');

  await close.click();
  await expect.element(ask.yes).toHaveTextContent('Close for good');
  await expect.element(ask.yes).toHaveAttribute('title', WORDS);
  await expect.element(ask.yes).toHaveClass('btn-danger');
  await expect.element(ask.cancel).toHaveTextContent('Cancel');
  await expect.element(ask.cancel).toHaveFocus();
  // Close stays shown while it asks, the mouse and the focus off the line, whole where the quiet
  // line's buttons are faded; the question stands under it.
  expect(line.element().matches(':hover, :focus-within')).toBe(false);
  await expect.element(close).toBeVisible();
  expect(getComputedStyle(close.element()).opacity).toBe('1');
  expect(boxOf(ask.root).top).toBeGreaterThanOrEqual(boxOf(close).bottom);

  await userEvent.keyboard('{Escape}');
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();

  await close.click();
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();
});

test('confirmed, closes the run for good: its line under the grey cancelled mark, the focus on its title, no Close, no Undo and no reason', async () => {
  const write = held();
  const onClose = vi.fn(() => write.promise.then(() => work({ state: 'idle' })));
  const { root, redraw, line, kind, title, undo, close, discuss, note, ask } = await lineOf(WAITING, onClose);
  await line.hover();
  await close.click();
  await ask.yes.click();
  expect(onClose.mock.calls).toEqual([[WAITING.id]]);
  // The timeline has read the run closed by the time the act lands.
  await redraw(closed());
  write.resolve();

  await expect.element(kind).toHaveAttribute('title', 'Cancelled');
  await expect.element(kind).toHaveAttribute('class', 'kind-icon cancelled');
  await expect.element(kind.css('g[mask] > svg')).toHaveClass('lucide-terminal');
  expect(getComputedStyle(kind.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));
  await expect.element(root).toHaveClass('quiet');
  await expect.element(title).toHaveFocus();
  // The focus in the line shows its actions, Close no more among them.
  await expect.element(discuss).toBeVisible();
  for (const gone of [ask.root, close, undo, note]) expect(gone.query()).toBeNull();
});

test('goes with its question once Pilot closed the run with a reason: the line under the cancelled mark, Pilot’s reason under its title', async () => {
  const { redraw, line, kind, close, note, ask } = await lineOf(WAITING);
  await line.hover();
  await close.click();
  await expect.element(ask.root).toBeVisible();

  await redraw(closed(PILOT, REASON));
  await expect.element(kind).toHaveAttribute('class', 'kind-icon cancelled');
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(close.query()).toBeNull();
  await expect.element(note).toHaveTextContent(REASON);
});

test('goes once no document of the run is open, its line as its turn ended it', async () => {
  const { redraw, line, kind, close } = await lineOf(WAITING);
  await line.hover();
  await expect.element(close).toBeVisible();

  await redraw(surveyed());
  expect(close.query()).toBeNull();
  await expect.element(kind).toHaveAttribute('class', 'kind-icon');
});

test('stays on the line on a phone, as Undo does, Open and Discuss gone; a tap on its question, or on the line under it, opens nothing', async () => {
  await page.viewport(390, 844);
  const { title, open, close, discuss, ask, address } = await lineOf(WAITING);
  await expect.element(close).toBeVisible();
  expect(open.query()).toBeNull();
  expect(discuss.query()).toBeNull();

  await close.click();
  await ask.root.click({ position: { x: 3, y: 3 } });
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();
  await expect.element(address).toHaveTextContent(AT_PROJECT);

  // The line's title under the layer drops the question alone.
  await close.click();
  await title.click({ force: true });
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();
  await expect.element(address).toHaveTextContent(AT_PROJECT);
});
