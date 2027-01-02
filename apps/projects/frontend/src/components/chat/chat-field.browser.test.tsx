/**
 * The composer's field (chat-field.tsx, F44.1): each link of this stage's among its words a chip, the
 * thing's icon and its name, its cross leaving it out and nothing else with it; a paste's links chips
 * at the caret and the rest of it plain text; a link that names nothing, or what is gone, its words
 * again; a copy and a cut of its words their text, a chip's link among them; its text as Send writes
 * it, each chip the thing's link set apart from the words; its
 * width, which a chip never makes it scroll; and what Enter does in it, as the person has it (D508).
 * What a link names is the server's to say: that it draws
 * the chip, that the words outlive a reload and that the message sent carries the links is
 * tests/chat/discuss.spec.ts's, a paste of the browser's own among them.
 */

import { useState, type ComponentType } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { ChatField, textOf, ThingChip, type ChipProps } from '@/components/chat/chat-field';
import type { Thing } from '@/hooks/use-permalink';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { itemOf, readOf, thing } from '@/testing/things';

/** A link of this stage's to an item of a project. */
const linkTo = (item: string) => `${window.location.origin}/projects/camping/items/${item}`;
const LINK = linkTo('4-which-tent');
const DECISION = thing('item', 'items/4-which-tent', 'Which tent?', { item: itemOf(4, 'decision') });

/** Draws each chip as a link to `named`, or to nothing, whatever the link. */
const drawing = (named: Thing | null) =>
  function Chip(props: ChipProps) {
    return <ThingChip {...props} read={readOf(named, props.link)} />;
  };
/** Draws each chip under its link's own words. */
function WordsOfLink(props: ChipProps) {
  return <ThingChip {...props} read={readOf({ ...DECISION, name: props.link.split('/').at(-1)! }, props.link)} />;
}

/** The field in the composer's box, `width` wide, holding `words`, Enter breaking the line there or sending, by its parts. */
async function fieldOf(words: string, chip: ComponentType<ChipProps>, { width = 420, enterSends = false }: { width?: number | string; enterSends?: boolean } = {}) {
  const onSend = vi.fn();
  const told = vi.fn<(text: string) => void>();
  function Composing() {
    const [text, setText] = useState(words);
    const change = (next: string) => {
      told(next);
      setText(next);
    };
    return (
      <div className="composer" style={{ width }}>
        <div className="composer-column px-3.5">
          <div className="composer-box">
            <ChatField
              value={text}
              onChange={change}
              onSend={onSend}
              enterSends={enterSends}
              label="Message Pilot"
              placeholder="At your service"
              chip={chip}
              testId="chat.composer.field"
            />
          </div>
        </div>
      </div>
    );
  }
  const screen = await mount(<Composing />);
  const chips = screen.getByTestId('chat.composer.chip');
  return {
    screen,
    field: screen.getByTestId('chat.composer.field'),
    chips,
    labels: chips.getByTestId('chat.composer.chip.label'),
    crosses: chips.getByTestId('chat.composer.chip.remove'),
    /** Its text as it last told it, which Send writes. */
    words: () => told.mock.lastCall?.[0] ?? words,
    onSend,
  };
}

const linksOf = (chips: Locator) => chips.elements().map((chip) => (chip as HTMLElement).dataset.link);

/** Pastes at the caret, given as the browser gives a paste, whose own insertion must be refused. */
function paste(text: string, html = '') {
  const clipboardData = new DataTransfer();
  clipboardData.setData('text/plain', text);
  clipboardData.setData('text/html', html);
  const refused = !document.activeElement!.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }));
  expect(refused).toBe(true);
}

/** What a copy or a cut takes of what is selected, asked for as the browser asks for one, whose own must be refused. */
function taken(by: 'copy' | 'cut'): string {
  const clipboardData = new DataTransfer();
  const refused = !document.activeElement!.dispatchEvent(new ClipboardEvent(by, { clipboardData, bubbles: true, cancelable: true }));
  expect(refused).toBe(true);
  return clipboardData.getData('text/plain');
}

test('draws each link among its words as a chip where it stands, the thing’s icon, its name and a cross, “Leave it out”; the cross takes that chip out with the space after it, and nothing else, the focus in the field', async () => {
  const [dome, tunnel, tarp] = [linkTo('1-dome'), linkTo('2-tunnel'), linkTo('3-tarp')];
  const { field, chips, labels, crosses, words } = await fieldOf(`${dome} Dome, or ${tunnel} this one? Not ${tarp} at least.`, WordsOfLink);
  expect(linksOf(chips)).toEqual([dome, tunnel, tarp]);
  expect(textsOf(labels)).toEqual(['1-dome', '2-tunnel', '3-tarp']);
  await expect.element(field).toHaveTextContent('1-dome Dome, or 2-tunnel this one? Not 3-tarp at least.');
  await expect.element(chips.nth(1).css('svg')).toHaveLength(2);
  await expect.element(crosses.nth(1)).toHaveAttribute('title', 'Leave it out');

  await crosses.nth(1).click();
  await expect.element(chips).toHaveLength(2);
  expect(linksOf(chips)).toEqual([dome, tarp]);
  expect(textsOf(labels)).toEqual(['1-dome', '3-tarp']);
  expect(words()).toBe(`${dome} Dome, or this one? Not ${tarp} at least.`);
  await expect.element(field).toHaveTextContent('1-dome Dome, or this one? Not 3-tarp at least.');
  await expect.element(field).toHaveFocus();
});

test('a paste puts its plain text at the caret, each link of this stage’s in it a chip, another site’s its words, with none of its formatting; what is typed next follows it', async () => {
  const { field, chips, labels, words } = await fieldOf('', drawing(DECISION));
  await field.click();
  await userEvent.keyboard('Pilot: Thanks.{ArrowLeft>7/}');
  const pasted = `Is ${LINK}, settled? See https://example.com/tents.`;
  paste(pasted, `<b>Is</b> <a href="${LINK}">it</a> settled?`);

  await expect.element(chips).toHaveLength(1);
  await expect.element(chips).toHaveAttribute('data-link', LINK);
  await expect.element(labels).toHaveTextContent('Which tent?');
  expect(field.css('b, a').query()).toBeNull();
  expect(words()).toBe(`Pilot: ${pasted}Thanks.`);
  await userEvent.keyboard(' Ben: ');
  expect(words()).toBe(`Pilot: ${pasted} Ben: Thanks.`);
  await expect.element(field).toHaveTextContent('Pilot: Is Which tent?, settled? See https://example.com/tents. Ben: Thanks.');
});

test.each<[string, Thing | null]>([
  ['names nothing', null],
  ['names what is gone', { ...DECISION, gone: true }],
])('a pasted link that %s is its words again where it stood, and what is typed next follows the paste', async (_, named) => {
  const { field, chips, words } = await fieldOf('', drawing(named));
  await field.click();
  await userEvent.keyboard('Pilot: ');
  paste(`is ${LINK}, settled?`);
  await expect.element(chips).not.toBeInTheDocument();
  await userEvent.keyboard(' Thanks.');
  expect(words()).toBe(`Pilot: is ${LINK}, settled? Thanks.`);
  await expect.element(field).toHaveTextContent(`Pilot: is ${LINK}, settled? Thanks.`);
});

test('a copy and a cut of words with a chip among them give their text, the thing’s link in the chip’s place; the copy leaves them in the field, and the cut takes them out', async () => {
  const line = `Is ${LINK} settled?`;
  const { field, chips, words } = await fieldOf(`${line}\nBen asks.`, drawing(DECISION));
  await field.click();
  await userEvent.keyboard('{Control>}{Home}{/Control}{Shift>}{End}{/Shift}');

  expect(taken('copy')).toBe(line);
  await expect.element(chips).toHaveLength(1);
  await expect.element(field).toHaveTextContent('Is Which tent? settled? Ben asks.');

  expect(taken('cut')).toBe(line);
  await expect.element(chips).not.toBeInTheDocument();
  expect(words()).toBe('\nBen asks.');
  await expect.element(field).toHaveTextContent('Ben asks.');
});

describe('Its text, as Send writes it, sets a chip’s link apart from the words', () => {
  const chip = { link: LINK };
  test.each<[where: string, pieces: Parameters<typeof textOf>[0], text: string]>([
    ['by no space after `(` nor before `)`', ['See (', chip, ') now'], `See (${LINK}) now`],
    ['by no space more where one stands', ['See ', chip, ' now'], `See ${LINK} now`],
    ['by none before a comma that ends it', ['Is ', chip, ', settled?'], `Is ${LINK}, settled?`],
    ['by one before a word typed against it', ['See ', chip, 'too'], `See ${LINK} too`],
  ])('%s', (_, pieces, text) => {
    expect(textOf(pieces)).toBe(text);
  });

  test('typed and pasted in turn, the words typed after a chip standing after it', async () => {
    const { field, chips, words } = await fieldOf('', drawing(DECISION));
    await field.click();
    await userEvent.keyboard('See (');
    paste(LINK);
    await userEvent.keyboard(') now and ');
    paste(LINK);
    await userEvent.keyboard('too, not that.');
    await expect.element(chips).toHaveLength(2);
    expect(words()).toBe(`See (${LINK}) now and ${LINK} too, not that.`);
  });
});

test.each([
  ['at the side panel’s least width', 1200, 320],
  ['on a phone', 390, '100%'],
])('%s a chip at its start and a pasted one, of the longest name the cut allows, give it no horizontal scrollbar, each label ellipsized', async (_, across, width) => {
  // A name whose first 40 characters are as wide as the chip's label takes.
  const wide = 'WHICH WIDE MOUNTAIN TENT WE WANT FOR THE WHOLE WEEK BY THE LAKE';
  await page.viewport(across, 844);
  const { field, chips, labels } = await fieldOf(`${LINK} `, drawing({ ...DECISION, name: wide }), { width });
  await field.click();
  paste(LINK);
  await expect.element(chips).toHaveLength(2);
  expect(textsOf(labels)).toEqual([`${wide.slice(0, 40)}…`, `${wide.slice(0, 40)}…`]);
  const { scrollWidth, clientWidth } = field.element();
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  for (const label of labels.elements()) {
    expect(getComputedStyle(label).textOverflow).toBe('ellipsis');
    expect(label.scrollWidth).toBeGreaterThan(label.clientWidth);
  }
});

const [ENTER, SHIFT, CTRL, META] = ['{Enter}', '{Shift>}{Enter}{/Shift}', '{Control>}{Enter}{/Control}', '{Meta>}{Enter}{/Meta}'];

describe('Enter', () => {
  test.each([
    ['breaks the line and Ctrl+Enter sends', false, [ENTER, SHIFT], [CTRL, META]],
    ['sends where the person has it so, and Ctrl+Enter breaks the line', true, [SHIFT, CTRL, META], [ENTER]],
  ])('%s, Cmd+Enter as Ctrl+Enter, Shift+Enter a line either way', async (_, enterSends, breaks, sends) => {
    const { field, words, onSend } = await fieldOf('', drawing(DECISION), { enterSends });
    await field.click();
    for (const key of breaks) {
      await userEvent.keyboard(`Tent${key}peg`);
      expect(words()).toBe('Tent\npeg');
      expect(onSend).not.toHaveBeenCalled();
      await userEvent.clear(field);
    }
    for (const key of sends) {
      onSend.mockClear();
      await userEvent.keyboard('Tent');
      await userEvent.keyboard(key);
      expect(onSend).toHaveBeenCalledOnce();
      expect(words()).toBe('Tent');
      await userEvent.clear(field);
    }
  });

  test('with Ctrl breaks a line as the browser’s own does: at the caret, in front of a chip and behind one too, taken back by one undo, and with the caret in sight', async () => {
    const LINES = ['One', 'two', LINK, 'four', 'five'];
    const broken = async (key: string) => {
      const { screen, field, words } = await fieldOf(LINES.join('\n'), drawing(DECISION), { enterSends: true });
      const states: unknown[] = [];
      const press = async (keys: string) => {
        await userEvent.keyboard(keys);
        states.push([words(), Math.round(field.element().scrollTop)]);
      };
      await field.click();
      await userEvent.keyboard('{Control>}{Home}{/Control}{ArrowRight}');
      await press(key);
      await press('{Control>}z{/Control}');
      await userEvent.keyboard('{ArrowDown}{ArrowDown}{Home}');
      for (let line = 0; line < 5; line += 1) await press(key);
      await userEvent.keyboard('{End}');
      for (let line = 0; line < 3; line += 1) await press(key);
      await userEvent.keyboard('{Control>}{End}{/Control}');
      for (let line = 0; line < 3; line += 1) await press(key);
      await press('six');
      await screen.unmount();
      return states;
    };
    const byTheBrowser = await broken(SHIFT);
    const states = await broken(CTRL);
    expect(states).toEqual(byTheBrowser);
    expect(states[0]).toEqual([`O\nne\n${LINES.slice(1).join('\n')}`, 0]);
    expect(states[1]).toEqual([LINES.join('\n'), 0]);
  });

  test.each([true, false])('that ends an input method’s word sends nothing and breaks no line, where it sends %s', async (enterSends) => {
    const { field, onSend } = await fieldOf('', drawing(DECISION), { enterSends });
    await field.click();
    await userEvent.keyboard('Zelt');
    const press = (init: KeyboardEventInit) => field.element().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...init }));
    for (const modifier of [{}, { ctrlKey: true }]) {
      // As Chromium and Firefox tell of one, and as Safari does, with the input method's own key code.
      for (const ending of [{ isComposing: true, keyCode: 229 }, { isComposing: false, keyCode: 229 }]) expect(press({ ...modifier, ...ending })).toBe(true);
    }
    expect(onSend).not.toHaveBeenCalled();
    expect(press({ ctrlKey: !enterSends, keyCode: 13 })).toBe(false);
    expect(onSend).toHaveBeenCalledOnce();
  });
});
