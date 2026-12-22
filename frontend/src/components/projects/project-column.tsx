/**
 * The side column (F1): the project list, the person's projects first, then Other projects, under
 * its head's plus, which opens a new project's chat (F46.1), and at its foot Finished, with its
 * count, and Archived (F1.5, F128.2); or the view one of them opens, in the list's place under a
 * back arrow, the browser keeping none (D012). Each view has the list's find field at its head,
 * "Find a project", which filters that view's projects on the name as it is typed, one muted line
 * where none matches, Esc clearing it. A finished project on screen opens no view and marks no row.
 * The list and the views are the phone's home's too (`phone-home.tsx`), where the plus opens the
 * new project's chat over the home (F98.5) and a view is pushed over the home.
 */

import { useState } from 'react';
import { Link } from '@tanstack/react-router';
import { Archive, ArrowLeft, ChevronDown, ChevronRight, Flag, Plus, type LucideIcon } from 'lucide-react';
import { ProjectTab } from '@/components/projects/project-tab';
import { FindField } from '@/components/shared/find-field';
import { usePhone } from '@/hooks/use-phone';
import { OVER_HOME } from '@/hooks/use-phone-home';
import { useProjectOnScreen } from '@/hooks/use-project-address';
import {
  findProjects,
  groupProjects,
  LIST_VIEWS,
  useArchivedProjects,
  useProjectList,
  type ListView,
  type ProjectTab as Project,
} from '@/hooks/use-projects';
import { rememberInBrowser, useBrowserState, type Group } from '@/lib/browser-state';
import { escapeClears } from '@/lib/keys';

export function ProjectColumn() {
  const [view, setView] = useState<ListView | null>(null);
  return view === null ? <ProjectList onView={setView} /> : <ColumnView view={view} onBack={() => setView(null)} />;
}

const GROUP_NAMES: Record<Group, string> = { others: 'Other projects' };

const VIEW_ICONS: Record<ListView, LucideIcon> = { finished: Flag, archived: Archive };

export function ProjectList({ onView }: { onView: (view: ListView) => void }) {
  const { data } = useProjectList();
  const onScreen = useProjectOnScreen();
  const { chevrons } = useBrowserState();
  // A group the project on screen is in stands open by itself; closed by the person, it stays
  // closed until another project comes on screen.
  const [closed, setClosed] = useState<{ project: string | undefined; groups: Partial<Record<Group, true>> }>({
    project: onScreen,
    groups: {},
  });
  if (closed.project !== onScreen) setClosed({ project: onScreen, groups: {} });

  const groups = groupProjects(data?.projects ?? []);
  const holdsOnScreen = (group: Group) => groups[group].some((project) => project.id === onScreen);
  const isOpen = (group: Group) => chevrons[group] || (holdsOnScreen(group) && !closed.groups[group]);
  const toggle = (group: Group) => {
    const open = isOpen(group);
    rememberInBrowser({ chevrons: { ...chevrons, [group]: !open } });
    if (open && holdsOnScreen(group)) setClosed({ project: onScreen, groups: { ...closed.groups, [group]: true } });
  };

  return (
    <>
      <div className="tabs-head" data-testid="projects.head">
        Projects
        <span className="grow" />
        <NewProjectButton />
      </div>
      <div data-testid="projects.mine">
        {groups.mine.map((project) => (
          <ProjectTab key={project.id} project={project} />
        ))}
      </div>
      <TabsGroup group="others" projects={groups.others} open={isOpen('others')} onToggle={() => toggle('others')} />
      <div className="tabs-foot" data-testid="projects.foot">
        <ViewRow view="finished" count={groups.finished.length} onView={onView} />
        <ViewRow view="archived" onView={onView} />
      </div>
    </>
  );
}

/** A row at the list's foot, a tile's name in size and colour after its icon, which opens its view (F128.2). */
function ViewRow({ view, count, onView }: { view: ListView; count?: number; onView: (view: ListView) => void }) {
  const Icon = VIEW_ICONS[view];
  return (
    <button type="button" className="tabs-nav" onClick={() => onView(view)} data-testid={`projects.row.${view}`}>
      <Icon className="icon" aria-hidden="true" />
      {LIST_VIEWS[view]}
      {count !== undefined && count > 0 && (
        <span className="ptab-count" data-testid={`projects.row.${view}.count`}>
          {count}
        </span>
      )}
    </button>
  );
}

/** The plus: a new project's definition chat, nothing behind it on the server until its first message makes the draft (F46.1). */
function NewProjectButton() {
  const phone = usePhone();
  return (
    <Link
      to="/projects/draft-new"
      state={phone ? OVER_HOME : undefined}
      className="btn btn-ghost btn-sm btn-icon"
      title="New project"
      aria-label="New project"
      data-testid="projects.new"
    >
      <Plus className="icon" aria-hidden="true" />
    </Link>
  );
}

interface TabsGroupProps {
  group: Group;
  projects: Project[];
  open: boolean;
  onToggle: () => void;
}

function TabsGroup({ group, projects, open, onToggle }: TabsGroupProps) {
  if (projects.length === 0) return null;
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <div data-testid={`projects.group.${group}`}>
      <button
        type="button"
        className="tabs-group"
        aria-expanded={open}
        onClick={onToggle}
        data-testid={`projects.group.${group}.toggle`}
      >
        <Chevron className="icon" aria-hidden="true" />
        {GROUP_NAMES[group]}
        <span className="ptab-count" data-testid={`projects.group.${group}.count`}>
          {projects.length}
        </span>
      </button>
      {open && projects.map((project) => <ProjectTab key={project.id} project={project} />)}
    </div>
  );
}

/** A view off a phone, in the list's place: the back arrow and its name, then its projects. */
function ColumnView({ view, onBack }: { view: ListView; onBack: () => void }) {
  return (
    <div data-testid={`projects.${view}`}>
      <div className="tabs-head sub">
        <button
          type="button"
          className="btn btn-ghost btn-sm btn-icon"
          title="Back to the projects"
          aria-label="Back to the projects"
          onClick={onBack}
          data-testid={`projects.${view}.back`}
        >
          <ArrowLeft className="icon" aria-hidden="true" />
        </button>
        {LIST_VIEWS[view]}
      </div>
      <ViewProjects view={view} />
    </div>
  );
}

/** A view's projects under its find field: the list's finished ones, or the archived ones. */
export function ViewProjects({ view }: { view: ListView }) {
  return view === 'finished' ? <FinishedProjects /> : <ArchivedProjects />;
}

function FinishedProjects() {
  const { data } = useProjectList();
  return <FoundProjects view="finished" projects={data && groupProjects(data.projects).finished} />;
}

function ArchivedProjects() {
  const { data } = useArchivedProjects();
  return <FoundProjects view="archived" projects={data?.projects} />;
}

/** The find field, then the tabs of the projects it finds, once read; or that there are none, or that none matches. */
function FoundProjects({ view, projects }: { view: ListView; projects: Project[] | undefined }) {
  const [find, setFind] = useState('');
  const found = projects && findProjects(projects, find);
  return (
    <>
      <div className="tabs-find">
        <FindField
          value={find}
          onChange={setFind}
          placeholder="Find a project"
          onKeyDown={escapeClears(find, () => setFind(''))}
          testId={`projects.${view}.find`}
        />
      </div>
      {found?.length === 0 && (
        <p className="tabs-none" data-testid={`projects.${view}.none`}>
          {find.trim() === '' ? 'None yet' : `No project matches “${find.trim()}”`}
        </p>
      )}
      {found?.map((project) => <ProjectTab key={project.id} project={project} archived={view === 'archived'} />)}
    </>
  );
}
