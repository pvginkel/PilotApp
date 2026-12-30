/**
 * Create project at the end of a draft's definition chat (F48; D119): none while the head gives a
 * reason, and once it gives none a box, the last thing in the chat, its button above its line on a
 * phone, never a disabled one. Pressed, it asks first, in the app's one question (F67.1), its act
 * Create project in the primary with the job's mark under the mouse (F59.3); Cancel, Esc and a press
 * outside only dismiss it, and one standing as Pilot starts writing goes with the button. A chat that
 * did not load has no box (F113). The box's own look is ready-box.browser.test.tsx's, the reasons are
 * backend/tests/services/project/test_project_draft_create.py's, and that the button comes live once
 * Pilot's turn ends, and creates the project, is tests/projects/create-project.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, onTestFinished, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { Chats } from '@/components/chat/project-chat';
import { CreateReady } from '@/components/projects/create-project';
import { boxOf } from 'pilot-ui/testing/boxes';
import { Transcript } from '@/testing/chat';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const HOW = 'Hand the project to Pilot: it sets it up and starts the plan';

interface Given extends Partial<ComponentProps<typeof CreateReady>> {
  read?: ComponentProps<typeof Chats>['read'];
}

/** Creating is the test's own call: one that is not to come fails the test. */
const unexpected = (): Promise<never> => {
  console.error('The project was created');
  return Promise.reject(new Error('The project was created'));
};

const chat = ({ read = 'read', refusal = null, onCreate = unexpected }: Given) => (
  <>
    <ShellKeys />
    <Transcript home="feed" width="100%">
      <Chats read={read} end={<CreateReady refusal={refusal} onCreate={onCreate} />}>
        <p data-testid="reply">I drafted the trip; where you sleep is still open.</p>
      </Chats>
    </Transcript>
  </>
);

/** The definition chat by its parts, drawn again as the head or the chat is read. */
async function definitionChat(given: Given = {}) {
  const screen = await mount(chat(given));
  const [button, ask] = ['project.create', 'project.create-ask'].map((testId) => screen.getByTestId(testId));
  return {
    redraw: (next: Given) => screen.rerender(chat(next)),
    column: screen.getByTestId('chat'),
    reply: screen.getByTestId('reply'),
    field: screen.getByRole('textbox'),
    send: screen.getByRole('button', { name: 'Send' }),
    ready: screen.getByTestId('project.create-ready'),
    line: screen.getByTestId('project.create-ready.line'),
    button: button!,
    ask: { root: ask!, yes: screen.getByTestId('project.create-ask.yes'), cancel: screen.getByTestId('project.create-ask.cancel') },
    failed: screen.getByTestId('chat.failed'),
  };
}

test('shows at the definition chat’s end only once the project can be created: none while nothing is drafted, while Pilot writes or while the draft names no slug', async () => {
  const { redraw, column, reply, ready, line, button } = await definitionChat({ refusal: 'nothing is drafted' });
  for (const refusal of ['nothing is drafted', 'Pilot is writing', 'the draft names no slug'] as const) {
    await redraw({ refusal });
    await expect.element(reply).toBeVisible();
    expect(ready.query()).toBeNull();
    expect(button.query()).toBeNull();
  }

  await redraw({ refusal: null });
  await expect.element(button).toHaveTextContent('Create project');
  await expect.element(button).toBeEnabled();
  await expect.element(button).toHaveAttribute('title', HOW);
  await expect.element(line).toHaveTextContent('The project is ready to be created.');
  expect(column.element().lastElementChild).toBe(ready.element());
});

test('stands on a phone centred in its box, its button above its line', async () => {
  await page.viewport(390, 844);
  const { ready, button, line } = await definitionChat();
  await expect.element(button).toBeVisible();
  const [box, act, words] = [ready, button, line].map(boxOf);
  expect(act!.bottom).toBeLessThanOrEqual(words!.top);
  for (const each of [act!, words!]) expect(Math.abs(each.left + each.width / 2 - (box!.left + box!.width / 2))).toBeLessThan(1);
});

test('asks first in the one question under it, its act Create project in the primary with the job’s mark, the button only asking; Cancel, Esc and a press outside only dismiss it, the focus back on the button', async () => {
  const { field, send, ready, button, ask } = await definitionChat();
  // Send enabled under the question, so that a press through its layer would be heard.
  await field.fill('A line the question keeps from Send.');
  await expect.element(send).toBeEnabled();
  // The button only asks: under the mouse its plus stays.
  await button.hover();
  expect(button.css('.job-glyph').query()).toBeNull();
  await expect.element(button.css('.lucide-plus')).toBeVisible();
  await expect.element(button).toHaveAttribute('aria-expanded', 'false');

  await button.click();
  await expect.element(ask.root).toHaveTextContent('Create projectCancel');
  await expect.element(ask.yes).toHaveClass('btn-primary');
  await expect.element(ask.yes).toHaveAttribute('title', HOW);
  await expect.element(ask.cancel).toHaveFocus();
  await expect.element(button).toHaveAttribute('aria-expanded', 'true');
  expect(boxOf(ask.root).top).toBeGreaterThanOrEqual(boxOf(button).bottom);
  // Its act places the setup, Pilot's work: under the mouse its plus gives way to the job's mark (F59.3).
  await ask.yes.hover();
  await expect.element(ask.yes.css('.job-glyph')).toBeVisible();
  await expect.element(ask.yes.css('.lucide-plus')).not.toBeVisible();

  const heard = vi.fn();
  document.addEventListener('click', heard);
  onTestFinished(() => document.removeEventListener('click', heard));
  for (const dismiss of [
    () => ask.cancel.click(),
    () => userEvent.keyboard('{Escape}'),
    // The composer's Send, under the layer.
    () => send.click({ force: true }),
  ]) {
    if (ask.root.query() === null) await button.click();
    await expect.element(ask.cancel).toHaveFocus();
    heard.mockClear();
    await dismiss();
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(button).toHaveFocus();
    expect(heard).not.toHaveBeenCalled();
  }
  await expect.element(ready).toBeVisible();
});

test('a question it leaves standing as Pilot starts writing goes with it: once the turn ends the button is back alone, and a press asks again', async () => {
  const { redraw, ready, button, ask } = await definitionChat();
  await button.click();
  await expect.element(ask.root).toBeVisible();

  await redraw({ refusal: 'Pilot is writing' });
  await expect.element(ready).not.toBeInTheDocument();
  await expect.element(ask.root).not.toBeInTheDocument();

  await redraw({ refusal: null });
  await expect.element(button).toHaveAttribute('aria-expanded', 'false');
  // Nobody pressed it again: no question.
  expect(ask.root.query()).toBeNull();
  await button.click();
  await expect.element(ask.root).toBeVisible();
  await expect.element(ask.cancel).toHaveFocus();
});

test('stands nowhere while the definition chat did not load, the line that says so alone in its place', async () => {
  const { redraw, reply, ready, failed } = await definitionChat();
  await expect.element(ready).toBeVisible();

  await redraw({ read: 'failed' });
  await expect.element(failed).toHaveTextContent('The chat did not load.');
  expect(ready.query()).toBeNull();
  expect(reply.query()).toBeNull();
});
