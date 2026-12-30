/**
 * The composer of a project's chat as a person presses it (project-composer.tsx, composer.tsx): one
 * line at rest, growing to five and then scrolling (F115); Enter breaking the line, Ctrl+Enter and
 * Send sending (F110), the words out of the field at once and the focus in it, Send disabled while the
 * field is blank and while a message is on its way (F44); Stop in Send's place while Pilot answers,
 * the field not waiting, the focus back after its words; and in an archived project no message and
 * why, over the box, until Bring back (F128.5). Its box is composer.browser.test.tsx's, a message sent
 * as it stands in the chat project-chat-sent.browser.test.tsx's, and what the server takes, refuses
 * and stops tests/chat/composer.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { ended, recordsOf, said, sent } from '@/testing/chat-lines';
import { held } from 'pilot-ui/testing/held';
import { chatOf, projectChat } from '@/testing/project-chat';

/** The words in the field, a line break a newline. */
const wordsIn = (field: Locator) => (field.element() as HTMLElement).innerText;

const CTRL_ENTER = '{Control>}{Enter}{/Control}';

test('the field is one line at rest and grows to five, then scrolls', async () => {
  const { field } = await projectChat({ chats: [] });
  const line = parseFloat(getComputedStyle(field.element()).lineHeight);
  const rest = boxOf(field).height;
  expect(field.element().clientHeight).toBe(line);
  await field.fill(Array.from({ length: 8 }, (_, index) => `Line ${index + 1}`).join('\n'));
  await expect.poll(() => boxOf(field).height).toBeCloseTo(rest + 4 * line, 0);
  expect(getComputedStyle(field.element()).overflowY).toBe('auto');
});

test('Enter breaks the line, and Ctrl+Enter sends as Send does: the words leave the field, which keeps the focus and takes the next ones; Send stands disabled while the field is blank and while a message is on its way', async () => {
  const write = held();
  const send = vi.fn(() => write.promise.then(() => true));
  const { field, send: button } = await projectChat({ chats: [], send });
  await expect.element(button).toBeDisabled();
  await expect.element(button).toHaveAttribute('title', 'Send (Ctrl+Enter)');
  await field.fill('  \n ');
  expect(wordsIn(field)).not.toBe('');
  await expect.element(button).toBeDisabled();
  await field.fill('');

  await userEvent.type(field, 'Which tent{Enter}do we take?');
  expect(wordsIn(field)).toBe('Which tent\ndo we take?');
  await expect.element(button).toBeEnabled();
  expect(send).not.toHaveBeenCalled();
  await userEvent.keyboard(CTRL_ENTER);
  expect(send.mock.calls).toEqual([['Which tent\ndo we take?']]);
  expect(wordsIn(field)).toBe('');
  await expect.element(field).toHaveFocus();
  await expect.element(field).not.toHaveAttribute('aria-readonly');

  await userEvent.keyboard('And the stove?');
  expect(wordsIn(field)).toBe('And the stove?');
  await expect.element(button).toBeDisabled();
  write.resolve();
  await expect.element(button).toBeEnabled();
  await button.click();
  expect(send.mock.calls).toEqual([['Which tent\ndo we take?'], ['And the stove?']]);
  expect(wordsIn(field)).toBe('');
  await expect.element(field).toHaveFocus();
});

test('while Pilot answers, Stop stands in Send’s place, whoever sent the message; the field takes the next words, which Ctrl+Enter does not send, and has the focus back after them once Stop is pressed', async () => {
  const [send, stop] = [vi.fn(() => Promise.resolve(true)), vi.fn(() => Promise.resolve())];
  const survey = [sent('Survey the campsites.', 1, 'ben'), said('Three sites so far.')];
  const { field, messages, texts, redraw, ...at } = await projectChat({ chats: [chatOf('survey', recordsOf(...survey), { answering: true })], send, stop });
  await expect.element(at.stop).toHaveAttribute('title', 'Stop Pilot’s answer');
  await expect.element(at.send).not.toBeInTheDocument();
  await field.fill('Only the lakeside ones.');
  await userEvent.keyboard(CTRL_ENTER);
  expect(send).not.toHaveBeenCalled();
  expect(wordsIn(field)).toBe('Only the lakeside ones.');
  expect(textsOf(messages)).toEqual(['Survey the campsites.']);

  // The reply's words selected, the caret leaves the field; Stop puts it back after its words.
  await texts.tripleClick();
  await expect.element(field).not.toHaveFocus();
  await at.stop.click();
  expect(stop).toHaveBeenCalledOnce();
  await expect.element(field).toHaveFocus();

  await redraw({ chats: [chatOf('survey', recordsOf(...survey, ended({ interrupted: true })))] });
  await expect.element(at.stop).not.toBeInTheDocument();
  await expect.element(at.send).toBeEnabled();
  await userEvent.keyboard(' Please.');
  expect(wordsIn(field)).toBe('Only the lakeside ones. Please.');
  await at.send.click();
  expect(send.mock.calls).toEqual([['Only the lakeside ones. Please.']]);
  expect(wordsIn(field)).toBe('');
  await expect.element(field).toHaveFocus();
});

test('in an archived project it takes no message and says why over the box, opened anew too, its words kept, until Bring back', async () => {
  const whole = async (archived: boolean) => {
    const chat = await projectChat({ chats: [], archived });
    return { ...chat, line: chat.screen.getByTestId('chat.composer.archived'), box: chat.screen.getByTestId('chat.composer.box') };
  };
  const expectArchived = async ({ line, box, field, send }: Awaited<ReturnType<typeof whole>>) => {
    await expect.element(line).toHaveTextContent('The project is archived: bring it back to message Pilot.');
    expect(boxOf(line).bottom).toBeLessThanOrEqual(boxOf(box).top);
    await expect.element(field).toHaveAttribute('contenteditable', 'false');
    await expect.element(field).toHaveAttribute('aria-disabled', 'true');
    expect(wordsIn(field)).toBe('Shall we go after all?');
    await expect.element(send).toBeDisabled();
  };
  const open = await whole(false);
  await open.field.fill('Shall we go after all?');
  await expect.element(open.line).not.toBeInTheDocument();
  await open.redraw({ archived: true });
  await expectArchived(open);
  await open.screen.unmount();

  const again = await whole(true);
  await expectArchived(again);
  await again.redraw({ archived: false });
  await expect.element(again.line).not.toBeInTheDocument();
  await expect.element(again.field).toHaveAttribute('contenteditable', 'plaintext-only');
  await expect.element(again.field).not.toHaveAttribute('aria-disabled');
  await expect.element(again.send).toBeEnabled();
});
