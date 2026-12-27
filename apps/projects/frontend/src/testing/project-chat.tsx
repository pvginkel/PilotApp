/**
 * A project's chat whole (components/chat/project-chat.tsx), in its project and down a pane of the
 * window: its chats as the test reads them, each with what its stream has given, and its composer. A
 * write the test did not give is refused with a `console.error` that names it, which fails the test.
 */

import { useContext, type ComponentProps } from 'react';
import { ChatRecords, type ChatSectionProps } from '@/components/chat/chat-section';
import { ProjectChatView } from '@/components/chat/project-chat';
import { ProjectComposerView, type ProjectComposerProps } from '@/components/chat/project-composer';
import type { Chat } from '@/hooks/use-chats';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { shownAtEnd, type useSeen } from '@/hooks/use-seen';
import type { ChatRecord } from '@/lib/chat/records';
import { initialStreamState, type ChatStreamState } from '@/lib/chat/stream-state';
import { STARTED } from '@/testing/chat-lines';
import { mount } from '@/testing/mount';
import { ADA, BEN, InProject } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { unexpected } from '@/testing/writes';

type View = ComponentProps<typeof ProjectChatView>;

/** Its members, each on the avatar slot the record gives them. */
const MEMBERS: View['members'] = [ADA, BEN].map(({ handle, name, initials }, index) => ({ handle, name, initials, avatar_slot: index + 1 }));

/** A chat as its project lists it, with what its stream has given. */
interface StreamedChat extends Chat {
  stream: ChatStreamState;
}

/**
 * The chat `name`, its id the test's own, its stream `records`, closed where the last of them closes
 * it; `answering` while Pilot answers in it, `stream` what its stream gives beside them: the reply
 * that streams in, from where they came live.
 */
export function chatOf(name: string, records: ChatRecord[], { answering = false, stream = {} }: { answering?: boolean; stream?: Partial<ChatStreamState> } = {}): StreamedChat {
  const last = records.at(-1);
  const closed = last?.kind === 'server' && last.payload.type === 'closed' ? { at: last.at, cause: last.payload.cause } : null;
  return {
    id: own(name),
    kind: 'project',
    opened_at: records[0]?.at ?? STARTED,
    closed_at: closed?.at ?? null,
    close_cause: closed?.cause ?? null,
    answering,
    stream: { ...initialStreamState, records, lastSeq: last?.seq ?? 0, ...stream },
  };
}

/** A chat drawn from the stream it came with. */
function Section({ chat, ...props }: ChatSectionProps) {
  return <ChatRecords chat={chat} {...props} stream={(chat as StreamedChat).stream} />;
}

interface Given extends Partial<Pick<View, 'home' | 'covered' | 'end' | 'reading' | 'changedUnshown'>> {
  /** The project's chats as read, or where their read stands without one to show. */
  chats: readonly StreamedChat[] | 'pending' | 'failed';
  /** The list says that a reply is unread. */
  unread?: boolean;
  archived?: boolean;
  /** The pane's width, the side panel's unless given. */
  width?: number | string;
}

/** What the chat writes. */
interface Writes {
  /** A message: whether the server took it. */
  send: (message: string) => Promise<boolean>;
  stop: () => Promise<void>;
  /** The chat as seen. */
  mark: Parameters<typeof useSeen>[3]['mark'];
}

/** The project's chat by its parts, Ada at it, Ben the project's other member. */
export async function projectChat(
  { send = unexpected('send'), stop = unexpected('stop'), mark = unexpected('mark'), ...given }: Given & Partial<Writes>,
  around?: Parameters<typeof mount>[1],
) {
  const project = own('camping');
  const seen: View['seen'] = { shown: shownAtEnd(), form: 'chat.read', fields: { project }, mark, pending: false };
  function Foot(props: ProjectComposerProps) {
    const { archived } = useContext(ShownProjectContext)!;
    return <ProjectComposerView {...props} send={send} stop={{ act: stop, pending: false }} archived={archived} />;
  }
  const chat = ({ chats, unread = false, archived, width = 420, ...over }: Given) => (
    <InProject archived={archived}>
      <div className="flex h-window flex-col" style={{ width }}>
        <ProjectChatView
          projectId={project}
          members={MEMBERS}
          home="panel"
          covered={false}
          read={typeof chats === 'string' ? chats : { chats: [...chats], runs_on: { model: 'opus', reasoning_effort: 'xhigh' }, read_at: null, unread }}
          reading={false}
          changedUnshown={false}
          seen={seen}
          section={Section}
          composer={Foot}
          {...over}
        />
      </div>
    </InProject>
  );
  const screen = await mount(chat(given), around);
  return {
    screen,
    /** The project's id, which the page keeps its chat's reach, place and words by. */
    project,
    /** Draws it again, what changed over what it was given: the next read, a record that came. */
    redraw: (next: Partial<Given>) => screen.rerender(chat({ ...given, ...next })),
    /** What scrolls. */
    body: screen.getByTestId('chat.body'),
    /** The words of the persons' messages, and of Pilot's texts. */
    messages: screen.getByTestId('chat.person.text'),
    texts: screen.getByTestId('chat.text'),
    before: screen.getByTestId('chat.before'),
    closed: screen.getByTestId('chat.closed'),
    empty: screen.getByTestId('chat.empty'),
    failed: screen.getByTestId('chat.failed'),
    field: screen.getByTestId('chat.composer.field'),
    send: screen.getByTestId('chat.composer.send'),
    stop: screen.getByTestId('chat.composer.stop'),
  };
}
