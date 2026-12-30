/**
 * Pilot's note on a block that is the person's (F168.1): between its head and its controls, or at
 * the top of an open one-ask panel, and on no block Pilot answered, no confirmation and no card;
 * *Send answers* waiting on a block whose note suggests another answer than recommended (F168.4);
 * its button, which takes what it suggests into the block as the person's own, in a document the
 * answer with its note, in a one-ask item the choice and the note its Send carries (F168.2); the
 * work it offers on an action (F168.7); and Pilot's note on the document as a whole (F168.5). The
 * line it is once its block is answered is pilots-note.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import type { Block, TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { textsOf } from 'pilot-ui/testing/boxes';
import { classesIn, documentIn, inline, PITCH, TENT, trip, VAN } from '@/testing/document';
import { held } from 'pilot-ui/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { confirmation, done, item, option, PILOT, pilotsNote, work } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const WIND = 'The forecast for the weekend gives gusts of 60 km/h on the lake.';
const STAKES = 'Take the long stakes.';
const UNTAKEN = 'Pilot’s own note on this ask, not the writer’s';
const DIFFERS = 'Pilot’s note on Which tent? suggests another answer than recommended: answer it first';
const FERRY = 'The ferry runs on Sundays.';
const CARD = 'Booked with the club’s card.';
const BELL = 'A borrowed bell tent';
const FUEL = 'Find the cheapest station on the way';
const SITE = 'The campsite has moved its gate to the east road since the writer last went.';

/** The person's answer, as the next read has it. */
const mine = (over: Partial<Block>): Partial<Block> => ({ by: ADA, at: '2026-10-20T09:20:00Z', ...over });
const noted = (asked: Block, note: Parameters<typeof pilotsNote>[0]): Block => ({ ...asked, pilots_note: pilotsNote(note) });
/** An open item of one ask of its own, whose choice and words no other test's block shows. */
const oneAsk = (name: string, asked: Block, over: Partial<TimelineItem> = {}) =>
  item({ id: own(name), kind: asked.kind, body: [{ type: 'block', block: asked }], ...over });
/** An answer, and a Done, the record holds at once. */
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
const marked = () => vi.fn<TimelineWrites['done']>(() => Promise.resolve(kept()));

/** Pilot's note in a block, by its parts. */
function noteIn(block: Locator) {
  const part = (name: string) => block.getByTestId(`timeline.block.pilots-note.${name}`);
  return {
    root: block.getByTestId('timeline.block.pilots-note'),
    mark: part('mark'),
    text: part('text'),
    answer: part('answer'),
    note: part('note'),
    line: part('line'),
    toggle: part('toggle'),
    take: part('take'),
    offer: part('offer'),
    start: part('start'),
  };
}

describe('Pilot’s note on a block', () => {
  test('stands inside a block of a document that is the person’s, between its head and its controls: its triangle saying it is Pilot’s, its text, the answer it suggests and the note beside it; the head, the segment and the option’s Recommended as they were', async () => {
    const tentNote = { text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES, differs: true };
    const { root } = await boxOfItem(inline({ body: trip({ tent: noted(TENT, tentNote), van: noted(VAN, { suggested_note: CARD }) }) }));
    const { blockAt, segment } = documentIn(root);
    const tent = blockAt('D1');
    const note = noteIn(tent.root);

    expect(classesIn(tent.root)).toEqual(['block-head', 'pilot-note', 'block-controls']);
    await expect.element(note.mark).toHaveAttribute('title', UNTAKEN);
    await expect.element(note.mark).toHaveAttribute('data-late', 'false');
    await expect.element(note.text).toHaveTextContent(WIND);
    await expect.element(note.root).toMatchTextContent('Pilot would answer');
    await expect.element(note.answer).toHaveTextContent('Tunnel');
    await expect.element(note.note).toHaveTextContent(STAKES);
    await expect.element(note.toggle).not.toBeInTheDocument();
    await expect.element(tent.head.css('.pn-mark')).not.toBeInTheDocument();
    await expect.element(tent.head).not.toMatchTextContent('Pilot');
    await expect.element(tent.option('Dome').css('.rec')).toHaveTextContent('Recommended');
    await expect.element(tent.option('Tunnel')).not.toHaveClass('recommended');
    await expect.element(segment('D1')).toHaveAttribute('title', 'Which tent? · open');
    await expect.element(segment('D1')).not.toHaveClass('done');

    // A suggested note alone, on an action.
    const van = noteIn(blockAt('A1').root);
    await expect.element(van.text).not.toBeInTheDocument();
    await expect.element(van.answer).not.toBeInTheDocument();
    await expect.element(van.root).toMatchTextContent('Pilot would add');
    await expect.element(van.note).toHaveTextContent(CARD);

    // A block with no note of Pilot's shows nothing of it.
    await expect.element(blockAt('Q1').root).toBeVisible();
    await expect.element(noteIn(blockAt('Q1').root).root).not.toBeInTheDocument();
  });

  test('in a one-ask item stands at the top of its panel, which draws no head, and with its item done, under the head of its block opened, one line', async () => {
    const asked = noted(TENT, { text: WIND, suggested_answer: 'Tunnel', differs: true });
    const { screen, block: tent } = await boxOfItem(oneAsk('panel', asked));
    expect(classesIn(tent.root)).toEqual(['pilot-note', 'block-controls']);
    await expect.element(noteIn(tent.root).text).toHaveTextContent(WIND);
    await expect.element(noteIn(tent.root).answer).toHaveTextContent('Tunnel');

    await screen.unmount();
    const { block } = await sheetOf({ data: documentOf(oneAsk('panel', { ...asked, ...mine({ answer: 'Tunnel' }) }, { done: done({ by: ADA }) })) });
    const opened = block('D1').root;
    expect(classesIn(opened)).toEqual(['block-head', 'pilot-note one', 'block-controls']);
    await expect.element(noteIn(opened).line).toHaveTextContent('Pilot would have answered Tunnel');
  });

  test('shows on no block Pilot answered, and on no confirmation, on its card or opened', async () => {
    const settled = noted({ ...TENT, answer: 'Dome', by: PILOT, at: '2026-10-20T09:00:00Z' }, { text: WIND });
    // With no section of its own, whose line would stand in its place.
    const document = await boxOfItem(inline({ body: [{ type: 'block', block: settled }] }));
    const tent = document.block;
    await expect.element(tent.answered).toBeVisible();
    await expect.element(tent.who.getByTitle('Pilot')).toBeVisible();
    await expect.element(noteIn(tent.root).root).not.toBeInTheDocument();
    await document.screen.unmount();

    const push = oneAsk('push', noted(confirmation(), { text: WIND }), { kind: 'confirmation', title: 'Push the release?' });
    const card = await boxOfItem(push);
    await expect.element(card.block.yes).toBeVisible();
    await expect.element(noteIn(card.root).root).not.toBeInTheDocument();
    await card.screen.unmount();
    const { root, block } = await sheetOf({ data: documentOf(push) });
    await expect.element(block('C1').yes).toBeVisible();
    await expect.element(noteIn(root).root).not.toBeInTheDocument();
  });

  test('leaves the card of a larger document as it was', async () => {
    const { root } = await boxOfItem(inline({ body: trip({ tent: noted(TENT, { text: WIND, suggested_answer: 'Tunnel', differs: true }) }), word_count: 220 }));
    const card = root.getByTestId('timeline.item.card');
    await expect.element(card).toBeVisible();
    expect(textsOf(root.getByTestId('timeline.item.count'))).toEqual(['1 decision', '1 question', '1 action']);
    await expect.element(card).not.toMatchTextContent('Pilot');
    await expect.element(card.css('.pn-mark')).not.toBeInTheDocument();
  });
});

describe('Send answers and Pilot’s note', () => {
  /** *Send answers* and the dialog it asks in, on the trip by its asks, the van booked; `write` its send. */
  async function sending(name: string, asks: Parameters<typeof trip>[0]) {
    const id = own(name);
    const booked = { ...VAN, ...mine({ done: '2026-10-20T09:20:00Z' }) };
    const document = (over: Parameters<typeof trip>[0]) => inline({ id, body: trip({ van: booked, ...asks, ...over }) });
    const [answer, write] = [taken(), vi.fn(() => Promise.resolve())];
    const { screen, root, redraw } = await boxOfItem(document({}), { writes: writes({ answer, send: write }) });
    return {
      id,
      answer,
      write,
      redraw: (over: Parameters<typeof trip>[0]) => redraw(document(over)),
      ...documentIn(root),
      lines: screen.getByTestId('timeline.send-dialog.line'),
      confirm: screen.getByTestId('timeline.send-dialog.confirm'),
    };
  }

  test('waits on an open block Pilot’s note suggests another answer on, as on one with no recommendation, its tooltip naming the block, and sends once the person answers it', async () => {
    const asked = noted(TENT, { suggested_answer: 'Tunnel', differs: true });
    const { id, answer, write, redraw, blockAt, send, lines, confirm } = await sending('differs', { tent: asked });
    await expect.element(send).toBeDisabled();
    await expect.element(send).toHaveAttribute('title', DIFFERS);
    await expect.element(blockAt('D1').option('Dome').css('.rec')).toHaveTextContent('Recommended');

    await blockAt('D1').option('Tunnel').click();
    expect(answer.mock.calls).toEqual([[id, 'D1', { answer: 'Tunnel', note: undefined }]]);
    await redraw({ tent: { ...asked, ...mine({ answer: 'Tunnel' }) } });
    await expect.element(send).toBeEnabled();
    await expect.element(send).toHaveAttribute('title', 'Send the answers to Pilot');
    await send.click();
    await expect.element(lines).toHaveLength(1);
    await expect.element(lines).toHaveTextContent('Where do we pitch? · Lake Garda');
    await confirm.click();
    expect(write.mock.calls).toEqual([[id]]);
  });

  test('takes the recommendation where Pilot’s note suggests the same answer, and a note on a block with no recommendation changes nothing', async () => {
    const pitch = noted({ ...PITCH, default: null }, { suggested_answer: 'Lake Como' });
    const { id, answer, write, redraw, blockAt, send, lines, confirm } = await sending('agrees', {
      tent: noted(TENT, { text: WIND, suggested_answer: 'Dome' }),
      pitch,
    });
    await expect.element(send).toBeDisabled();
    await expect.element(send).toHaveAttribute('title', 'Answer every block that has no recommendation first');

    await blockAt('Q1').field.fill('Lake Como');
    await blockAt('Q1').send.click();
    expect(answer.mock.calls).toEqual([[id, 'Q1', { answer: 'Lake Como', note: undefined }]]);
    await redraw({ pitch: { ...pitch, ...mine({ answer: 'Lake Como' }) } });
    await expect.element(send).toBeEnabled();
    await send.click();
    await expect.element(lines).toHaveLength(1);
    await expect.element(lines).toHaveTextContent('Which tent? · Dome');
    await confirm.click();
    expect(write.mock.calls).toEqual([[id]]);
  });
});

describe('Taking Pilot’s note in a document', () => {
  test('answers the block as the person’s own, its note with it, until another answer, which has the note offer its own again', async () => {
    const answer = taken();
    const id = own('taken');
    const tent = noted(TENT, { text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES, differs: true });
    const document = (over: Partial<Block> = {}) => inline({ id, body: trip({ tent: { ...tent, ...over } }) });
    const { root, redraw } = await boxOfItem(document(), { writes: writes({ answer }) });
    const block = documentIn(root).blockAt('D1');
    const note = noteIn(block.root);

    await expect.element(note.take).toHaveTextContent('Take this answer');
    await expect.element(note.take).toHaveAttribute('title', expect.stringMatching(/its note with it/));
    await note.take.click();
    expect(answer.mock.calls).toEqual([[id, 'D1', { answer: 'Tunnel', note: STAKES }]]);

    await redraw(document(mine({ answer: 'Tunnel', note: STAKES })));
    await expect.element(block.answered).toBeVisible();
    await expect.element(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect.element(block.note).toHaveTextContent(STAKES);
    // Taken, the note is its line, and opened offers nothing more to take.
    await expect.element(note.line).toHaveTextContent('Pilot would have answered Tunnel');
    await note.toggle.click();
    await expect.element(note.answer).toBeVisible();
    await expect.element(note.take).not.toBeInTheDocument();

    // Another answer is the person's to give, and the note offers its own again.
    await block.option('Dome').click();
    expect(answer.mock.calls.slice(1)).toEqual([[id, 'D1', { answer: 'Dome', note: undefined }]]);
    await redraw(document(mine({ answer: 'Dome' })));
    await expect.element(block.option('Dome')).toHaveAttribute('data-chosen', 'true');
    await expect.element(note.take).toBeVisible();
  });

  test('with words no option has gives them as free words, Other’s row chosen with them', async () => {
    const answer = taken();
    const id = own('free words');
    const tent = noted({ ...TENT, ...mine({ answer: 'Dome' }) }, { suggested_answer: BELL });
    const { root, redraw } = await boxOfItem(inline({ id, body: trip({ tent }) }), { writes: writes({ answer }) });
    const block = documentIn(root).blockAt('D1');

    await noteIn(block.root).toggle.click();
    await noteIn(block.root).take.click();
    expect(answer.mock.calls).toEqual([[id, 'D1', { answer: BELL, note: undefined }]]);
    await redraw(inline({ id, body: trip({ tent: { ...tent, answer: BELL } }) }));
    await expect.element(block.other).toHaveAttribute('data-chosen', 'true');
    await expect.element(block.other).toMatchTextContent(BELL);
  });

  test('on a question has its field open on the answer, whatever was typed in it before, drawn again too', async () => {
    const readBack = held();
    const answer = vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept(readBack.promise)));
    const id = own('question');
    const pitch = noted(PITCH, { suggested_answer: 'Lake Como', suggested_note: FERRY, differs: true });
    const answered = inline({ id, body: trip({ pitch: { ...pitch, ...mine({ answer: 'Lake Como', note: FERRY }) } }) });
    const { screen, root, redraw } = await boxOfItem(inline({ id, body: trip({ pitch }) }), { writes: writes({ answer }) });
    const block = documentIn(root).blockAt('Q1');

    await block.field.fill('Somewhere by the water');
    await noteIn(block.root).take.click();
    expect(answer.mock.calls).toEqual([[id, 'Q1', { answer: 'Lake Como', note: FERRY }]]);
    // The screens read the answer back before the block takes another, its field drawn anew.
    await redraw(answered);
    readBack.resolve();
    await expect.element(block.answered).toBeVisible();
    await expect.element(block.field).toHaveValue('Lake Como');

    await screen.unmount();
    const again = await boxOfItem(answered);
    await expect.element(documentIn(again.root).blockAt('Q1').field).toHaveValue('Lake Como');
  });

  test('on an action puts a note alone in the paste-back, which takes the focus, the Done still the person’s', async () => {
    const write = marked();
    const id = own('action');
    const van = noted(VAN, { suggested_note: CARD });
    const { root, redraw } = await boxOfItem(inline({ id, body: trip({ van }) }), { writes: writes({ done: write }) });
    const block = documentIn(root).blockAt('A1');
    const note = noteIn(block.root);

    await expect.element(note.take).toHaveTextContent('Take this note');
    await note.take.click();
    await expect.element(block.paste).toHaveValue(CARD);
    await expect.element(block.paste).toHaveFocus();
    await expect.element(block.answered).not.toBeInTheDocument();
    expect(write).not.toHaveBeenCalled();
    const words = `${CARD} Pick it up on Friday.`;
    await block.paste.fill(words);
    await block.done.click();
    expect(write.mock.calls).toEqual([[id, 'A1', { note: words }]]);

    await redraw(inline({ id, body: trip({ van: { ...van, ...mine({ done: '2026-10-20T09:20:00Z', note: words }) } }) }));
    await expect.element(block.answered).toBeVisible();
    await expect.element(note.root).toHaveAttribute('data-line', 'true');
  });
});

describe('Taking Pilot’s note in a one-ask item', () => {
  test('on a decision chooses the answer and puts its note in the field its Send carries, which takes the focus, both the person’s to change and standing drawn again', async () => {
    const answer = taken();
    const asked = oneAsk('decision', noted(TENT, { text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES, differs: true }));
    const first = await boxOfItem(asked);
    const take = noteIn(first.block.root).take;

    await expect.element(first.block.noteField).not.toBeInTheDocument();
    await expect.element(take).toHaveAttribute('title', expect.stringMatching(/before you send it/));
    // Nothing is written: a write here fails the test.
    await take.click();
    await expect.element(first.block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect.element(first.block.noteField).toHaveValue(STAKES);
    await expect.element(first.block.noteField).toHaveFocus();
    await expect.element(first.block.send).toBeEnabled();
    await expect.element(first.root).toHaveAttribute('data-state', 'open');

    await first.block.option('Dome').click();
    await first.block.noteField.fill('');
    await expect.element(first.block.noteField).toBeVisible();
    const words = `${STAKES} And a mallet.`;
    await first.block.noteField.fill(words);

    await first.screen.unmount();
    const { block } = await boxOfItem(asked, { writes: writes({ answer }) });
    await expect.element(block.option('Dome')).toHaveAttribute('data-chosen', 'true');
    await expect.element(block.noteField).toHaveValue(words);
    await block.send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Dome', note: words }]]);
  });

  test('with words no option has opens Other with them, its field focused', async () => {
    const answer = taken();
    const asked = oneAsk('other', noted(TENT, { suggested_answer: BELL, differs: true }));
    const { block } = await boxOfItem(asked, { writes: writes({ answer }) });

    await noteIn(block.root).take.click();
    await expect.element(block.console).toBeVisible();
    await expect.element(block.consoleField).toHaveValue(BELL);
    await expect.element(block.consoleField).toHaveFocus();
    await expect.element(block.noteField).not.toBeInTheDocument();
    await block.send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: BELL, note: undefined }]]);
  });

  test('on a question puts the answer in its field, which takes the focus, and the note in the one its Send carries', async () => {
    const answer = taken();
    const asked = oneAsk('pitch', noted(PITCH, { suggested_answer: 'Lake Como', suggested_note: FERRY, differs: true }));
    const { block } = await boxOfItem(asked, { writes: writes({ answer }) });

    await noteIn(block.root).take.click();
    await expect.element(block.field).toHaveValue('Lake Como');
    await expect.element(block.field).toHaveFocus();
    await expect.element(block.noteField).toHaveValue(FERRY);
    expect(answer).not.toHaveBeenCalled();
    await block.send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'Q1', { answer: 'Lake Como', note: FERRY }]]);
  });

  test('on an action chooses the option, the note in the field its Send carries, which takes the focus', async () => {
    const answer = taken();
    const booking = { ...VAN, options: [option('Booked'), option('Not needed')] };
    const asked = oneAsk('van', noted(booking, { suggested_answer: 'Booked', suggested_note: CARD }));
    const { block } = await boxOfItem(asked, { writes: writes({ answer }) });

    await noteIn(block.root).take.click();
    await expect.element(block.act('Booked')).toHaveAttribute('data-chosen', 'true');
    await expect.element(block.paste).toHaveValue(CARD);
    await expect.element(block.paste).toHaveFocus();
    await expect.element(block.noteField).not.toBeInTheDocument();
    expect(answer).not.toHaveBeenCalled();
    await block.send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'A1', { answer: 'Booked', note: CARD }]]);
  });

  test('has nothing to take of a note that offers work, whose offer has its button', async () => {
    const { block } = await boxOfItem(oneAsk('fuel', noted(VAN, { suggested_note: CARD, offer: FUEL })));
    await expect.element(noteIn(block.root).note).toHaveTextContent(CARD);
    await expect.element(noteIn(block.root).start).toBeVisible();
    await expect.element(noteIn(block.root).take).not.toBeInTheDocument();
  });
});

test('Pilot’s offer on an action shows the work Pilot would do, a primary button that starts it, the job’s mark under the mouse; taken, Pilot’s job stands on the document, the note folds to its line saying the work started, and the action stays the person’s, unheld, with its Done', async () => {
  const [offer, write] = [vi.fn<TimelineWrites['offer']>(() => Promise.resolve()), marked()];
  const id = own('offer');
  const offered = { id: 7, text: 'The club’s van is booked that weekend.', offer: FUEL };
  const van = noted(VAN, offered);
  const { root, redraw } = await boxOfItem(inline({ id, body: trip({ van }) }), { writes: writes({ offer, done: write }) });
  const block = documentIn(root).blockAt('A1');
  const note = noteIn(block.root);
  const job = root.getByTestId('timeline.job');

  await expect.element(note.text).toHaveTextContent('The club’s van is booked that weekend.');
  await expect.element(note.root).toMatchTextContent('Work Pilot would do');
  await expect.element(note.offer).toHaveTextContent(FUEL);
  await expect.element(note.take).not.toBeInTheDocument();
  await expect.element(note.start).toHaveTextContent('Start a work item');
  await expect.element(note.start).toHaveClass('btn-primary');
  await expect.element(note.start).toHaveAttribute('title', 'Pilot puts a work item for this on the timeline; the action stays yours, with its Done');
  await expect.element(note.start.css(':scope > .starts-work > .job-glyph')).toHaveLength(1);
  await expect.element(job).not.toBeInTheDocument();

  await note.start.click();
  expect(offer.mock.calls).toEqual([[id, 'A1', 7]]);
  const started = { ...van, pilots_note: pilotsNote({ ...offered, offer_taken: true }) };
  const placed = { id: 'job', title: 'Starting the work offered on A1', work: work({ pilots_own: true, environment: null }) };
  await redraw(inline({ id, body: trip({ van: started }), job: placed }));
  await expect.element(note.root).toHaveAttribute('data-line', 'true');
  await expect.element(note.line).toHaveTextContent(`Started as a work item: ${FUEL}`);
  await expect.element(job).toMatchTextContent('Starting the work offered on A1');
  await expect.element(root.getByTestId('timeline.block.held')).not.toBeInTheDocument();
  await expect.element(block.answered).not.toBeInTheDocument();
  await expect.element(block.done).toBeEnabled();

  // Opened, it says the work started and offers nothing more to press.
  await note.toggle.click();
  await expect.element(note.root).toMatchTextContent('Started as a work item');
  await expect.element(note.offer).toHaveTextContent(FUEL);
  await expect.element(note.start).not.toBeInTheDocument();
  await note.toggle.click();

  // The Done is the person's still.
  await block.done.click();
  expect(write.mock.calls).toEqual([[id, 'A1', { note: undefined }]]);
  await redraw(inline({ id, body: trip({ van: { ...started, ...mine({ done: '2026-10-20T09:20:00Z' }) } }), job: placed }));
  await expect.element(block.answered).toBeVisible();
  await expect.element(note.line).toHaveTextContent(`Started as a work item: ${FUEL}`);
});

test('Pilot’s note on the document as a whole stands at an inline document’s top, and opened under its summary, before its text: the block’s box, its triangle saying it is Pilot’s note on the document', async () => {
  const noteOn = (root: Locator) => ({
    root: root.getByTestId('timeline.item.pilots-note'),
    mark: root.getByTestId('timeline.item.pilots-note.mark'),
    text: root.getByTestId('timeline.item.pilots-note.text'),
  });
  const site = inline({ summary: 'Three choices for the weekend.', pilots_note: pilotsNote({ text: SITE }) });
  const { screen, root } = await boxOfItem(site);
  const note = noteOn(root);

  expect(classesIn(root.getByTestId('timeline.item.document'))[0]).toBe('pilot-note doc');
  await expect.element(note.text).toHaveTextContent(SITE);
  await expect.element(note.mark).toHaveAttribute('title', 'Pilot’s own note on this document, not the writer’s');
  await expect.element(note.mark).toHaveAttribute('data-late', 'false');
  await expect.element(note.root.getByRole('button')).not.toBeInTheDocument();
  await expect.element(noteIn(documentIn(root).blockAt('D1').root).root).not.toBeInTheDocument();
  await screen.unmount();

  const { root: tab } = await sheetOf({ data: documentOf(site) });
  expect(classesIn(tab.getByTestId('overlay.body').css('.column')).slice(0, 3)).toEqual(['lead', 'pilot-note doc', 'sheet-doc']);
  await expect.element(noteOn(tab).text).toHaveTextContent(SITE);
  await expect.element(noteOn(tab).mark).toHaveAttribute('title', 'Pilot’s own note on this document, not the writer’s');
});
