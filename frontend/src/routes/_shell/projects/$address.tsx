/**
 * A project at its own address (F1.6), its slug or a draft's `draft-<number>` (`use-project-address.ts`):
 * its head over its timeline. At its id, or a created project's `draft-<number>`, it is the same
 * screen, and its own address takes the other's place. The browser remembers it as the current
 * project, which the bare address opens. An address under it that names a thing of the project, a
 * link of Pilot's or an address by id, the link's alias, lands as `use-landing.ts` reads it, the bar
 * then holding the thing's full link (F185.6). Under it an item's address, under `items/` or
 * `inbox/`, and under that a block's, open the timeline at the item or the block, and a document's opens
 * the document (F97), as a block's does where its document is a card, at the block (F33), the
 * document's own address giving way in the bar to its item's link, at which its entry shows it but
 * a reload lands on the timeline at the item (`use-landing.ts`), and the address under a
 * document's of the box of Pilot's questions to its writer at the box (F52.2), which gives way so
 * too once the box is gone to. A press on a link lands again each time (`use-reached.ts`). An
 * attachment's address under an item's or a document's opens it (F28.5), and under the project's,
 * by its path or its id, wherever it hangs, a draft's material hung on nothing (F36.6). The
 * handbook's address, the journal's and the project document's, `project` or `project-document`,
 * open it (F129.4, F169.4, F37.4); an ask of the draft's, `project/blocks/<id>`, goes to it in the
 * Draft tab, and past Create opens the project document; a plan task's, `plan/<id>`, goes to it in
 * the plan, and a plan note's, `plan/notes/<id>`, under its step there or in the head's notes
 * (`use-plan-place.ts`), what is gone from the plan opening the plan with a toast that says so; a
 * work item's session log's opens it (F69):
 * off a phone a popover over the tab showing, the one the line showed last, as its own address
 * draws it (F69.1); a done work item's debrief's, under it, opens the debrief there (F26.9), and
 * its full debrief's, under that, the full debrief in the debrief's place (F26.10). A
 * conversation's opens its transcript where the session log opens (F150.24).
 * Another project's address closes them. A draft has its
 * definition chat in the timeline's place (F46.1), once the head says it is one, Create project at
 * its end once the project can be created (D119). Off a phone, what opens as a document is a tab
 * in the timeline's place (F28.1, F28.8), the tab line the head's last row while one is open
 * (`use-doc-tabs.ts`), the address following the tab showing and a move to another of the
 * project's addresses replacing the browser's entry (F97); beside the head and the timeline stands
 * the side panel, the project's own and always open (F38.1), its width dragged at its divider. Discuss anywhere on the project's
 * screens shows its Chat tab, with what it quotes in the composer (F39), and *In the chat* on a
 * block answered in the chat shows it there at the message that gave the answer (F42.3). A draft's
 * panel has the Draft and Documents tabs (F46.3), its chat standing in the timeline's place: there
 * Discuss and *In the chat* take the definition chat, showing its tab. An ask of the draft gone to
 * from its chat opens the Draft tab at it, and past Create the project document. While a tab
 * shows, the timeline under it takes no focus; the head's buttons, the tab line and the panel
 * beside it do, at the narrow width as on a wide window (F98.2), and so does what lies under the
 * session log's popover. On a phone the screen
 * is its own (`PhoneProject`), its tabs at the bottom standing for the panel, whose state it leaves
 * alone, and what the address opens a view pushed over them (F98.4), but for an item's address, and
 * a block's whose item is no card, which opens its Timeline tab at the item or the block (F94.2).
 * The router keeps the screen showing until the project's head and its timeline, or a draft's
 * chats, are read, and what an address under it opens as a document, its document; the project's
 * tab in the list reads them on hover or touch (`screen-reads.ts`).
 */

import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { createFileRoute, redirect, useMatches, useNavigate, useRouter } from '@tanstack/react-router';
import { ProjectChat } from '@/components/chat/project-chat';
import { AttachmentOverlay } from '@/components/overlay/attachment-overlay';
import { ConversationOverlay } from '@/components/overlay/conversation-overlay';
import { DebriefOverlay } from '@/components/overlay/debrief-overlay';
import { DocumentOverlay } from '@/components/overlay/document-overlay';
import { HandbookOverlay, JournalOverlay, ProjectDocumentOverlay } from '@/components/overlay/project-document-overlay';
import { SessionLogOverlay } from '@/components/overlay/session-log-overlay';
import { Panel } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { CreateProject } from '@/components/projects/create-project';
import { DocTabs } from '@/components/projects/doc-tabs';
import { PhoneProject } from '@/components/projects/phone-project';
import { ProjectHead } from '@/components/projects/project-head';
import { isCard } from '@/components/timeline/document-state';
import { Timeline } from '@/components/timeline/timeline';
import { DocTabContext, tabLeftOn, TabMovesContext, useDocTabs } from '@/hooks/use-doc-tabs';
import { discussIn, DiscussContext } from '@/hooks/use-discuss';
import { DraftBlockContext, goToDraftBlock, useDraftLanding, type DraftLanding } from '@/hooks/use-draft-place';
import { useEstimates } from '@/hooks/use-estimates';
import { CLARIFICATION, DRAFT_BLOCK, planLandingOf, useGoneToast, useItemDocument, useLanding, useLinkInBar, usePressAt } from '@/hooks/use-landing';
import { goToChat, InChatContext, type ChatPlace } from '@/hooks/use-in-chat';
import { enterPlan } from '@/hooks/use-open-steps';
import { usePanel } from '@/hooks/use-panel';
import { isPhone, usePhone } from '@/hooks/use-phone';
import { goToPlan, usePlanLanding, type PlanLanding } from '@/hooks/use-plan-place';
import { knowAt, ShownProjectContext, useProjectIdAt, useShownProject } from '@/hooks/use-project-address';
import { useProjectHead, type ProjectHead as ProjectHeadOf } from '@/hooks/use-projects';
import { useTimelineItem, type TimelineItem } from '@/hooks/use-timeline';
import { rememberInBrowser, type DocTab } from '@/lib/browser-state';
import { useGetItemsDocumentByItemId } from '@/lib/api/generated/hooks';
import { addressUnder, pathWithin } from '@/lib/project-paths';
import { readFirst, readProject } from '@/lib/screen-reads';

export const Route = createFileRoute('/_shell/projects/$address')({
  // Off a phone, a project gone to from its row in the list shows the tab it was left on, at the
  // tab's address in the entry's place (F1.6); at its own address however else, its timeline.
  beforeLoad: ({ location, params, preload }) => {
    const row = location.state.fromList;
    const tab = !preload && row !== undefined && !isPhone() ? tabLeftOn(row) : null;
    if (tab !== null) throw redirect({ href: addressUnder(params.address, tab.path), replace: true });
  },
  loader: readFirst(({ address }: { address: string }) => readProject(address)),
  component: Project,
});

/**
 * The project at the address, once the address is resolved to its id. Everything it opens under
 * its route starts closed on each project, and its timeline at its end (F1.6), or at the address it
 * is opened at; another of the same project's addresses keeps all of it.
 */
function Project() {
  const { address } = Route.useParams();
  const id = useProjectIdAt(address);
  if (id === undefined) return null;
  return <ProjectAt key={id} projectId={id} address={address} />;
}

function ProjectAt({ projectId, address }: { projectId: string; address: string }) {
  useEffect(() => rememberInBrowser({ project: projectId }), [projectId]);
  useEffect(() => enterPlan(projectId), [projectId]);
  const { data } = useProjectHead(projectId);
  const archived = data?.archived ?? false;
  const autopilotOff = data?.autopilot === false;
  const shown = useMemo(() => ({ id: projectId, address, archived, autopilotOff }), [projectId, address, archived, autopilotOff]);
  const phone = usePhone();
  const router = useRouter();
  // At another of its addresses, an id or a created project's `draft-<number>`, the project's own
  // takes its place in the entry, the rest of the path and the entry's state kept: a phone's views.
  // Known at it first, it is the same screen there, never drawn afresh while it is looked up.
  const named = data?.address;
  useEffect(() => {
    if (named === undefined || named === address) return;
    knowAt(named, projectId);
    const { href, state } = router.history.location;
    router.history.replace(href.replace(/^\/projects\/[^/?#]+/, `/projects/${named}`), state);
  }, [named, address, projectId, router]);
  // The matches' address: the router takes a new location a render before the matches it draws.
  const at = useMatches({ select: (matches) => matches.at(-1)!.pathname });
  const { route: logRoute, sessionId, conversationId } = shownAt(router, at);
  // Off a phone the session log's address, and a conversation's, names no tab: the one under it is the line's last.
  const under = phone || (sessionId === undefined && conversationId === undefined) ? null : tabLeftOn(projectId);
  const pathname = under === null ? at : addressUnder(address, under.path);
  const { route, documentId: documentAt, params } = shownAt(router, pathname);
  const landing = useLanding(projectId, address, route, pathWithin(pathname), params, useItemDocument(at));
  const { itemId, blockId, attachmentId, draftBlock } = landing;
  // Under the session log's popover no press goes to the tab's address.
  const pressAt = usePressAt(at);
  const press = under === null ? pressAt : undefined;
  useGoneToast(landing.gone, pathWithin(pathname), press);
  const plan = planLandingOf(landing, pathWithin(pathname), press);
  const documentId = landing.document ?? documentAt;
  const draft = data?.state === 'draft';
  const addressed = useTimelineItem(projectId, blockId === undefined ? undefined : itemId);
  const box = route === CLARIFICATION;
  // At the box's address the bar waits for the document's read, fetching nothing: the box is drawn
  // with the document and gone to in the commit that draws it, before the bar gives way to the
  // item's link, where it is not gone to.
  const boxRead = useGetItemsDocumentByItemId({ path: { item_id: documentId } }, { enabled: false }).data !== undefined;
  const opened =
    documentId !== undefined ? { documentId, block: null, attachment: attachmentId ?? null, box } : cardAt(addressed, blockId, press);
  // An item's attachment, or the project's by its link, the one overlay at either.
  const attached = documentId === undefined && attachmentId !== undefined ? { itemId: itemId ?? null, attachmentId } : null;
  // A card's block opens its document, not the timeline at it.
  const goneTo = itemId === undefined || attached !== null || opened !== null ? null : { item: itemId, block: blockId ?? null, press };
  const handbook = route === '/_shell/projects/$address/handbook';
  const journal = route === '/_shell/projects/$address/journal';
  // Past Create an ask of the draft opens the project document.
  const projectDocument =
    route === '/_shell/projects/$address/project-document' ||
    route === '/_shell/projects/$address/project' ||
    (route === DRAFT_BLOCK && data !== undefined && !draft);
  const documents = (
    <>
      {opened !== null && <DocumentOverlay projectId={projectId} {...opened} />}
      {attached !== null && <AttachmentOverlay projectId={projectId} {...attached} />}
      {handbook && <HandbookOverlay projectId={projectId} />}
      {journal && <JournalOverlay projectId={projectId} />}
      {projectDocument && <ProjectDocumentOverlay projectId={projectId} />}
    </>
  );
  const log = logAt(projectId, logRoute, sessionId, conversationId);
  // A link waits for the read of what it names, a block's address for the timeline's, which says
  // whether its item is a card, and an ask of the draft's for the head, which says whether it is one.
  const overlaid =
    landing.pending || (blockId !== undefined && addressed === undefined) || (route === DRAFT_BLOCK && data === undefined)
      ? null
      : opened !== null || attached !== null || handbook || journal || projectDocument || log !== null;
  useLinkInBar(projectId, address, pathWithin(pathname), landing, under === null && overlaid !== null && (!box || boxRead));
  // An ask of the draft goes to the Draft tab at it, where its project is a draft.
  const draftPlace = draft && draftBlock !== undefined ? { block: draftBlock, press } : null;
  if (phone) {
    return (
      <ShownProjectContext.Provider value={shown}>
        <Estimates projectId={projectId} />
        <PhoneProject projectId={projectId} project={data} overlaid={overlaid} goneTo={goneTo} draftBlock={draftPlace} plan={plan}>
          {documents}
          {log}
        </PhoneProject>
      </ShownProjectContext.Provider>
    );
  }
  const path = pathWithin(pathname);
  const tab = tabAt({ router, address, route, path, opened, attachmentId, documentId, handbook, journal, projectDocument });
  return (
    <ShownProjectContext.Provider value={shown}>
      <Estimates projectId={projectId} />
      <DeskProject projectId={projectId} project={data} tab={tab} goneTo={goneTo} draftBlock={draftPlace} plan={plan} log={log}>
        {documents}
      </DeskProject>
    </ShownProjectContext.Provider>
  );
}

/** Keeps the badges of the project's running work current (use-estimates.ts), drawing nothing: each of the timeline's moves draws it alone. */
function Estimates({ projectId }: { projectId: string }) {
  useEstimates(projectId);
  return null;
}

interface DeskProjectProps {
  projectId: string;
  project: ProjectHeadOf | undefined;
  /** The tab the address shows, or the session log's popover lies over, none for the timeline. */
  tab: DocTab | null;
  goneTo: { item: string; block: string | null; press: number | undefined } | null;
  /** The ask of the draft the address goes to. */
  draftBlock: DraftLanding | null;
  /** Where in the plan the address goes. */
  plan: PlanLanding | null;
  /** The session log, a done work item's debrief or a conversation's transcript, the address opens in its popover, or none. */
  log: ReactNode | null;
  /** What the tab showing shows. */
  children: ReactNode;
}

/**
 * Off a phone: the head over the tab line, and the timeline, or a draft's definition chat, or the
 * tab showing in its place, the session log's popover over it; the side panel beside them.
 */
function DeskProject({ projectId, project: data, tab, goneTo, draftBlock, plan, log, children }: DeskProjectProps) {
  const { address } = useShownProject();
  const draft = data?.state === 'draft';
  const panel = usePanel(projectId, draft);
  const line = useDocTabs(tab);
  const navigate = useNavigate();
  const covered = tab !== null;
  // A draft's chat is its first tab.
  const toDefinitionChat = () => {
    if (covered) line.show(null);
  };
  const discuss = (link: string) => {
    discussIn(projectId, link);
    if (draft) toDefinitionChat();
    else panel.show('chat');
  };
  const inChat = (place: ChatPlace) => {
    goToChat(projectId, place);
    if (draft) toDefinitionChat();
    else panel.show('chat');
  };
  const toDraftBlock = (block: string) => {
    if (!draft) {
      void navigate({ to: '/projects/$address/project', params: { address }, replace: true });
      return;
    }
    goToDraftBlock(projectId, block);
    panel.show('draft');
  };
  useDraftLanding(draftBlock, toDraftBlock);
  usePlanLanding(plan, (place) => goToPlan(projectId, place));
  const [head, setHead] = useState<HTMLElement | null>(null);
  const [page, setPage] = useState<HTMLElement | null>(null);
  return (
    <TabMovesContext.Provider value>
      <DiscussContext.Provider value={discuss}>
        <InChatContext.Provider value={inChat}>
          <DraftBlockContext.Provider value={toDraftBlock}>
            <div ref={setPage} className="project">
              <div className="project-main">
                {data && <ProjectHead ref={setHead} project={data} />}
                {data && <DocTabs projectId={projectId} draft={draft} line={line} />}
                <div className="stage">
                  {data !== undefined &&
                    (draft ? (
                      <ProjectChat
                        projectId={projectId}
                        members={data.members}
                        home="feed"
                        covered={covered}
                        end={<CreateProject project={data} />}
                      />
                    ) : (
                      <Timeline projectId={projectId} address={goneTo} inert={covered} />
                    ))}
                  {tab !== null && (
                    <DocTabContext.Provider key={tab.key} value={line.shown(tab.key)}>
                      {children}
                    </DocTabContext.Provider>
                  )}
                  {log}
                </div>
              </div>
              {/* Not before the head is read, which says whether it is a draft. */}
              {data !== undefined && (
                <>
                  <PanelDivider project={page} draft={draft} />
                  <Panel projectId={projectId} draft={draft} members={data.members} tab={panel.tab} head={head} onTab={panel.show} />
                </>
              )}
            </div>
          </DraftBlockContext.Provider>
        </InChatContext.Provider>
      </DiscussContext.Provider>
    </TabMovesContext.Provider>
  );
}

/** What an address of the project shows: its route, by its id, and its params. */
function shownAt(router: ReturnType<typeof useRouter>, pathname: string) {
  const [routes, matched] = router.getMatchedRoutes(pathname);
  const params = matched as Partial<Record<string, string>>;
  const { documentId, sessionId, conversationId } = params;
  return { route: routes.at(-1)!.id, documentId, sessionId, conversationId, params };
}

/** An address off a phone and what it opens, which its tab is made of. */
interface AddressTab {
  router: ReturnType<typeof useRouter>;
  address: string;
  route: string;
  /** The address's path within the project. */
  path: string;
  /** The document it opens, at its attachment where it opens one. */
  opened: { documentId: string; attachment: string | null } | null;
  attachmentId: string | undefined;
  documentId: string | undefined;
  handbook: boolean;
  journal: boolean;
  projectDocument: boolean;
}

/** The tab the address shows off a phone, none for the timeline. */
function tabAt({ router, address, route, path, opened, attachmentId, documentId, handbook, journal, projectDocument }: AddressTab): DocTab | null {
  // A document's tab shows it again at its own address, not at a block's or its box's.
  const documentTab = (id: string): DocTab => ({
    key: `document ${id}`,
    kind: 'document',
    id,
    path: pathWithin(router.buildLocation({ to: '/projects/$address/documents/$documentId', params: { address, documentId: id } }).pathname),
  });
  return opened !== null && opened.attachment === null
    ? documentTab(opened.documentId)
    : attachmentId !== undefined
      ? { key: `attachment ${attachmentId}`, kind: 'attachment', id: attachmentId, documentId, path }
      : handbook
        ? { key: 'handbook', kind: 'handbook', id: null, path }
        : journal
          ? { key: 'journal', kind: 'journal', id: null, path }
          : projectDocument
            ? // Its tab shows it again at its own link, not at an ask's.
              { key: 'project-document', kind: 'project-document', id: null, path: route === DRAFT_BLOCK ? 'project' : path }
            : null;
}

/** The session log, a done work item's debrief, its full debrief or a conversation's transcript, that the address at `route` opens in its popover, or none. */
function logAt(projectId: string, route: string, sessionId: string | undefined, conversationId: string | undefined): ReactNode | null {
  const full = route === '/_shell/projects/$address/sessions/$sessionId/debrief/full';
  return conversationId !== undefined ? (
    <ConversationOverlay projectId={projectId} conversationId={conversationId} />
  ) : sessionId === undefined ? null : full || route === '/_shell/projects/$address/sessions/$sessionId/debrief' ? (
    <DebriefOverlay projectId={projectId} sessionId={sessionId} full={full} />
  ) : (
    <SessionLogOverlay projectId={projectId} sessionId={sessionId} />
  );
}

/** The document a block's address opens, at the block, at its entry's press: its item, where it is a card. */
function cardAt(item: TimelineItem | null | undefined, blockId: string | undefined, press: number | undefined) {
  return item !== undefined && item !== null && blockId !== undefined && isCard(item)
    ? { documentId: item.id, block: blockId, press, attachment: null, box: false }
    : null;
}
