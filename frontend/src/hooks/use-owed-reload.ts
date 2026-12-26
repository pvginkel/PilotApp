/**
 * The reload a new version owes the page (`deployment-context-provider.tsx`), held for as long as it
 * would take something being typed in.
 */

import { useEffect } from 'react';
import { emitTestEvent } from '@/lib/test/event-emitter';

/** How often a held reload looks at the page's fields again. */
const RELOAD_LOOK_MS = 1000;

const TEXT_INPUTS = new Set(['text', 'search', 'email', 'url', 'tel', 'password', 'number']);

function isField(element: Element | null): element is HTMLElement {
  return (
    element instanceof HTMLTextAreaElement ||
    (element instanceof HTMLInputElement && TEXT_INPUTS.has(element.type)) ||
    (element instanceof HTMLElement && element.isContentEditable)
  );
}

/**
 * What a reload would take from what is being typed, or null where it takes nothing: a field's
 * words it would put out of sight, those of any field but one whose words stand in it again after
 * a reload (`data-survives-reload`); a write on its way, such as an answer sent from a field that
 * closed on Send; or, unless the tab has just come back into view, the keys of a field with the
 * focus.
 */
function reloadHold(isWriting: () => boolean, returning: boolean): 'words' | 'write' | 'focus' | null {
  for (const field of document.querySelectorAll('textarea, input, [contenteditable]')) {
    if (!isField(field) || field.hasAttribute('data-survives-reload')) continue;
    const words = field instanceof HTMLTextAreaElement || field instanceof HTMLInputElement ? field.value : (field.textContent ?? '');
    if (words.trim() !== '') return 'words';
  }
  if (isWriting()) return 'write';
  return !returning && isField(document.activeElement) ? 'focus' : null;
}

/**
 * A reload owed waits for the first look that finds it takes nothing being typed in: at once,
 * every second after, and as the tab comes back into view. While it waits, a test event says why.
 * `isWriting` says whether a write of the page's is on its way at that moment.
 */
export function useOwedReload(isReloadOwed: boolean, isWriting: () => boolean, reloadApp: () => void) {
  useEffect(() => {
    if (!isReloadOwed) {
      return;
    }
    let held: string | null = null;
    let reloading = false;
    const look = (returning: boolean) => {
      if (reloading) return;
      const hold = reloadHold(isWriting, returning);
      if (hold === null) {
        reloading = true;
        reloadApp();
      } else if (hold !== held) {
        held = hold;
        emitTestEvent({ kind: 'ui_state', scope: 'deployment.reload', phase: 'loading', metadata: { held: hold } });
      }
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') look(true);
    };
    const timer = window.setInterval(() => look(false), RELOAD_LOOK_MS);
    document.addEventListener('visibilitychange', onVisible);
    look(false);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [isReloadOwed, isWriting, reloadApp]);
}
