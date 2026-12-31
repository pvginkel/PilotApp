/**
 * What Enter and Ctrl+Enter do in a chat, which a person picks on the profile page (enter-switches.tsx), for the chat of
 * a project or a draft and for Chat: Enter breaks the line and Ctrl+Enter sends, and switched over it is the other way
 * round. Each browser has its own.
 *
 * The chats are an app's, which reads the entry in the browser's storage by itself, and hears of a pick by the browser's
 * `storage` event. So apps are written against its name and its fields. One that is missing is as at the start.
 */

import { useSyncExternalStore } from 'react';
import type { KeptSetting } from 'pilot-ui';

const STORAGE_KEY = 'pilot.enter-sends';

/** Whether Enter sends. */
interface EnterSends {
  /** In the chat of a project or a draft. */
  project: boolean;
  /** In Chat. */
  chat: boolean;
}

/** As it is stored now, by this tab of the browser or by another. */
function stored(): EnterSends {
  const { project, chat } = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<Record<keyof EnterSends, unknown>>;
  return { project: project === true, chat: chat === true };
}

const listeners = new Set<() => void>();

function onChange(listener: () => void): () => void {
  listeners.add(listener);
  // The browser tells the other pages alone, and not the one that writes.
  window.addEventListener('storage', listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', listener);
  };
}

const settingOf = (chat: keyof EnterSends): KeptSetting<boolean> => ({
  read: () => stored()[chat],
  keep: (sends) => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...stored(), [chat]: sends }));
    listeners.forEach((listener) => listener());
  },
  onChange,
});

interface EnterChat {
  field: keyof EnterSends;
  /** Which chat it is, in words. */
  words: string;
  /** Whether Enter sends there. */
  sends: KeptSetting<boolean>;
}

export const ENTER_CHATS: readonly EnterChat[] = [
  { field: 'project', words: 'the chat of a project or a draft', sends: settingOf('project') },
  { field: 'chat', words: 'Chat', sends: settingOf('chat') },
];

const whereEnterSends = () =>
  ENTER_CHATS.filter(({ sends }) => sends.read())
    .map(({ words }) => `in ${words}`)
    .join(' and ');

/** Where Enter sends now, as `in Chat`; empty where it does nowhere. */
export const useWhereEnterSends = (): string => useSyncExternalStore(onChange, whereEnterSends);
