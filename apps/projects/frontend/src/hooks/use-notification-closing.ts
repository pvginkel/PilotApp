/**
 * The notifications this page closes on its device (F94.3; DB 642): every one of Pilot's that may
 * no longer stand, by what may stand as the server reads it (GET
 * /api/projects/ui/people/self/standing-notifications), when the page loads, when it comes back to
 * the foreground, and when it hears that what waits on its person may have changed: a project's
 * `project_changed`, its own write's among them, and `conditions_changed`. A read closes only a
 * notification pushed before it was read, by the `read_at` its push carried, as the service worker
 * closes by a push's list (`public/sw.js`). Nothing closes for being shown, and a tap closes nothing.
 *
 * Only a person with a handle reads: the server refuses a page before it. A browser that has not
 * granted Pilot the notifications permission shows none of its notifications and reads nothing.
 * A closing asked for while one is under way runs once more after it, however often it was asked.
 *
 * Its ui state, `shell.closing`, is loading as a closing starts and ready once none is under way,
 * each under the page's load, `performance.timeOrigin`: Chromium drops a push it is displaying as a
 * page reads them.
 */

import { useEffect } from 'react';
import { useSseContext } from '@/contexts/sse-context';
import { isPerson, type Self } from '@/hooks/use-self';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/generated/client';
import { emitTestEvent } from '@/lib/test/event-emitter';

/** The server's events after which what waits on a person may have changed. */
const CHANGES = ['project_changed', 'conditions_changed'] as const;

/** Notifications on this device: absent outside a secure context, as on the dev server reached by its address. */
const NOTIFIES = 'serviceWorker' in navigator && 'Notification' in window;

function closingState(phase: 'loading' | 'ready'): void {
  emitTestEvent({ kind: 'ui_state', scope: 'shell.closing', phase, metadata: { load: performance.timeOrigin } });
}

/**
 * Whether `notification` was pushed before `readAt`, by the `read_at` its push carried, compared as
 * times: one with none, pushed before decision 88, before any.
 */
function pushedBefore(notification: Notification, readAt: string): boolean {
  const pushed = (notification.data as { read_at?: string }).read_at;
  return pushed === undefined || Date.parse(pushed) < Date.parse(readAt);
}

/** Closes this device's notifications that may no longer stand; none stands before the service worker is registered. */
async function closeUnlisted(): Promise<void> {
  const registration = await navigator.serviceWorker.getRegistration();
  if (registration === undefined) return;
  const { data, error, response } = await api.GET('/api/projects/ui/people/self/standing-notifications');
  if (error !== undefined) throw toApiError(error, response.status);
  const standing = new Set(data.tags);
  for (const notification of await registration.getNotifications()) {
    if (!standing.has(notification.tag) && pushedBefore(notification, data.read_at)) notification.close();
  }
}

/** Closings one after another: one asked for while another is under way runs once after it. */
function closer(): () => void {
  let underWay = false;
  let again = false;
  return () => {
    if (Notification.permission !== 'granted') return;
    if (underWay) {
      again = true;
      return;
    }
    underWay = true;
    closingState('loading');
    void (async () => {
      try {
        do {
          again = false;
          try {
            await closeUnlisted();
          } catch (error) {
            // A closing the network lost is a closing missed: the next load, return, change or push closes.
            if (!(error instanceof TypeError)) throw error;
          }
        } while (again);
      } finally {
        underWay = false;
        closingState('ready');
      }
    })();
  };
}

/** This page's closing of its device's notifications, for `self` once it has a handle. */
export function useNotificationClosing(self: Self | undefined): void {
  const person = self !== undefined && isPerson(self);
  const { addEventListener } = useSseContext();

  useEffect(() => {
    if (!NOTIFIES || !person) return;
    const close = closer();
    close();
    const foreground = () => {
      if (document.visibilityState === 'visible') close();
    };
    document.addEventListener('visibilitychange', foreground);
    const unsubscribes = CHANGES.map((event) => addEventListener(event, close));
    return () => {
      document.removeEventListener('visibilitychange', foreground);
      unsubscribes.forEach((unsubscribe) => unsubscribe());
    };
  }, [person, addEventListener]);
}
