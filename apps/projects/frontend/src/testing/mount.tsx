/**
 * A component drawn as the app draws it, with no backend: inside a router on memory history, whose
 * links go nowhere, with what links in text as the test gives it and its toasts as calls the test
 * reads, since the shell draws them, whom no unit test has. It holds no query client, so a
 * component that reads or writes for itself does not draw here: its presentational part does.
 */

import { createContext, useContext, useState, type ReactNode } from 'react';
import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import { vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { LinksContext } from '@/components/shared/links-context';
import { ToastContext, type Toasts } from '@/contexts/toast-context';
import { unlinked, type Linker } from '@/lib/links';

const Drawn = createContext<ReactNode>(null);

/** The drawn component, at every address: a rerender's new one comes through the context. */
function Everywhere() {
  return useContext(Drawn);
}

function newRouter(at: string) {
  const root = createRootRoute({ component: Everywhere });
  const any = createRoute({ getParentRoute: () => root, path: '$' });
  return createRouter({
    routeTree: root.addChildren([any]),
    history: createMemoryHistory({ initialEntries: [at] }),
    // A component's error is the test's, not the router's page of one.
    disableGlobalCatchBoundary: true,
  });
}

/** The app's toasts as calls a test reads. */
export const newToasts = () =>
  ({
    showSuccess: vi.fn(),
    showError: vi.fn(),
    showException: vi.fn(),
  }) satisfies Toasts;

interface Around {
  /** The address the router stands at. */
  at?: string;
  link?: Linker;
  toasts?: Toasts;
}

export function mount(ui: ReactNode, { at = '/', link = unlinked, toasts = newToasts() }: Around = {}) {
  function App({ children }: { children: ReactNode }) {
    const [router] = useState(() => newRouter(at));
    return (
      <LinksContext value={link}>
        <ToastContext value={toasts}>
          <Drawn value={children}>
            {/* The type registered is the app's own router's (router.ts). */}
            <RouterProvider router={router as never} />
          </Drawn>
        </ToastContext>
      </LinksContext>
    );
  }
  return render(ui, { wrapper: App });
}
