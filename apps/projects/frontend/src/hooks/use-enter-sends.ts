/**
 * Whether Enter sends in a chat (D508), which a person picks on the shell's profile page for each of two kinds: the chat of
 * a project or a draft, and Chat. The shell keeps the pick in the browser's storage, and a page hears of it there by
 * itself, one that is hidden too. Until one is made Enter breaks the line and Ctrl+Enter sends.
 */

import { useSyncExternalStore } from 'react';

/** The entry's name and its fields are the shell's to write. */
const STORAGE_KEY = 'pilot.enter-sends';

/** `project` is the chat of a project or a draft, `chat` Chat. */
export type EnterSetting = 'project' | 'chat';

function sends(setting: EnterSetting): boolean {
  const kept = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<Record<EnterSetting, unknown>>;
  return kept[setting] === true;
}

function onChange(listener: () => void): () => void {
  window.addEventListener('storage', listener);
  return () => window.removeEventListener('storage', listener);
}

export const useEnterSends = (setting: EnterSetting): boolean => useSyncExternalStore(onChange, () => sends(setting));
