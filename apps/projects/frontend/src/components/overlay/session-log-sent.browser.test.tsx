/**
 * What the server sent each turn, in a work item's session log (T5, F69), as Pilot's message before the
 * turn's reply, Pilot and its time under it: a long brief is cut after its first eight lines, Show more
 * over the end of the last; opened whole where it stood, Show less after its last word cuts it again,
 * each taking the focus from the other; a short message, a Resume's, stands whole before the turn it
 * starts, the turn before it closing on its time; and a page that is hidden and shown again leaves the
 * cut as it was. That the turns are read as they come is
 * tests/work/session-log/turns.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { ended, recordsOf, said } from '@/testing/chat-lines';
import { logOf, sentTurns } from '@/testing/session-log';
import { work } from '@/testing/timeline';

const lines = ['Survey the stylesheets.', ...Array.from({ length: 24 }, (_, n) => `Step ${n + 1}: read the next stylesheet.`)];
/** A worker's brief ends in its line break, as the server's does. */
const BRIEF = `${lines.join('\n')}\n`;

test('a long brief is cut after eight lines, Show more at the end of the last, Pilot and its time under it; opened whole it stands where it stood, Show less after its last word, which cuts it again', async () => {
  const { body, sentTexts, sentEnds, more, less } = await logOf({ work: work(), sent: sentTurns(BRIEF) });
  await expect.element(more).toBeVisible();
  await expect.element(sentTexts).toMatchTextContent('Survey the stylesheets.');
  expect(textsOf(sentEnds)).toEqual([expect.stringMatching(/^Pilot\s*11:00$/)]);
  const own = sentTexts.element();
  expect(own.clientHeight / parseFloat(getComputedStyle(own).lineHeight)).toBeCloseTo(8, 1);
  const cut = boxOf(sentTexts);
  expect(Math.abs(cut.bottom - boxOf(more).bottom)).toBeLessThanOrEqual(1);
  expect(Math.abs(cut.right - boxOf(more).right)).toBeLessThanOrEqual(1);

  // Opened whole, the view stays where it stood: the reader's own open moves nothing.
  await more.click();
  await expect.element(more).not.toBeInTheDocument();
  await expect.element(less).toHaveFocus();
  expect(own.textContent).toBe(`${BRIEF.trimEnd()} Show less`);
  expect(scrolled(body).furthest).toBeGreaterThan(0);
  expect(boxOf(sentTexts).top).toBeCloseTo(cut.top, 0);
  // Show less after its last word, on its line, not on a line of its own.
  const button = boxOf(less);
  expect(Math.abs(boxOf(sentTexts).bottom - button.bottom)).toBeLessThanOrEqual(1);
  const text = Array.from(own.childNodes).filter((node): node is Text => node instanceof Text && node.data.trim() !== '').at(-1)!;
  const range = document.createRange();
  range.setStart(text, text.data.trimEnd().length - 1);
  range.setEnd(text, text.data.trimEnd().length);
  const word = range.getBoundingClientRect();
  expect(button.left).toBeGreaterThan(word.right);
  expect(button.top + button.height / 2).toBeGreaterThan(word.top);
  expect(button.top + button.height / 2).toBeLessThan(word.bottom);

  // Show less cuts it again.
  await less.click();
  await expect.element(less).not.toBeInTheDocument();
  await expect.element(more).toHaveFocus();
  expect(boxOf(sentTexts).height).toBeCloseTo(cut.height, 0);
});

test('stands before its turn’s reply, before it has one too, and a Resume’s, short, whole before the turn it starts, under the end of the turn it carries on', async () => {
  const { redraw, turns, more } = await logOf({ work: work(), sent: sentTurns(BRIEF) });
  /** Each turn's parts in their order, by their test ids. */
  const parts = () => turns.elements().map((turn) => Array.from(turn.children, (part) => part.getAttribute('data-testid')));
  await expect.element(more).toBeVisible();
  expect(parts()).toEqual([['session-log.sent']]);

  const first = said('Looking at the stylesheets.');
  await redraw({ work: work(), sent: sentTurns(BRIEF), records: recordsOf(first) });
  expect(parts()).toEqual([['session-log.sent', 'chat.reply']]);
  await expect.element(turns.getByTestId('chat.text')).toHaveTextContent('Looking at the stylesheets.');

  // Stopped, and carried on by a Resume.
  const records = recordsOf(first, ended({ interrupted: true }), { kind: 'claude', turn: 2, raw_offset: 2, payload: said('There are two stylesheets.') });
  await redraw({ work: work(), sent: sentTurns(BRIEF, 'continue'), records });
  expect(parts()).toEqual([
    ['session-log.sent', 'chat.reply', 'session-log.turn-end'],
    ['session-log.sent', 'chat.reply'],
  ]);
  const second = turns.nth(1);
  await expect.element(second.getByTestId('session-log.sent.text')).toHaveTextContent('continue');
  expect(second.getByTestId('session-log.sent.text.more').query()).toBeNull();
  await expect.element(second.getByTestId('chat.text')).toHaveTextContent('There are two stylesheets.');
  await expect.element(turns.first().getByTestId('session-log.turn-end')).toMatchTextContent(/^11:00 · Stopped$/);
});

test('in a page hidden and shown again a brief is cut as it was, one that came meanwhile too, and stands whole where another window has the room', async () => {
  const { redraw, sentTexts, more } = await logOf({ work: work(), sent: sentTurns(BRIEF) });
  await expect.element(more).toBeVisible();
  const [button, was] = [more.element(), boxOf(sentTexts)];

  await hidePage();
  expect(more.query()).toBe(button);
  await showPage();
  expect(more.query()).toBe(button);
  expect(boxOf(sentTexts)).toEqual(was);

  await redraw({ work: work(), sent: sentTurns('continue') });
  await expect.element(more).not.toBeInTheDocument();
  await hidePage();
  await redraw({ work: work(), sent: sentTurns(BRIEF) });
  await showPage();
  await expect.element(more).toBeVisible();

  // More than eight lines on a phone, and fewer in a wide window.
  await page.viewport(390, 844);
  await redraw({ work: work(), sent: sentTurns('Read the next stylesheet and name the rules that nothing of the page draws by any more. '.repeat(6)) });
  await expect.element(more).toBeVisible();
  await hidePage();
  await page.viewport(1280, 720);
  await showPage();
  await expect.element(more).not.toBeInTheDocument();
});
