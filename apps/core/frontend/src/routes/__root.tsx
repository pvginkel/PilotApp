/**
 * Root layout component.
 * Composes provider groups and renders the shell around every address, in the theme and the size that its person
 * has it in and kept signed in for as long as it is open.
 */

import { createRootRoute, Outlet } from '@tanstack/react-router';
import { Shell } from '@/components/shell/shell';
import { WindowFrame } from '@/components/shell/window-frame';
import { signIn } from '@/lib/api/fetch-extensions';
import { whileOpen } from '@/lib/awake';
import { startKeyboard } from '@/lib/keyboard';
import { startLook } from '@/lib/look';
import { startPresses } from '@/lib/presses';
import { startServiceWorker } from '@/lib/service-worker';
import { Providers } from '@/providers';

startLook();
startPresses();
startKeyboard();
startServiceWorker();
whileOpen((date) => signIn.renewDueBy(date));

export const Route = createRootRoute({
  component: RootLayout,
});

function RootLayout() {
  return (
    <WindowFrame>
      <Providers>
        <Shell>
          <Outlet />
        </Shell>
      </Providers>
    </WindowFrame>
  );
}
