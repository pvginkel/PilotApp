/**
 * A spec's page as its device: the service worker that controls it, a push handed to that worker as a push service hands
 * it (CDP `ServiceWorker.deliverPushMessage`), and the notifications standing there. A push shows only in Chromium's full
 * build with the notifications permission granted (`test.use({ channel: 'chromium', permissions: ['notifications'] })`):
 * the suite's headless shell keeps the permission denied and shows none.
 */

import { expect, type CDPSession, type Page, type Worker } from '@playwright/test';

/** A push as the server sends it. */
export interface Push {
  title: string;
  body: string;
  tag: string;
  url: string;
  renotify: true;
  /** When `standing` was read, ISO 8601; none in a push from before decision 88. */
  read_at?: string;
  /** The tags that may stand on the person's devices; none where the payload had no room for them. */
  standing?: string[];
}

/** A notification standing on the device. */
interface Shown {
  title: string;
  body: string;
  tag: string;
  renotify: boolean;
  silent: boolean | null;
  icon: string;
  badge: string;
  url: string;
  /** The `read_at` of the push that showed it; null where it carried none. */
  read_at: string | null;
}

export class Device {
  private cdp: Promise<{ session: CDPSession; registrationId: string }> | null = null;

  constructor(private readonly page: Page) {}

  /** From the next load on the browser says that it has a push subscription of this endpoint: no push service can be had here. */
  async hasSubscription(endpoint: string): Promise<void> {
    await this.page.addInitScript((endpoint) => {
      PushManager.prototype.getSubscription = () => Promise.resolve({ endpoint, unsubscribe: () => Promise.resolve(true) } as unknown as PushSubscription);
    }, endpoint);
  }

  /** Resolves once the service worker controls the page. */
  async controlled(): Promise<void> {
    await this.page.evaluate(async () => {
      await navigator.serviceWorker.ready;
      if (!navigator.serviceWorker.controller) {
        await new Promise((resolve) => navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true }));
      }
    });
  }

  /** The worker, in whose own scope a spec calls what it does at a tap, which no test can make. */
  async worker(): Promise<Worker> {
    await this.controlled();
    const [worker] = this.page.context().serviceWorkers();
    return worker;
  }

  /**
   * Hands `push` to the page's service worker, resolving once it stands on the device. Headless Chromium drops a
   * notification that is read while it is being displayed, so nothing reads before DevTools tells it displayed, under
   * its tag.
   */
  async deliver(push: Push): Promise<void> {
    const { session, registrationId } = await (this.cdp ??= this.attach());
    const displayed = new Promise<void>((resolve) => {
      const listener = ({ backgroundServiceEvent }: { backgroundServiceEvent: { eventName: string; instanceId: string } }) => {
        if (backgroundServiceEvent.eventName === 'Notification displayed' && backgroundServiceEvent.instanceId === push.tag) {
          session.off('BackgroundService.backgroundServiceEventReceived', listener);
          resolve();
        }
      };
      session.on('BackgroundService.backgroundServiceEventReceived', listener);
    });
    await session.send('ServiceWorker.deliverPushMessage', {
      origin: new URL(this.page.url()).origin,
      registrationId,
      data: JSON.stringify(push),
    });
    await displayed;
    const shown = async () =>
      (await this.notifications()).some((each) => each.tag === push.tag && each.body === push.body && each.read_at === (push.read_at ?? null));
    await expect.poll(shown, { message: `the push under ${push.tag} shows` }).toBe(true);
  }

  /** The notifications standing on the device, in the order they first showed. */
  async notifications(): Promise<Shown[]> {
    return this.page.evaluate(async () => {
      const registration = await navigator.serviceWorker.ready;
      return (await registration.getNotifications()).map((notification) => ({
        title: notification.title,
        body: notification.body,
        tag: notification.tag,
        renotify: (notification as Notification & { renotify: boolean }).renotify,
        silent: notification.silent,
        icon: notification.icon,
        badge: notification.badge,
        url: (notification.data as { url: string }).url,
        read_at: (notification.data as { read_at?: string }).read_at ?? null,
      }));
    });
  }

  /** The tags of the notifications standing on the device. */
  async tags(): Promise<string[]> {
    return (await this.notifications()).map((notification) => notification.tag).sort();
  }

  /** The page's service worker as CDP names it, once it is active. */
  private async attach(): Promise<{ session: CDPSession; registrationId: string }> {
    const scope = await this.page.evaluate(async () => (await navigator.serviceWorker.ready).scope);
    const session = await this.page.context().newCDPSession(this.page);
    const registrationId = new Promise<string>((resolve) => {
      session.on('ServiceWorker.workerRegistrationUpdated', ({ registrations }) => {
        const registration = registrations.find((each) => each.scopeURL === scope && !each.isDeleted);
        if (registration !== undefined) resolve(registration.registrationId);
      });
    });
    await session.send('ServiceWorker.enable');
    await session.send('BackgroundService.setRecording', { shouldRecord: true, service: 'notifications' });
    await session.send('BackgroundService.startObserving', { service: 'notifications' });
    return { session, registrationId: await registrationId };
  }
}
