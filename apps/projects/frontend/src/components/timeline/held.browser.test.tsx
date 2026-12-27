/**
 * A block Pilot's work holds, inside a document that is the person's (F31.7): its section's line, a
 * claimed action's "Doing it" and a researched block's "Researching" (F52.3) going to the work item,
 * the claim's note under it, its segment in progress, its controls taking nothing once opened and
 * *Send answers* waiting on it; and once that work left it undone, a block as any other, its head
 * saying so, in a one-ask item too (F21.6). Pilot's note on it shows nowhere while it is held
 * (F168.1). What holds a block is the backend's (tests/services/working_on/), and that a hand-back
 * reaches an open page, whose Done the server then takes, tests/work/claimed.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import type { Block, BodyPart } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { classesIn, documentIn, inline, section } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { CLAIM_NOTE, claimed, CUT_OVER, cutOver, DAY, HELD, ROTATING, TOKEN, UNDONE } from '@/testing/pilots-work';
import { block, item, option, pilotsNote, timeline } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const AT = '2026-10-20T09:20:00Z';
const LEFT_UNDONE = 'Pilot’s work left it undone';
const HOLDS = 'Pilot is working on a block of it: send once Pilot is done';

/** The document of `body` on its project's timeline, by its parts, redrawn with its body as the next read has it. */
async function onTimeline(body: BodyPart[], given: TimelineWrites = writes()) {
  const read = (next: BodyPart[]) => ({ data: timeline([inline({ ...CUT_OVER, body: next })]) });
  const { screen, item: box, redraw } = await feedOf({ ...read(body), writes: given });
  const root = box(CUT_OVER.id);
  return { root, address: screen.getByTestId('address'), redraw: (next: BodyPart[]) => redraw(read(next)), ...documentIn(root) };
}

/** A block's held line by its parts, and the marks of Pilot's claim on it. */
function heldIn({ root }: { root: Locator }) {
  const part = (name: string) => root.getByTestId(`timeline.block.${name}`);
  return {
    line: part('held'),
    heading: part('held.heading'),
    pilots: part('held.pilots'),
    pulse: part('held.pilots.pulse'),
    toggle: part('held.toggle'),
    body: part('held.body'),
    claim: part('claim'),
    undone: part('undone'),
    pilotsNote: part('pilots-note'),
  };
}

const colourOf = (segment: Locator) => getComputedStyle(segment.element()).backgroundColor;

test('is its section’s line inline, “Doing it” going to the work item that does it, the claim’s note under it and its segment in progress; opened, its controls take nothing, and Send answers waits on it', async () => {
  const { blockAt, segment, unsent, send, address } = await onTimeline(cutOver());
  const [action, held] = [blockAt('A1'), heldIn(blockAt('A1'))];

  await expect.element(action.root).toHaveClass('held');
  await expect.element(held.heading).toHaveTextContent(TOKEN);
  await expect.element(held.pilots).toHaveTextContent('Doing it');
  await expect.element(held.pilots).toHaveAttribute('data-doing', 'doing');
  await expect.element(held.pilots).toHaveAttribute('title', `Go to the work item: ${ROTATING.title}`);
  // Pilot's mark leads the line, and its button has none.
  await expect.element(held.line.css('.avatar')).toHaveLength(1);
  expect(held.pilots.css('.avatar').query()).toBeNull();
  await expect.element(held.pulse).toBeVisible();
  await expect.element(action.note).toHaveTextContent(CLAIM_NOTE);
  for (const none of [action.head, held.claim, action.paste]) expect(none.query()).toBeNull();
  await expect.element(segment('A1')).toHaveClass('held');
  await expect.element(segment('A1')).toHaveAttribute('title', `${TOKEN} · Pilot is working on it`);
  expect(colourOf(segment('A1'))).not.toBe(colourOf(segment('D1')));
  expect(unsent.query()).toBeNull();
  await expect.element(send).toBeDisabled();

  await held.heading.click();
  await expect.element(held.toggle).toHaveAttribute('aria-expanded', 'true');
  await expect.element(held.body).toBeVisible();
  await expect.element(action.paste).toBeDisabled();
  await expect.element(action.done).toBeDisabled();
  await held.toggle.click();
  await expect.element(held.body).not.toBeInTheDocument();
  // Its button goes to the work item, and opens nothing.
  await held.pilots.click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/items/${ROTATING.id}`);
  expect(held.body.query()).toBeNull();
});

test('unfolds once that work is stopped, with its controls, its head saying Pilot’s work left it undone, its segment as an open block’s', async () => {
  const { blockAt, segment, redraw } = await onTimeline(cutOver());
  const [action, held] = [blockAt('A1'), heldIn(blockAt('A1'))];
  await held.toggle.click();
  await expect.element(action.done).toBeDisabled();

  await redraw(cutOver({ token: UNDONE }));
  expect(held.line.query()).toBeNull();
  await expect.element(action.root).toHaveClass('open');
  await expect.element(held.undone).toHaveTextContent(LEFT_UNDONE);
  await expect.element(held.undone).toHaveAttribute('title', `${ROTATING.title} ended without doing it: it is yours again`);
  expect(held.claim.query()).toBeNull();
  await expect.element(action.paste).toBeEnabled();
  await expect.element(action.done).toBeEnabled();
  await expect.element(segment('A1')).not.toHaveClass('held');
  expect(colourOf(segment('A1'))).toBe(colourOf(segment('D1')));
});

test('alone in its document, its head says Pilot’s work left it undone, over its controls', async () => {
  const { block: action } = await boxOfItem(item({ kind: 'action', title: 'The roll-out', body: [{ type: 'block', block: UNDONE }] }));
  const { undone } = heldIn(action);

  await expect.element(action.root).toHaveClass('solo', 'open');
  expect(classesIn(action.root)).toEqual(['block-head', 'block-controls']);
  await expect.element(undone).toHaveTextContent(LEFT_UNDONE);
  await expect.element(undone).toHaveAttribute('title', `${ROTATING.title} ended without doing it: it is yours again`);
  await expect.element(action.done).toBeEnabled();
});

test('Pilot’s note on it shows nowhere while the work holds it, and Send answers names a block Pilot’s note differs on ahead of it', async () => {
  const token = { ...HELD, pilots_note: pilotsNote({ text: 'The token is also in the nightly job.' }) };
  const day = { ...DAY, pilots_note: pilotsNote({ suggested_answer: 'Monday', differs: true }) };
  const { blockAt, send, redraw } = await onTimeline(cutOver({ token, day }));
  const held = heldIn(blockAt('A1'));

  await held.toggle.click();
  await expect.element(held.body).toBeVisible();
  expect(held.pilotsNote.query()).toBeNull();
  await expect.element(blockAt('D1').root.getByTestId('timeline.block.pilots-note.answer')).toHaveTextContent('Monday');
  await expect.element(send).toHaveAttribute('title', 'Pilot’s note on The day suggests another answer than recommended: answer it first');

  await redraw(cutOver({ token, day: { ...day, answer: 'Monday', by: ADA, at: AT } }));
  await expect.element(send).toHaveAttribute('title', HOLDS);
});

test('a researched block is its section’s line, “Researching” going to the work item that checks its fact, beside an action claimed for no work item, which is the person’s; that action done and every other block recommended, Send answers waits on it', async () => {
  const CHECKING = { id: '00000000-0000-4000-8000-0000000000b3', title: 'Checking the release calendar' };
  const friday = [option('Friday', { recommended: true }), option('Monday')];
  const day = block({ options: friday, held: { doing: 'researching', work: CHECKING, pulse: true, asked_in: null } });
  const hour = block({ id: 'D2', options: [option('Morning', { recommended: true }), option('Evening')] });
  const text = (token: Block) => [...cutOver({ token, day }), ...section('The hour', hour)];
  const onDone = vi.fn<TimelineWrites['done']>(() => Promise.resolve(kept()));
  const { root, blockAt, segment, send, redraw } = await onTimeline(text(claimed({ claim: { work: null, undone: false } })), writes({ done: onDone }));

  await expect.element(root).toHaveAttribute('data-state', 'open');
  const researched = heldIn(blockAt('D1'));
  await expect.element(researched.heading).toHaveTextContent('The day');
  await expect.element(researched.pilots).toHaveTextContent('Researching');
  await expect.element(researched.pilots).toHaveAttribute('href', `${AT_PROJECT}/items/${CHECKING.id}`);
  await expect.element(segment('D1')).toHaveClass('held');
  await researched.toggle.click();
  for (const label of ['Friday', 'Monday']) await expect.element(blockAt('D1').option(label)).toBeDisabled();

  const [action, token] = [blockAt('A1'), heldIn(blockAt('A1'))];
  expect(token.line.query()).toBeNull();
  expect(token.undone.query()).toBeNull();
  await expect.element(token.claim).toMatchTextContent('Pilot does it');
  await action.paste.fill('Rotated by hand.');
  await action.done.click();
  expect(onDone.mock.calls).toEqual([[CUT_OVER.id, 'A1', { note: 'Rotated by hand.' }]]);

  // D1 and D2 recommended and A1 done, only D1's hold keeps Send from sending.
  await redraw(text(claimed({ claim: null, answer: null, done: AT, by: ADA, at: AT, note: 'Rotated by hand.' })));
  await expect.element(action.answered).toBeVisible();
  await expect.element(send).toBeDisabled();
  await expect.element(send).toHaveAttribute('title', HOLDS);
});
