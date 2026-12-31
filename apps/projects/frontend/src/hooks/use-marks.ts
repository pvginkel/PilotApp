/**
 * A mark on an item from the page: Read on a notice (F23.1), *Send answers* on a document (F24.3),
 * Reviewed on a review (F25.2), Undo on a done item's answer or mark (F14.1), and the like, whose
 * button is gone once the screens have read it. Each is a press that writes, one at a time across
 * the app (pilot-ui's use-press.ts), its write use-item-writes.ts's.
 */

import { useState } from 'react';
import { usePress } from 'pilot-ui';

/**
 * A mark's press, whose button waits from the click until the screens read the item back, or until
 * the write is refused; `write` keeps the mark, and `onMarked` runs once the record holds it.
 */
export function useMarkPress(write: () => Promise<void>, onMarked?: () => void) {
  const press = usePress();
  const [marked, setMarked] = useState(false);
  const mark = () => {
    press.run(() =>
      write().then(
        () => {
          setMarked(true);
          onMarked?.();
        },
        () => undefined,
      ),
    );
  };
  return { mark, pending: press.held !== null || marked };
}
