/**
 * The phone's home (F98.6), at the bare address: under the gold bar its head, the top bar's block
 * of colour (`home-head.tsx`), and the project list as the side column has it (F1), the plus at its
 * head, each group closed until opened, no project marked as on screen; at its foot the home's tab
 * line, Projects showing (`home-tabs.tsx`, F175.5). A row opens its project's Timeline over the
 * home (F98.3). Finished and Archived, the rows at the list's foot, each open a view of their own
 * pushed over the home and its head (F128.2, F98.4), an entry in the browser's history, so that a
 * reload keeps it and Back from a project opened there shows it again: its arrow back, Esc and Back
 * take it off. `HomeFrame` and `HomeView` are the home and a view as they are laid out, each part
 * that reads handed to them.
 */

import { useRef, type ReactNode } from 'react';
import { useNavigate, useRouter, useRouterState } from '@tanstack/react-router';
import { ArrowLeft } from 'lucide-react';
import { ProjectList, ViewProjects } from '@/components/projects/project-column';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { HomeHead } from '@/components/shell/home-head';
import { HomeTabs } from '@/components/shell/home-tabs';
import { LIST_VIEWS, type ListView } from '@/hooks/use-projects';
import { usePerson } from '@/hooks/use-self';
import { useEscape } from '@/lib/keys';

export function PhoneHome() {
  const person = usePerson();
  const view = useRouterState({ select: (state) => state.location.state.homeView });
  const navigate = useNavigate();
  if (view !== undefined) {
    return (
      <HomeView view={view}>
        <ViewProjects view={view} />
      </HomeView>
    );
  }
  return (
    <HomeFrame head={<HomeHead self={person} />} tabs={<HomeTabs shown="projects" />}>
      <ProjectList onView={(homeView) => void navigate({ to: '/', state: { homeView } })} />
    </HomeFrame>
  );
}

interface HomeFrameProps {
  head: ReactNode;
  /** The home's tab line, at its foot. */
  tabs: ReactNode;
  /** The project list. */
  children: ReactNode;
}

/** The home itself, around its head, the project list and its tab line. */
export function HomeFrame({ head, tabs, children }: HomeFrameProps) {
  return (
    <div className="home" data-testid="home">
      {head}
      <HomeList label="Projects">{children}</HomeList>
      {tabs}
    </div>
  );
}

/** A view over the home, around its projects, `children`; Esc takes it off, as its arrow back does. */
export function HomeView({ view, children }: { view: ListView; children: ReactNode }) {
  const router = useRouter();
  const back = () => router.history.back();
  useEscape('overlay', true, back);
  const name = LIST_VIEWS[view];
  return (
    <div className="home" data-testid={`projects.${view}`}>
      <header className="feed-head phone-head">
        <button
          type="button"
          className="btn btn-ghost btn-icon head-home"
          title="Back to the projects"
          aria-label="Back to the projects"
          onClick={back}
          data-testid={`projects.${view}.back`}
        >
          <ArrowLeft className="icon" aria-hidden="true" />
        </button>
        <h1>{name}</h1>
      </header>
      <HomeList label={`${name} projects`}>{children}</HomeList>
    </div>
  );
}

/** The home's list, or a view's, scrolling under its drawn bar. */
function HomeList({ label, children }: { label: string; children: ReactNode }) {
  const list = useRef<HTMLElement>(null);
  return (
    <div className="scroll-frame">
      <nav ref={list} className="home-list scroll-view" aria-label={label} data-testid="home.list">
        {children}
      </nav>
      <ScrollBar view={list} testId="home.list.scrollbar" />
    </div>
  );
}
