/**
 * An action's block in its item (F21): a paste-back field and Done, no Other (F21.1); or its options
 * as buttons that choose and Other, the block's Send sending the choice with what was pasted back
 * as its note (F21.2, F32.3); an answer of Pilot's, the action still open; and, its item done, the
 * answer alone, opening to its controls, which take nothing (F31.2).
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, item, option, PILOT, prose } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const PLAIN = block({ id: 'A1', kind: 'action' });
const OPTIONED = block({ id: 'A1', kind: 'action', options: [option('Works'), option("Doesn't")] });
const AT = '2026-10-20T09:00:00Z';
/** An action item of its own, whose words and choice no other test's block shows. */
const action = (name: string, asked = OPTIONED) =>
  item({ id: own(name), kind: 'action', title: 'Try the lamp', body: [prose('Plug the lamp in.'), { type: 'block', block: asked }] });
/** An answer the record holds at once. */
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));

test('an action without options is a paste-back field and Done, no Other', async () => {
  const { kind, text, block: lamp } = await boxOfItem(action('plain', PLAIN));
  await expect.element(kind).toHaveTextContent('Action');
  await expect.element(text).toHaveTextContent('Plug the lamp in.');
  await expect.element(lamp.paste).toHaveAttribute('placeholder', 'What to paste back, if anything');
  await expect.element(lamp.done).toHaveTextContent('Done');
  await expect.element(lamp.done).toHaveClass('btn-primary');
  await expect.element(lamp.other).not.toBeInTheDocument();
  await expect.element(lamp.acts).not.toBeInTheDocument();
});

describe('An action with options', () => {
  test('is its options as plain buttons, then Other and Send, and no Done; an option only chooses, a soft button then, and Send gives it with the paste-back as its note', async () => {
    const answer = taken();
    const asked = action('options');
    const { block: lamp } = await boxOfItem(asked, { writes: writes({ answer }) });

    await expect.element(lamp.acts).toHaveLength(2);
    expect(textsOf(lamp.acts)).toEqual(['Works', "Doesn't"]);
    await expect.element(lamp.act('Works')).toHaveClass('btn', { exact: true });
    await expect.element(lamp.act("Doesn't")).toHaveClass('btn', { exact: true });
    await expect.element(lamp.other).toHaveTextContent('Other…');
    await expect.element(lamp.done).not.toBeInTheDocument();
    // The block's Send ends the buttons' row, at its right, and waits for a choice.
    await expect.element(lamp.send.css('svg')).toHaveClass('lucide-send');
    await expect.element(lamp.send).toBeDisabled();
    const [row, send, other] = [lamp.root.css('.item-actions'), lamp.send, lamp.other].map(boxOf);
    expect(send.top).toBeCloseTo(other.top, 0);
    expect(send.right).toBeCloseTo(row.right, 0);

    await lamp.paste.fill('The light stays off');
    // Ctrl+Enter sends nothing while nothing is chosen.
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    expect(answer).not.toHaveBeenCalled();
    await lamp.act('Works').click();
    await expect.element(lamp.act('Works')).toHaveClass('btn btn-soft', { exact: true });
    // Another press moves the choice, and nothing of it is sent.
    await lamp.act("Doesn't").click();
    await expect.element(lamp.act("Doesn't")).toHaveClass('btn btn-soft', { exact: true });
    await expect.element(lamp.act('Works')).toHaveClass('btn', { exact: true });
    await expect.element(lamp.paste).toHaveValue('The light stays off');
    expect(answer).not.toHaveBeenCalled();
    await lamp.send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'A1', { answer: "Doesn't", note: 'The light stays off' }]]);
  });

  test('sends Other’s words as the answer and the paste-back as the note', async () => {
    const answer = taken();
    const asked = action('other');
    const { block: lamp } = await boxOfItem(asked, { writes: writes({ answer }) });

    await lamp.paste.fill('flicker at 12:03');
    await lamp.other.click();
    await expect.element(lamp.other).not.toBeInTheDocument();
    await expect.element(lamp.consoleField).toHaveFocus();
    await expect.element(lamp.consoleField).toHaveAttribute('placeholder', 'Other: in your own words');
    // Other is a choice: its console has no Send of its own, and the block's waits for its words.
    await expect.element(lamp.consoleSend).not.toBeInTheDocument();
    await expect.element(lamp.send).toBeDisabled();
    await lamp.consoleField.fill('Half works');
    await expect.element(lamp.send).toBeEnabled();
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    expect(answer.mock.calls).toEqual([[asked.id, 'A1', { answer: 'Half works', note: 'flicker at 12:03' }]]);
  });

  test('closes Other’s console on Esc, keeping the paste-back and giving back the option chosen before it, drawn again too', async () => {
    const asked = action('esc');
    const left = await boxOfItem(asked);
    await left.block.paste.fill('flicker');
    await left.block.act('Works').click();
    await left.block.other.click();
    await expect.element(left.block.act('Works')).toHaveAttribute('data-chosen', 'false');
    await left.screen.unmount();

    const { block: lamp } = await boxOfItem(asked);
    await expect.element(lamp.console).toBeVisible();
    await expect.element(lamp.consoleField).not.toHaveFocus();
    await lamp.consoleField.click();
    await userEvent.keyboard('{Escape}');
    await expect.element(lamp.console).not.toBeInTheDocument();
    await expect.element(lamp.other).toBeVisible();
    await expect.element(lamp.paste).toHaveValue('flicker');
    await expect.element(lamp.act('Works')).toHaveClass('btn btn-soft', { exact: true });
    await expect.element(lamp.send).toBeEnabled();
  });

  test('reads the option chosen in its block, not boxed, while it saves, sent by Ctrl+Enter in its paste-back', async () => {
    const write = held();
    const answer = vi.fn<TimelineWrites['answer']>(() => write.promise.then(() => kept()));
    const asked = action('saving');
    const { block: lamp } = await boxOfItem(asked, { writes: writes({ answer }) });

    await lamp.act('Works').click();
    await lamp.paste.click();
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    expect(answer.mock.calls).toEqual([[asked.id, 'A1', { answer: 'Works', note: undefined }]]);
    await expect.element(lamp.said.css('.said')).toHaveTextContent('Works');
    await expect.element(lamp.said.css('.said')).not.toHaveClass('boxed');
  });

  test.for([
    { answer: 'Works', what: 'an option, not boxed', boxed: false },
    { answer: 'Half works', what: 'words of its own, boxed', boxed: true },
  ])('answered by Pilot stays open, Pilot’s answer in its block: $what', async ({ answer, boxed }) => {
    const { root, block: lamp } = await boxOfItem(action(answer, { ...OPTIONED, answer, by: PILOT, at: AT }));
    await expect.element(root).toHaveAttribute('data-state', 'open');
    await expect.element(lamp.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
    const said = lamp.said.css('.said');
    await expect.element(said).toHaveTextContent(answer);
    if (boxed) await expect.element(said).toHaveClass('boxed');
    else await expect.element(said).not.toHaveClass('boxed');
  });
});

describe('A done action reads its answer alone, and opens on its chevron to its controls, standing and taking nothing, then closes again:', () => {
  test.for([
    { what: 'one with options', asked: { ...OPTIONED, answer: 'Works', by: ADA, at: AT, note: 'The light is on' }, said: 'Works', note: 'The light is on' },
    { what: 'one without', asked: { ...PLAIN, by: ADA, at: AT, done: AT, note: 'Plugged in' }, said: 'Done', note: 'Plugged in' },
  ])('$what', async ({ what, asked, said, note }) => {
    const { screen, block: at } = await sheetOf({ data: documentOf({ ...action(what, asked), done: done({ by: ADA }) }) });
    const lamp = at('A1');
    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    await expect.element(lamp.root).toHaveAttribute('data-closed', 'true');
    await expect.element(lamp.said.css('.said')).toHaveTextContent(said);
    await expect.element(lamp.note).toHaveTextContent(note);
    await expect.element(lamp.paste).not.toBeInTheDocument();
    await expect.element(lamp.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect.element(lamp.toggle).toHaveAttribute('aria-label', 'Show expansion list');

    await lamp.toggle.click();
    await expect.element(lamp.root).toHaveAttribute('data-closed', 'false');
    await expect.element(lamp.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect.element(lamp.toggle).toHaveAttribute('aria-label', 'Show only the answer');
    await expect.element(lamp.said.css('.said')).toHaveTextContent(said);
    await expect.element(lamp.paste).toBeDisabled();
    if (asked.options.length > 0) {
      expect(textsOf(lamp.acts)).toEqual(['Works', "Doesn't"]);
      for (const act of lamp.acts.all()) await expect.element(act).toBeDisabled();
      await expect.element(lamp.other).toBeDisabled();
      await expect.element(lamp.done).not.toBeInTheDocument();
    } else {
      await expect.element(lamp.done).toBeDisabled();
      await expect.element(lamp.acts).not.toBeInTheDocument();
    }

    await lamp.toggle.click();
    await expect.element(lamp.root).toHaveAttribute('data-closed', 'true');
    await expect.element(lamp.paste).not.toBeInTheDocument();
    await expect.element(lamp.acts).not.toBeInTheDocument();
    await expect.element(lamp.done).not.toBeInTheDocument();
  });
});
