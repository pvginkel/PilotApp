/**
 * A decision's option rows and Other (F19), drawn with what its block hands them: the rows and where
 * an option's line stands in one (F19.2); in a document of more than one ask, where a press answers,
 * the row being saved (F148) and Other's console, which closes once its words are saved (F19.4); in
 * a one-ask item (F32.3), words an answer holds under another option's save, and Other's console
 * over a phone's keyboard.
 */

import { afterEach, describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { DecisionOptions } from '@/components/timeline/decision';
import type { Answer } from '@/hooks/use-answer';
import { useChoice } from '@/hooks/use-choice';
import type { Block } from '@/hooks/use-timeline';
import { boxOf } from '@/testing/boxes';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';
import { Panel } from '@/testing/panel';
import { block, option, PILOT } from '@/testing/timeline';

const TENTS = block({ options: [option('Dome', { text: 'up in five minutes' }), option('Tunnel')] });
const SPINNER = '.lucide-loader-circle';

interface Drawn {
  block: Block;
  /** The answer being saved; none while nothing is. */
  saving?: string;
}

/** The decision `field`, drawn; `draw()` draws it again as its block does while an answer saves, and once it is saved. */
async function decision(field: string, asked: Block, { oneAsk = false } = {}) {
  const onAnswer = vi.fn<Answer>();
  function Decision({ block, saving }: Drawn) {
    const choice = useChoice(field);
    return (
      <Panel solo={oneAsk}>
        <DecisionOptions
          field={field}
          block={block}
          chosen={saving ?? block.answer}
          saving={saving !== undefined}
          closed={false}
          live={saving === undefined}
          settled={false}
          onOpen={null}
          onAnswer={onAnswer}
          choice={oneAsk ? choice : null}
          starts={false}
        />
      </Panel>
    );
  }
  const screen = await mount(<Decision block={asked} />);
  const options = screen.getByTestId('timeline.block.option');
  return {
    onAnswer,
    draw: (block: Block, saving?: string) => screen.rerender(<Decision block={block} saving={saving} />),
    list: screen.css('.options'),
    options,
    dome: options.nth(0),
    tunnel: options.nth(1),
    other: screen.getByTestId('timeline.block.other'),
    console: screen.getByTestId('timeline.block.console'),
    words: screen.getByTestId('timeline.block.console.field'),
    consoleSend: screen.getByTestId('timeline.block.console.send'),
    send: screen.getByTestId('timeline.block.send'),
  };
}

test('A decision’s options are full-width rows of a label and its line, Recommended on the recommendation, Other last', async () => {
  const asked = { ...TENTS, options: [option('Dome', { text: 'up in five minutes', recommended: true }), option('Tunnel')] };
  const { list, options, dome, tunnel, other } = await decision('rows/D1', asked, { oneAsk: true });
  await expect.element(options).toHaveLength(2);
  await expect.element(dome.css('.label')).toHaveTextContent('Dome');
  await expect.element(dome.css('.desc')).toHaveTextContent('up in five minutes');
  await expect.element(dome.css('.rec')).toHaveTextContent('Recommended');
  await expect.element(dome).toHaveClass('recommended');
  await expect.element(tunnel.css('.label')).toHaveTextContent('Tunnel');
  expect(tunnel.css('.desc').query()).toBeNull();
  expect(tunnel.css('.rec').query()).toBeNull();
  await expect.element(other.css('.label')).toHaveTextContent('Other');
  await expect.element(other.css('.desc')).toHaveTextContent('Something else');
  expect([...list.element().children]).toEqual([dome.element(), tunnel.element(), other.element()]);
  for (const row of [dome, tunnel, other]) expect(boxOf(row).width).toBeCloseTo(boxOf(list).width, 0);
});

describe('An option’s line sits under its label, Recommended at the label’s end', () => {
  test.for([
    { on: 'a phone', width: 390, height: 844 },
    { on: 'a wide window', width: 1280, height: 720 },
  ])('on $on', async ({ on, width, height }) => {
    await page.viewport(width, height);
    const text = 'up in five minutes, and light enough to carry on the bike';
    const { dome } = await decision(`${on}/D1`, { ...TENTS, options: [option('Dome', { text, recommended: true })] }, { oneAsk: true });
    const [row, label, desc, rec] = [dome, dome.css('.label'), dome.css('.desc'), dome.css('.rec')].map(boxOf);
    expect(desc.top).toBeGreaterThanOrEqual(label.bottom - 1);
    expect(Math.abs(desc.left - label.left)).toBeLessThan(1);
    expect(rec.top).toBeLessThan(label.bottom);
    expect(rec.bottom).toBeGreaterThan(label.top);
    expect(rec.left).toBeGreaterThan(label.left);
    expect(row.right - rec.right).toBeLessThan(16);
  });
});

describe('In a document of more than one ask', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  test('the row pressed has the spinner at its end while it saves, chosen, the others faded', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { dome, tunnel, onAnswer, draw } = await decision('row/D1', TENTS);
    await tunnel.click();
    expect(onAnswer.mock.calls).toEqual([['Tunnel']]);

    await draw(TENTS, 'Tunnel');
    await advance(332);
    expect(tunnel.css(SPINNER).query()).toBeNull();
    await advance(1);
    // Read at once: a look of expect.element() that fails moves the fake clock.
    expect(tunnel.css(SPINNER).query()).not.toBeNull();
    expect(tunnel.element().lastElementChild).toBe(tunnel.css(SPINNER).element());
    await expect.element(tunnel.css(SPINNER)).toBeVisible();
    await expect.element(tunnel).toHaveClass('chosen');
    await expect.element(dome).toHaveClass('faded');
    await expect.element(dome).toBeDisabled();
    expect(dome.css(SPINNER).query()).toBeNull();

    await draw({ ...TENTS, answer: 'Tunnel' });
    await expect.element(tunnel).toHaveAttribute('data-chosen', 'true');
    expect(tunnel.css(SPINNER).query()).toBeNull();
    await expect.element(dome).toBeEnabled();
  });

  test('Other’s console closes once its words are saved, Other’s row then holding them', async () => {
    const { other, console, words, consoleSend, send, onAnswer, draw } = await decision('console/D1', TENTS);
    // A press answers: the block has no Send, and the console its own.
    expect(send.query()).toBeNull();
    await other.click();
    await expect.element(consoleSend).toBeDisabled();
    await words.fill('The van');
    await consoleSend.click();
    expect(onAnswer.mock.calls).toEqual([['The van', { onSaved: expect.any(Function) }]]);

    onAnswer.mock.calls[0][1]!.onSaved!();
    await draw({ ...TENTS, answer: 'The van' });
    await expect.element(other).toBeEnabled();
    await expect.element(other).toHaveAttribute('data-chosen', 'true');
    await expect.element(other.css('.desc')).toHaveTextContent('The van');
    expect(console.query()).toBeNull();
  });
});

describe('In a one-ask item', () => {
  test('an answer in free words stays in Other’s row, unchosen and faded, while another option saves', async () => {
    const answered = { ...TENTS, answer: 'The van, not a tent', by: PILOT, at: '2026-10-20T09:00:00Z' };
    const { tunnel, other, send, onAnswer, draw } = await decision('kept/D1', answered, { oneAsk: true });
    await expect.element(other).toHaveAttribute('data-chosen', 'true');
    await tunnel.click();
    await send.click();
    expect(onAnswer.mock.calls).toEqual([['Tunnel', { note: '', onSaved: expect.any(Function) }]]);

    await draw(answered, 'Tunnel');
    await expect.element(tunnel).toHaveClass('chosen');
    await expect.element(other.css('.desc')).toHaveTextContent('The van, not a tent');
    await expect.element(other).toHaveAttribute('data-chosen', 'false');
    await expect.element(other).toHaveClass('faded');
  });

  test('Other’s console stays above a phone’s keyboard while it is typed in, the block’s Send with it, and its words are the answer', async () => {
    await page.viewport(390, 844);
    const shelters = ['Dome', 'Tunnel', 'Tarp', 'Hammock', 'Bivvy', 'Cabin'].map((name) => option(name));
    const { other, console, words, send, onAnswer } = await decision('keyboard/D1', { ...TENTS, options: shelters }, { oneAsk: true });
    await other.click();
    await expect.element(words).toHaveFocus();
    // The keyboard opening: the page's viewport resizes its content to what the keyboard leaves.
    await page.viewport(390, 300);
    await expect.element(console).toBeInViewport({ ratio: 1 });
    await expect.element(send).toBeInViewport({ ratio: 1 });

    await words.fill('A tent from the neighbours');
    await send.click();
    expect(onAnswer.mock.calls).toEqual([['A tent from the neighbours', { note: '', onSaved: expect.any(Function) }]]);
  });
});
