/**
 * A question's block in its item (F20): its field and Send, for whomever the item is meant (F107.1);
 * an answer of Pilot's, boxed and closed until it is opened to the field; and, its item done, the
 * answer boxed with no chevron, which would open to nothing more (F31.2).
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOfItem } from '@/testing/item-box';
import { ADA, BEN } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, item, PILOT, prose } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const LAKE = block({ id: 'Q1', kind: 'question' });
const PILOTS = { ...LAKE, answer: 'Lake Garda', by: PILOT, at: '2026-10-20T09:00:00Z', note: 'The closest one.' };
/** A question item of its own, whose words no other test's field shows. */
const question = (name: string, asked = LAKE) =>
  item({ id: own(name), kind: 'question', title: 'Which lake?', body: [prose('Where do we pitch?'), { type: 'block', block: asked }] });
/** An answer the record holds at once. */
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));

test('a question is a field, “Your answer”, and Send, held until something is typed; Enter breaks the line and Ctrl+Enter sends it as typed', async () => {
  const answer = taken();
  const asked = question('open');
  const { kind, text, block: lake } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(kind).toHaveTextContent('Question');
  await expect.element(text).toHaveTextContent('Where do we pitch?');
  await expect.element(lake.head).not.toBeInTheDocument();
  await expect.element(lake.field).toHaveAttribute('placeholder', 'Your answer');
  await expect.element(lake.send).toHaveTextContent('Send');
  await expect.element(lake.send).toBeDisabled();
  await expect.element(lake.other).not.toBeInTheDocument();

  await lake.field.click();
  await userEvent.keyboard('Lake Como,{Enter}the north shore.');
  await expect.element(lake.field).toHaveValue('Lake Como,\nthe north shore.');
  await expect.element(lake.send).toBeEnabled();
  expect(answer).not.toHaveBeenCalled();

  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(answer.mock.calls).toEqual([[asked.id, 'Q1', { answer: 'Lake Como,\nthe north shore.', note: undefined }]]);
});

test('a question meant for the other person takes the answer of whoever reads it', async () => {
  const answer = taken();
  const asked = { ...question('hers'), for_user: BEN };
  const { block: lake } = await boxOfItem(asked, { writes: writes({ answer }) });

  await lake.field.fill('Lake Como');
  await lake.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'Q1', { answer: 'Lake Como', note: undefined }]]);
});

test('a question Pilot answered reads boxed and closed, and opens to the field holding the answer, for the person’s to replace', async () => {
  const answer = taken();
  const asked = question('pilot’s', PILOTS);
  const { root, block: lake } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(lake.kind).toHaveTextContent('Question');
  await expect.element(lake.answered).toHaveTextContent('Answered');
  await expect.element(lake.time).toHaveTextContent('11:00');
  await expect.element(lake.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
  await expect.element(lake.said.css('.said')).toHaveTextContent('Lake Garda');
  await expect.element(lake.said.css('.said')).toHaveClass('boxed');
  await expect.element(lake.note).toHaveTextContent('The closest one.');
  await expect.element(lake.field).not.toBeInTheDocument();
  // Its chevron says what a press shows, closed and open, by its name and its tooltip.
  await expect.element(lake.toggle).toHaveAttribute('aria-expanded', 'false');
  await expect.element(lake.toggle).toHaveAccessibleName('Show expansion list');
  await expect.element(lake.toggle).toHaveAttribute('title', 'Show expansion list');

  await lake.toggle.click();
  await expect.element(lake.toggle).toHaveAttribute('aria-expanded', 'true');
  await expect.element(lake.toggle).toHaveAccessibleName('Show only the answer');
  await expect.element(lake.toggle).toHaveAttribute('title', 'Show only the answer');
  await expect.element(lake.said).not.toBeInTheDocument();
  await expect.element(lake.field).toHaveValue('Lake Garda');
  await lake.field.fill('Lake Como');
  await userEvent.keyboard('{Meta>}{Enter}{/Meta}');
  expect(answer.mock.calls).toEqual([[asked.id, 'Q1', { answer: 'Lake Como', note: undefined }]]);
});

describe('A done question reads its answer boxed with no chevron, since it opens to nothing more:', () => {
  test.for([
    { whose: 'a person’s', asked: { ...LAKE, answer: 'Lake Como', by: ADA, at: '2026-10-20T09:20:00Z' }, how: done({ by: ADA }), said: 'Lake Como' },
    { whose: 'Pilot’s, the project finished', asked: PILOTS, how: done({ cause: 'finished' }), said: 'Lake Garda' },
  ])('$whose', async ({ whose, asked, how, said }) => {
    const { screen, block: at } = await sheetOf({ data: documentOf({ ...question(whose, asked), done: how }) });
    const lake = at('Q1');
    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    await expect.element(lake.root).toHaveAttribute('data-closed', 'true');
    await expect.element(lake.answered).toBeVisible();
    await expect.element(lake.said.css('.said')).toHaveTextContent(said);
    await expect.element(lake.said.css('.said')).toHaveClass('boxed');
    await expect.element(lake.toggle).not.toBeInTheDocument();
    await expect.element(lake.field).not.toBeInTheDocument();
  });
});
