/**
 * Composed provider tree.
 * Nests active provider groups based on enabled features.
 *
 * Provider ordering:
 * 1. CoreProviders: QueryClientProvider > ToastProvider > QuerySetup (always)
 * 2. SseProviders: SseContextProvider > DeploymentProvider (use_sse)
 */

import type { ReactNode } from 'react';
import { CoreProviders } from './core-providers';
import { SseProviders } from './sse-providers';

export function Providers({ children }: { children: ReactNode }) {
  return (
    <CoreProviders>
      <SseProviders>
        {children}
      </SseProviders>
    </CoreProviders>
  );
}
