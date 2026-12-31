/**
 * An open item's fold on the timeline (F12.3): the kind's label in its head folds it in its place,
 * and a press or Enter anywhere on it folded unfolds it. The fold is the item's, the record's, the
 * same for every member: each press is a write, and the screens read the item back. The timeline
 * alone offers it; an item drawn anywhere else, in an opened document, has no fold.
 * An archived project's items keep the folds they were left with and take neither (D012). Each is
 * a press that writes, one at a time across the app (pilot-ui's use-press.ts), its write
 * use-timeline-writes.ts's.
 */

import { createContext, useCallback, useContext, useRef } from 'react';
import { usePress } from 'pilot-ui';
import { useShownProject } from '@/hooks/use-project-address';

interface Folds {
  fold: (itemId: string) => void;
  unfold: (itemId: string) => void;
  /** The project is archived: its folds show and take no press. */
  archived: boolean;
  /** Whether this browser's latest press folded or unfolded the item, asked once, by its box as it draws the change. */
  pressedOn: (itemId: string) => boolean;
  /** This browser's press on the item waits on the server: its kind's icon is busy (pilot-ui's busy-icon.tsx). */
  busy: (itemId: string) => boolean;
}

/** The timeline's folds; null wherever an item is drawn off the timeline. */
export const FoldsContext = createContext<Folds | null>(null);

export const useFolds = () => useContext(FoldsContext);

/** The folds of the project's timeline, for its items: `onFold` and `onUnfold` write one, each answering once the screens have read it back. */
export function useTimelineFolds(onFold: (itemId: string) => Promise<void>, onUnfold: (itemId: string) => Promise<void>): Folds {
  const { archived } = useShownProject();
  const press = usePress();
  const pressed = useRef<string | null>(null);
  const pressedOn = useCallback((itemId: string) => {
    if (pressed.current !== itemId) return false;
    pressed.current = null;
    return true;
  }, []);
  const write = (fold: (itemId: string) => Promise<void>, itemId: string) => {
    if (archived) return;
    press.run(() => {
      pressed.current = itemId;
      return fold(itemId).catch(() => {
        pressed.current = null;
      });
    }, itemId);
  };
  return {
    fold: (itemId) => write(onFold, itemId),
    unfold: (itemId) => write(onUnfold, itemId),
    archived,
    pressedOn,
    busy: (itemId) => press.held === itemId,
  };
}
