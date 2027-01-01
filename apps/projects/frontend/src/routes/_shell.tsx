/**
 * The frame every screen sits in, the child route showing in its centre: off a phone the side column
 * beside the centre (`DeskFrame`), at the narrow width a drawer over the centre, opened from the start of
 * a project's head and closed by its scrim or by going elsewhere (F98.2); on a phone no side column, the
 * project list the home (`PhoneFrame`, F98.3). What stands around it is the shell's, Core's page.
 * At a first sign-in the handle step stands in their place (F137): no screen opens before it.
 * Chat (F175) and, off a phone, the dashboard (F160.2) are screens drawn beside the frame once an
 * address first names them, their code loaded then, and never taken down by the router. A change
 * of frame leaves both drawn as they were, so that a window that crosses a phone's width keeps Chat
 * as it was left, its layout the new width's (F175.6). The
 * screen out of sight lies under the one that shows, in the same box, out of the flow, its
 * visibility off and inert, so that its place and its scroll are kept.
 * The page closes, on its device, the notifications that may no longer stand
 * (`use-notification-closing.ts`), and beats while its person is active in it (`use-app-page.ts`),
 * the Projects screen behind the dashboard showing nothing.
 * On a phone a dashboard address shows the app, its hash taken off (`use-screens.ts`).
 * A press on an entry of the shell's navigation leads where the app says (`use-entry-presses.ts`).
 * Every text of a screen links through the link settings read here.
 * Once it shows, a route keeps the screen showing while it reads its own (`screen-reads.ts`).
 * While the connection to the server is down or slow, the page lies under its tint (F149).
 */

import { lazy, Suspense, useEffect, useState } from 'react';
import { createFileRoute, Outlet, useRouterState } from '@tanstack/react-router';
import { usePhone } from 'pilot-ui';
import { LinksProvider } from '@/components/shared/linked-text';
import { ConnectionTint } from '@/components/shell/connection-tint';
import { DeskFrame } from '@/components/shell/desk-frame';
import { PhoneFrame } from '@/components/shell/phone-frame';
import { useAppPage } from '@/hooks/use-app-page';
import { useEntryPresses } from '@/hooks/use-entry-presses';
import { useNarrow } from '@/hooks/use-narrow';
import { useNotificationClosing } from '@/hooks/use-notification-closing';
import { useProjectEvents } from '@/hooks/use-project-events';
import { useScreens } from '@/hooks/use-screens';
import { isPerson, PersonProvider, useSelf } from '@/hooks/use-self';
import { screenShown } from '@/lib/screen-reads';

const ChatScreen = lazy(() => import('@/components/chats/chat-screen').then((module) => ({ default: module.ChatScreen })));
const DashboardScreen = lazy(() => import('@/components/dashboard/dashboard-screen').then((module) => ({ default: module.DashboardScreen })));

export const Route = createFileRoute('/_shell')({
  component: Shell,
});

function Shell() {
  const { data: self } = useSelf();
  useEffect(screenShown, []);
  const phone = usePhone();
  const narrow = useNarrow();
  const person = self !== undefined && isPerson(self) ? self : null;
  const screens = useScreens(phone, person !== null);
  useEntryPresses(phone, screens);
  useAppPage(self, screens.shown === 'projects');
  useNotificationClosing(self);
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  // The drawer is open on the page it was opened on, and going elsewhere closes it: coming back
  // to that page, by Back or a link, finds it closed.
  const [drawerOn, setDrawerOn] = useState<string | null>(null);
  if (drawerOn !== null && drawerOn !== pathname) setDrawerOn(null);
  const drawerOpen = drawerOn === pathname;
  const drawer = {
    open: drawerOpen,
    toggle: () => setDrawerOn(drawerOpen ? null : pathname),
    close: () => setDrawerOn(null),
  };
  useProjectEvents();
  // Chat and the dashboard are drawn for a person alone, under what the frame gives its screens.
  const besides = (screens.drawn.chat || screens.drawn.dashboard) && person !== null && (
    <PersonProvider value={person}>
      <LinksProvider>
        {screens.drawn.chat && (
          <Suspense fallback={null}>
            <ChatScreen shown={screens.shown === 'chat'} />
          </Suspense>
        )}
        {screens.drawn.dashboard && (
          <Suspense fallback={null}>
            <DashboardScreen shown={screens.shown === 'dashboard'} />
          </Suspense>
        )}
      </LinksProvider>
    </PersonProvider>
  );

  return (
    <>
      <div className="screen-stack" data-testid="shell.screen-stack">
        {phone ? (
          <PhoneFrame self={self} away={screens.shown === 'chat'}>
            <Outlet />
          </PhoneFrame>
        ) : (
          <DeskFrame self={self} drawer={narrow ? drawer : null} away={screens.shown !== 'projects'}>
            <Outlet />
          </DeskFrame>
        )}
        {besides}
      </div>
      <ConnectionTint />
    </>
  );
}
