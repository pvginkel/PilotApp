/**
 * The button of an act that asks first and its question (ask.tsx): a press on the button opens the
 * question, and drops it while it stands, the focus back on the button.
 */

import { useCallback, useState } from 'react';

export interface Ask<T extends HTMLElement = HTMLElement> {
  /** The question stands, under the button it was opened on: one whose button went goes with it, and a button drawn again asks anew. */
  open: boolean;
  /** The button that asks, which the question stands under, once it is drawn. */
  button: T | null;
  /** The ref of the button that asks. */
  anchor: (element: T | null) => void;
  /** What the button that asks takes: a press opens the question, and drops it while it stands. */
  trigger: { onClick: () => void; 'aria-haspopup': 'dialog'; 'aria-expanded': boolean };
  /** Drops the question, the focus back on its button. */
  drop: () => void;
  /** Drops the question and moves no focus. */
  close: () => void;
}

export function useAsk<T extends HTMLElement = HTMLButtonElement>(): Ask<T> {
  const [on, setOn] = useState<T | null>(null);
  const [button, anchor] = useState<T | null>(null);
  const open = on !== null && on === button;
  const close = useCallback(() => setOn(null), []);
  const drop = useCallback(() => {
    setOn(null);
    button?.focus();
  }, [button]);
  return {
    open,
    button,
    anchor,
    trigger: { onClick: () => (open ? drop() : setOn(button)), 'aria-haspopup': 'dialog', 'aria-expanded': open },
    drop,
    close,
  };
}
