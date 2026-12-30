/**
 * A conversation with Pilot on its project's timeline (F150.24): open, a box as a running work
 * item's, which never folds, has no Discuss and is no ask; closed, a done item's line, never quiet;
 * and where it stands on a finished project and against "N open above" (F11). Its chip on a phone is
 * conversation.browser.test.tsx's, its place among the rows rows.test.ts's; that it comes in,
 * follows its messages, stops and closes live, and a closed one's tap on a phone, are
 * tests/timeline/conversations.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { TimelineConversation, TimelineItem } from '@/hooks/use-timeline';
import { linker } from '@/lib/links';
import { stopClock } from 'pilot-ui/testing/clock';
import { feedOf } from '@/testing/feed';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { block, conversation, done, item, option, timeline } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const NAME = 'RecipeBox-2';
/** Environments link where a text names one. */
const ENVIRONMENTS = linker({
  ticket_id_pattern: '[A-Z]+-\\d+',
  ticket_url_template: null,
  environment_link_base_url: 'https://kubecoder.example',
  environments: [{ id: 'env-2', name: NAME }],
});

const ask = (id: string, title: string) => item({ id, kind: 'question', title, body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }] });
/** A question you answered: a done line. */
const answered = (id: string, title: string): TimelineItem => ({
  ...ask(id, title),
  body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', answer: 'Yes', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
  done: done({ by: ADA }),
});

const OPEN = conversation({ title: 'How is the fix going?', environment: { id: 'env-2', name: NAME }, session: 'ui-sweep-triage' });
const ANSWERING: TimelineConversation = { ...OPEN, answering: true, answering_since: '2026-10-20T09:10:00Z' };
const CLOSED: TimelineConversation = { ...OPEN, closed_at: '2026-10-20T09:20:00Z', close_cause: 'ended' };
const TRANSCRIPT = `${AT_PROJECT}/conversations/${OPEN.id}`;

/** A conversation's parts in `root`, its box or its line. */
function partsOf(root: Locator) {
  const part = (name: string) => root.getByTestId(`timeline.conversation.${name}`);
  return {
    root,
    head: part('head'),
    kind: part('kind'),
    environment: part('environment'),
    environmentIcon: part('environment.icon'),
    session: part('session'),
    live: part('live'),
    running: part('running'),
    stop: part('stop'),
    title: part('title'),
    line: { root: part('line'), kind: part('line.kind'), title: part('line.title'), open: part('line.open'), time: part('line.time') },
  };
}

/** The feed with an answered question and a conversation after it. */
async function onFeed(which: TimelineConversation, stopConversation = writes().stopConversation) {
  const read = (next: TimelineConversation) => ({ data: timeline([answered('lake', 'Which lake?')], { conversations: [next] }) });
  const { screen, item: box, redraw } = await feedOf({ ...read(which), writes: writes({ stopConversation }) }, { link: ENVIRONMENTS });
  return { ...partsOf(screen.getByTestId('timeline.conversation')), screen, box, address: screen.getByTestId('address'), redraw: (next: TimelineConversation) => redraw(read(next)) };
}

const fontSize = (locator: Locator) => getComputedStyle(locator.element()).fontSize;

describe('An open conversation', () => {
  test('is a box: the icon and Conversation, the environment’s chip going nowhere, the session, the pulse with its running time and Stop, its title opening its transcript; it never folds, has no Discuss and is no ask', async () => {
    stopClock('2026-10-20T09:10:10Z');
    const at = await onFeed(ANSWERING);

    await expect.element(at.root).toHaveAttribute('data-state', 'open');
    await expect.element(at.root).toHaveClass('open');
    await expect.element(at.kind).toHaveTextContent('Conversation');
    await expect.element(at.kind.css('svg.lucide-phone-incoming')).toBeVisible();
    // A work item's env chip, its name and its tooltip, going nowhere though environments link (F93).
    await expect.element(at.environment).toHaveTextContent(NAME);
    await expect.element(at.environment).toHaveAttribute('title', NAME);
    await expect.element(at.environment).toHaveClass('chip', 'env');
    expect(at.head.css('a, [role="link"]').query()).toBeNull();
    await expect.element(at.environmentIcon).not.toBeVisible();
    await expect.element(at.session).toHaveTextContent('ui-sweep-triage');
    await expect.element(at.live.css('.pulse')).toBeVisible();
    await expect.element(at.running).toHaveTextContent('0m');
    await expect.element(at.stop).toHaveAttribute('title', 'Stop Pilot’s answer');
    await expect.element(at.title).toHaveTextContent('How is the fix going?');

    expect(at.root.css('button.kind').query()).toBeNull();
    expect(at.root.getByTitle('Fold, for everyone').query()).toBeNull();
    expect(at.root.getByRole('button', { name: 'Discuss' }).query()).toBeNull();
    await expect.element(at.root).not.toHaveAttribute('data-actionable');

    await expect.element(at.title).toHaveAttribute('href', TRANSCRIPT);
    await at.title.click();
    await expect.element(at.address).toHaveTextContent(TRANSCRIPT);
  });

  test('takes its Stop at once, with no question first, and stays a box, the pulse and Stop gone once Pilot no longer answers', async () => {
    const stop = vi.fn(() => Promise.resolve());
    const at = await onFeed(ANSWERING, stop);

    await at.stop.click();
    expect(stop.mock.calls).toEqual([[OPEN.id]]);
    expect(at.screen.getByRole('dialog', { name: 'Stop' }).query()).toBeNull();
    await at.redraw(OPEN);
    await expect.element(at.stop).not.toBeInTheDocument();
    await expect.element(at.live).not.toBeInTheDocument();
    await expect.element(at.root).toHaveAttribute('data-state', 'open');
  });

  test('adds nothing to “N open above” while it is scrolled out above', async () => {
    await page.viewport(1280, 600);
    const lines = Array.from({ length: 14 }, (_, index) => answered(`a${index + 1}`, `Answered ${index + 1}`));
    const data = timeline([ask('first', 'First ask'), ...lines], { conversations: [{ ...OPEN, before: 'a1' }] });
    const { screen, item: box, fromEnd } = await feedOf({ data });
    const talk = screen.getByTestId('timeline.conversation');
    const chip = screen.getByTestId('timeline.open-above');
    await expect.poll(fromEnd).toBeLessThan(2);

    await expect.element(talk).toHaveAttribute('data-state', 'open');
    await expect.element(talk).not.toBeInViewport();
    await expect.element(chip).toHaveTextContent('1 open above');
    await chip.click();
    await expect.element(box('first')).toBeInViewport();
    await expect.element(chip).not.toBeInTheDocument();
  });
});

test('A closed conversation is a done item’s line, never quiet: its icon, its title opening its transcript and the time it closed, with no Undo and no Discuss, Open under the mouse', async () => {
  const at = await onFeed(CLOSED);
  const { line } = at;

  await expect.element(at.root).toHaveAttribute('data-state', 'closed');
  await expect.element(at.root).toHaveClass('collapsed');
  await expect.element(at.root).not.toHaveClass('quiet');
  await expect.element(line.kind.css('svg.lucide-phone-incoming')).toBeVisible();
  await expect.element(line.title).toHaveTextContent('How is the fix going?');
  await expect.element(line.title).toHaveAttribute('href', TRANSCRIPT);
  await expect.element(line.time).toHaveTextContent('11:20');
  for (const name of ['Undo', 'Discuss']) expect(line.root.getByRole('button', { name }).query()).toBeNull();

  // A done item's weight: its line is drawn as the answered question's.
  const lake = at.box('lake');
  await expect.element(lake).toHaveAttribute('data-state', 'done');
  expect(fontSize(line.root)).toBe(fontSize(lake.getByTestId('timeline.line')));
  expect(fontSize(line.time)).toBe(fontSize(lake.getByTestId('timeline.line.time')));

  await userEvent.unhover(line.root);
  await expect.element(line.open).not.toBeVisible();
  await line.root.hover();
  await expect.element(line.open).toBeVisible();
  await expect.element(line.open).toHaveAttribute('title', 'Open the transcript');
  await line.open.click();
  await expect.element(at.address).toHaveTextContent(TRANSCRIPT);
});

test('On a finished project, one opened before the finish stands at the rows’ end above the Finished divider, closed; one opened after it, under the archive question', async () => {
  const question = item({ id: 'question', kind: 'archive_question', title: 'Archive the project?', body: [{ type: 'block', block: block({ options: [option('Archive'), option('Keep')] }) }] });
  const [before, after] = [{ ...CLOSED, id: 'before', before: question.id }, { ...OPEN, id: 'after' }];
  const { screen } = await feedOf({
    data: timeline([answered('lake', 'Which lake?'), question], { conversations: [before, after], archive_question: question.id, finished_at: '2026-10-20T10:00:00Z' }),
  });

  const rows = [...screen.css('.feed-inner').element().children].slice(-4) as HTMLElement[];
  expect(rows.map(({ dataset }) => [dataset.testid, dataset.conversationId ?? dataset.itemId, dataset.state])).toEqual([
    ['timeline.conversation', 'before', 'closed'],
    ['timeline.divider.finished', undefined, undefined],
    ['timeline.item', 'question', 'open'],
    ['timeline.conversation', 'after', 'open'],
  ]);
});
