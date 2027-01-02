/**
 * The side panel (F38.1), its shell: the tab strip, Chat first with the unread dot (F43), then
 * Documents with its count (F37.3); a draft's, Draft in Chat's place (F46.3). Off a phone, wide or
 * narrow, it stands beside the timeline, always open, with no cross, its head as tall as the
 * project's head and its tab's text on the project name's baseline, in whatever font (F98.1,
 * F98.2). On a phone its tab stands alone between the project's head and the tabs at the bottom,
 * which carry the names, the dot and the count (F98.3). A new project's, before its draft exists
 * (`new-project.tsx`), is a draft's with nothing in it: Draft empty and nothing attached.
 */

import { useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react';
import { cssPx, hasSize, ScrollBar, SizeObserver } from 'pilot-ui';
import { ProjectChat } from '@/components/chat/project-chat';
import { useHeldPlace } from '@/components/overlay/read-place';
import { DocumentsTab, NewDocumentsTab } from '@/components/panel/documents-tab';
import { DraftEmpty, DraftTab } from '@/components/panel/draft-tab';
import { useChatDot } from '@/hooks/use-chats';
import { usePanelDocuments, type PanelDocuments } from '@/hooks/use-panel';
import type { components } from '@/lib/api/generated/types';
import type { PanelTab } from '@/lib/browser-state';
import { cn } from '@/lib/utils';

type Member = components['schemas']['ProjectHeadSchema.e86ccd6.MemberSchema'];

interface PanelProps {
  projectId: string;
  /** The project is a draft. */
  draft: boolean;
  /** The project's members, as its head reads them. */
  members: readonly Member[];
  tab: PanelTab;
  /** The project's head, once drawn, which the panel's head lines up with. */
  head: HTMLElement | null;
  onTab: (tab: PanelTab) => void;
}

export function Panel({ projectId, draft, members, tab, head, onTab }: PanelProps) {
  const documents = usePanelDocuments(projectId);
  return (
    <PanelFrame draft={draft} tab={tab} count={documents.count} dot={<ChatDot projectId={projectId} />} head={head} onTab={onTab}>
      <PanelBody projectId={projectId} draft={draft} members={members} tab={tab} documents={documents} covered={false} />
    </PanelFrame>
  );
}

interface PanelFrameProps extends Pick<PanelProps, 'draft' | 'tab' | 'head' | 'onTab'> {
  /** The Documents tab's count. */
  count: number;
  /** The Chat tab's unread dot, which a draft's panel does not draw. */
  dot: ReactNode;
  /** The tab's body. */
  children: ReactNode;
}

/** The panel off a phone: its tab strip, lined up with the project's head, over the tab's body. */
export function PanelFrame({ draft, tab, count, dot, head, onTab, children }: PanelFrameProps) {
  const panelHead = useAlignedHead(head);
  return (
    <aside className="panel" aria-label={labelOf(draft)} data-testid="panel">
      <div ref={panelHead} className="panel-head" role="tablist" data-testid="panel.head">
        {draft ? (
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'draft'}
            className={cn('ptab', tab === 'draft' && 'on')}
            onClick={() => onTab('draft')}
            data-testid="panel.tab.draft"
          >
            Draft
          </button>
        ) : (
          <ChatTab on={tab === 'chat'} dot={dot} onTab={onTab} />
        )}
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'documents'}
          className={cn('ptab', tab === 'documents' && 'on')}
          onClick={() => onTab('documents')}
          data-testid="panel.tab.documents"
        >
          Documents
          {count > 0 && (
            <span className="ptab-count" data-testid="panel.tab.documents.count">
              {count}
            </span>
          )}
        </button>
      </div>
      {children}
    </aside>
  );
}

type PhonePanelProps = Pick<PanelProps, 'projectId' | 'draft' | 'members' | 'tab'> & {
  /** The Documents tab's lists, which the tabs at the bottom read for its count. */
  documents: PanelDocuments;
  /** A view lies over it: it takes no focus. */
  covered: boolean;
};

/** The panel on a phone: its tab alone, with no head (F98.3). */
export function PhonePanel({ projectId, draft, members, tab, documents, covered }: PhonePanelProps) {
  return (
    <aside className="panel" aria-label={labelOf(draft)} inert={covered} data-testid="panel">
      <PanelBody projectId={projectId} draft={draft} members={members} tab={tab} documents={documents} covered={covered} />
    </aside>
  );
}

/** A new project's tabs, a draft's. */
export type NewPanelTab = 'draft' | 'documents';

interface NewPanelProps {
  tab: NewPanelTab;
  /** The new project's head, once drawn, which the panel's head lines up with. */
  head: HTMLElement | null;
  onTab: (tab: NewPanelTab) => void;
}

/** A new project's panel, off a phone, before its draft exists: a draft's, Draft first. */
export function NewPanel({ tab, head, onTab }: NewPanelProps) {
  const panelHead = useAlignedHead(head);
  return (
    <aside className="panel" aria-label={labelOf(true)} data-testid="panel">
      <div ref={panelHead} className="panel-head" role="tablist" data-testid="panel.head">
        {(['draft', 'documents'] as const).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={cn('ptab', tab === key && 'on')}
            onClick={() => onTab(key)}
            data-testid={`panel.tab.${key}`}
          >
            {key === 'draft' ? 'Draft' : 'Documents'}
          </button>
        ))}
      </div>
      <NewPanelBody tab={tab} />
    </aside>
  );
}

/** A new project's panel on a phone: its tab alone, with no head. */
export function NewPhonePanel({ tab }: { tab: NewPanelTab }) {
  return (
    <aside className="panel" aria-label={labelOf(true)} data-testid="panel">
      <NewPanelBody tab={tab} />
    </aside>
  );
}

function NewPanelBody({ tab }: { tab: NewPanelTab }) {
  return <ScrollingBody>{tab === 'draft' ? <DraftEmpty /> : <NewDocumentsTab />}</ScrollingBody>;
}

const labelOf = (draft: boolean) => (draft ? 'The draft and its documents' : 'The project’s chat and documents');

function PanelBody({ projectId, draft, members, tab, documents, covered }: PhonePanelProps) {
  if (tab === 'chat') {
    return (
      <div className="panel-body chat" role="tabpanel" data-testid="panel.body">
        <ProjectChat projectId={projectId} members={members} home="panel" covered={covered} />
      </div>
    );
  }
  return (
    <ScrollingBody>
      {tab === 'draft' ? <DraftTab projectId={projectId} /> : <DocumentsTab projectId={projectId} draft={draft} documents={documents} />}
    </ScrollingBody>
  );
}

/** A tab's body that scrolls, under its drawn bar, what is being read in it held over a page that is hidden; the Chat tab's transcript scrolls alone. */
export function ScrollingBody({ children }: { children: ReactNode }) {
  const body = useRef<HTMLDivElement>(null);
  useHeldPlace(body);
  return (
    <div className="scroll-frame">
      <div ref={body} className="panel-body scroll-view" role="tabpanel" data-testid="panel.body">
        <div>{children}</div>
      </div>
      <ScrollBar view={body} testId="panel.scrollbar" />
    </div>
  );
}

/** The Chat tab, with its unread dot (F43). */
function ChatTab({ on, dot, onTab }: { on: boolean; dot: ReactNode; onTab: (tab: PanelTab) => void }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={on}
      className={cn('ptab', on && 'on')}
      onClick={() => onTab('chat')}
      data-testid="panel.tab.chat"
    >
      Chat
      {dot}
    </button>
  );
}

/** The dot, while a reply is unread. */
function ChatDot({ projectId }: { projectId: string }) {
  const unread = useChatDot(projectId);
  return unread && <span className="unread" role="img" aria-label="Unread reply" data-testid="panel.tab.chat.unread" />;
}

/** The panel's head, lined up with the project's: its height, and its tab's baseline on the name's; as it was in a page that is hidden, where the project's has no size. */
export function useAlignedHead(head: HTMLElement | null): RefObject<HTMLDivElement | null> {
  const panelHead = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const own = panelHead.current!;
    const reset = () => {
      own.style.height = '';
      own.style.removeProperty('--tab-top');
    };
    if (head === null) {
      reset();
      return undefined;
    }
    const align = () => {
      // The head's height as it stands with no tab line under it (project-head.css): its bottom
      // padding its top's, and its rule the panel head's.
      const box = getComputedStyle(head);
      const ruled = parseFloat(getComputedStyle(own).borderBottomWidth) - parseFloat(box.borderBottomWidth);
      own.style.height = `${cssPx(head.getBoundingClientRect().height) + parseFloat(box.paddingTop) - parseFloat(box.paddingBottom) + ruled}px`;
      const tab = own.querySelector<HTMLElement>('.ptab')!;
      const want = baselineOf(head.querySelector('h1')!) - head.getBoundingClientRect().top;
      const now = baselineOf(tab) - own.getBoundingClientRect().top;
      const pad = parseFloat(getComputedStyle(tab).paddingTop);
      own.style.setProperty('--tab-top', `${Math.max(0, pad + cssPx(want - now))}px`);
    };
    if (hasSize(head)) align();
    const observer = new SizeObserver(align);
    observer.observe(head);
    return () => {
      observer.disconnect();
      reset();
    };
  }, [head]);
  return panelHead;
}

/** The page's y of the element's first line's baseline, measured by an empty mark put before its content and taken out again. */
function baselineOf(element: Element): number {
  const mark = document.createElement('span');
  mark.style.cssText = 'display:inline-block;width:0;height:0';
  element.prepend(mark);
  const y = mark.getBoundingClientRect().bottom;
  mark.remove();
  return y;
}
