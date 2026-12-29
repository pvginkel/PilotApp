/**
 * The project list and the archived projects, as GET /api/projects/ui/projects reads them, and a
 * project's head, as GET /api/projects/ui/projects/<id> does. Each refetches when the window comes
 * back into focus, after the person's own writes, which invalidate every query, and on a project's
 * live event (F1, F2, F80.2; use-project-events.ts).
 */

import { useGetProjects, useGetProjectsByProjectId } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

export type ProjectTab = components['schemas']['ProjectListResponseSchema.e86ccd6.ProjectTabSchema'];

function useProjects(archived: boolean, scope: string) {
  const query = useGetProjects({ query: { archived } }, { refetchOnWindowFocus: 'always' });
  useUiStateInstrumentation(scope, { isLoading: query.isLoading, error: query.error });
  return query;
}

export function useProjectList() {
  return useProjects(false, 'projects.list');
}

export function useArchivedProjects() {
  return useProjects(true, 'projects.archived');
}

type Badge = ProjectTab['badge'];

/** Whether a tile's badge is a ring: the only item it counts folded on the timeline (F1.4, F12.3). */
export const isRing = (badge: Badge): boolean => badge.count === 1 && badge.folded === 1;

/** Whether a tile's badge is tinted: one of its items urgent, and the badge no ring, which is blue (F1.4). */
export const isTinted = (badge: Badge): boolean => badge.urgent && !isRing(badge);

/**
 * Whether any project's tile in the list has its badge tinted (F1.4), from the list's own read: the
 * amber dot on the way back to the list (F98.7).
 */
export function useListTinted(): boolean {
  const { data } = useGetProjects({ query: { archived: false } }, { refetchOnWindowFocus: 'always' });
  return data?.projects.some(({ badge }) => isTinted(badge)) ?? false;
}

/**
 * Whether the project's badge is a ring, from the read of the list its tile stands in, the archived
 * projects' for an archived one: the timeline's "N open above" is muted then (F11).
 */
export function useBadgeRing(projectId: string): boolean {
  const archived = useArchived(projectId);
  const { data } = useGetProjects({ query: { archived } }, { refetchOnWindowFocus: 'always' });
  const tab = data?.projects.find((project) => project.id === projectId);
  return tab !== undefined && isRing(tab.badge);
}

interface Groups {
  /** The person's projects, under the list's head. */
  mine: ProjectTab[];
  others: ProjectTab[];
  /** Finished's, a view of its own at the list's foot. */
  finished: ProjectTab[];
}

/** The list's groups (F1.5, F1.7), and the finished projects, member or not, which Finished shows (F128.2). */
export function groupProjects(projects: ProjectTab[]): Groups {
  const active = projects.filter((project) => project.state !== 'finished');
  return {
    mine: active.filter((project) => project.member),
    others: active.filter((project) => !project.member),
    finished: projects.filter((project) => project.state === 'finished'),
  };
}

/**
 * The project the bare address opens off a phone: the one the browser remembers, `remembered` its
 * id, while it is in the list, else the list's first (F1.6, F133), the finished ones after both
 * groups; none where the list is empty.
 */
export function projectToOpen(projects: ProjectTab[], remembered: string | null): ProjectTab | undefined {
  const { mine, others, finished } = groupProjects(projects);
  const listed = [...mine, ...others, ...finished];
  return listed.find((tab) => tab.id === remembered) ?? listed[0];
}

/** The views at the list's foot, each a list of its own (F1.5, F128.2), by their names. */
export const LIST_VIEWS = { finished: 'Finished', archived: 'Archived' } as const;
export type ListView = keyof typeof LIST_VIEWS;

/** The name a project's tab shows: a draft with none yet is "New project". */
export const shownName = (project: ProjectTab): string => project.name ?? 'New project';

/** The projects whose shown name holds what the find field holds, in any case; all of them while it holds nothing. */
export function findProjects(projects: ProjectTab[], text: string): ProjectTab[] {
  const finding = text.trim().toLowerCase();
  return finding === '' ? projects : projects.filter((project) => shownName(project).toLowerCase().includes(finding));
}

export type ProjectHead = components['schemas']['ProjectHeadSchema.e86ccd6'];

export function useProjectHead(id: string) {
  const query = useGetProjectsByProjectId({ path: { project_id: id } }, { refetchOnWindowFocus: 'always' });
  useUiStateInstrumentation('project.head', { isLoading: query.isLoading, error: query.error });
  return query;
}

/**
 * Whether the project is archived, from the head the page already reads (useProjectHead), its
 * cache shared and not read again on mount; false until it is read.
 */
export function useArchived(id: string): boolean {
  return useGetProjectsByProjectId({ path: { project_id: id } }, { refetchOnMount: false }).data?.archived ?? false;
}
