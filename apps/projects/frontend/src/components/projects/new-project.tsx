/**
 * A new project, the plus's (F46.1; D174, on its first message): its definition chat,
 * "Tell Pilot what to manage", with nothing behind it on the server, its composer over its foot, the
 * focus in its field, its foot naming the brain's model and effort, which the draft's chat takes;
 * over it the draft's head, "New project" and its Draft chip, and beside it the panel's Draft and
 * Documents, both empty; on a phone the tabs at the bottom, a draft's. The first
 * message sent makes the draft (`useStartProject`), which the page then shows at its address,
 * `draft-<number>`, in this entry's place, the focus in its chat's field, its composer waiting until
 * the draft's chats are read and the route shows them (`screen-reads.ts`); the plus pressed while it
 * waits brings the page back here, to a new project afresh. From its Send the message
 * stands in the chat, here and then in the draft's until the draft's chat has streamed it
 * (use-stand-ins.ts), its words out of the field. Until the draft is made the server holds
 * nothing of it, so leaving leaves nothing behind; a message the server refuses makes nothing
 * either, its words back in the field. They are kept in the browser until the server takes them
 * (F133, D171).
 */

import { useEffect, useMemo, useRef, useState, type Ref } from 'react';
import { useNavigate, useRouterState } from '@tanstack/react-router';
import { usePhone } from 'pilot-ui';
import { ChatEmptyState } from '@/components/chat/chat-empty-state';
import { focusField } from '@/components/chat/chat-field';
import { ComposerBox } from '@/components/chat/composer';
import { PILOT } from '@/components/chat/party';
import { chatPeople } from '@/components/chat/people';
import { StandIns } from '@/components/chat/person-message';
import { ChatColumn } from '@/components/chat/chat-column';
import { NewPanel, NewPhonePanel, type NewPanelTab } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { PhoneTabs } from '@/components/projects/phone-project';
import { ProjectFrame } from '@/components/projects/project-frame';
import { HomeButton } from '@/components/shell/home-button';
import { useNewProjectRunsOn, useStartProject } from '@/hooks/use-chats';
import { composerField, discussIn } from '@/hooks/use-discuss';
import { useKeyboardUp } from '@/hooks/use-keyboard';
import { usePhoneTab } from '@/hooks/use-phone-tab';
import { knowAt } from '@/hooks/use-project-address';
import { usePerson } from '@/hooks/use-person';
import { NEW_PROJECT, standInFor, standInRefused, standInTaken, useStandIns } from '@/hooks/use-stand-ins';
import { useUnsentText } from '@/hooks/use-unsent-text';
import { giveFocus } from '@/lib/first-focus';

/** The words not sent yet, as the browser keeps them. */
const UNSENT = 'chat/new-project';
/** The new project's address, the route's (`draft-new.tsx`). */
const NEW_ADDRESS = '/projects/draft-new';

export function NewProject() {
  return usePhone() ? <PhoneNewProject /> : <DeskNewProject />;
}

function DeskNewProject() {
  const [tab, setTab] = useState<NewPanelTab>('draft');
  const [head, setHead] = useState<HTMLElement | null>(null);
  const [page, setPage] = useState<HTMLElement | null>(null);
  return (
    <ProjectFrame
      ref={setPage}
      head={<NewHead ref={setHead} />}
      side={
        <>
          <PanelDivider project={page} draft />
          <NewPanel tab={tab} head={head} onTab={setTab} />
        </>
      }
    >
      <NewChat covered={false} />
    </ProjectFrame>
  );
}

function PhoneNewProject() {
  const { tab, show, home } = usePhoneTab(true, false);
  const keyboardUp = useKeyboardUp();
  return (
    <div className="project">
      <div className="project-main">
        <NewHead onHome={home} />
        <div className="phone-page" data-tab={tab} data-testid="project.phone-page">
          <NewChat covered={tab !== 'timeline'} />
          {(tab === 'draft' || tab === 'documents') && <NewPhonePanel tab={tab} />}
        </div>
        <PhoneTabs draft tab={tab} count={0} unread={false} onTab={show} keyboardUp={keyboardUp} />
      </div>
    </div>
  );
}

/** A draft's head with no draft yet: its name, "New project", and the Draft chip; on a phone the arrow to the home first. */
function NewHead({ onHome, ref }: { onHome?: () => void; ref?: Ref<HTMLElement> }) {
  return (
    <header ref={ref} className={onHome ? 'feed-head phone-head' : 'feed-head'} data-testid="project.head">
      {onHome && <HomeButton onHome={onHome} />}
      <h1 data-testid="project.name">New project</h1>
      <span className="chip draft-chip" data-testid="project.draft">
        Draft
      </span>
      <div className="grow" />
    </header>
  );
}

function NewChat({ covered }: { covered: boolean }) {
  const person = usePerson();
  const people = useMemo(() => chatPeople(person, []), [person]);
  /** The draft the first message made, which the page shows next, `left` once the router is on its way there. */
  const [draft, setDraft] = useState<{ id: string; left: boolean } | null>(null);
  // This screen stands until the draft's is read. The router here again while it stands, the plus
  // was pressed on the way: the draft is left to the list.
  const here = useRouterState({ select: (state) => state.location.pathname === NEW_ADDRESS });
  if (draft !== null && draft.left === here) setDraft(here ? null : { ...draft, left: true });
  const standIns = useStandIns(draft === null ? NEW_PROJECT : composerField(draft.id));
  return (
    <ChatColumn home="feed" covered={covered} testId="project.chat" composer={<NewComposer moving={draft !== null} onDraft={(id) => setDraft({ id, left: false })} />}>
      {standIns.length === 0 ? <ChatEmptyState home="feed" /> : <StandIns standIns={standIns} people={people} after={null} />}
    </ChatColumn>
  );
}

interface NewComposerProps {
  /** The draft is made, and the page is on its way to it. */
  moving: boolean;
  onDraft: (id: string) => void;
}

function NewComposer({ moving, onDraft }: NewComposerProps) {
  const { text, change, leave } = useUnsentText(UNSENT);
  const start = useStartProject();
  const runsOn = useNewProjectRunsOn();
  const navigate = useNavigate();
  const field = useRef<HTMLDivElement>(null);
  const words = text.trim();
  const sendable = !start.pending && !moving && words !== '';

  // As it is drawn, and as a move to a draft is cut short.
  useEffect(() => {
    const drawn = field.current!;
    if (!moving) giveFocus(() => focusField(drawn));
  }, [moving]);

  const send = () => {
    field.current!.focus();
    if (!sendable) return;
    const standIn = standInFor(NEW_PROJECT, words);
    const left = leave();
    void start.act(words).then((draft) => {
      if (draft === null) {
        left.refused();
        standInRefused(standIn);
        return;
      }
      left.taken();
      standInTaken(standIn, composerField(draft.id));
      knowAt(draft.address, draft.id);
      // As Discuss asks for it, with nothing quoted: the draft's composer takes the focus once drawn.
      discussIn(draft.id, null);
      onDraft(draft.id);
      // On a phone the draft lies over the home, as the new project did.
      void navigate({ to: '/projects/$address', params: { address: draft.address }, replace: true, state: ({ overHome }) => ({ overHome }) });
    });
  };

  return (
    <ComposerBox
      home="feed"
      party={PILOT}
      runsOn={runsOn}
      field={field}
      text={text}
      onChange={change}
      onSend={send}
      sendable={sendable}
      waiting={start.pending || moving}
      enter="project"
    />
  );
}
