/**
 * A chat open in Chat's conversation (chat-conversation.tsx) off a phone, by its head and its
 * transcript: the head's title over where the chat runs (F178.3); the messages in the project chat's
 * forms, Claude's reply closing on his mark and Pilot's on his avatar, each party's cue before its first
 * step, a turn stopped, one failed and a start that failed (F178.4, F181.7); its runs one after the
 * other, with the dividers where one closed and the next resumed it (F180.2, F180.3); and nothing before
 * the transcript is read, or the line of a read that failed. That a row opens its chat, that a reply
 * streams in, live to every viewer, and that a chat stops and resumes are tests/chats/conversation.spec.ts's;
 * a read that fails and the later one that lands, tests/chats/list.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import type { OpenChat } from '@/hooks/use-open-chat';
import type { ChatTranscript } from '@/hooks/use-chat-transcript';
import type { Phantom } from '@/lib/chat/stream-state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { atRecord, ended, recordsOf, said, sent, server, STARTED, type Entry } from '@/testing/chat-lines';
import { chatOf, IN_CAMP, OpenedChat, transcriptOf, WholeChatList } from '@/testing/chats';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

const FLEET = { read: true, environments: [environment('camp', { name: 'The camp' })] };

/** The chat, its row the one open in the list beside it. */
const opened = (chat: OpenChat, transcript?: ChatTranscript) => (
  <WholeChatList chats={[chatOf(chat.id, chat)]} fleet={FLEET} open={chat.id}>
    <OpenedChat chat={chat} transcript={transcript} fleet={FLEET} />
  </WholeChatList>
);

/** Ada's message in the turn `turn`. */
const asked = (words: string, turn = 1): Entry => ({ ...sent(words, turn), author: 'ada' });
/** What the party said in a later turn than the first. */
const saidIn = (turn: number, words: string): Entry => ({ kind: 'claude', turn, raw_offset: 0, payload: said(words) });

const phantomOf = (text: string): Phantom => ({ index: 0, block: 'text', text, deltas: [] });

describe('The head', () => {
  test('is the title over the row’s second line, and nothing else', async () => {
    const words = 'Where is the tent that we packed for the long trip up the mountain last summer, and the stove, the lantern and the maps we took along the lake to the far camp?';
    const screen = await mount(opened(chatOf('c1', { ...IN_CAMP, title: words })));
    const [head, title, line] = ['head', 'title', 'line'].map((part) => screen.getByTestId(`chats.${part}`));
    const row = (part: string) => screen.getByTestId(`chats.list.row.${part}`).element();

    // The title, semibold on one line in the row's title size, the whole its tooltip.
    await expect.element(title).toHaveTextContent(words);
    await expect.element(title).toHaveAttribute('title', words);
    const { fontWeight, fontSize } = getComputedStyle(title.element());
    expect(fontWeight).toBe('600');
    expect(fontSize).toBe(getComputedStyle(row('title')).fontSize);
    expect(title.element().scrollWidth).toBeGreaterThan(title.element().clientWidth);

    // Under it, muted, the row's second line, 2 px under the title in the row's line height.
    await expect.element(screen.getByTestId('chats.line.env')).toHaveTextContent('The camp');
    await expect.element(screen.getByTestId('chats.line.folder')).toHaveTextContent('Camp');
    await expect.element(line).toHaveAttribute('title', 'The camp · Camp');
    const { lineHeight, color } = getComputedStyle(line.element());
    expect(lineHeight).toBe(getComputedStyle(row('where').parentElement!).lineHeight);
    expect(color).toBe(cssColour('hsl(var(--muted-foreground))'));
    expect(boxOf(line).y - boxOf(title).bottom).toBeCloseTo(2, 1);

    // No time, no status words, no person and no button.
    expect(head.css('time, .avatar, button, [role="img"]').query()).toBeNull();
    await expect.element(head).toHaveTextContent(`${words}The campCamp`);
  });

  test('has Pilot’s mark and “Pilot” under a chat with Pilot’s title, its tooltip “Pilot”', async () => {
    const screen = await mount(opened(chatOf('c1')));
    const line = screen.getByTestId('chats.line');
    await expect.element(screen.getByTestId('chats.title')).toHaveTextContent('Is the stove packed?');
    await expect.element(screen.getByTestId('chats.line.pilot')).toHaveTextContent('Pilot');
    await expect.element(line).toHaveAttribute('title', 'Pilot');
    await expect.element(line.css('svg.icon')).toHaveLength(1);
    expect(screen.getByTestId('chats.line.env').query()).toBeNull();
  });
});

describe('The transcript', () => {
  test('of an environment’s chat closes a reply on Claude’s mark and its time, and says “Waiting for Claude” before a later one; “· Stopped” by a stopped turn’s, “· Failed” with its reason by a failed one’s', async () => {
    stopClock(STARTED);
    const lines: Entry[] = [asked('Which tent do we take?'), said('The dome is lighter.'), ended()];
    const at = (chat: Partial<OpenChat>, phantom: Phantom | null = null) => opened(chatOf('c1', { ...IN_CAMP, ...chat }), transcriptOf({ records: recordsOf(...lines), phantom }));
    const screen = await mount(at({}));
    const [ends, cue, phantom] = ['answer.end', 'cue', 'phantom'].map((part) => screen.getByTestId(`chat.${part}`));

    // The person's message under the day, their own with no name; the reply's end.
    expect(textsOf(screen.getByTestId('chat.person.text'))).toEqual(['Which tent do we take?']);
    expect(textsOf(screen.getByTestId('chat.day'))).toEqual(['Tuesday 20 October']);
    expect(screen.getByTestId('chat.person.name').query()).toBeNull();
    await expect.element(screen.getByTestId('chat.person.end').css('.avatar')).toHaveAttribute('title', 'Ada Example');
    expect(textsOf(ends)).toEqual(['11:00']);
    expect(cue.query()).toBeNull();
    expect(ends.css('.avatar').query()).toBeNull();
    await expect.element(ends.getByTestId('chat.answer.copy')).toHaveLength(1);
    // Claude's symbol alone, 20 px, in the muted ink, with no circle.
    const claude = ends.getByTestId('chat.claude');
    expect(boxOf(claude)).toMatchObject({ width: 20, height: 20 });
    const { fill, backgroundColor, borderRadius } = getComputedStyle(claude.element());
    expect({ fill, backgroundColor, borderRadius }).toEqual({ fill: cssColour('hsl(var(--muted-foreground))'), backgroundColor: 'rgba(0, 0, 0, 0)', borderRadius: '0px' });

    // A later message: Claude's cue before anything comes; Stopped where it ended so, what it was writing gone.
    lines.push(asked('And the stove?', 2));
    await screen.rerender(at({ answering: true }));
    await expect.element(cue).toHaveTextContent('Waiting for Claude');
    await expect.element(cue.getByTestId('chat.cue.dots')).toBeVisible();
    lines.push(saidIn(2, 'The gas one'));
    await screen.rerender(at({ answering: true }, phantomOf('and its')));
    await expect.element(phantom).toHaveTextContent('and its');
    lines.push(ended({ interrupted: true }, 2));
    await screen.rerender(at({}, phantomOf('and its')));
    await expect.element(phantom).not.toBeInTheDocument();
    expect(textsOf(ends)).toEqual(['11:00', '11:00· Stopped']);

    // Failed: its reason in red, "· Failed" by its time.
    lines.push(asked('Carry on.', 3), ended({ isError: true, result: 'The model is overloaded.' }, 3));
    await screen.rerender(at({}));
    const failure = screen.getByTestId('chat.failure');
    await expect.element(failure).toHaveTextContent('The model is overloaded.');
    await expect.element(failure.css('[class*="text-destructive"]')).toHaveLength(1);
    expect(textsOf(ends)).toEqual(['11:00', '11:00· Stopped', '11:00· Failed']);
    await expect.element(ends.nth(2).getByText('· Failed')).toHaveClass('text-destructive-text');
    await expect.element(ends.getByTestId('chat.claude')).toHaveLength(3);
  });

  test('of a chat with Pilot closes a reply on Pilot’s avatar and its time, and says “Waiting for Pilot” before a later one', async () => {
    const lines: Entry[] = [asked('Which projects wait on me?'), said('None wait on you.'), ended()];
    const screen = await mount(opened(chatOf('c1'), transcriptOf({ records: recordsOf(...lines) })));
    const [ends, cue] = ['answer.end', 'cue'].map((part) => screen.getByTestId(`chat.${part}`));
    expect(textsOf(ends)).toEqual(['11:00']);
    await expect.element(ends.css('.avatar')).toHaveAttribute('title', 'Pilot');
    expect(ends.getByTestId('chat.claude').query()).toBeNull();

    lines.push(asked('And tomorrow?', 2));
    await screen.rerender(opened(chatOf('c1', { answering: true }), transcriptOf({ records: recordsOf(...lines) })));
    await expect.element(cue).toHaveTextContent('Waiting for Pilot');
    lines.push(saidIn(2, 'The same.'), ended({}, 2));
    await screen.rerender(opened(chatOf('c1'), transcriptOf({ records: recordsOf(...lines) })));
    await expect.element(cue).not.toBeInTheDocument();
  });

  test('of a chat whose start failed ends the turn with the controller’s words alone and “· Failed”, the chat stopped', async () => {
    const reason = 'no such file or directory: \'/work/Missing\'';
    const records = recordsOf(asked('Pitch the tent.'), server({ type: 'start-failed', reason }));
    const screen = await mount(opened(chatOf('c1', { ...IN_CAMP, running: false }), transcriptOf({ records, closed_at: atRecord(2) })));
    await expect.element(screen.getByTestId('chats.list.row.mark')).toHaveAttribute('title', 'Stopped');
    expect(textsOf(screen.getByTestId('chat.person.text'))).toEqual(['Pitch the tent.']);
    expect(textsOf(screen.getByTestId('chat.failure'))).toEqual([reason]);
    expect(textsOf(screen.getByTestId('chat.answer.end'))).toEqual(['11:00· Failed']);
    for (const part of ['cue', 'closed']) expect(screen.getByTestId(`chat.${part}`).query()).toBeNull();
  });

  test('is its runs one after the other: “Stopped” and its time where one closed, “Resumed” and its time under the message that resumed it, the time alone today, one date divider for the day', async () => {
    stopClock('2026-10-20T12:00:00Z');
    const surveyed = { records: recordsOf(asked('Survey the campsites.'), said('Three sites so far.'), ended(), server({ type: 'closed', cause: 'timeout' }, null)), closed_at: '2026-10-20T09:30:00Z' };
    const chat = (over: Partial<OpenChat>) => chatOf('c1', { ...IN_CAMP, ...over });
    const screen = await mount(opened(chat({ running: false }), transcriptOf(surveyed)));
    const [closed, texts] = ['closed', 'text'].map((part) => screen.getByTestId(`chat.${part}`));
    expect(textsOf(closed)).toEqual(['Stopped · 11:00']);
    await expect.element(closed).toHaveAttribute('data-cause', 'timeout');

    const resumed = { records: recordsOf(asked('Carry on.'), said('Two more by the river.'), ended()), opened_at: '2026-10-20T09:45:00Z', resumes: true };
    await screen.rerender(opened(chat({}), transcriptOf(surveyed, resumed)));
    await expect.element(screen.getByTestId('chat.resumed')).toHaveTextContent('Resumed · 11:45');
    expect(textsOf(texts)).toEqual(['Three sites so far.', 'Two more by the river.']);
    expect(screen.css('[data-testid="chat"] > *').elements().map((part) => part.getAttribute('data-testid'))).toEqual([
      'chat.day',
      'chat.person',
      'chat.answer',
      'chat.closed',
      'chat.person',
      'chat.resumed',
      'chat.answer',
    ]);
  });

  test('stands empty until it is read; “The chat did not load.” while a read of the chat or of its transcript failed, and the chat once a later one landed', async () => {
    const packed = transcriptOf({ records: recordsOf(asked('Is the tent packed?'), said('It is packed.'), ended()) });
    const chat = chatOf('c1', IN_CAMP);
    const beside = (column: Parameters<typeof OpenedChat>[0]) => (
      <WholeChatList chats={[chat]} open="c1">
        <OpenedChat {...column} />
      </WholeChatList>
    );
    const screen = await mount(beside({ chat, transcript: { ...packed, read: false } }));
    const lines = screen.css('[data-testid="chat"] > *');
    await expect.element(screen.getByTestId('chats.chat')).toBeVisible();
    expect(lines.query()).toBeNull();
    await screen.rerender(beside({ chat: undefined, transcript: packed }));
    expect(lines.query()).toBeNull();

    for (const failed of [
      { chat, failed: true, transcript: packed },
      { chat: undefined, failed: true, transcript: transcriptOf() },
      { chat, transcript: { ...packed, failed: true } },
    ]) {
      await screen.rerender(beside(failed));
      expect(textsOf(lines)).toEqual(['The chat did not load.']);
      await screen.rerender(beside({ chat, transcript: packed }));
      expect(textsOf(screen.getByTestId('chat.person.text'))).toEqual(['Is the tent packed?']);
      expect(textsOf(screen.getByTestId('chat.text'))).toEqual(['It is packed.']);
      expect(screen.getByTestId('chat.failed').query()).toBeNull();
    }
  });

  test('shows an old quote tag of a message as its label alone, over the message or in it, with nothing to press, since no project is shown', async () => {
    const quote = (label: string) => `<quoted_item id="7">${label}</quoted_item id="7">`;
    const words = `${quote('Which tent?')}\n\nIs it ${quote('the red one')}, then?`;
    const screen = await mount(opened(chatOf('c1'), transcriptOf({ records: recordsOf(asked(words)) })));
    const message = screen.getByTestId('chat.person');
    await expect.element(message).toHaveLength(1);
    expect(textsOf(message.getByTestId('chat.quote'))).toEqual(['Which tent?', 'the red one']);
    expect(message.getByRole('button').query()).toBeNull();
  });
});
