/**
 * The project's chats where they stand (F38, F40.3, F130.1): the side panel's Chat tab, or, for a
 * draft, its definition chat in the timeline's place, the composer over its foot in the timeline's
 * column (F46.1; the mockup's `renderChat`, its home the page until Create). Either shows the
 * project's latest chat, or with none open the latest closed one, above the line where it closed.
 * "Load previous" at the top loads the chat before above what is in view and leaves the view where
 * it is (the chat mockup's decision 11; D170); how far back it shows is kept in the page by the
 * project, and a chat opened since it last showed has it show the latest alone
 * (use-chat-reach.ts); a chat that opens while it shows comes in below.
 * Every viewer streams the chats it shows, so another person's message and Pilot's reply come to
 * them as to the sender (decision 13); the list is read again on `project_changed`, which a chat's
 * open and close and each move of its session raise. Nothing stands in it while the list's read is
 * under way, "The chat did not load." while its latest read failed, and with no chat yet what to
 * ask, or in a draft "Tell Pilot what to manage" (F113). A chat shorter than its column stands at
 * its top. Sticky scroll keeps a streaming reply in view while the reader is at the bottom; only
 * their own scrolling lets go, or their own open of a step list or a card that takes the end out of
 * reach, which grows downward (use-sticky-bottom.ts); their message sent from the composer over its
 * foot, or a quote Discuss put there, goes back to the bottom. That message stands at the
 * transcript's end from its Send, in the open chat it goes to, or after the last chat where it
 * opens one, until its record takes its place (use-stand-ins.ts). Shown at its
 * end, and not lying under a tab or the overlay, the chat is seen (F43). *In the chat* takes it to the
 * message that gave an answer (F42.3): the chats before loaded until the one holding it, the
 * pinning let go, the message scrolled into the middle of the view and flashed, and kept in its
 * place, as *load more* keeps the line in view, until the reader scrolls; in a page that is hidden
 * all of it as the page is shown. On a phone it is the same column (decision 12). `ProjectChat` reads
 * and writes; what stands, and where the view goes, is `ProjectChatView`'s.
 */

import { useCallback, useEffect, useMemo, useRef, type ComponentType, type ReactNode } from 'react';
import { ChevronUp } from 'lucide-react';
import { cssPx, onceSized } from 'pilot-ui';
import { useFlashes } from '@/components/timeline/flash';
import { useChatReach } from '@/hooks/use-chat-reach';
import { chatsChangedUnshown, useProjectChats, useSeenMark, type ChatRead, type SeenMark } from '@/hooks/use-chats';
import { composerField } from '@/hooks/use-discuss';
import { useChatPlace, type ChatPlace } from '@/hooks/use-in-chat';
import { useKeptLine } from '@/hooks/use-kept-line';
import { useSeen } from '@/hooks/use-seen';
import { usePerson } from '@/hooks/use-person';
import { useStandIns } from '@/hooks/use-stand-ins';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';
import type { components } from '@/lib/api/generated/types';
import { ChatColumn } from './chat-column';
import { ChatEmptyState, type ChatHome } from './chat-empty-state';
import { ChatSection, messageKey, type ChatSectionProps } from './chat-section';
import { PILOT } from './party';
import { chatPeople } from './people';
import { StandIns } from './person-message';
import { ProjectComposer, type ProjectComposerProps } from './project-composer';

type Member = components['schemas']['ProjectHeadSchema.e86ccd6.MemberSchema'];

interface ProjectChatProps {
  projectId: string;
  members: readonly Member[];
  home: ChatHome;
  /** It lies under a tab or the overlay: it takes no focus. */
  covered: boolean;
  /** What stands at the transcript's end, after its last chat, scrolling with it. */
  end?: ReactNode;
}

export function ProjectChat(props: ProjectChatProps) {
  const { projectId } = props;
  const { read, reading } = useProjectChats(projectId);
  return (
    <ProjectChatView
      {...props}
      read={read}
      reading={reading}
      changedUnshown={chatsChangedUnshown(projectId)}
      seen={useSeenMark(projectId)}
      section={ChatSection}
      composer={ProjectComposer}
    />
  );
}

interface ProjectChatViewProps extends ProjectChatProps {
  read: ChatRead;
  /** A read of the chats is under way. */
  reading: boolean;
  /** The project changed while no screen showed its chats, and no read of them has landed since: it counts as the chat opens (use-chat-reach.ts). */
  changedUnshown: boolean;
  /** The mark of the chat as seen, made where it shows at its end with a reply unread. */
  seen: SeenMark;
  /** Draws a chat of those shown, on its session's stream. */
  section: ComponentType<ChatSectionProps>;
  /** Draws the composer over its foot. */
  composer: ComponentType<ProjectComposerProps>;
}

/** The project's chats as they stand, from their read: which of them show, what stands in for a message on its way, and where the view goes and stays. */
export function ProjectChatView({
  projectId,
  members,
  home,
  covered,
  end,
  read,
  reading,
  changedUnshown,
  seen,
  section: Section,
  composer: FootComposer,
}: ProjectChatViewProps) {
  const person = usePerson();
  const people = useMemo(() => chatPeople(person, members), [person, members]);
  const chats = typeof read === 'string' ? null : read.chats;
  const { from, setFrom } = useChatReach(projectId, chats, reading, changedUnshown);
  const standIns = useStandIns(composerField(projectId));
  // A message goes to the project's latest chat while it is open, and opens one otherwise.
  const latest = chats?.at(-1);
  const opens = latest === undefined || latest.closed_at !== null;
  const container = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const { stick, unstick, stuck } = useStickyBottom(container, wrapper, 'chat');
  const { place, reached } = useChatPlace(projectId);
  // On its way to a place the chat is not shown at its end, however the view stands.
  useSeen(projectId, !covered && stuck && place === null && chats !== null, typeof read !== 'string' && read.unread, seen);
  const { fresh: flashing, flashed, flash } = useFlashes();
  // The chats before load until the one holding the place.
  const holding = place === null || chats === null ? -1 : chats.findIndex((chat) => chat.id === place.chat);
  if (from !== null && holding >= 0 && holding < from) setFrom(holding);
  // While the chat before loads above, the line at the top of the view keeps its place, until the
  // reader scrolls: a chat's records land after the click, and its growth moves what is below.
  const { keep, keepTop } = useKeptLine(container, wrapper, stuck);

  useEffect(() => {
    if (place !== null) unstick();
  }, [place, unstick]);

  const gone = useRef<ChatPlace | null>(null);
  const found = useCallback(
    (message: HTMLElement, seq: number) => {
      const box = container.current!;
      return onceSized(box, () => {
        if (place === null || gone.current === place) return;
        gone.current = place;
        const offset = () => cssPx(message.getBoundingClientRect().top - box.getBoundingClientRect().top);
        unstick();
        box.scrollTop += offset() - Math.max(0, (box.clientHeight - message.offsetHeight) / 2);
        keep(message);
        flash(messageKey(place.chat, seq));
        reached(place);
      });
    },
    [place, unstick, keep, flash, reached],
  );

  const shown = chats !== null && from !== null ? chats.slice(from) : [];
  const before = chats !== null && from !== null && from > 0 ? chats[from - 1] : undefined;

  const loadMore = () => {
    keepTop();
    unstick();
    setFrom(from! - 1);
  };

  const toEnd = useCallback(() => {
    keep(null);
    stick();
  }, [keep, stick]);

  return (
    <ChatColumn
      home={home}
      covered={covered}
      testId={home === 'feed' ? 'project.chat' : 'panel.chat'}
      container={container}
      wrapper={wrapper}
      composer={
        <FootComposer
          projectId={projectId}
          home={home}
          runsOn={typeof read === 'string' ? undefined : read.runs_on}
          answering={chats?.at(-1)?.answering ?? false}
          onSent={toEnd}
          onDiscussed={toEnd}
          covered={covered}
        />
      }
    >
      <Chats read={typeof read === 'string' ? read : 'read'} end={end}>
        {before !== undefined && (
          <button
            type="button"
            onClick={loadMore}
            className="mx-auto mt-1 inline-flex items-center gap-1.5 rounded-md border border-r-2 border-b-2 px-2.5 py-0.5 text-sm/[1.6] text-muted-foreground hover:bg-accent hover:text-foreground"
            data-testid="chat.before"
          >
            <ChevronUp className="size-3.5" aria-hidden />
            Load previous
          </button>
        )}
        {chats?.length === 0 && standIns.length === 0 && <ChatEmptyState home={home} />}
        {shown.map((chat) => (
          <Section
            key={chat.id}
            chat={chat}
            party={PILOT}
            closed="chat"
            people={people}
            goTo={place?.chat === chat.id ? place.seq : undefined}
            onFound={found}
            flashing={flashing}
            onFlashed={flashed}
            standIns={chat === latest ? standIns : undefined}
          />
        ))}
        {chats !== null && opens && <StandIns standIns={standIns} people={people} after={null} />}
      </Chats>
    </ChatColumn>
  );
}

interface ChatsProps {
  /** Where the chats' latest read stands. */
  read: 'pending' | 'failed' | 'read';
  /** The chats shown, and what stands in their place while there is none. */
  children: ReactNode;
  end: ProjectChatProps['end'];
}

/** What the column holds: the chats, then `end` once they are read, or the line alone that they did not load. */
export function Chats({ read, children, end }: ChatsProps) {
  if (read === 'failed') {
    return (
      <p className="mx-2 my-auto text-center text-base/[1.6] text-muted-foreground" data-testid="chat.failed">
        The chat did not load.
      </p>
    );
  }
  return (
    <>
      {children}
      {read === 'read' && end}
    </>
  );
}
