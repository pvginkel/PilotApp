/** What holds a reload back, of the whole page or of an app's alone, which takes nothing from anybody. */

import { allPages } from '@/lib/app-frames';
import { hasWordsToLose, isTypedOn } from '@/lib/text-fields';

/** Words that it would take, a write on its way that it would cut off, or the keys of somebody who types. */
export type Hold = 'words' | 'saving' | 'focus';

/**
 * What holds a reload of `pages` back at this moment; nothing where it is free. `isSaving` says whether one of them is
 * saving something. A text field with the focus holds back every reload, whichever page it is on, unless the tab has just
 * come back into view, which `returning` says.
 */
export function reloadHold(pages: readonly Document[], isSaving: boolean, returning: boolean): Hold | null {
  if (pages.some(hasWordsToLose)) return 'words';
  if (isSaving) return 'saving';
  return !returning && allPages().some(isTypedOn) ? 'focus' : null;
}
