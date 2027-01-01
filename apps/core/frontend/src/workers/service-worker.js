// Pilot's service worker, there so Chrome on Android installs the app to the home screen (F95) and
// to show the server's pushes (F94, F142); served from the root, as /sw.js, its scope is the whole of
// Pilot's address, the apps' pages in their frames among it. It caches nothing. Where the network does
// not answer a navigation to the shell's page, it does, with one line, and it answers a picture or a
// tab of an app's that was asked for with a sign-in that has run out, once that is renewed.
//
// It names no app's address (D427). `OUTSIDE` stands before this text as it is served
// (vite-service-worker.ts), from the list of the apps: each address whose pages are an app's and stand
// outside the shell, in tabs of their own.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (isAnApps(e.request)) {
    e.respondWith(signedIn(e.request));
    return;
  }
  if (e.request.mode !== 'navigate' || !isShells(e.request.url)) return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pilot</title>'
    + '<p style="font-family:system-ui;margin:40px">Pilot is unreachable. Try again when you are back on the network.</p>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});

// Whether the page at an address of Pilot's is the shell's. None under /api/ is, where sign-in, its
// callback and sign-out are navigations, and none under /ui/, where the apps' own pages are: in a
// frame's place the shell itself says that an app does not answer. Nor is one outside the shell, and
// where such a page cannot be reached, as an environment's editor, the browser shows its own error
// (F194.7).
function isShells(url) {
  const { pathname } = new URL(url);
  return !['/api/', '/ui/', ...OUTSIDE].some((address) => pathname.startsWith(address));
}

// A picture, or a tab of its own, of an app's internal API, as an attachment: no code of a page's sends
// these requests, so none of it renews the sign-in for them as it does for its own calls
// (pilot-core-frame). Core's own are left alone, since signing in is one of them.
function isAnApps({ url, mode, destination }) {
  const { origin, pathname } = new URL(url);
  return origin === self.location.origin && /^\/api\/(?!core\/)[^/]+\/ui\//.test(pathname) && (mode === 'navigate' || destination === 'image');
}

async function signedIn(request) {
  const answer = await fetch(request);
  if (answer.status !== 401) return answer;
  if (await renewed()) return fetch(request);
  // Nobody is signed in any more: a tab goes to sign in, and comes back to its address.
  const { pathname, search } = new URL(request.url);
  return request.mode === 'navigate' ? Response.redirect(`/api/core/ui/auth/login?redirect=${encodeURIComponent(pathname + search)}`) : answer;
}

// Whether Core renewed the sign-in, else refused it. Asked again until it says one of the two, each
// time with longer than Core itself waits for Keycloak.
async function renewed() {
  for (let wait = 1000; ; wait = Math.min(wait * 2, 5000)) {
    const status = await fetch('/api/core/ui/auth/renew', { method: 'POST', signal: AbortSignal.timeout(15_000) }).then((answer) => answer.status, () => 0);
    if (status === 200) return true;
    if (status === 401) return false;
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
}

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
// as times: one with none, pushed before decision 88, before any. A page that closes what may no
// longer stand holds to the same.
function pushedBefore(notification, readAt) {
  const pushed = notification.data.read_at;
  return pushed === undefined || Date.parse(pushed) < Date.parse(readAt);
}

// A tap brings the shell's page last focused to the push's `url`, else opens Pilot there, and closes
// nothing: a notification goes once what it shows no longer waits (F94.2). The page is focused first,
// while the tap's permission to focus one lasts.
self.addEventListener('notificationclick', (e) => {
  e.waitUntil(openAt(new URL(e.notification.data.url, self.location.origin).href));
});

async function openAt(url) {
  const page = await shellsPage();
  return page === undefined ? self.clients.openWindow(url) : lead(await page.focus(), url);
}

// The browser lists an app's page in its frame as a window too, and a tab outside the shell, each
// first where it was the last one used.
async function shellsPage() {
  const windows = await self.clients.matchAll({ type: 'window' });
  return windows.find(({ frameType, url }) => frameType !== 'nested' && isShells(url));
}

// How long a page has to say that it has gone there, in milliseconds.
const ANSWER_MS = 3000;

// The page goes there by itself, with nothing loaded again, so that each app is as it was left. One that
// doesn't say so is loaded at the address: a page from before there was a shell, or the one line above.
async function lead(page, url, wait = ANSWER_MS) {
  const { pathname, search, hash } = new URL(url);
  const { port1, port2 } = new MessageChannel();
  const gone = new Promise((resolve) => {
    port1.onmessage = () => resolve(true);
    setTimeout(() => resolve(false), wait);
  });
  page.postMessage({ goTo: pathname + search + hash }, [port2]);
  if (!(await gone)) await page.navigate(url);
}
