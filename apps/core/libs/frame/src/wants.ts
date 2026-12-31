/**
 * What an app wants of the shell's page, as the parts of the app say it, each by itself: the shell is told all of it,
 * once for what changed in one go, so that one screen in the place of another never shows as neither.
 */

import type { AllWants, Wants } from './words';

export interface AppWants {
  /** The app wants this from here on. What it leaves out stays as it was, and what it gives as undefined is the shell's again. */
  want: (wants: Wants) => void;
  /**
   * A modal dialog of the app's is open from here on; returns its end. `pressedBeside` is called where somebody presses
   * beside it on the shell's page, and does what such a press on the app's own does.
   */
  dialogOpen: (pressedBeside: () => void) => () => void;
  /** Somebody did, and the dialog that was opened last hears of it. */
  pressedBeside: () => void;
}

/** `say` tells the shell all that the app wants. */
export function wantsBy(say: (wants: AllWants) => void): AppWants {
  let wanted: Wants = {};
  const dialogs = new Set<{ pressedBeside: () => void }>();
  let toSay = false;
  const changed = () => {
    if (toSay) return;
    toSay = true;
    queueMicrotask(() => {
      toSay = false;
      say({ ...wanted, dialog: dialogs.size > 0 });
    });
  };
  return {
    want: (wants) => {
      wanted = { ...wanted, ...wants };
      changed();
    },
    dialogOpen: (pressedBeside) => {
      const dialog = { pressedBeside };
      dialogs.add(dialog);
      changed();
      return () => {
        dialogs.delete(dialog);
        changed();
      };
    },
    pressedBeside: () => [...dialogs].at(-1)?.pressedBeside(),
  };
}
