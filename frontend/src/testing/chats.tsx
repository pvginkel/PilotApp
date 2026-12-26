/**
 * Chat's screen (chat-screen.tsx) on what a test gives: its list whole in the screen's frame, beside
 * the conversation the test draws or, on a phone, under it; a chat open in the conversation's column,
 * its head over its transcript, which is pinned to its end; and the chats and their runs, invented. A
 * press, a find or a chat's mark as seen that a test gave no call for fails it, by a `console.error`
 * that names it. The window says whether it is a phone's, as in the app.
 */

import { useRef, useState, type ReactNode } from 'react';
import { ChatColumn } from '@/components/chat/chat-column';
import { CLAUDE, PILOT } from '@/components/chat/party';
import { chatPeople } from '@/components/chat/people';
import { ChatHistory, ChatTitleLines } from '@/components/chats/chat-conversation';
import { ChatListFrame, ChatRows } from '@/components/chats/chat-list';
import { ConversationHeadFrame } from '@/components/chats/chat-screen';
import { ChatsFrame } from '@/components/chats/chats-frame';
import { HomeTabLine } from '@/components/shell/home-tabs';
import { CHATS_AT_END } from '@/hooks/use-chat-acts';
import { useChatEnd, type ChatReads } from '@/hooks/use-chat-end';
import type { ChatList, ListedChat } from '@/hooks/use-chat-list';
import type { ChatRun, ChatTranscript } from '@/hooks/use-chat-transcript';
import { usePageListWidth } from '@/hooks/use-list-width';
import type { OpenChat } from '@/hooks/use-open-chat';
import { usePhone } from '@/hooks/use-phone';
import { useSeen } from '@/hooks/use-seen';
import type { StandIn } from '@/hooks/use-stand-ins';
import type { ChatRecord } from '@/lib/chat/records';
import { initialStreamState, type ChatStreamState } from '@/lib/chat/stream-state';
import type { Fleet } from '@/lib/fleet';
import { Box } from '@/testing/chat';
import { STARTED } from '@/testing/chat-lines';
import { own } from '@/testing/own';
import { person } from '@/testing/people';
import '@/components/chats/chats.css';

/** Ada's chat `id` with Pilot, running, its last reply seen, its last message sent on 20 October 2026 at 11:00 in Amsterdam: a row of the list, and a chat as it is opened. */
export const chatOf = (id: string, over: Partial<ListedChat> = {}): ListedChat & OpenChat => ({
  id,
  kind: 'pilot',
  title: 'Is the stove packed?',
  environment: null,
  cwd: null,
  model: 'opus',
  reasoning_effort: 'xhigh',
  running: true,
  answering: false,
  unread: false,
  last_message_at: STARTED,
  people: [{ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }],
  ...over,
});

/** What makes a chat one in an environment's: `camp`, in its folder /work/Camp. */
export const IN_CAMP: Pick<ListedChat, 'kind' | 'environment' | 'cwd'> = {
  kind: 'environment',
  environment: { id: 'camp', name: 'camp', repo: 'example/Camp', gone: false },
  cwd: '/work/Camp',
};

type Run = Partial<ChatRun> & Partial<Pick<ChatStreamState, 'phantom'>> & { records: ChatRecord[] };

/** A chat's transcript as read, its runs in their order on their records, each open and resuming nothing unless the test says so. */
export function transcriptOf(...given: Run[]): ChatTranscript {
  const runs = given.map(({ records, phantom = null, ...over }, index) => ({
    run: { id: own(`run-${index + 1}`), opened_at: STARTED, closed_at: null, resumes: false, ...over },
    stream: { ...initialStreamState, records, lastSeq: records.at(-1)?.seq ?? 0, phantom, status: 'open' as const },
  }));
  return {
    runs: runs.map(({ run }) => run),
    streams: Object.fromEntries(runs.map(({ run, stream }) => [run.id, stream])),
    read: true,
    failed: false,
    status: 'open',
  };
}

const unexpected = (name: string) => (): void => console.error(`The test gave no call for \`${name}\``);
const unmarked = (): Promise<never> => {
  unexpected('mark')();
  return Promise.reject(new Error('mark'));
};

interface WholeChatListProps extends Partial<ChatList> {
  /** The chats read, in the list's order; undefined until the first read lands. */
  chats: ListedChat[] | undefined;
  fleet?: Fleet;
  /** The chat open beside it, by its id. */
  open?: string | null;
  /** On a phone, `children` lie over it. */
  over?: boolean;
  picker?: ReactNode;
  popup?: ReactNode;
  /** The find field's text as it changes, which the list is then read for. */
  onFind?: (find: string) => void;
  onNewChat?: () => void;
  onEnvironments?: () => void;
  /** A press on another chat's row. */
  onOpen?: (chatId: string) => void;
  /** The conversation. */
  children?: ReactNode;
}

/** Chat's list whole, down the window in the screen's frame, on a phone over the home's tab line. */
export function WholeChatList({
  chats,
  more = 0,
  found = '',
  failed = false,
  showMore = unexpected('showMore'),
  fleet,
  open = null,
  over = false,
  picker = null,
  popup = null,
  onFind = unexpected('onFind'),
  onNewChat = unexpected('onNewChat'),
  onEnvironments = unexpected('onEnvironments'),
  onOpen = unexpected('onOpen'),
  children,
}: WholeChatListProps) {
  const phone = usePhone();
  usePageListWidth();
  const [newChat, environments, pane] = [useRef(null), useRef(null), useRef<HTMLDivElement>(null)];
  const [find, setFind] = useState('');
  const list = (
    <ChatListFrame
      phone={phone}
      newChat={newChat}
      environments={environments}
      picking={picker !== null}
      popup={popup !== null}
      onNewChat={onNewChat}
      onEnvironments={onEnvironments}
      find={find}
      onFind={(text) => {
        setFind(text);
        onFind(text);
      }}
      pane={pane}
    >
      <ChatRows list={{ chats, more, found, failed, showMore }} fleet={fleet} phone={phone} open={open} pane={pane} onOpen={onOpen} />
    </ChatListFrame>
  );
  return (
    <div className="flex h-window flex-col">
      <div className="screen-stack">
        <ChatsFrame phone={phone} shown over={over} covered={false} list={list} tabs={<HomeTabLine shown="chat" dot={false} />} picker={picker} popup={popup}>
          {children}
        </ChatsFrame>
      </div>
    </div>
  );
}

interface OpenedChatProps extends Partial<ChatReads> {
  /** The chat, undefined until it is read. */
  chat: OpenChat | undefined;
  fleet?: Fleet;
  /** The messages sent from this page that no record shows yet. */
  standIns?: readonly StandIn[];
  /** Says the chat seen on the server. */
  mark?: () => Promise<void>;
  /** On a phone, the head's arrow back. */
  onBack?: () => void;
  /** What lies over the column's foot in place of the composer's box, whose Send is no test's. */
  composer?: ReactNode;
}

/** A chat open in the conversation's column, what a `WholeChatList` stands beside: its head over its transcript, marked as seen where it holds a reply unseen and shows at its end. */
export function OpenedChat({
  chat,
  failed = false,
  transcript = transcriptOf(),
  fleet,
  standIns = [],
  mark = unmarked,
  onBack = unexpected('onBack'),
  composer = <Box home="feed" party={chat?.kind === 'environment' ? CLAUDE : PILOT} onSend={unexpected('onSend')} />,
}: OpenedChatProps) {
  const phone = usePhone();
  const { container, wrapper, atEnd } = useChatEnd({ chat, failed, transcript }, false);
  const id = chat?.id ?? '';
  useSeen(id, atEnd, chat?.unread === true, { shown: CHATS_AT_END, form: 'chats.read', fields: { chat: id }, mark, pending: false });
  return (
    <>
      <ConversationHeadFrame phone={phone} covered={false} onBack={onBack}>
        <ChatTitleLines chat={chat} fleet={fleet} marked={phone} />
      </ConversationHeadFrame>
      <ChatColumn home="feed" covered={false} container={container} wrapper={wrapper} composer={chat && composer} testId="chats.chat">
        <ChatHistory chat={chat} failed={failed} transcript={transcript} people={chatPeople(person(), chat?.people ?? [])} standIns={standIns} />
      </ChatColumn>
    </>
  );
}
