/**
 * A confirmation's Yes and No (F22.2), drawn with what its block hands them: in a document of more
 * than one ask a press answers, No through its console, whose reason is the note (F22.3); in a
 * one-ask item a press only chooses and its Send answers (F32.3); and the spinner of an answer that
 * saves (F148).
 */

import { afterEach, describe, expect, test, vi } from 'vitest';
import { ConfirmAnswer } from '@/components/timeline/confirm-answer';
import type { Answer, Saving } from '@/hooks/use-answer';
import { useChoice } from '@/hooks/use-choice';
import type { Block } from '@/hooks/use-timeline';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';
import { Panel } from '@/testing/panel';
import { block } from '@/testing/timeline';

const PUSH = block({ id: 'C1', confirmation: true, proposal: 'Push the release' });
const SPINNER = '.lucide-loader-circle';

/** The confirmation `field`, drawn; `draw()` draws it again as its block does while an answer saves, and once it is saved. */
async function confirmation(field: string, { oneAsk = false } = {}) {
  const onAnswer = vi.fn<Answer>();
  function Confirm({ block, saving = null }: { block: Block; saving?: Saving | null }) {
    const choice = useChoice(field);
    return (
      <Panel solo={oneAsk}>
        <ConfirmAnswer
          field={field}
          block={block}
          bare={oneAsk}
          saving={saving}
          closed={false}
          opens={false}
          live={saving === null}
          settled={false}
          onAnswer={onAnswer}
          choice={oneAsk ? choice : null}
          starts={false}
        />
      </Panel>
    );
  }
  const screen = await mount(<Confirm block={PUSH} />);
  return {
    onAnswer,
    draw: (block: Block, saving: Saving | null = null) => screen.rerender(<Confirm block={block} saving={saving} />),
    yes: screen.getByTestId('timeline.confirm.yes'),
    no: screen.getByTestId('timeline.confirm.no'),
    send: screen.getByTestId('timeline.block.send'),
    console: screen.getByTestId('timeline.confirm.console'),
    reason: screen.getByTestId('timeline.confirm.console.field'),
    noSend: screen.getByTestId('timeline.confirm.console.send'),
    said: screen.getByTestId('timeline.block.said').css('.said'),
    note: screen.getByTestId('timeline.block.note'),
  };
}

test('A confirmation in a document is answered No through its button, with the reason its console takes as the note', async () => {
  const { no, noSend, reason, console, said, note, onAnswer, draw } = await confirmation('no/C1');
  await no.click();
  await expect.element(no).toHaveAttribute('aria-expanded', 'true');
  await expect.element(noSend).toHaveAttribute('title', 'Send No (Ctrl+Enter)');
  await expect.element(noSend).toBeEnabled();
  await reason.fill('Wait for the freeze to end.');
  await noSend.click();
  expect(onAnswer.mock.calls).toEqual([['No', { note: 'Wait for the freeze to end.', onSaved: expect.any(Function) }]]);

  // The console closes once the reason is saved: No takes answers again, and none reopens it.
  onAnswer.mock.calls[0][1]!.onSaved!();
  await draw({ ...PUSH, answer: 'No', note: 'Wait for the freeze to end.' });
  await expect.element(said).toHaveTextContent('No');
  await expect.element(note).toHaveTextContent('Wait for the freeze to end.');
  await expect.element(no).toBeEnabled();
  await expect.element(no).toHaveAttribute('aria-expanded', 'false');
  expect(console.query()).toBeNull();
});

describe('While its answer saves', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  test('a document’s Yes, a button with no icon, has the spinner at its start once it has waited', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { yes, onAnswer, draw } = await confirmation('yes/C1');
    expect(yes.css('svg').query()).toBeNull();
    await yes.click();
    expect(onAnswer.mock.calls).toEqual([['Yes']]);

    await draw(PUSH, { answer: 'Yes', note: null });
    // Read at once up to the spinner: a look of expect.element() that fails moves the fake clock.
    await advance(332);
    expect(yes.css('svg').query()).toBeNull();
    await advance(1);
    expect(yes.css(SPINNER).query()).not.toBeNull();
    // The words are the button's text, after it.
    expect(yes.element().firstChild).toBe(yes.css(SPINNER).element());
    await expect.element(yes.css(SPINNER)).toBeVisible();
    await expect.element(yes).toBeDisabled();

    await draw({ ...PUSH, answer: 'Yes' });
    expect(yes.css(SPINNER).query()).toBeNull();
    await expect.element(yes).toBeEnabled();
  });

  test('a one-ask item’s Send has the spinner, the block’s buttons standing disabled, the one chosen still chosen', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { yes, no, send, onAnswer, draw } = await confirmation('send/C1', { oneAsk: true });
    await yes.click();
    expect(onAnswer).not.toHaveBeenCalled();
    await send.click();
    expect(onAnswer.mock.calls).toEqual([['Yes', { onSaved: expect.any(Function) }]]);

    await draw(PUSH, { answer: 'Yes', note: null });
    await advance(332);
    expect(send.css('.lucide-send').query()).not.toBeNull();
    expect(send.css(SPINNER).query()).toBeNull();
    await advance(1);
    expect(send.css(SPINNER).query()).not.toBeNull();
    expect(send.css('.lucide-send').query()).toBeNull();
    await expect.element(send.css(SPINNER)).toBeVisible();
    await expect.element(send).toBeDisabled();
    await expect.element(yes).toBeDisabled();
    await expect.element(yes).toHaveAttribute('data-chosen', 'true');
    await expect.element(no).toBeDisabled();
    expect(yes.css(SPINNER).query()).toBeNull();
  });
});
