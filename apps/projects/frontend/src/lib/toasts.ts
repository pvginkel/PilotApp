/**
 * The page's toasts, which the shell draws (pilot-core-frame), over its own page and the app's: it says how long each
 * stands, and whether an error's detail may be copied from one.
 */

import type { Toasts } from '@/contexts/toast-context';
import { frame } from '@/lib/frame';
import { serializeErrorDiagnostics } from '@/lib/utils/error-diagnostics';

export const toasts: Toasts = {
  showSuccess: (words, name) => frame().toast({ kind: 'success', words, name }),
  showError: (words, name) => frame().toast({ kind: 'error', words, name }),
  showException: (words, error) => {
    if (process.env.NODE_ENV !== 'production') {
      console.error('Toast exception', error);
    }
    frame().toast({ kind: 'error', words, detail: serializeErrorDiagnostics(error) });
  },
};
