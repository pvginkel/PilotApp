/**
 * A router's history that leaves an address as it finds it. By itself a router writes the one that it starts at
 * anew, in a form of its own, with other characters escaped than were. What is in an address means something to its
 * app alone, and an entry that was only opened stays one that nobody has written to.
 */

import type { RouterHistory } from '@tanstack/react-router';

/** `history`, on which that one write does nothing. */
export function keptAsWritten(history: RouterHistory): RouterHistory {
  const { replace } = history;
  history.replace = (href, state, options) => {
    // The router's alone, which has nobody hold it back, and gives the entry the key that it has. A redirect's has none.
    const itsForm = options?.ignoreBlocker === true && state?.__TSR_key === history.location.state.__TSR_key;
    // The router waits to hear of it.
    if (itsForm) history.notify({ type: 'REPLACE' });
    else replace(href, state, options);
  };
  return history;
}
