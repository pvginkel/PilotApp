/**
 * What stands under a call's bar in the reader (reader-texts.tsx; F165.4), as drawn: a message with its time
 * and who sent it; the harness's lines and a tool call, each one line that opens, for the browser's search as
 * well; a call that started a sub-agent, which reads that conversation; and what failed, in the danger
 * colour. What came in with which call and in what words is reader-texts.test.ts's, a long text's fold
 * reader-folds.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import { textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { readerOf } from '@/testing/drawer';
import { person } from '@/testing/people';
import { at, call, conversation, event, lines, NO_DETAIL, result, shown, texts, tool, user } from '@/testing/reader';

/** The conversation of the calls `given`, the first of them call 1, each by its texts. */
const calling = (given: Parameters<typeof texts>[0][], events: Parameters<typeof call>[2][] = []) => ({
  calls: conversation(given.map((_, index) => call(index + 1, at(10 * index), events[index]))),
  texts: new Map(given.map((each, index) => [index + 1, texts({ ...each, call: index + 1 })])),
});

const sign = (of: Locator) => of.getByTestId('dashboard.transcript-sign');

describe('Under a call’s bar', () => {
  test('stands a brief with its time and no result of the call’s own tool, which stands whole on the next call with no message there; what followed the last call is under no other', async () => {
    const reader = await readerOf(calling([{ received: [user(5, 'brief', 'Sort the spices.')], sent: [tool('Read', { file_path: 'spices/list.md' }, result(9, lines(40)))] }, {}, { sent: [tool('Edit', { file_path: 'pantry/jars.md' }, result(25, 'The file was updated.'))] }]));
    const first = reader.texts('Call 1');
    await expect.element(reader.messages(first)).toBeVisible();
    await expect.element(reader.messages(first).css('time')).toHaveTextContent('09:31');
    expect(reader.results(first).query()).toBeNull();

    const second = reader.texts('Call 2');
    expect(reader.results(second).elements()).toHaveLength(1);
    await expect.element(reader.results(second)).toMatchTextContent(/line 40$/);
    expect(reader.messages(second).query()).toBeNull();

    await expect.element(reader.texts('Call 3').getByTestId('dashboard.reader.after')).toHaveTextContent('After the last call');
    expect(first.getByTestId('dashboard.reader.after').query()).toBeNull();
  });

  test('the harness’s entries are under one line, which opens to them', async () => {
    const attachment = (type: string, text: string) => shown({ kind: 'attachment', at: at(4), type, text });
    const reader = await readerOf(calling([{ received: [attachment('instructions', 'Ask before a jar is thrown out.'), attachment('date', 'Today is 12 November.')] }]));
    const harness = reader.harness(reader.texts('Call 1'));
    const entries = harness.getByTestId('dashboard.reader.harness.entry');
    await expect.element(harness.getByRole('button')).toHaveTextContent('Harness: instructions, date');
    await expect.element(entries.first()).not.toBeVisible();

    await harness.getByRole('button').click();

    await expect.element(entries.last()).toBeVisible();
    expect(textsOf(entries.css('.name'))).toEqual(['Instructions', 'Date']);
  });

  test('a tool call is one line, which a press opens to all it was given and closes; closed, the browser’s search finds that still, and opens it', async () => {
    const reader = await readerOf(calling([{ sent: [tool('Read', { file_path: 'spices/list.md' })] }]));
    const read = reader.tools(reader.texts('Call 1'));
    const line = read.getByRole('button');
    const given = read.getByText('file_path: spices/list.md');
    await expect.element(line).toHaveTextContent('Readspices/list.md');
    await expect.element(read.css('[hidden="until-found"]')).toHaveTextContent('file_path: spices/list.md');
    await expect.element(given).not.toBeVisible();
    await line.click();
    await expect.element(line).toHaveAttribute('aria-expanded', 'true');
    await expect.element(given).toBeVisible();
    await line.click();
    await expect.element(given).not.toBeVisible();

    read.css('[hidden="until-found"]').element().dispatchEvent(new Event('beforematch', { bubbles: true }));

    await expect.element(given).toBeVisible();
  });
});

test('A call that started a sub-agent carries the transcript’s sign on its line, whose words read that conversation and whose chevron opens what it was given', async () => {
  const reader = await readerOf(
    calling([{ sent: [tool('Read', { file_path: 'spices/list.md' })] }, { sent: [tool('Agent', { description: 'Find where the jars are counted', subagent_type: 'Explore' }, null, 'jars')] }]),
  );
  const agent = reader.tools(reader.texts('Call 2'));
  await expect.element(sign(agent)).toBeVisible();
  expect(sign(reader.tools(reader.texts('Call 1'))).query()).toBeNull();

  await agent.getByRole('button', { expanded: false }).click();
  await expect.element(agent.getByText('subagent_type: Explore', { exact: false })).toBeVisible();
  expect(reader.moves.read).not.toHaveBeenCalled();

  await agent.getByText('Find where the jars are counted').click();
  expect(reader.moves.read.mock.calls).toEqual([['jars', null, null]]);
});

test('A message a person sent in one of Pilot’s chats stands as theirs, their own words alone, with nothing over it, their name and their own avatar under it', async () => {
  const ada = { handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };
  const ben = { handle: 'ben', name: 'Ben Example', initials: 'BE', avatar_slot: 2 };
  const reader = await readerOf(
    calling([{ received: [user(5, 'person', 'Which spices run out first?', ada)] }, {}, { received: [user(25, 'person', 'And which do we buy most?', ben)] }]),
    person({ handle: 'cleo', name: 'Cleo Example', initials: 'CE', avatar_slot: 3 }),
  );
  for (const [name, words, who, initials, colour] of [
    ['Call 1', 'Which spices run out first?', 'Ada Example', 'AE', '1'],
    ['Call 3', 'And which do we buy most?', 'Ben Example', 'BE', '2'],
  ] as const) {
    const message = reader.messages(reader.texts(name));
    expect(message.elements()).toHaveLength(1);
    await expect.element(reader.words(message)).toHaveTextContent(words);
    expect(reader.sender(message).query()).toBeNull();
    await expect.element(message.getByTestId('dashboard.reader.message.person')).toHaveTextContent(who);
    const avatar = message.getByTitle(who);
    await expect.element(avatar).toHaveTextContent(initials);
    await expect.element(avatar).toHaveAttribute('data-colour', colour);
  }
});

describe('What failed', () => {
  const danger = () => cssColour('hsl(var(--destructive-text))');
  const colourOf = (locator: Locator) => getComputedStyle(locator.element()).color;

  test('is in the danger colour, on the bar of the call that asked for it and over the tool’s result, which says that it is an error', async () => {
    const reader = await readerOf(calling([{ sent: [tool('Bash', { command: 'python tally.py' }, result(5, 'Exit code 1', { error: true }))] }, {}]));
    const failed = reader.results(reader.texts('Call 2'));
    await expect.element(failed.css('.rd-head')).toHaveTextContent('ErrorBashpython tally.py');
    await expect.element(failed).toMatchTextContent('Exit code 1');
    expect(colourOf(reader.bar('Call 1').getByTestId('dashboard.reader.bar.wrong'))).toBe(danger());
    expect(colourOf(failed.css('.error'))).toBe(danger());
  });

  test('is a tool’s use that was denied too, its result an error', async () => {
    const reader = await readerOf(calling([{ sent: [tool('Bash', { command: 'python tally.py' }, result(5, 'It was not allowed.', { error: true }))] }, {}], [{ events: [event('denied', 'Tool use denied', { detail: { ...NO_DETAIL, tool: 'Bash', denial: 'rule' } })] }]));
    await expect.element(reader.results(reader.texts('Call 2')).css('.error')).toHaveTextContent('Error');
  });

  test('is a request in Claude Code’s own words, in the danger colour', async () => {
    const reader = await readerOf(calling([{}, { received: [shown({ kind: 'synthetic', at: at(9), text: 'API Error: 529 the kitchen is full' })] }]));
    const said = reader.texts('Call 2').getByTestId('dashboard.reader.said');
    await expect.element(said).toHaveTextContent('Claude Code API Error: 529 the kitchen is full');
    expect(colourOf(said)).toBe(danger());
  });
});
