// Pilot's service worker, there so Chrome on Android installs the app to the home screen (F95)
// and to show the server's pushes (F94, F142); served from the root, its scope is the whole app.
// It caches nothing. It answers only a navigation the network does not, with one line, and never a
// request under /api/, where sign-in, its callback and sign-out are navigations, or under /code/,
// where an environment's editor that cannot be reached shows the browser's own error (F194.7).
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate' || /^\/(api|code)\//.test(new URL(e.request.url).pathname)) return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pilot</title>'
    + '<p style="font-family:system-ui;margin:40px">Pilot is unreachable. Try again when you are back on the network.</p>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});

// A push shows under its `tag`, replacing what stands there, alerting, with Pilot's logo, and the
// tower's silhouette as its badge, what Android shows in the status bar (F94.1): the server's JSON,
// `standing` the tags that may stand on the person's devices and `read_at` when they were read,
// which the notification keeps. Before it shows, it closes every notification on this device that
// is not on its list and was pushed before the list was read (`pushedBefore`); a push whose payload
// had no room for the list closes nothing. Nothing is pushed only to close.
// The pushes are taken one after another, the next waiting for this one, failed or not: a failure
// is its own push event's.
let taken = Promise.resolve();
self.addEventListener('push', (e) => {
  const push = e.data.json();
  const shown = taken.then(() => show(push));
  taken = shown.catch(() => undefined);
  e.waitUntil(shown);
});

async function show({ title, body, tag, url, read_at, standing }) {
  if (standing !== undefined) {
    for (const notification of await self.registration.getNotifications()) {
      if (!standing.includes(notification.tag) && pushedBefore(notification, read_at)) notification.close();
    }
  }
  await self.registration.showNotification(title, {
    body, tag, renotify: true, icon: '/icon-192.png', badge: '/badge.png', data: { url, read_at },
  });
}

// Whether the notification was pushed before `readAt`, by the `read_at` its push carried, compared
// as times: one with none, pushed before decision 88, before any. The page's closing
// (`use-notification-closing.ts`) holds to the same.
function pushedBefore(notification, readAt) {
  const pushed = notification.data.read_at;
  return pushed === undefined || Date.parse(pushed) < Date.parse(readAt);
}

// A tap brings the window last focused to the push's `url`, else opens the app there, and closes
// nothing: a notification goes once what it shows no longer waits (F94.2). The window is focused
// first, while the tap's permission to focus one lasts.
self.addEventListener('notificationclick', (e) => {
  e.waitUntil(openAt(new URL(e.notification.data.url, self.location.origin).href));
});

async function openAt(url) {
  const [open] = await self.clients.matchAll({ type: 'window' });
  if (open === undefined) return self.clients.openWindow(url);
  const focused = await open.focus();
  return focused.navigate(url);
}
