/**
 * Composed provider tree.
 * Nests active provider groups based on enabled features.
 *
 * Provider ordering:
 * 1. CoreProviders: QueryClientProvider > ToastProvider > QuerySetup (always)
 */

import type { ReactNode } from 'react';
import { CoreProviders } from './core-providers';

export function Providers({ children }: { children: ReactNode }) {
  return (
    <CoreProviders>
          {children}
    </CoreProviders>
  );
}
