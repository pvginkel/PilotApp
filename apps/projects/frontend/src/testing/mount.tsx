/**
 * A component drawn as the app draws it, with no backend: inside a router on memory history, whose
 * links go nowhere, with what links in text as the test gives it and its toasts as calls the test
 * reads, since the app's toast itself reads who is signed in. It holds no query client, so a
 * component that reads or writes for itself does not draw here: its presentational part does.
 */

import { createContext, useContext, useState, type ReactNode } from 'react';
import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import { vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { LinksContext } from '@/components/shared/links-context';
import { ToastContext, type ToastContextValue } from '@/contexts/toast-context-base';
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
    showToast: vi.fn(),
    showSuccess: vi.fn(),
    showError: vi.fn(),
    showWarning: vi.fn(),
    showInfo: vi.fn(),
    showException: vi.fn(),
    removeToast: vi.fn(),
  }) satisfies ToastContextValue;

interface Around {
  /** The address the router stands at. */
  at?: string;
  link?: Linker;
  toasts?: ToastContextValue;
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
