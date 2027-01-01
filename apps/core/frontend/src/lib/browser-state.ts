/**
 * What the browser remembers for the page: kept in its storage, nothing of it on the server. The entry is the
 * page's own. Each app on the origin has others, which nothing here reads or writes, but for what one of them
 * held of this page's before there was one (before-the-shell.ts).
 */

import { SIZES, THEMES, type KeptSetting, type Theme } from 'pilot-ui';
import { takeWhatWasKept } from '@/exceptions/before-the-shell';

interface BrowserState {
  theme: Theme;
  /** The UI's size as the person picked it, its step from 0, or none: the default's (pilot-ui's size.ts). */
  size: number | null;
  /** The offer of this browser's notifications answered (F146.2), or the profile page's switch having turned them on. */
  notificationsOffered: boolean;
  /** The handle of the person for whom this browser's push subscription was written, while it stands (F146). */
  subscribedFor: string | null;
}

const STORAGE_KEY = 'pilot.shell';

function load(): BrowserState {
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<Record<keyof BrowserState, unknown>>;
  return {
    theme: THEMES.find((theme) => theme === saved.theme) ?? 'system',
    size: typeof saved.size === 'number' && saved.size in SIZES ? saved.size : null,
    notificationsOffered: saved.notificationsOffered === true,
    subscribedFor: typeof saved.subscribedFor === 'string' ? saved.subscribedFor : null,
  };
}

takeWhatWasKept(STORAGE_KEY);
let state = load();
const listeners = new Set<() => void>();

/** Writes only what changed over what is stored, so that what another tab chose stays. */
function remember(change: Partial<BrowserState>): void {
  state = { ...state, ...change };
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...load(), ...change }));
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** One thing of it as a setting that the library's parts go by, as the theme. */
export const keptSetting = <Key extends keyof BrowserState>(key: Key): KeptSetting<BrowserState[Key]> => ({
  read: () => state[key],
  keep: (value) => remember({ [key]: value }),
  onChange: subscribe,
});
