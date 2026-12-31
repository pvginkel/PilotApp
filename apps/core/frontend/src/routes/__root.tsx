/**
 * Root layout component.
 * Composes provider groups and renders the page's frame, in the theme and the size that its person has it in.
 */

import { createRootRoute, Outlet } from '@tanstack/react-router';
import { WindowFrame } from '@/components/shell/window-frame';
import { startLook } from '@/lib/look';
import { Providers } from '@/providers';

startLook();

export const Route = createRootRoute({
  component: RootLayout,
});

function RootLayout() {
  return (
    <Providers>
      <WindowFrame>
        <Outlet />
      </WindowFrame>
    </Providers>
  );
}
