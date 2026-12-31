/** Opens the page for somebody who is signed in and has the role. Nobody signed in is on their way to the sign-in page (`use-auth.ts`). */

import type { ReactNode } from 'react';
import { AuthError, AuthForbidden, AuthLoading } from '@/components/auth/auth-screens';
import { useAuth } from '@/hooks/use-auth';
import { signOut } from '@/lib/auth-redirect';

export function AuthGate({ children }: { children: ReactNode }) {
  const { state, readAgain } = useAuth();
  switch (state.is) {
    case 'unknown':
      return <AuthLoading />;
    case 'without the role':
      return <AuthForbidden onLogout={signOut} />;
    case 'failed':
      return <AuthError status={state.status} onRetry={readAgain} />;
    case 'signed in':
      return children;
  }
}
