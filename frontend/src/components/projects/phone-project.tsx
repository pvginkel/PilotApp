/**
 * A project's screen on a phone (F98.3), over the home (F98.6): its head in one line
 * (`phone-head.tsx`), its arrow showing the home again from any tab, the tab showing,
 * and the tabs at the bottom — Timeline, Chat, Plan and Documents; a draft's Chat, the definition
 * chat in the timeline's place, Create project at its end (D119), Draft and Documents. Each tab is
 * its icon over its name, the one showing in the primary's tint, its icon on a pill; Chat carries
 * the unread dot (F43) and Documents its count (F37.3) on the icon's corner. Chat, Documents and
 * Draft are the side panel's tabs without its head (F38.1), the phone's Documents listing the
 * handbook under the project document; Plan the plan popover's content as a page (F3.7), which the
 * head's donut shows too. The Timeline, or a draft's Chat, keeps its place under the other tabs.
 * What opens from a tab is a view pushed over the head and the tabs (F98.4), a view opened from a
 * view on top of it; an item's address, and a block's whose item is no card, is the Timeline gone to
 * the item or the block. Discuss and *In the chat* anywhere on it show the Chat tab, a draft's its
 * Chat, an ask of the draft gone to the Draft tab at it, and a place in the plan the Plan tab at
 * it, the plan's own note the head's notes (`use-plan-place.ts`), every view taken off first. The tab
 * and the views are the entry's in the browser's history, and a view keeps its scroll while another
 * lies over it (`use-phone-tab.ts`).
 */

import type { ReactNode } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { Files, FileText, List, ListChecks, MessagesSquare, type LucideIcon } from 'lucide-react';
import { ProjectChat } from '@/components/chat/project-chat';
import { PhonePanel } from '@/components/panel/panel';
import { CreateProject } from '@/components/projects/create-project';
import { PhoneHead } from '@/components/projects/phone-head';
import { PlanPage } from '@/components/projects/plan-popover';
import { Timeline } from '@/components/timeline/timeline';
import { useChatDot } from '@/hooks/use-chats';
import { discussIn, DiscussContext } from '@/hooks/use-discuss';
import { DraftBlockContext, goToDraftBlock, useDraftLanding, type DraftLanding } from '@/hooks/use-draft-place';
import { goToChat, InChatContext, type ChatPlace } from '@/hooks/use-in-chat';
import { usePanelDocuments } from '@/hooks/use-panel';
import { goToPlan, isOwnNote, usePlanLanding, type PlanLanding, type PlanPlace } from '@/hooks/use-plan-place';
import { DRAFT_TABS, PhoneViewContext, PROJECT_TABS, usePhoneTab, type PhoneTab } from '@/hooks/use-phone-tab';
import { useShownProject } from '@/hooks/use-project-address';
import type { ProjectHead as Project } from '@/hooks/use-projects';
import { cn } from '@/lib/utils';

interface PhoneProjectProps {
  projectId: string;
  /** The project's head, once read. */
  project: Project | undefined;
  /** Whether a view the address opens lies over the screen; null while a read says whether one does. */
  overlaid: boolean | null;
  /** The item or the block the address goes to on the Timeline, and its entry's press. */
  goneTo: { item: string; block: string | null; press: number | undefined } | null;
  /** The ask of the draft the address goes to. */
  draftBlock: DraftLanding | null;
  /** Where in the plan the address goes. */
  plan: PlanLanding | null;
  /** The view the address opens. */
  children: ReactNode;
}

export function PhoneProject({ projectId, project, overlaid: opens, goneTo, draftBlock, plan, children }: PhoneProjectProps) {
  const draft = project?.state === 'draft';
  const { tab, show, home, views, back, scroll, keep, following } = usePhoneTab(draft, opens);
  const overlaid = opens === true;
  const { address } = useShownProject();
  const documents = usePanelDocuments(projectId);
  const unread = useChatDot(projectId);
  const navigate = useNavigate();
  const chatTab = draft ? 'timeline' : 'chat';
  const discuss = (link: string) => {
    discussIn(projectId, link);
    show(chatTab);
  };
  const inChat = (place: ChatPlace) => {
    goToChat(projectId, place);
    show(chatTab);
  };
  const toDraftBlock = (block: string) => {
    if (!draft) {
      void navigate({ to: '/projects/$address/project', params: { address } });
      return;
    }
    goToDraftBlock(projectId, block);
    show('draft');
  };
  // An address followed lands once it has taken the Timeline's entry's place.
  useDraftLanding(following ? null : draftBlock, toDraftBlock);
  const toPlan = (place: PlanPlace) => {
    goToPlan(projectId, place);
    if (!isOwnNote(place)) show('plan');
  };
  usePlanLanding(following ? null : plan, toPlan);
  const away = tab !== 'timeline';
  return (
    <DiscussContext.Provider value={discuss}>
      <InChatContext.Provider value={inChat}>
        <DraftBlockContext.Provider value={toDraftBlock}>
          <div className="project">
            {project && (
              <div className="project-main" inert={overlaid}>
                <PhoneHead project={project} onHome={home} onPlan={() => show('plan')} />
                <div className="phone-page" data-tab={tab} data-testid="project.phone-page">
                  {draft ? (
                    <ProjectChat
                      projectId={projectId}
                      members={project.members}
                      home="feed"
                      covered={overlaid || away}
                      end={<CreateProject project={project} />}
                    />
                  ) : (
                    <Timeline projectId={projectId} address={following ? null : goneTo} inert={overlaid || away} />
                  )}
                  {(tab === 'chat' || tab === 'documents' || tab === 'draft') && (
                    <PhonePanel projectId={projectId} draft={draft} members={project.members} tab={tab} documents={documents} covered={overlaid} />
                  )}
                  {tab === 'plan' && <PlanPage projectId={projectId} tasks={project.tasks} />}
                </div>
                <PhoneTabs draft={draft} tab={tab} count={documents.count} unread={unread} onTab={show} />
              </div>
            )}
            <PhoneViewContext.Provider value={{ back, under: views.at(-2) ?? null, scroll, keep }}>{children}</PhoneViewContext.Provider>
          </div>
        </DraftBlockContext.Provider>
      </InChatContext.Provider>
    </DiscussContext.Provider>
  );
}

const TABS: Record<PhoneTab, { name: string; icon: LucideIcon }> = {
  timeline: { name: 'Timeline', icon: List },
  chat: { name: 'Chat', icon: MessagesSquare },
  plan: { name: 'Plan', icon: ListChecks },
  documents: { name: 'Documents', icon: Files },
  draft: { name: 'Draft', icon: FileText },
};

interface PhoneTabsProps {
  draft: boolean;
  tab: PhoneTab;
  /** The Documents tab's count. */
  count: number;
  /** The unread dot stands on the Chat tab (F43). */
  unread: boolean;
  onTab: (tab: PhoneTab) => void;
}

/** The tabs at the bottom; a new project's too (`new-project.tsx`), a draft's. */
export function PhoneTabs({ draft, tab, count, unread, onTab }: PhoneTabsProps) {
  return (
    <nav className="phone-tabs" role="tablist" aria-label="The project" data-testid="project.tabs">
      {(draft ? DRAFT_TABS : PROJECT_TABS).map((key) => {
        const { name, icon: Icon } = key === 'timeline' && draft ? TABS.chat : TABS[key];
        const dot = key === 'chat' && unread;
        return (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={key === tab}
            aria-label={dot ? `${name}, a reply unread` : undefined}
            className={cn('ttab', key === tab && 'on')}
            onClick={() => onTab(key)}
            data-testid={`project.tabs.${key}`}
          >
            <span className="pill">
              <Icon className="icon" aria-hidden="true" />
              {dot && <span className="unread" data-testid="project.tabs.chat.unread" />}
              {key === 'documents' && count > 0 && (
                <span className="ptab-count" data-testid="project.tabs.documents.count">
                  {count}
                </span>
              )}
            </span>
            {name}
          </button>
        );
      })}
    </nav>
  );
}
