/**
 * The phone's home (F98.6), at the bare address: the project list as the side column has it (F1), the
 * plus at its head, each group closed until opened, no project marked as on screen; over it Pilot's bar
 * and under it the navigation, both the shell's (`use-shell-parts.ts`). A row opens its project's
 * Timeline over the home (F98.3). Finished and Archived, the rows at the list's foot, each open a view
 * of their own pushed over the home and its bar (F128.2, F98.4), an entry in the browser's history, so
 * that a reload keeps it and Back from a project opened there shows it again: its arrow back, Esc and
 * Back take it off. `HomeFrame` and `HomeView` are the home and a view as they are laid out, each part
 * that reads handed to them.
 */

import { useRef, type ReactNode } from 'react';
import { useNavigate, useRouter, useRouterState } from '@tanstack/react-router';
import { ArrowLeft } from 'lucide-react';
import { LAYERS, ScrollBar, useEscape } from 'pilot-ui';
import { ProjectList, ViewProjects } from '@/components/projects/project-column';
import { useListPlace } from '@/hooks/use-list-place';
import { LIST_VIEWS, type ListView } from '@/hooks/use-projects';
import { useShellParts } from '@/hooks/use-shell-parts';
import { hashOf, screenOf } from '@/lib/screens';

export function PhoneHome() {
  const view = useRouterState({ select: (state) => state.location.state.homeView });
  // Chat lies over the home, which stays drawn under it.
  const shows = useRouterState({ select: (state) => screenOf(hashOf(state.location.href)) !== 'chat' });
  const navigate = useNavigate();
  useShellParts(shows && view === undefined, { homeBar: true });
  if (view !== undefined) {
    return (
      <HomeView view={view}>
        <ViewProjects view={view} />
      </HomeView>
    );
  }
  return (
    <HomeFrame>
      <ProjectList onView={(homeView) => void navigate({ to: '/', state: { homeView } })} />
    </HomeFrame>
  );
}

/** The home itself around the project list, its `children`. */
export function HomeFrame({ children }: { children: ReactNode }) {
  return (
    <div className="home" data-testid="home">
      <HomeList label="Projects">{children}</HomeList>
    </div>
  );
}

/** A view over the home, around its projects, `children`; Esc takes it off, as its arrow back does. */
export function HomeView({ view, children }: { view: ListView; children: ReactNode }) {
  const router = useRouter();
  const back = () => router.history.back();
  useEscape(LAYERS.sheet, true, back);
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
  useListPlace(list);
  return (
    <div className="scroll-frame">
      <nav ref={list} className="home-list scroll-view" aria-label={label} data-testid="home.list">
        {children}
      </nav>
      <ScrollBar view={list} testId="home.list.scrollbar" />
    </div>
  );
}
