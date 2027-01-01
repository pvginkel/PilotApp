/**
 * The frame off a phone (F98.1): the side column with the project list beside the centre, the Projects
 * screen, the side column at the lists' one width, which the page takes from here, the lists' divider
 * over its right edge (F175.7). At the narrow width (F98.2) the side column is a drawer over the centre
 * at that width, with no divider, behind its scrim, opened from the button at the start of a project's
 * head (D420), which it slides over. At a first sign-in the handle step stands in their place (F137).
 * The loading bar lies at their top. While Chat or the dashboard shows, the Projects screen is out of
 * sight and inert, and what lies under it is out of view (`InView`, F160.5).
 */

import { useRef, useState, type ReactNode } from 'react';
import { InView, ScrollBar } from 'pilot-ui';
import { HandleStep } from '@/components/people/handle-step';
import { LoadingBar } from '@/components/shell/loading-bar';
import { ProjectColumn } from '@/components/projects/project-column';
import { LinksProvider } from '@/components/shared/linked-text';
import { ListDivider } from '@/components/shared/list-divider';
import { DrawerToggle, type Drawer } from '@/components/shell/drawer';
import { usePageListWidth } from '@/hooks/use-list-width';
import { isPerson, PersonProvider, type Self } from '@/hooks/use-self';

interface DeskFrameProps {
  self: Self | undefined;
  /** The project list's drawer, at the narrow width; none on a wide window. */
  drawer: (Drawer & { close: () => void }) | null;
  /** Another screen shows, this one out of sight under it. */
  away: boolean;
  children: ReactNode;
}

export function DeskFrame({ self, drawer, away, children }: DeskFrameProps) {
  usePageListWidth();
  if (self === undefined) return null;
  if (!isPerson(self)) return <HandleStep self={self} />;
  return (
    <PersonProvider value={self}>
      <LinksProvider>
        <DeskBody away={away} drawer={drawer} toggle={drawer && <DrawerToggle drawer={drawer} />} list={<ProjectColumn />}>
          {children}
        </DeskBody>
      </LinksProvider>
    </PersonProvider>
  );
}

interface DeskBodyProps extends Pick<DeskFrameProps, 'drawer' | 'away' | 'children'> {
  /** The button that slides the drawer in, where there is one. */
  toggle?: ReactNode;
  /** The side column's project list. */
  list: ReactNode;
}

/** The Projects screen: the side column, or its drawer with its button, and the centre around its `children`. */
export function DeskBody({ away, drawer, toggle, list, children }: DeskBodyProps) {
  const side = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  return (
    <InView value={!away}>
      <div
        ref={setColumns}
        className={away ? 'app away' : 'app'}
        inert={away}
        data-drawer={drawer === null ? undefined : drawer.open ? 'open' : 'closed'}
        data-testid="shell.app"
      >
        <LoadingBar />
        {toggle}
        <nav className="tabs" aria-label="Projects" data-testid="shell.side">
          <div ref={side} className="tabs-view scroll-view">
            {list}
          </div>
          <ScrollBar view={side} testId="shell.side.scrollbar" />
        </nav>
        {drawer === null && <ListDivider columns={columns} testId="shell.side.divider" />}
        {drawer !== null && <div className="drawer-scrim" onClick={drawer.close} data-testid="shell.scrim" />}
        <main className="centre" data-testid="shell.centre">
          {children}
        </main>
      </div>
    </InView>
  );
}
