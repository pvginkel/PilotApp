/**
 * An action's controls (F21), drawn with what its block hands them: a paste-back field and Done
 * (F21.1), or its options and Other (F21.2), a press answering in a document of more than one ask
 * and only choosing in a one-ask item (F32.3); what each sends, and how the answer reads while it
 * saves (F148) and once it is saved.
 */

import { afterEach, describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { ActionAnswer } from '@/components/timeline/action';
import type { Answer, Saving, Sent } from '@/hooks/use-answer';
import { useChoice } from '@/hooks/use-choice';
import type { Block } from '@/hooks/use-timeline';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';
import { Panel } from '@/testing/panel';
import { block, option, PILOT } from '@/testing/timeline';

const PLAIN = block({ id: 'A1', kind: 'action' });
const OPTIONED = block({ id: 'A1', kind: 'action', options: [option('Works'), option("Doesn't")] });

/** What the browser keeps unsent, by its field. */
const kept = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, unknown>;

/** The action `field`, drawn; `draw()` draws it again as its block does while an answer saves, and once it is saved. */
async function action(field: string, asked: Block, { oneAsk = false, closable = false } = {}) {
  const onAnswer = vi.fn<Answer>();
  const onDone = vi.fn<(sent: Sent) => void>();
  function Action({ block, saving = null }: { block: Block; saving?: Saving | null }) {
    const choice = useChoice(field);
    return (
      <Panel solo={oneAsk}>
        <ActionAnswer
          field={field}
          block={block}
          claimed
          saving={saving}
          closable={closable}
          closed={false}
          live={saving === null}
          settled={false}
          onAnswer={onAnswer}
          onDone={onDone}
          choice={oneAsk ? choice : null}
          starts={false}
        />
      </Panel>
    );
  }
  const screen = await mount(<Action block={asked} />);
  const acts = screen.getByTestId('timeline.block.act');
  return {
    onAnswer,
    onDone,
    draw: (block: Block, saving: Saving | null = null) => screen.rerender(<Action block={block} saving={saving} />),
    unmount: () => screen.unmount(),
    paste: screen.getByTestId('timeline.block.paste'),
    done: screen.getByTestId('timeline.block.done'),
    acts,
    works: acts.nth(0),
    other: screen.getByTestId('timeline.block.other'),
    console: screen.getByTestId('timeline.block.console'),
    words: screen.getByTestId('timeline.block.console.field'),
    consoleSend: screen.getByTestId('timeline.block.console.send'),
    send: screen.getByTestId('timeline.block.send'),
    said: screen.getByTestId('timeline.block.said').css('.said'),
  };
}

describe('An action without options', () => {
  test('is marked Done by Ctrl+Enter in its field, with a blank note when nothing was pasted back', async () => {
    const { paste, onDone, onAnswer } = await action('bare/A1', PLAIN);
    await paste.click();
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    expect(onDone.mock.calls).toEqual([[{ note: '', onSaved: expect.any(Function) }]]);
    expect(onAnswer).not.toHaveBeenCalled();
  });

  test('keeps its paste-back when drawn again, until its Done is saved', async () => {
    const left = await action('kept/A1', PLAIN);
    await left.paste.fill('It hums');
    await left.unmount();

    const { paste, done, onDone } = await action('kept/A1', PLAIN);
    await expect.element(paste).toHaveValue('It hums');
    await done.click();
    expect(onDone.mock.calls).toEqual([[{ note: 'It hums', onSaved: expect.any(Function) }]]);
    expect(kept()).toHaveProperty(['kept/A1/paste'], 'It hums');
    onDone.mock.calls[0][0].onSaved!();
    expect(kept()).not.toHaveProperty(['kept/A1/paste']);
  });
});

/** The reload on a new version waits for the words of a field without this mark (deployment-context-provider.tsx). */
const SURVIVES = 'data-survives-reload';

test('An action’s paste-back holds a reload on what is pasted in it where Pilot’s answer was opened to change, which the reload closes again, and else stands through one', async () => {
  const pilots = await action('overruled/A1', { ...OPTIONED, answer: 'Works', by: PILOT, at: '2026-10-20T09:00:00Z' }, { oneAsk: true, closable: true });
  await pilots.paste.fill('The bulb was loose');
  await expect.element(pilots.paste).toHaveValue('The bulb was loose');
  await expect.element(pilots.paste).not.toHaveAttribute(SURVIVES);
  await pilots.unmount();

  const open = await action('open/A1', OPTIONED, { oneAsk: true });
  await open.paste.fill('The bulb was loose');
  await expect.element(open.paste).toHaveAttribute(SURVIVES);
});

describe('While Done saves', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  test('it reads Done in its block, not boxed, Done standing disabled under it, its icon the spinner once it has waited', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { said, done, draw } = await action('saving/A1', PLAIN);
    expect(said.query()).toBeNull();
    await expect.element(done).toBeEnabled();

    await draw(PLAIN, { answer: null, note: null });
    // Read at once up to the spinner: a look of expect.element() that fails moves the fake clock.
    await advance(332);
    expect(done.css('.lucide-check').query()).not.toBeNull();
    expect(done.css('.lucide-loader-circle').query()).toBeNull();
    await advance(1);
    expect(done.css('.lucide-loader-circle').query()).not.toBeNull();
    expect(done.css('.lucide-check').query()).toBeNull();
    await expect.element(done.css('.lucide-loader-circle')).toBeVisible();
    await expect.element(done).toBeDisabled();
    await expect.element(said).toHaveTextContent('Done');
    await expect.element(said).not.toHaveClass('boxed');
  });
});

describe('An action with options in a document of more than one ask', () => {
  test('closes Other’s console once its words are saved', async () => {
    const { acts, works, send, other, words, consoleSend, console, said, onAnswer, draw } = await action('two-asks/A1', OPTIONED);
    // A press answers: the first option the primary, and the block has no Send.
    await expect.element(works).toHaveClass('btn-primary');
    await expect.element(acts.nth(1)).not.toHaveClass('btn-primary');
    expect(send.query()).toBeNull();

    await other.click();
    await words.fill('Half works');
    await consoleSend.click();
    expect(onAnswer.mock.calls).toEqual([['Half works', { note: '', onSaved: expect.any(Function) }]]);
    await draw(OPTIONED, { answer: 'Half works', note: null });
    await expect.element(said).toHaveTextContent('Half works');
    await expect.element(console).toBeVisible();

    onAnswer.mock.calls[0][1]!.onSaved!();
    await draw({ ...OPTIONED, answer: 'Half works' });
    await expect.element(said).toHaveTextContent('Half works');
    await expect.element(other).toBeEnabled();
    expect(console.query()).toBeNull();
  });

  test('closes Other’s console as an option is pressed, the words left in it answering nothing', async () => {
    const { works, other, words, console, said, onAnswer, draw } = await action('two-asks-option/A1', OPTIONED);
    await other.click();
    await words.fill('Half works');
    await expect.element(console).toBeVisible();
    await works.click();
    await expect.element(console).not.toBeInTheDocument();
    expect(onAnswer.mock.calls).toEqual([['Works', { note: '', onSaved: expect.any(Function) }]]);

    onAnswer.mock.calls[0][1]!.onSaved!();
    await draw({ ...OPTIONED, answer: 'Works' });
    await expect.element(said).toHaveTextContent('Works');
    await expect.element(other).toBeEnabled();
    expect(console.query()).toBeNull();
  });
});

test('An action’s Other in a one-ask item reads its words in its block, boxed, while they save, sent by Ctrl+Enter in its field', async () => {
  const { other, words, said, onAnswer, draw } = await action('worded/A1', OPTIONED, { oneAsk: true });
  await other.click();
  await words.fill('Half works');
  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(onAnswer.mock.calls).toEqual([['Half works', { note: '', onSaved: expect.any(Function) }]]);

  await draw(OPTIONED, { answer: 'Half works', note: null });
  await expect.element(said).toHaveTextContent('Half works');
  await expect.element(said).toHaveClass('boxed');
});
