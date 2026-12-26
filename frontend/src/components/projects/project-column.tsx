/**
 * The side column (F1): the project list, the person's projects first, then Other projects, under
 * its head, Chat's list's (F1.8): the find field, "Find a project", then New project, the project
 * glyph with a plus, which opens a new project's chat (F46.1); and at its foot Finished, with its
 * count, and Archived (F1.5, F128.2); or the view one of them opens, in the list's place under a
 * back arrow, the browser keeping none (D012). The head scrolls with the tiles. Its field filters
 * every group on the name the tile shows as it is typed, a group with a match standing open while
 * it has text, one muted line where none matches, Esc clearing it; Finished and Archived are out of
 * its reach. Each view has a field of its own at its head, which filters that view's projects the
 * same way. A finished project on screen opens no view and marks no row. The list and the views are
 * the phone's home's too (`phone-home.tsx`), where New project opens the new project's chat over
 * the home (F98.5) and a view is pushed over the home.
 */

import { useState } from 'react';
import { Link } from '@tanstack/react-router';
import { Archive, ArrowLeft, ChevronDown, ChevronRight, Flag, type LucideIcon } from 'lucide-react';
import { ProjectTab } from '@/components/projects/project-tab';
import { FindField } from '@/components/shared/find-field';
import { ProjectGlyph } from '@/components/shared/project-glyph';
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
  const [find, setFind] = useState('');
  // A group the project on screen is in stands open by itself; closed by the person, it stays
  // closed until another project comes on screen.
  const [closed, setClosed] = useState<{ project: string | undefined; groups: Partial<Record<Group, true>> }>({
    project: onScreen,
    groups: {},
  });
  if (closed.project !== onScreen) setClosed({ project: onScreen, groups: {} });

  const projects = data?.projects ?? [];
  const finding = find.trim() !== '';
  const groups = groupProjects(projects);
  const found = groupProjects(findProjects(projects, find));
  const holdsOnScreen = (group: Group) => groups[group].some((project) => project.id === onScreen);
  const isOpen = (group: Group) => finding || chevrons[group] || (holdsOnScreen(group) && !closed.groups[group]);
  const toggle = (group: Group) => {
    const open = isOpen(group);
    rememberInBrowser({ chevrons: { ...chevrons, [group]: !open } });
    if (open && holdsOnScreen(group)) setClosed({ project: onScreen, groups: { ...closed.groups, [group]: true } });
  };

  return (
    <>
      <div className="tabs-find" data-testid="projects.head">
        <FindField
          value={find}
          onChange={setFind}
          placeholder="Find a project"
          onKeyDown={escapeClears(find, () => setFind(''))}
          testId="projects.find"
        />
        <NewProjectButton />
      </div>
      {finding && found.mine.length + found.others.length === 0 && (
        <p className="tabs-none" data-testid="projects.none">
          No project matches “{find.trim()}”
        </p>
      )}
      <div data-testid="projects.mine">
        {found.mine.map((project) => (
          <ProjectTab key={project.id} project={project} />
        ))}
      </div>
      <TabsGroup group="others" projects={found.others} open={isOpen('others')} onToggle={() => toggle('others')} />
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

/**
 * New project, an icon button of New chat's form, the project glyph with a plus: a new project's
 * definition chat, nothing behind it on the server until its first message makes the draft (F46.1).
 */
export function NewProjectButton() {
  const phone = usePhone();
  return (
    <Link
      to="/projects/draft-new"
      state={phone ? OVER_HOME : undefined}
      className="btn btn-ghost btn-icon"
      title="New project"
      aria-label="New project"
      data-testid="projects.new"
    >
      <ProjectGlyph plus className="icon" aria-hidden="true" />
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
      <div className="tabs-head">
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
