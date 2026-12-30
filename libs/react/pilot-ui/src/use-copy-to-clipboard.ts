/** A copy to the clipboard, and what came of it: `copyState` is `success` or `error` for a moment, `idle` before and after. */

import { useCallback, useState } from 'react';

type CopyState = 'idle' | 'success' | 'error';

/** How long what came of a copy stands, in milliseconds. */
const STANDS = 1500;

export function useCopyToClipboard() {
  const [copyState, setCopyState] = useState<CopyState>('idle');

  const copy = useCallback((text: string) => {
    const came = (state: CopyState) => {
      setCopyState(state);
      setTimeout(() => setCopyState('idle'), STANDS);
    };
    try {
      void navigator.clipboard.writeText(text).then(
        () => came('success'),
        () => came('error'),
      );
    } catch {
      // A page that is not secure has no clipboard.
      came('error');
    }
  }, []);

  return { copyState, copy };
}
