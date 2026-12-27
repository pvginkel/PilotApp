/**
 * The project list whole, in the side column (F1): the projects a test gives, each tab with its status
 * icon, whose pause and resume are the test's own call, or refused with a `console.error`, which
 * fails the test.
 */

import type { ReactNode } from 'react';
import { ProjectListBody } from '@/components/projects/project-column';
import { ProjectTile } from '@/components/projects/project-tab';
import { StatusMark } from '@/components/projects/status-icon';
import type { ListView, ProjectTab } from '@/hooks/use-projects';

/** Ada's open project Camping on its tab, idle, nothing waiting and no plan. */
export const projectTab = (over: Partial<ProjectTab> = {}): ProjectTab => ({
  id: 'camping',
  address: 'camping',
  name: 'Camping',
  ticket: null,
  state: 'open',
  status: 'idle',
  member: true,
  finished_at: null,
  badge: { count: 0, urgent: false, folded: 0 },
  progress: { done: 0, total: 0, in_progress: [] },
  ...over,
});

type Turn = Parameters<typeof StatusMark>[0]['onTurn'];

interface TileProps {
  project: ProjectTab;
  /** The project is the one on screen. */
  onScreen?: boolean;
  archived?: boolean;
  /** Its icon's act, by the project's id. */
  onTurn?: (id: string, kind: Parameters<Turn>[0]) => Promise<void>;
}

const unexpected: NonNullable<TileProps['onTurn']> = (id, kind) => {
  console.error(`The test gave no write for ${id}: ${kind}`);
  return Promise.reject(new Error(kind));
};

/** A project's tab with its status icon. */
export const Tile = ({ project, onScreen = false, archived = false, onTurn = unexpected }: TileProps) => (
  <ProjectTile
    project={project}
    onScreen={onScreen}
    icon={<StatusMark project={project} archived={archived} asked={null} onTurn={(kind) => onTurn(project.id, kind)} />}
  />
);

/** The side column around a list, `width` px wide where a test gives one. */
export const Column = ({ width, children }: { width?: number; children: ReactNode }) => (
  <nav className="tabs" aria-label="Projects" style={{ width }}>
    <div className="tabs-view scroll-view">{children}</div>
  </nav>
);

interface WholeListProps extends Pick<TileProps, 'onTurn'> {
  projects: ProjectTab[];
  /** The id of the project on screen. */
  onScreen?: string;
  onView?: (view: ListView) => void;
}

/** The list itself, without the column around it. */
export const WholeProjectList = ({ projects, onScreen, onView = () => undefined, onTurn }: WholeListProps) => (
  <ProjectListBody
    projects={projects}
    onScreen={onScreen}
    onView={onView}
    tile={(project) => <Tile key={project.id} project={project} onScreen={project.id === onScreen} onTurn={onTurn} />}
  />
);
