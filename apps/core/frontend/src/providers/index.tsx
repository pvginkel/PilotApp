/**
 * Composed provider tree.
 * Nests active provider groups based on enabled features.
 *
 * Provider ordering:
 * 1. CoreProviders: QueryClientProvider > ToastProvider > QuerySetup (always)
 * 2. AuthGate, which opens what is under it for somebody who is signed in
 */

import type { ReactNode } from 'react';
import { AuthGate } from '@/components/auth/auth-gate';
import { CoreProviders } from './core-providers';

export function Providers({ children }: { children: ReactNode }) {
  return (
    <CoreProviders>
      <AuthGate>{children}</AuthGate>
    </CoreProviders>
  );
}
