/**
 * The screens kept live (F80.2). The server's `project_changed` names a project whose timeline,
 * head or tab moved, and what the screens show of it is read again: its timeline, its head, a
 * document of it in the overlay, its handbook, its journal and its project document, its chats,
 * what the links to its things name (F186), and the project lists' tabs. A chat's open and close, and each move of its session's state, send one:
 * the Chat tab shows a chat that opens, its close, and whether Pilot is answering (F40.3); a
 * conversation's do too, and the timeline shows them (F150.24). A save of any of
 * the project's documents, the handbook, the journal and the project document included, sends one where it
 * changes the text or makes its turn the document's writer, and a turn's end sends one for each
 * document it lets go: Pilot's dots come and go live (F35). Every project's events are heard for as long
 * as the page is open, and all the screens show is read again as they begin to be heard and each time the stream is back (`channels.ts`):
 * nothing waits for the stream, the screens are read without it (SSE-4). A read under way when the event
 * arrives is left to land, and read again once it has (`read-again.ts`).
 * An event a page's write committed names that page, which reads nothing on it: the write's own
 * hook reads every query again once it is answered, so a click reads each query once. A query an
 * event names while no screen shows it is read when one shows it again, and until that read lands
 * it is known as changed unshown: what the cache holds of it may predate the event.
 *
 * The server's `work_moved` carries a work item's session as it moves (F26.2, F80.2): it replaces
 * the item's in its project's timeline as read, with no read of its own, and so in the session log
 * over it; a job's goes too where an item shows it, as its job or as the job after its turn
 * (F59.1). A read of the timeline under way when one arrives may have been made before it, so the
 * moves heard meanwhile go over that read once it lands. They are heard of the project alone that the
 * page shows, behind Chat and the dashboard too. Another's timeline may have moved unheard, and is read again as it is shown.
 */

import { useEffect } from 'react';
import { hashKey, useQueryClient, type QueryClient } from '@tanstack/react-query';
import type { ItemDocument } from '@/hooks/use-document';
import { LANDING } from '@/hooks/use-landing';
import { PERMALINK, type Permalink } from '@/hooks/use-permalink';
import { SENDER } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { feedOf, PROJECTS } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { patchQueryData } from '@/lib/patch-query';
import { readAgain } from '@/lib/read-again';

type Timeline = components['schemas']['TimelineSchema.1fdd8ae'];
type Work = components['schemas']['TimelineSchema.1fdd8ae.WorkSchema'];
type Job = components['schemas']['TimelineSchema.1fdd8ae.JobSchema'];

/** What `project_changed` carries; `sender` is the page whose write committed it. */
interface ProjectChanged {
  project_id: string;
  sender?: string;
}

/** What `work_moved` carries: the item's work. */
interface WorkMoved {
  item_id: string;
  work: Work;
}

const LISTS = ['getProjects'] as const;
const HEAD = 'getProjectsByProjectId';
const TIMELINE = 'getProjectsTimelineByProjectId';
const DOCUMENT = 'getItemsDocumentByItemId';
const HANDBOOK = 'getProjectsHandbookByProjectId';
const JOURNAL = 'getProjectsJournalByProjectId';
const DRAFT = 'getProjectsDraftByProjectId';
const CHATS = 'getProjectsChatsByProjectId';

/** Reads again what the page holds of the projects. */
function readProjectsAgain(projects: ReadonlySet<string>): void {
  const keyed = [...projects].flatMap((project_id) =>
    [HEAD, TIMELINE, HANDBOOK, JOURNAL, DRAFT, CHATS].map((key) => ({ queryKey: [key, { path: { project_id } }] })),
  );
  readAgain(
    { queryKey: LISTS },
    ...keyed,
    // A document's read is keyed by its item; what it read names its project.
    {
      queryKey: [DOCUMENT],
      predicate: (query) => {
        const shown = query.state.data as ItemDocument | undefined;
        return shown !== undefined && projects.has(shown.project_id);
      },
    },
    // A link's read is keyed by the link; what it read names its project.
    {
      queryKey: [PERMALINK],
      predicate: (query) => {
        const named = (query.state.data as Permalink | undefined)?.project;
        return named !== undefined && named !== null && projects.has(named.id);
      },
    },
  );
}

const timelineOf = (project_id: string) => [TIMELINE, { path: { project_id } }];

/**
 * Writes `work` into the item's in its project's timeline as read, and into each item's job and job
 * after its turn that is the item; given `from`, only where the session there is still in one of
 * those states, so that a move heard first is not undone. A timeline an event marked to be read
 * again while no screen showed it stays marked, and is read when one shows it again.
 */
export function moveWork(queryClient: QueryClient, project: string, item: string, work: Work, from?: readonly Work['state'][]): void {
  const moves = (current: Work | null) => from === undefined || (current !== null && from.includes(current.state));
  const moveJob = (job: Job | null) => (job !== null && job.id === item && moves(job.work) ? { ...job, work } : job);
  patchQueryData<Timeline>(queryClient, timelineOf(project), (timeline) =>
    timeline === undefined
      ? undefined
      : {
          ...timeline,
          items: timeline.items.map((each) => {
            const job = moveJob(each.job);
            const afterTurn = moveJob(each.after_turn);
            const moved = each.id === item && moves(each.work) ? { ...each, work } : each;
            return job === each.job && afterTurn === each.after_turn ? moved : { ...moved, job, after_turn: afterTurn };
          }),
        },
  );
}

/** Hears every project's events, for as long as the page is open. */
export function useProjectEvents(): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    // Events that arrive together, as one act can send several, are read again once, after them.
    const pending = new Set<string>();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const unfollow = follow([PROJECTS], {
      hears: {
        project_changed: (data) => {
          const { project_id, sender } = data as ProjectChanged;
          if (sender === SENDER) return;
          pending.add(project_id);
          timer ??= setTimeout(() => {
            timer = undefined;
            readProjectsAgain(new Set(pending));
            // A landing's read is read again once its address is gone to, and the landing shown stays.
            for (const project_id of pending) void queryClient.invalidateQueries({ queryKey: [LANDING, project_id], refetchType: 'none' });
            pending.clear();
          });
        },
      },
      live: () => {
        // The timeline of the project shown is read with its moves (`useProjectMoves`).
        readAgain({ queryKey: [TIMELINE], type: 'inactive' }, ...[...LISTS, HEAD, DOCUMENT, HANDBOOK, JOURNAL, DRAFT, CHATS, PERMALINK].map((key) => ({ queryKey: [key] })));
        void queryClient.invalidateQueries({ queryKey: [LANDING], refetchType: 'none' });
      },
    });
    return () => {
      unfollow();
      clearTimeout(timer);
    };
  }, [queryClient]);
}

/** Hears the moves of the work items of the project that the page shows, for as long as its screen stands. */
export function useProjectMoves(projectId: string): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    const timeline = { queryKey: timelineOf(projectId), exact: true };
    // The moves heard while the timeline is being read, by item.
    const heard = new Map<string, Work>();
    const unfollow = follow([PROJECTS, feedOf(projectId)], {
      hears: {
        work_moved: (data) => {
          const { item_id, work } = data as WorkMoved;
          moveWork(queryClient, projectId, item_id, work);
          if (queryClient.isFetching(timeline) > 0) heard.set(item_id, work);
        },
      },
      live: () => readAgain(timeline),
    });
    const read = hashKey(timeline.queryKey);
    const unwatch = queryClient.getQueryCache().subscribe((event) => {
      if (event.type !== 'updated' || event.query.queryHash !== read) return;
      const { action } = event;
      // A read that starts is made after every move heard so far; one that lands may be older
      // than the moves heard while it was under way. A write of the cache's own is no read.
      if (action.type === 'fetch' || action.type === 'error') heard.clear();
      if (action.type !== 'success' || action.manual === true) return;
      const moves = [...heard];
      heard.clear();
      for (const [item, work] of moves) moveWork(queryClient, projectId, item, work);
    });
    return () => {
      unfollow();
      unwatch();
      // From here on it moves unheard.
      void queryClient.invalidateQueries({ ...timeline, refetchType: 'none' });
    };
  }, [projectId, queryClient]);
}
