/**
 * The page's service worker, `/sw.js` (src/workers/service-worker.js), by which Chrome installs Pilot (F95) and the
 * server's pushes show (F94). At a tap on a notification it brings the page that was used last to the front and says
 * where that leads. The page goes there by itself, as by a link, and says so: nothing is loaded again, and each app is as
 * it was left.
 */

import { browserHistory, placeNow } from '@/lib/address';

/** Registers the worker, and goes where it says from then on. */
export function startServiceWorker(): void {
  // Absent outside a secure context: the dev server reached over plain http by its address.
  if (!('serviceWorker' in navigator)) return;
  void navigator.serviceWorker.register('/sw.js');
  navigator.serviceWorker.addEventListener('message', ({ data, ports: [worker] }: MessageEvent<{ goTo: string }>) => {
    // A browser's own link to the address where the page is adds no entry to the history either.
    if (data.goTo === placeNow().href) browserHistory.replace(data.goTo, {});
    else browserHistory.push(data.goTo, {});
    worker.postMessage('gone');
  });
}
