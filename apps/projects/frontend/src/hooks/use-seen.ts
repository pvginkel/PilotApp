/**
 * A chat seen at its end (F43, F178.5), the rule its uses share: a project's chat, by the project
 * (use-chats.ts), and a chat of Chat's, by the chat (use-chat-acts.ts). Shown at its end on this
 * page, the browser's tab visible and its screen in view (F160.5), which it isn't in a frame that the
 * shell hides (`InView`, `_shell.tsx`), the chat is marked seen whenever the server says a reply in it
 * is unread, and its dot does not stand while it shows so: a reply watched arriving leaves none. A mark
 * that failed is made again once the chat shows at its end again. Each use keeps the chats of its own
 * this page shows at their end (`shownAtEnd`), which its dot reads, and gives its mark, which puts the
 * server's answer into what the page holds, and the id and fields of its form events.
 */

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { useInView } from 'pilot-ui';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

/** The chats of one use this page shows at their end now, by their key. */
interface ShownAtEnd {
  has: (key: string) => boolean;
  subscribe: (listener: () => void) => () => void;
  set: (key: string, shown: boolean) => void;
}

/** A use's chats shown at their end, none yet. */
export function shownAtEnd(): ShownAtEnd {
  const keys = new Set<string>();
  const listeners = new Set<() => void>();
  return {
    has: (key) => keys.has(key),
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    set: (key, shown) => {
      if (shown) keys.add(key);
      else keys.delete(key);
      listeners.forEach((listener) => listener());
    },
  };
}

/** Whether this page shows the use's chat at its end now. */
export function useShownAtEnd(shown: ShownAtEnd, key: string): boolean {
  return useSyncExternalStore(shown.subscribe, () => shown.has(key));
}

function subscribeVisibility(listener: () => void): () => void {
  document.addEventListener('visibilitychange', listener);
  return () => document.removeEventListener('visibilitychange', listener);
}

interface SeenUse {
  /** The use's chats shown at their end, this one among them while it is. */
  shown: ShownAtEnd;
  /** Its form events' id, and their fields. */
  form: string;
  fields: Record<string, string>;
  /** Says the chat seen on the server and puts the answer into what the page holds; rejects where the server refused it. */
  mark: () => Promise<void>;
  /** A mark is on its way. */
  pending: boolean;
}

/** The use's chat `key`, which this page shows at its end while `atEnd`, marked seen while the server says it `unread`. */
export function useSeen(key: string, atEnd: boolean, unread: boolean, { shown: atEndNow, form, fields, mark, pending }: SeenUse): void {
  const visible = useSyncExternalStore(subscribeVisibility, () => document.visibilityState === 'visible');
  const inView = useInView();
  const shown = atEnd && visible && inView;
  const tried = useRef(false);
  const latest = useRef({ form, fields, mark });
  useEffect(() => {
    latest.current = { form, fields, mark };
  });
  useEffect(() => {
    if (!shown) return undefined;
    atEndNow.set(key, true);
    return () => atEndNow.set(key, false);
  }, [atEndNow, key, shown]);
  useEffect(() => {
    if (!shown || !unread) {
      tried.current = false;
      return;
    }
    if (tried.current || pending) return;
    tried.current = true;
    const use = latest.current;
    trackFormSubmit(use.form, use.fields);
    use.mark().then(
      () => {
        trackFormSuccess(use.form, use.fields);
        tried.current = false;
      },
      () => trackFormError(use.form, use.fields),
    );
  }, [key, shown, unread, pending]);
}
