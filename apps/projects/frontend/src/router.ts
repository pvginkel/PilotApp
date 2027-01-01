import { createRouter } from '@tanstack/react-router';
import type { Frame } from 'pilot-core-frame';
import { appHistory } from '@/lib/app-history';

// Import the generated route tree
import { routeTree } from './routeTree.gen';

/** The app's router, on the history that it has of the shell. */
export const routerIn = (frame: Frame) => createRouter({ routeTree, history: appHistory(frame) });

// Register the router instance for type safety
declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof routerIn>;
  }
}
