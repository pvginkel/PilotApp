/**
 * The frame off a phone (F98.1, F111): the offer of the browser's notifications over the top bar
 * (F146.2), the top bar with the screens' tabs and the gold bar's badges, the side column with the
 * project list beside the centre, the Projects screen, the side column at the lists' one width,
 * which the page takes from here, the lists' divider over its right edge (F175.7). At the narrow
 * width (F98.2) the side column is a drawer over the centre at that width, with no divider, behind
 * its scrim, opened from the top bar's toggle, under the top bar. At a first sign-in the handle
 * step stands under the top bar in their place (F137). The loading bar lies at the top of what is
 * under the top bar. While Chat or the dashboard shows, the Projects screen is out of sight, inert,
 * and the top bar has no drawer's toggle (F160.2), and what lies under it is out of view
 * (`ScreenInView`, F160.5).
 */

import { useRef, useState, type ReactNode } from 'react';
import { HandleStep } from '@/components/people/handle-step';
import { LoadingBar } from '@/components/shell/loading-bar';
import { ProjectColumn } from '@/components/projects/project-column';
import { LinksProvider } from '@/components/shared/linked-text';
import { ListDivider } from '@/components/shared/list-divider';
import { ScrollBar } from '@/components/shared/scroll-bar';
import type { Drawer } from '@/components/shell/drawer';
import { NotificationsOffer } from '@/components/shell/notifications-offer';
import { TopBar } from '@/components/shell/top-bar';
import type { Condition } from '@/hooks/use-conditions';
import { usePageListWidth } from '@/hooks/use-list-width';
import { ScreenInView, type Screens } from '@/hooks/use-screens';
import { isPerson, PersonProvider, type Self } from '@/hooks/use-self';

interface DeskFrameProps {
  self: Self | undefined;
  /** The project list's drawer, at the narrow width; none on a wide window. */
  drawer: (Drawer & { close: () => void }) | null;
  screens: Screens;
  conditions: Condition[];
  children: ReactNode;
}

export function DeskFrame({ self, drawer, screens, conditions, children }: DeskFrameProps) {
  const person = self !== undefined && isPerson(self) ? self : null;
  const away = screens.shown !== 'projects';
  usePageListWidth();
  return (
    <>
      {person !== null && <NotificationsOffer handle={person.handle} />}
      <TopBar self={self} drawer={away ? null : person && drawer} screens={person && screens} conditions={person ? conditions : []} />
      {self !== undefined && person === null && <HandleStep self={self} />}
      {person !== null && (
        <PersonProvider value={person}>
          <LinksProvider>
            <DeskBody away={away} drawer={drawer} list={<ProjectColumn />}>
              {children}
            </DeskBody>
          </LinksProvider>
        </PersonProvider>
      )}
    </>
  );
}

interface DeskBodyProps extends Pick<DeskFrameProps, 'drawer' | 'children'> {
  /** Another screen shows, this one out of sight under it. */
  away: boolean;
  /** The side column's project list. */
  list: ReactNode;
}

/** The Projects screen, under the top bar: the side column, or its drawer, and the centre around its `children`. */
export function DeskBody({ away, drawer, list, children }: DeskBodyProps) {
  const side = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  return (
    <ScreenInView value={!away}>
      <div
        ref={setColumns}
        className={away ? 'app away' : 'app'}
        inert={away}
        data-drawer={drawer === null ? undefined : drawer.open ? 'open' : 'closed'}
        data-testid="shell.app"
      >
        <LoadingBar />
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
    </ScreenInView>
  );
}
