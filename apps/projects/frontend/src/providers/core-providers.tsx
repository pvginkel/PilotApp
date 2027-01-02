/** Core provider group: the query client, and the toasts that the parts of the page raise. */

import type { ReactNode } from 'react';
import { QueryClientProvider } from '@tanstack/react-query';
import { ToastContext } from '@/contexts/toast-context';
import { queryClient } from '@/lib/query-client';
import { toasts } from '@/lib/toasts';

export function CoreProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastContext value={toasts}>{children}</ToastContext>
    </QueryClientProvider>
  );
}
