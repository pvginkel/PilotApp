/**
 * The composer of a chat of Chat's (chat-composer.tsx) as a person presses it, over its transcript
 * (F178.6): the hint in its empty field, which is named for who answers, the chat's own model and
 * effort, and no menu; a message sent standing at the column's end at once, the focus staying in the
 * field; and while the party answers Stop in Send's place, the field taking the next words, which
 * Ctrl+Enter does not send, the focus back in it once Stop is pressed. That the model and effort are
 * the chat's as the server holds them is tests/chats/new-chat.spec.ts's, and that the message's record
 * takes its place and Stop ends the answer tests/chats/composer.spec.ts's.
 */

import { useRef } from 'react';
import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { Composer } from '@/components/chat/composer';
import { CLAUDE } from '@/components/chat/party';
import { chatComposerKey } from '@/hooks/use-chat-acts';
import type { OpenChat } from '@/hooks/use-open-chat';
import { useStandIns } from '@/hooks/use-stand-ins';
import { textsOf } from 'pilot-ui/testing/boxes';
import { ended, recordsOf, said, sent, type Entry } from '@/testing/chat-lines';
import { chatOf, IN_CAMP, OpenedChat, transcriptOf, WholeChatList } from '@/testing/chats';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';

const CTRL_ENTER = '{Control>}{Enter}{/Control}';

/** The words in the field, a line break a newline. */
const wordsIn = (field: Locator) => (field.element() as HTMLElement).innerText;

interface ChatProps {
  chat: OpenChat;
  records: Entry[];
  send: (message: string) => Promise<boolean>;
  stop: () => Promise<void>;
}

/** The chat open, its composer on what chat-composer.tsx takes of the chat. */
function Chat({ chat, records, send, stop }: ChatProps) {
  const field = useRef<HTMLDivElement>(null);
  const chatKey = chatComposerKey(chat.id);
  return (
    <WholeChatList chats={[chatOf(chat.id, chat)]} open={chat.id}>
      <OpenedChat
        chat={chat}
        transcript={transcriptOf({ records: recordsOf(...records) })}
        standIns={useStandIns(chatKey)}
        composer={
          <Composer
            chatKey={chatKey}
            home="feed"
            party={CLAUDE}
            runsOn={{ model: chat.model, reasoning_effort: chat.reasoning_effort }}
            answering={chat.answering}
            send={send}
            stop={{ act: stop, pending: false }}
            onSent={() => undefined}
            field={field}
            enter="chat"
          />
        }
      />
    </WholeChatList>
  );
}

const asked = (words: string, turn = 1): Entry => sent(words, turn, 'ada');
const ANSWERED = [asked('Which tent?'), said('The dome.'), ended()];

/** Ada's chat in the environment `camp`, on Sonnet and High, by its parts; `redraw` puts others of its fields and its records in their place. */
async function opened(over: Partial<OpenChat>, records: Entry[], { send = vi.fn(() => Promise.resolve(true)), stop = vi.fn(() => Promise.resolve()) } = {}) {
  const chat = chatOf(own('c1'), { ...IN_CAMP, model: 'sonnet', reasoning_effort: 'high' });
  const drawn = (now: Partial<OpenChat>, lines: Entry[]) => <Chat chat={{ ...chat, ...now }} records={lines} send={send} stop={stop} />;
  const screen = await mount(drawn(over, records));
  const part = (name: string) => screen.getByTestId(`chat.composer.${name}`);
  return {
    redraw: (now: Partial<OpenChat>, lines: Entry[]) => screen.rerender(drawn(now, lines)),
    send,
    stop,
    field: part('field'),
    hint: part('hint'),
    foot: part('foot'),
    runsOn: part('runs-on'),
    sendButton: part('send'),
    stopButton: part('stop'),
    messages: screen.getByTestId('chat.person.text'),
    texts: screen.getByTestId('chat.text'),
  };
}

test('has the hint over its empty field, named for Claude, the chat’s own model and effort, and no menu; a message sent stands at the column’s end at once, the focus in the field', async () => {
  const write = held();
  const { send, field, hint, foot, runsOn, sendButton, messages } = await opened({}, ANSWERED, { send: vi.fn(() => write.promise.then(() => true)) });
  await expect.element(hint).toHaveTextContent('At your service');
  await expect.element(hint).toBeVisible();
  await expect.element(field).toHaveAccessibleName('Message Claude');
  await expect.element(runsOn).toHaveTextContent('Sonnet · High');
  await expect.element(foot.getByRole('button')).toHaveLength(1);
  await expect.element(sendButton).toBeDisabled();

  await field.fill('And the pegs?');
  await userEvent.keyboard(CTRL_ENTER);
  expect(send.mock.calls).toEqual([['And the pegs?']]);
  expect(textsOf(messages)).toEqual(['Which tent?', 'And the pegs?']);
  expect(wordsIn(field)).toBe('');
  await expect.element(field).toHaveFocus();
  await expect.element(sendButton).toBeDisabled();
});

test('while Claude answers has Stop in Send’s place, the field taking typing and Ctrl+Enter sending nothing; Stop pressed, the focus is in the field, and once the answer has ended Send takes its words', async () => {
  const records = [...ANSWERED, asked('And the pegs?', 2)];
  const { redraw, send, stop, field, sendButton, stopButton, messages, texts } = await opened({ answering: true }, records);
  await expect.element(stopButton).toHaveAttribute('title', 'Stop Claude’s answer');
  expect(sendButton.query()).toBeNull();
  await field.click();
  await userEvent.keyboard('Only the blue ones.');
  await userEvent.keyboard(CTRL_ENTER);
  expect(wordsIn(field)).toBe('Only the blue ones.');
  expect(send).not.toHaveBeenCalled();
  expect(textsOf(messages)).toEqual(['Which tent?', 'And the pegs?']);

  // The caret out of the field, in the reply's words.
  await texts.tripleClick();
  await expect.element(field).not.toHaveFocus();
  await stopButton.click();
  expect(stop).toHaveBeenCalledOnce();
  await expect.element(field).toHaveFocus();

  await redraw({}, [...records, ended({ interrupted: true }, 2)]);
  await expect.element(stopButton).not.toBeInTheDocument();
  await expect.element(sendButton).toBeEnabled();
  expect(wordsIn(field)).toBe('Only the blue ones.');
  await sendButton.click();
  expect(send.mock.calls).toEqual([['Only the blue ones.']]);
  expect(wordsIn(field)).toBe('');
  await expect.element(field).toHaveFocus();
});
