/**
 * Close beside Resume on a stopped or a failed work item (F67; DB decisions 78, 345): it asks first in
 * the app's one question under it, as Stop does (F67.1; src/components/shared/ask.browser.test.tsx), its
 * act Close for good, in the danger's colour, its words its tooltip; Esc and Cancel dismiss the question,
 * the focus back on Close. Closed, the item is its quiet line, under the cancelled mark in the time's
 * grey, with no Undo and no Resume (F13.1), the focus on its title. The Close on the done line of a run
 * waiting on its documents is item-line-close.browser.test.tsx's; that it stands disabled while the
 * project is archived work-stop.browser.test.tsx's; and that the server closes the item, and the page
 * follows, tests/work/close.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { done, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Work = NonNullable<TimelineItem['work']>;

const ID = '00000000-0000-4000-8000-0000000000b1';
const TITLE = 'Surveying the stylesheets';
/** The words of Close for good, its tooltip, beside Resume. */
const WORDS = 'Close it for good: it takes no Resume afterwards, and what it put to you stays open';

const STOPPED = work({ state: 'stopped', stopped_at: '2026-10-20T09:20:00Z', stopped_by: ADA });
/** A failed start, which has no environment. */
const FAILED = work({ state: 'failed', environment: null, started_at: null, error: 'The node is at its cap.' });

const surveying = (session: Work, over: Partial<TimelineItem> = {}) =>
  item({ id: ID, kind: 'work', form: 'work', title: TITLE, work: session, ...over });
/** The item once a person closed it, its session as it ended. */
const closed = (session: Work) => surveying(session, { done: done({ cause: 'cancelled', by: ADA }) });

async function opened(which: TimelineItem, close = writes().close) {
  const { screen, root, redraw } = await boxOfItem(which, { writes: writes({ close }) });
  const [part, onLine] = [(name: string) => root.getByTestId(`timeline.work.${name}`), (name: string) => root.getByTestId(`timeline.line.${name}`)];
  return {
    root,
    redraw,
    row: part('row'),
    resume: part('resume'),
    close: part('close'),
    ask: { root: screen.getByTestId('timeline.work.close-ask'), yes: screen.getByTestId('timeline.work.close-ask.yes'), cancel: screen.getByTestId('timeline.work.close-ask.cancel') },
    line: { kind: onLine('kind'), title: onLine('title'), undo: onLine('undo'), note: onLine('close-note') },
  };
}

/** The classes of the item body's parts, in order. */
const bodyParts = (root: Locator) => [...root.element().querySelectorAll('.item-body > *')].map((part) => part.className);

test.each([
  { what: 'a stopped item', session: STOPPED },
  { what: 'a failed item with no environment', session: FAILED },
])('stands beside Resume on $what and asks first in the one question under it, its act Close for good in the danger’s colour, Cancel taking the focus; Esc and Cancel dismiss the question, the focus back on Close, and nothing closes', async ({ session }) => {
  // Given no write: one that closed the item would fail the test.
  const { root, row, close, ask } = await opened(surveying(session));
  await expect.element(row).toHaveTextContent('ResumeClose');
  await expect.element(close).toHaveTextContent('Close');
  await expect.element(close.css('svg')).toHaveClass('lucide-x');

  await close.click();
  await expect.element(ask.yes).toHaveTextContent('Close for good');
  await expect.element(ask.yes).toHaveAttribute('title', WORDS);
  await expect.element(ask.yes).toHaveClass('btn-danger');
  await expect.element(ask.yes.css('svg')).toHaveClass('lucide-x');
  await expect.element(ask.cancel).toHaveTextContent('Cancel');
  await expect.element(ask.cancel).toHaveFocus();
  // The row stays as it is under the question, Close in it.
  expect(bodyParts(root)).toEqual(['item-head', 'item-title', 'work-line ended', 'item-actions']);
  await expect.element(row).toHaveTextContent('ResumeClose');
  await expect.element(close).toHaveAttribute('aria-expanded', 'true');

  await userEvent.keyboard('{Escape}');
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();
  await expect.element(row).toHaveTextContent('ResumeClose');

  await close.click();
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(close).toHaveFocus();
});

test.each([
  { what: 'a stopped item', session: STOPPED },
  { what: 'a failed one', session: FAILED },
])('confirmed, closes $what for good: its quiet line under the grey cancelled mark with no Undo, no Resume and no reason, the focus on its title', async ({ session }) => {
  const write = held();
  const onClose = vi.fn(() => write.promise.then(() => session));
  const { root, redraw, resume, close, ask, line } = await opened(surveying(session), onClose);

  await close.click();
  await ask.yes.click();
  expect(onClose.mock.calls).toEqual([[ID]]);
  // The timeline has read the item done by the time the act lands.
  await redraw(closed(session));
  write.resolve();

  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(root).toHaveClass('quiet');
  for (const gone of [ask.root, resume, close, line.undo, line.note]) expect(gone.query()).toBeNull();
  await expect.element(line.title).toHaveTextContent(TITLE);
  await expect.element(line.title).toHaveFocus();
  // The line leads with the cancelled mark, grey on a work item's quiet line too.
  await expect.element(line.kind).toHaveAttribute('title', 'Cancelled');
  await expect.element(line.kind).toHaveAttribute('class', 'kind-icon cancelled');
  await expect.element(line.kind.css('g[mask] > svg')).toHaveClass('lucide-terminal');
  await expect.element(line.kind.css('svg.icon > path')).toHaveAttribute('d', 'm15 15 7 7M22 15l-7 7');
  expect(getComputedStyle(line.kind.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));
});
