/** The fake clock of a browser test, which `vi.useFakeTimers()` stopped. */

import { act } from 'react';
import { vi } from 'vitest';

/**
 * Moves the clock on and draws what that changed: past `vi.advanceTimersByTime()` alone the page
 * still stands as before, and a thing that must not be there yet is not seen where it is.
 */
export async function advance(milliseconds: number): Promise<void> {
  // Where React looks for leave to act, which the mount takes back once it has drawn.
  const environment = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  environment.IS_REACT_ACT_ENVIRONMENT = true;
  try {
    await act(async () => {
      vi.advanceTimersByTime(milliseconds);
    });
  } finally {
    environment.IS_REACT_ACT_ENVIRONMENT = false;
  }
}
