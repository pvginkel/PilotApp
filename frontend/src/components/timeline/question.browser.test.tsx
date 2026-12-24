/**
 * A question's field and Send (F20), drawn with what its block hands them: the default its Send
 * gives while the field is empty (F20.1), the words it keeps until they are sent (F133), its height
 * by its lines (F115), the answer boxed beside its Send while it saves (F20.2, F148), and what in it
 * holds a reload on a new version.
 */

import { afterEach, expect, test, vi } from 'vitest';
import { QuestionAnswer } from '@/components/timeline/question';
import type { Answer, Saving } from '@/hooks/use-answer';
import type { Block } from '@/hooks/use-timeline';
import { boxOf } from '@/testing/boxes';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';
import { Panel } from '@/testing/panel';
import { block, PILOT } from '@/testing/timeline';

const LAKE = block({ id: 'Q1', kind: 'question' });

/** The question `field`, drawn; `save()` draws it as its block does while an answer saves. */
async function question(field: string, asked: Block = LAKE, { closable = false } = {}) {
  const onAnswer = vi.fn<Answer>();
  const drawn = (saving: Saving | null) => (
    <Panel solo>
      <QuestionAnswer
        field={field}
        block={asked}
        saving={saving}
        closable={closable}
        closed={false}
        live={saving === null}
        onAnswer={onAnswer}
        starts={false}
      />
    </Panel>
  );
  const screen = await mount(drawn(null));
  return {
    onAnswer,
    save: (answer: string) => screen.rerender(drawn({ answer, note: null })),
    unmount: () => screen.unmount(),
    field: screen.getByTestId('timeline.block.field'),
    send: screen.getByTestId('timeline.block.send'),
    said: screen.getByTestId('timeline.block.said').css('.said'),
  };
}

afterEach(() => {
  vi.useRealTimers();
});

test('reads “Default: …” from its default, which Send gives while the field is empty', async () => {
  const { field, send, onAnswer } = await question('default/Q1', { ...LAKE, default: 'Lake Garda' });
  await expect.element(field).toHaveAttribute('placeholder', 'Default: Lake Garda');
  await expect.element(field).toHaveValue('');
  await expect.element(send).toBeEnabled();
  await send.click();
  expect(onAnswer.mock.calls).toEqual([['Lake Garda', { note: '', onSaved: expect.any(Function) }]]);
});

test('boxes the answer in its field’s place while it saves, beside its Send, disabled, whose icon, Lucide’s send, is the spinner once it has waited', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  const { field, send, said, onAnswer, save } = await question('saving/Q1');
  await field.fill('The north shore');
  await expect.element(send.css('.lucide-send')).toBeVisible();
  await send.click();
  expect(onAnswer.mock.calls).toEqual([['The north shore', { note: '', onSaved: expect.any(Function) }]]);

  await save('The north shore');
  // Read at once up to the spinner: a look of expect.element() that fails moves the fake clock.
  await advance(332);
  expect(send.css('.lucide-send').query()).not.toBeNull();
  expect(send.css('.lucide-loader-circle').query()).toBeNull();
  await advance(1);
  expect(send.element().firstElementChild).toBe(send.css('.lucide-loader-circle').query());
  expect(send.css('.lucide-send').query()).toBeNull();
  await expect.element(send.css('.lucide-loader-circle')).toBeVisible();
  await expect.element(send).toBeDisabled();
  expect(field.query()).toBeNull();
  await expect.element(said).toHaveTextContent('The north shore');
  await expect.element(said).toHaveClass('boxed');
});

test('keeps what was typed when drawn again, until its Send is saved', async () => {
  const kept = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, unknown>;
  const left = await question('kept/Q1');
  await left.field.fill('Lake Como');
  expect(kept()).toHaveProperty(['kept/Q1/answer'], 'Lake Como');
  await left.unmount();

  const { field, send, onAnswer } = await question('kept/Q1');
  await expect.element(field).toHaveValue('Lake Como');
  await send.click();
  expect(onAnswer.mock.calls).toEqual([['Lake Como', { note: '', onSaved: expect.any(Function) }]]);
  onAnswer.mock.calls[0][1]!.onSaved!();
  expect(kept()).not.toHaveProperty(['kept/Q1/answer']);
});

test('grows its field from one line with what is typed, Send level with its foot', async () => {
  const { field, send } = await question('grows/Q1');
  const line = parseFloat(getComputedStyle(field.element()).lineHeight);
  const rest = boxOf(field).height;
  await field.fill('One\nTwo\nThree');
  await expect.poll(() => boxOf(field).height).toBeCloseTo(rest + 2 * line, 0);
  expect(boxOf(send).bottom).toBeCloseTo(boxOf(field).bottom, 0);
});

/** The reload on a new version waits for the words of a field without this mark (deployment-context-provider.tsx). */
const SURVIVES = 'data-survives-reload';

test('answered by Pilot and opened to change, holds a reload on the person’s words, never on Pilot’s answer as it was', async () => {
  const answered = { ...LAKE, answer: 'Lake Garda', by: PILOT, at: '2026-10-20T09:00:00Z' };
  const { field } = await question('overruled/Q1', answered, { closable: true });
  await expect.element(field).toHaveValue('Lake Garda');
  await expect.element(field).toHaveAttribute(SURVIVES);
  await field.fill('Lake Como');
  await expect.element(field).not.toHaveAttribute(SURVIVES);
  await expect.element(field).toHaveValue('Lake Como');
});
