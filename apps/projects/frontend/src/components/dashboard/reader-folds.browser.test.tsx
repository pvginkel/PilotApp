/**
 * The long texts of a conversation in the reader (reader-fold.tsx; F165.5, F154.7): each kind at its fold, its
 * height and its fade, opened in place from its title, its fade or its own control and folded again; a message
 * by the width it wraps in, also in a page hidden and shown again; what the browser's search finds in one
 * opened, the hit in sight; and one whose rest is on its way, growing where it stands as that comes. Where a
 * text parts and how the whole is put in its place are reader-folds.test.ts's and reader-whole.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page, userEvent, type Locator } from 'vitest/browser';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { dragLine, readerOf } from '@/testing/drawer';
import { at, call, conversation, lines, readingOf, result, shown, SPICES, texts, tool, user } from '@/testing/reader';

const LAST_SHOWN = 'Ride 6: 14 km along the canal';
const FIRST_HIDDEN = 'Ride 7: 15 km along the canal';
const CHAIN = 'the new chain went on after it';

/** A log of rides, a line a ride, its 700th naming the chain: 48,000 characters on 1,490 lines. */
const RIDES = Array.from({ length: 2_000 }, (_, ride) => `Ride ${ride + 1}: ${((ride + 1) % 37) + 8} km along the canal${ride + 1 === 700 ? `, and ${CHAIN}` : ''}`)
  .join('\n')
  .slice(0, 48_000);

const LOG = 'projects/bike-log/rides.md';

/** What the last line of the instructions' one line names, far past the lines it wraps to at its fold. */
const LAST_RULE = 'A ride in the rain counts twice';

const read = tool('Read', { file_path: LOG }, result(5, RIDES));

/** The log as the server gives it at first: its first 1,500 characters. */
const readAtFirst = shown(tool('Read', { file_path: LOG }, result(5, RIDES.slice(0, 1_500))).block, RIDES.length + LOG.length);

const NOTES = conversation([call(1, at(1)), call(2, at(20)), call(3, at(45))]);

/** The first call of the ride notes, which `reads` the log: before it one entry of the harness's, of one line. */
const opening = (reads: typeof read) =>
  texts({
    call: 1,
    received: [
      shown({ kind: 'attachment', at: at(0), type: 'instructions', text: `${'Keep the notes short, and write down what a ride was like. '.repeat(45)}${LAST_RULE}.` }),
      user(0, 'brief', 'Tidy the ride notes the last ride left.'),
    ],
    sent: [reads],
  });

const EDIT = texts({ call: 2, sent: [tool('Edit', { file_path: LOG }, result(21, 'The file was updated.'))] });

const WORDS = texts({
  call: 3,
  sent: [
    shown({
      kind: 'thinking',
      at: at(40),
      text: ['The log has every ride of the year.', 'Its distances add up, but for the week of the storm.', 'The chain was changed once, after ride 700.', 'The notes should say so, and nothing else of it.', 'Then the map is all that is left to add.'].join('\n'),
    }),
    shown({ kind: 'text', at: at(44), text: ['Each ride has its day, its distance and its map, as the log has them.', 'The chain stands beside the ride it was changed after.', 'Three rides kept, none dropped.'].join('\n\n') }),
  ],
});

/** The texts of the ride notes, the log whole, or as it is given. */
const notes = (reads = read) => new Map([opening(reads), EDIT, WORDS].map((each) => [each.call, each]));

const rideNotes = (given: Parameters<typeof readerOf>[0] = {}) => readerOf({ name: 'Tidy the ride notes', calls: NOTES, texts: notes(), ...given });

const CHAT = conversation([call(1, at(1)), call(2, at(20)), call(3, at(45))]);

const LAST_SHELF = 'The fennel on the last shelf is all that needs no buying.';

/** An agent's long answer, a paragraph a shelf. */
const SHELVES = ['Cumin and sumac run out first, by the notes. Shelf by shelf:', ...Array.from({ length: 39 }, (_, shelf) => `**Shelf ${shelf + 1}** has ${((shelf + 1) % 7) + 3} jars, of which ${((shelf + 1) % 3) + 1} would not last the month.`), LAST_SHELF].join('\n\n');

const says = (text: string) => shown({ kind: 'text', at: at(19), text });

/** The chat's first call reads its notes; its last draws in a line of two million characters, cut at the first of them. */
const ASKED = texts({ call: 1, received: [user(0, 'person', 'Which spices run out first?')], sent: [tool('Read', { file_path: 'notes.md' }, result(5, lines(12)))] });
const PASTED = texts({ call: 3, received: [shown(user(40, 'person', 'All the jars, one by one. '.repeat(60).slice(0, 1_500)).block, 2_000_001)], sent: [says('That is a long list.')] });

/** The texts of a chat on the spices, whose second call answers in the words `answer`. */
const chat = (answer: ReturnType<typeof says>) => new Map([ASKED, texts({ call: 2, sent: [answer] }), PASTED].map((each) => [each.call, each]));

type Reader = Awaited<ReturnType<typeof readerOf>>;

/** The log the first call read, under the second. */
const log = (reader: Reader): Locator => reader.results(reader.texts('Call 2'));

/** A low window that is no phone's, the drawer half of it. */
async function lowWindow(): Promise<void> {
  await page.viewport(1600, 420);
  await commands.desktopScreen();
}

/** The conversation scrolled to `top`, once the page has heard of it. */
async function scrollTo(reader: Reader, top: number): Promise<void> {
  const box = reader.conversation.element();
  const heard = new Promise((done) => box.addEventListener('scroll', done, { once: true }));
  box.scrollTop = top;
  await heard;
}

const toItsEnd = (reader: Reader) => scrollTo(reader, reader.conversation.element().scrollHeight);

/** Two frames, in which the reader has heard that something grew, and brought back what that moved. */
const twoFrames = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));

/** That the first `words` of the conversation still stand where they `stood`: to the pixel, a line's height being half of one. */
async function stands(reader: Reader, words: string, stood: number): Promise<void> {
  await twoFrames();
  expect(Math.abs(reader.wordsAt(words)!.top - stood)).toBeLessThanOrEqual(1);
}

describe('A long text', () => {
  test('shows its first lines, by its kind, and fades out at its foot, with no scrollbar, opened in place from its title and its fade; a short one shows whole and opens nothing', async () => {
    await page.viewport(1600, 900);
    const reader = await rideNotes();
    const given = log(reader);
    const title = reader.foldTitle(given);
    await expect.element(title).toHaveTextContent(`Read${LOG}1,490 lines`);
    expect(title.element().getAttribute('aria-expanded')).toBe('false');
    expect(reader.foldBox(given)).toEqual({ height: 108, scrolls: false });
    expect(reader.wordsAt(LAST_SHOWN)).toMatchObject({ inSight: true });
    await expect.element(given.getByText(CHAIN, { exact: false })).not.toBeVisible();

    // Its fade is where its last lines are, under the pointer there, and opens it where it stands.
    const stood = reader.wordsAt(LAST_SHOWN)!.top;
    await reader.fade(given).click();
    await expect.element(title).toHaveAttribute('aria-expanded', 'true');
    expect(reader.fade(given).query()).toBeNull();
    await expect.element(given.getByText(CHAIN, { exact: false })).toBeVisible();
    await stands(reader, LAST_SHOWN, stood);
    expect(reader.wordsAt(FIRST_HIDDEN)).toMatchObject({ inSight: true });
    const open = reader.foldBox(given);
    expect(open.height).toBeGreaterThan(1_490 * 18 - 1);
    expect(open.scrolls).toBe(false);
    await title.click();
    await expect.element(given.getByText(CHAIN, { exact: false })).not.toBeVisible();
    expect(reader.foldBox(given).height).toBe(108);
    await title.click();
    await expect.element(given.getByText(CHAIN, { exact: false })).toBeVisible();
    await title.click();

    // Its thinking shows three lines, and what an edit answered is short.
    const last = reader.texts('Call 3');
    const thinking = reader.thinking(last);
    expect(reader.foldBox(thinking).height).toBe(63);
    await expect.element(thinking.getByText('Then the map is all that is left', { exact: false })).not.toBeVisible();
    await reader.foldTitle(thinking).click();
    await expect.element(thinking.getByText('Then the map is all that is left', { exact: false })).toBeVisible();
    await expect.element(reader.results(last).css('.rd-head')).toHaveTextContent(`Edit${LOG}`);
    expect(reader.foldTitle(reader.results(last)).query()).toBeNull();
    expect(reader.fade(reader.results(last)).query()).toBeNull();

    // An entry folds by the lines its one long line wraps to.
    const harness = reader.harness(reader.texts('Call 1'));
    await harness.getByRole('button').first().click();
    const entry = harness.getByTestId('dashboard.reader.harness.entry');
    await expect.element(reader.foldTitle(entry)).toHaveTextContent('Instructions');
    expect(reader.foldBox(entry).height).toBe(54);
    await reader.fade(entry).click();
    await expect.element(reader.foldTitle(entry)).toHaveAttribute('aria-expanded', 'true');
    expect(reader.foldBox(entry).height).toBeGreaterThan(500);
  });

  test('opens under what the person reads of it, its title out of sight as well', async () => {
    await lowWindow();
    const reader = await rideNotes();
    const given = log(reader);
    await expect.element(reader.fade(given)).toBeInTheDocument();
    await scrollTo(reader, reader.conversation.element().scrollTop + reader.fromTop(given) + 50);
    await expect.poll(() => reader.fromTop(given)).toBeLessThan(-40);
    const stood = reader.wordsAt(LAST_SHOWN)!.top;

    await reader.fade(given).click();

    await expect.element(given.getByText(CHAIN, { exact: false })).toBeVisible();
    await expect.poll(() => reader.wordsAt(FIRST_HIDDEN)!.inSight).toBe(true);
    await stands(reader, LAST_SHOWN, stood);
  });
});

/** The spices, their first call's brief one paragraph of 380 characters. */
const BRIEF =
  'Sort the spices by how often the recipes use them, the common ones in front, where a cook at the stove reaches them. Label the jars that have none, by their smell where you know it, and put the others by the baking shelf for a cook who does. No jar is thrown out before somebody was asked, and what no recipe has asked for this year goes on the top shelf, in the order it stands in now.';
const BRIEFED = new Map([...SPICES.texts, [1, texts({ call: 1, received: [user(5, 'brief', BRIEF)] })]]);

test('A message folds where it wraps past its first lines in the drawer’s width, and shows whole in a wider one; its control opens it and folds it, its head back in sight', async () => {
  await lowWindow();
  const reader = await readerOf({ texts: BRIEFED });
  const message = reader.messages(reader.texts('Call 1'));
  await expect.element(message).toBeVisible();
  expect(reader.toggle(message).query()).toBeNull();

  // Dragged as narrow as it goes, 380 characters take more than eight lines.
  await dragLine(reader.divider, 700);
  await expect.element(reader.toggle(message)).toHaveAccessibleName('Show all');
  expect(reader.fade(message).elements()).toHaveLength(1);
  expect(reader.foldBox(message)).toEqual({ height: 192, scrolls: false });
  await reader.toggle(message).click();
  await expect.element(reader.toggle(message)).toHaveAccessibleName('Fold');
  const { height } = reader.foldBox(message);
  expect(height).toBeGreaterThan(192);

  // Its control at its foot, its head out of sight above.
  await scrollTo(reader, height);
  expect(reader.fromTop(message)).toBeLessThan(-100);
  await reader.toggle(message).click();
  await expect.poll(() => reader.fromTop(message)).toBeGreaterThan(0);
  expect(reader.fromTop(message)).toBeLessThan(60);
  expect(reader.foldBox(message).height).toBe(192);

  await dragLine(reader.divider, -700);
  await expect.poll(() => reader.toggle(message).query()).toBeNull();
  expect(reader.fade(message).query()).toBeNull();
});

test('In a page hidden and shown again a message is folded as it was, or as it wraps in the width another window gives it, and one that came meanwhile as it wraps', async () => {
  await lowWindow();
  const reader = await readerOf({ texts: BRIEFED });
  await dragLine(reader.divider, 700);
  const message = reader.messages(reader.texts('Call 1'));
  await expect.element(reader.toggle(message)).toHaveAccessibleName('Show all');
  const fade = reader.fade(message).element();
  await hidePage();
  expect(reader.fade(message).query()).toBe(fade);
  await showPage();
  await twoFrames();
  expect(reader.fade(message).query()).toBe(fade);

  // The first call's brief gives way to a short one, and comes again as the page is hidden.
  await reader.draw({ texts: SPICES.texts });
  expect(reader.toggle(message).query()).toBeNull();
  await hidePage();
  await reader.draw({ texts: BRIEFED });
  await showPage();
  await expect.element(reader.toggle(message)).toHaveAccessibleName('Show all');

  // The drawer keeps its share of the window, and has room for the brief in one three times as wide.
  await hidePage();
  await page.viewport(4800, 420);
  await commands.desktopScreen();
  await showPage();
  await expect.poll(() => reader.toggle(message).query()).toBeNull();
  expect(reader.fade(message).query()).toBeNull();
});

describe('The browser’s search', () => {
  /** The browser's search gone to the first `words` on the page: by a link to a fragment of its text, which finds what the search does and shows it in the same way, where a test cannot type in the search's own box. */
  async function search(words: string): Promise<void> {
    const fragment = encodeURIComponent(words).replaceAll('-', '%2D');
    const link = Object.assign(document.createElement('a'), { href: `#:~:text=${fragment}`, textContent: 'Search' });
    link.style.cssText = 'position: fixed; top: 0; left: 0; z-index: 9999';
    document.body.append(link);
    await page.elementLocator(link).click();
    link.remove();
  }

  test('opens a result where what it finds is past its first lines, and goes there', async () => {
    await lowWindow();
    const reader = await rideNotes();
    const given = log(reader);
    await expect.element(reader.foldTitle(given)).toHaveAttribute('aria-expanded', 'false');
    // Read further down, what is found is above the place read.
    await toItsEnd(reader);
    await expect.poll(() => reader.fromTop(reader.fade(given))).toBeLessThan(-32);

    await search(CHAIN);

    await expect.element(reader.foldTitle(given)).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(() => reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });
  });

  test('in its own box opens a text and goes to the hit in one step, where a link’s takes two: the hit stays in sight', async () => {
    await lowWindow();
    const reader = await rideNotes();
    const given = log(reader);
    await expect.element(reader.foldTitle(given)).toHaveAttribute('aria-expanded', 'false');
    await toItsEnd(reader);
    await expect.poll(() => reader.fromTop(reader.fade(given))).toBeLessThan(-32);

    const past = given.css('[hidden="until-found"]').element();
    past.dispatchEvent(new Event('beforematch', { bubbles: true }));
    const box = reader.conversation.element();
    const hit = document.createRange();
    hit.setStart(past.firstChild!, past.textContent!.indexOf(CHAIN));
    box.scrollTop += hit.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 2;

    await expect.poll(() => reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });
    await twoFrames();
    expect(reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });
  });

  test('opens the harness’s closed line, and the entry under it whose first line is cut off where it wraps, and goes there', async () => {
    await lowWindow();
    const reader = await rideNotes();
    const harness = reader.harness(reader.texts('Call 1'));
    await expect.element(harness.getByRole('button').first()).toHaveAttribute('aria-expanded', 'false');

    await search(LAST_RULE);

    await expect.element(harness.css('.rd-row')).toHaveAttribute('aria-expanded', 'true');
    await expect.element(reader.foldTitle(harness)).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(() => reader.wordsAt(LAST_RULE)).toMatchObject({ inSight: true });
  });
});

describe('A text whose rest is on its way', () => {
  test('ends on an ellipsis with its size in characters, and says once open that it loads the rest; that comes where it stands, the place read under it held', async () => {
    await lowWindow();
    const reader = await rideNotes({ texts: notes(readAtFirst), busy: true });
    const given = log(reader);
    await reader.foldTitle(given).click();
    await expect.element(reader.rest).toHaveTextContent('Loading the rest…');
    await expect.element(reader.foldTitle(given)).toMatchTextContent(/48,000 characters$/);
    await expect.element(given).toMatchTextContent(/ …/);
    const box = reader.conversation.element();
    await scrollTo(reader, box.scrollHeight - box.clientHeight - 150);
    const last = reader.results(reader.texts('Call 3'));
    const stood = reader.fromTop(last);
    expect(box.getAttribute('aria-busy')).toBe('true');

    await reader.draw({ texts: new Map([...notes(readAtFirst), [1, opening(read)]]), busy: false });

    await expect.element(reader.foldTitle(given)).toMatchTextContent(/1,490 lines$/);
    expect(reader.rest.query()).toBeNull();
    await expect.element(given.getByText(CHAIN, { exact: false })).toBeVisible();
    await expect.poll(() => Math.abs(reader.fromTop(last) - stood)).toBeLessThanOrEqual(1);
  });

  test('leaves the agent’s words whole, with nothing to open', async () => {
    const reader = await readerOf({ calls: CHAT, texts: chat(says(SHELVES)) });
    await expect.element(reader.texts('Call 2').css('.rd-says')).toMatchTextContent(LAST_SHELF);
    expect(reader.fade(reader.texts('Call 2')).elements()).toHaveLength(1);
  });

  test('of the agent’s words, where each comes as it opens, is asked for by their Show all, from the keyboard too, and by nothing else, and comes where they stand', async () => {
    await lowWindow();
    const reader = await readerOf({ calls: CHAT, texts: chat(shown(says(SHELVES.slice(0, 1_500)).block, SHELVES.length)), reading: readingOf({ whole: false, characters: 2_100_000 }) });
    const answer = reader.texts('Call 2').css('.rd-says');
    await expect.element(answer).toMatchTextContent('Shelf 22');
    expect(answer.element().textContent).not.toContain(LAST_SHELF);
    expect(reader.fade(reader.messages(reader.texts('Call 3'))).elements()).toHaveLength(1);
    const all = answer.getByRole('button', { name: 'Show all' });
    (all.element() as HTMLElement).focus();
    // The focus has scrolled the conversation, which hears of it a frame later.
    await twoFrames();
    expect(reader.wordsAt('Shelf 22')).toMatchObject({ inSight: true });
    const stood = reader.wordsAt('Shelf 22')!.top;
    expect(reader.ask).not.toHaveBeenCalled();

    await userEvent.keyboard('{Enter}');

    expect(reader.ask.mock.calls).toEqual([[{ call: 2, part: 'sent', index: 0 }]]);
    await reader.draw({ texts: chat(says(SHELVES)) });
    await expect.element(answer).toMatchTextContent(LAST_SHELF);
    expect(all.query()).toBeNull();
    await stands(reader, 'Shelf 22', stood);
  });
});
