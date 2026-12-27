/**
 * Root layout component.
 * Composes provider groups and renders the app shell.
 */

import { createRootRoute, Outlet } from '@tanstack/react-router';
import { DeploymentNotificationBar } from '@/components/primitives/deployment-notification-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import { Providers } from '@/providers';

export const Route = createRootRoute({
  component: RootLayout,
});

function RootLayout() {
  return (
    <Providers>
      <WindowFrame>
        <DeploymentNotificationBar />
        <Outlet />
      </WindowFrame>
    </Providers>
  );
}
