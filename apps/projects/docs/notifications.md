# Notifications

Pilot notifies a person through web push, on each browser where they turned notifications on: the
installed app on a phone, a desktop browser. A notification stands there for each item that waits on
them in a project they are a member of, and one for each alarm, the controller out of reach or the
week's usage halt holding all work. Each alerts once, online or not, wherever the person is. No push
is sent only to close one: each device closes on its own every notification that may no longer
stand, its item handled, its project archived or left, its condition dealt with, when a page of
Pilot loads there, comes back to the foreground there or hears that what waits on its person
changed, and when a push arrives there. Opening Pilot, a project or the notification closes
nothing. A push that fails is logged and counted, and never retried.

## Web push

`WebPushService` (`backend/app/services/web_push.py`, the container's `web_push_service`) pushes to
a person's browsers, each through its own push service, under the stage's VAPID key,
`VAPID_PRIVATE_KEY`, a P-256 private key in unencrypted PEM, which the backend refuses to start
without in production. Where no key is set, nothing is pushed.

`push(user_id, pushes, db)` pushes each of `pushes`, in order, to every subscription of the
person's, one after the other, and answers a `Delivery` for each push: each browser it went to, by
its push service's host, with that service's answer, and none with no subscription, or no key. A
subscription answered gone is pushed no more. It runs in the transaction of the caller's turn
(below): the read of the subscriptions is rolled back to a savepoint before the push services'
calls, so that across them no row or table is locked, and the delete of the subscriptions answered
gone comes after the last call, in that transaction, committed with the turn.

- **The payload**, the service worker's input, is UTF-8 JSON, `{"title", "body", "tag", "url",
  "renotify", "read_at", "standing"}`, plain text: `renotify` true, every push alerting; `standing`
  the tags of the notifications that may stand on the person's devices, and `read_at` when they
  were read, in ISO 8601 ([below](#what-may-stand-on-a-device)). The body is cut, ending in "…", so
  that the payload without `standing` fits one record of 4096 octets, 3993 octets of payload;
  `standing` then goes in whole where the payload still fits, and is left out where it would not.
  It is encrypted to the browser as RFC 8291 has it, `aes128gcm`, with a fresh salt and key for
  each push.
- **The request** carries `Authorization: vapid t=<claim>, k=<public key>` (RFC 8292): the claim
  signed ES256 for the push service's origin, its contact the stage's `BASEURL`, expiring twelve
  hours on. `TTL` is a day, and `Urgency` is `high`. The call connects within 10 s and waits 30 s
  for the answer; redirects are not followed.
- **The answer**: a 2xx is `sent`. A `404` or `410` is `gone`, and the subscription is deleted
  while it is still the person's. Any other 4xx is `refused`. A 5xx, a timeout or no connection is
  `unanswered`. Each is counted; a gone is logged at info, and a refused or unanswered push at
  warning, each with the push service's host.

Each push writes one line to the log, at info, once the push services have answered it, naming the
person by id: `Pushed item <item> of project <project> to user <person>: <answers>`, or `Pushed the
alarm <condition> to user <person>: <answers>`, the answers each browser's push service's host and
its answer, `fcm.googleapis.com sent, updates.push.services.mozilla.com gone`, or `no browser`.

No push is retried: the next change pushes anew. Each subscription names its own push service, so
no readiness check stands for them; the counter shows them failing.

## A browser's subscription

A browser's subscription is a row of `push_subscriptions` ([`record.md`](record.md)), its
`endpoint`, the push service's URL for that browser, unique, and the browser's keys as it gives
them. The endpoints (`backend/app/api/web_push.py`, `backend/app/api/people.py`,
`PushSubscriptionService`):

- **`GET /api/projects/ui/web-push`** answers `{"public_key"}`, the stage's public key in base64url, which a
  browser subscribes with, or `null` where the deployment pushes nothing.
- **`POST /api/projects/ui/people/self/push-subscriptions`**, its body `PushSubscription.toJSON()`, writes the
  browser's subscription for the caller and answers `204`; its `expirationTime` is not read. An
  endpoint that is no absolute http(s) URL, or keys that are not a P-256 public key and a 16-octet
  secret in base64url, are a `400`. An endpoint another person holds becomes the caller's, with
  these keys, as if turned on now.
- **`DELETE /api/projects/ui/people/self/push-subscriptions?endpoint=<url>`** deletes the caller's
  subscription of the endpoint and answers `204`; another person's of it stays.

Both writes refuse a caller with no handle with `409` ([`sign-in.md`](sign-in.md)). Neither asks
for a reconcile: what waited, or held, while the person had no browser subscribed alerts at the
next reconcile ([below](#the-reconcile)).

**This browser's notifications are turned on and off in [the
shell](../../core/docs/shell.md#what-the-shell-has-of-todays-app)**, Core's page, which calls this app's endpoints for it
(`src/exceptions/device-notifications.ts` of `apps/core/frontend/`, from which the paths of this section's three parts
count; D509). It reads the browser alone: they are on while the
browser holds a subscription (`pushManager.getSubscription()`) and the browser's storage says it
was written for this person's handle ([`subscribedFor`](../../core/docs/shell.md#what-the-browser-keeps-for-the-shell)). A
person who signs in where another's session ended without a sign-out reads them off, and turning
them on makes the endpoint theirs. Turning them on asks the browser's permission, from that tap,
where the person has not answered it, subscribes the browser with the stage's key and writes the
subscription; with the permission refused, nothing is subscribed. Turning them off deletes the
subscription, then unsubscribes the browser, and leaves the permission granted, so that on again
asks nothing. A refused request is the query client's toast. A browser without a service worker,
the Push API or notifications, as outside a secure context, and a stage with no key, cannot turn
them on.

### On the profile page

[The profile page](../../core/docs/shell.md#the-profile-page) has two switches for the notifications:

- *Notify me on this device* (`src/exceptions/device-row.tsx`) turns this browser's notifications on and off. It is
  disabled while the browser cannot turn them on, while it reads them and while a turn is under
  way. Its note says "This deployment of Pilot sends no notifications.", "This browser cannot show
  Pilot's notifications." or, with the permission refused, "This browser blocks Pilot's
  notifications: its site settings for Pilot unblock them."; else what they are. With the
  permission refused it stays enabled, since a tap reads the permission afresh, so that an unblock
  in the site settings takes at the next tap.
- *Send me alarms*, the person's on every browser of theirs and on by default, whatever
  this browser's notifications. Its note names what alarms: KubeCoder out of reach for five
  minutes, or the week's usage limit halting the work. The switch is Core's, with the person, and the
  page turns it there, by **`PUT /api/core/ui/people/self/alarms`** ([Core's
  page](../../core/docs/people.md#a-persons-calls)). This app's backend goes by its [copy of
  Core's Users](core.md#the-copy-of-cores-users), which has the turn within about a second. Off pushes
  the person no alarm; on again, a condition begun after their last alarm alerts at the alarms' next
  reconcile ([below](#the-alarms)).

### The offer

The offer (`src/exceptions/notifications-offer.tsx`) is a gold bar of its own
across the full width of the page's top, on every browser (D154): over the top bar off a phone,
and over the conditions' gold bar on one. "Turn on notifications on this device?", with Turn on,
which asks the browser's permission from its tap, and Not now. It shows for a person with a handle
where the stage has a key, the browser can turn notifications on, its permission is not refused,
its notifications are not this person's, and it has not been offered before. Turn on and Not now
each write `notificationsOffered` to the browser's storage, and so does the profile page's switch
once it has turned them on, and the offer never shows in that browser again.

### Signing out

A person's Sign out, in the avatar's menu, deletes this browser's subscription,
unsubscribes it, and then signs out, so that a signed-out browser is pushed nothing. A refused
delete is the query client's toast and leaves them signed in. At the handle step, with no row and
so no subscription, Sign out signs out at once.

## The service worker

[The shell's service worker](../../core/docs/shell.md#the-installed-app-and-the-service-worker) shows each push under
its `tag`, replacing what stands there, `showNotification(title, {body, tag, renotify: true, icon: '/icon-192.png',
badge: '/badge.png', data: {url, read_at}})`: every push alerts, a second one under a tag replacing the first and
alerting again, with Pilot's logo as its icon and the tower's silhouette as its badge, what Android shows in
the status bar, drawing its alpha alone in the bar's colour. Before it shows a push that carries `standing`, it closes
every notification on the device that the list does not name and that was pushed before the list was
read ([below](#what-may-stand-on-a-device)); a push with no list closes nothing. It takes the
pushes one after another, each waiting for the one before it, failed or not.

A tap closes nothing: it brings the page of Pilot that was used last to the front and has it go to the push's `url`, with
nothing loaded again, or, with no page open, opens the app at the `url`.

## What may stand on a device

What may stand on a person's devices is the server's read (`StandingNotificationService.may_stand`,
`backend/app/services/standing_notification_service.py`), the tags, in this order, of:

- each item that waits on the person ([below](#an-items-notification)) in their open memberships of
  unarchived projects, by project and in the order placed;
- `week_halt`, the week's halt's, unless a Quota Overrule was made after the latest week's halt
  began ([`usage.md`](usage.md)), whoever made it, at the halt or ahead of the next one, whether
  that halt still holds or has ended by
  itself: an overrule closes its notification, and the halt's end never does, a later halt's push
  replacing it under the same tag;
- `outage`, always: only a swipe closes the outage's.

Nothing else may stand, a `tag` from before the notifications went one per item, a project's id or
`alarms`, among it. With the tags comes `read_at`, the database's `clock_timestamp()` taken before
the first read, which holds every commit made by then.

Whether the week's halt's may stand is `UsageHalts.week_halt_stands`
(`backend/app/services/usage_halts.py`). No halt of the week's begins while an overrule is open: one
that holds lifts it, and one made ahead takes hold in its place or ends. So with no overrule it may
stand; with one open, whether it holds or waits, it may not; and with every one ended, it may again
once the week's halt held at the last end or after it, at the reading latest then or one received
later. The readings never change, so each process keeps what it read of those since that end, and a
later read reads only the readings received since.

**`GET /api/projects/ui/people/self/standing-notifications`** answers `{"tags", "read_at"}`; a caller with no
handle is `409`.

**A device closes** every notification of Pilot's whose `tag` the tags do not name and whose
push's `read_at` is earlier than theirs, compared as times: one whose push carried no `read_at`
counts earliest, and an equal pair is kept, so that a list never closes a notification pushed after
it was read. It does so:

- in the service worker, at each push that carries the list, before it shows the push (above);
- in a page of Pilot, by the read above (`useNotificationClosing`,
  `frontend/src/hooks/use-notification-closing.ts`, which the layout runs): when the page loads,
  when it comes back into view, [in the browser or in the shell](ui.md#whether-the-page-is-in-view), when it hears
  `project_changed`, its own write's
  among them ([`projects-screen.md`](projects-screen.md)), or `conditions_changed` ([`core.md`](core.md)), and [as it
  begins to hear these and each time the stream is back](ui.md#what-the-page-hears). It reads only where
  the browser has granted Pilot the notifications permission and the service worker is registered.
  One closing runs at a time, and one asked for while it is under way runs once after it, however
  often it was asked; a closing the network lost is missed, the next load, return, change or push
  closing.

So the last item answered, Archive and Leave push nothing: each device closes theirs as it next
checks. A page of a project closes nothing for being shown.

## Online

A page of Pilot its person is active in beats, and the person is online while a page of theirs
counts (`AppPageService`, `backend/app/services/app_page_service.py`; `app_pages` in
[`record.md`](record.md)). Nothing reads it: every notification is pushed online or not, and a page
showing a project holds nothing back. `useAppPage` (`frontend/src/hooks/use-app-page.ts`) of the page's layout
beats while the page is [in view](ui.md#whether-the-page-is-in-view) and has had a key, a pointer, a touch or
a wheel in the last two minutes (`keydown`, `pointerdown`, `pointermove`, `touchstart`, `wheel`,
heard in the capture phase; not `scroll`, which the app's own scrolling fires too): at once as the
page goes active, every thirty seconds after, and at once when the project the route shows changes.
The project it beats with is the route's, by the id its address resolves to, whichever of the
project's addresses the route is at ([`projects-screen.md`](projects-screen.md)), while the Projects screen
shows: behind the dashboard or Chat, whose addresses keep the project's path, a page shows none and
beats with none ([`ui.md`](ui.md#the-layout)). Hidden, by the browser or by the shell, as behind its profile page, or two
minutes without input, it sends its away by
beacon, at once, or once a beat in flight is answered, so that it gets out as the page hides. A beat
the network lost is a beat missed, and the next goes at its time.

- **`POST /api/projects/ui/people/self/app-pages`** `{"project_id": <uuid> | null}` is a page's first beat: it
  writes the page, showing the project or none, and answers `201` `{"id"}`.
- **`PUT /api/projects/ui/people/self/app-pages/<id>`**, the same body, is each beat after it and answers
  `204`. A page that has ended, by its away or its beat's ninety seconds, or another person's, is
  `404`, and the page then beats afresh with the first beat's POST.
- **`POST /api/projects/ui/people/self/app-pages/<id>/away`** deletes the page and answers `204`; its body is
  not read, so that `navigator.sendBeacon` carries it. A page that has ended is nothing to delete.

An unknown project on either beat is `404`, and all three refuse a caller with no handle with
`409`. A page whose beat is ninety seconds old (`EXPIRY_SECONDS`) counts for nothing, so that a
phone locked, switched off or out of reach goes offline: it is deleted by the timer
`app-page-expiry`, on the scheduler's tick, or by the next beat or away of its person, whichever
comes first. Between its ninety seconds and its deletion it counts for nothing already, so that a
person with no other page reads offline before their going offline is told. A person goes offline
at their last page's away, or, where their last pages expired, at the beat of the last of them to
count plus ninety seconds, never at the sweep's moment: until the sweep, their pages say so
(`AppPageService.online_until`, the last beat among them plus ninety seconds), and the write that
deletes their last page calls the hooks registered with `on_going_offline(hook)` in its own
transaction, with that moment, so that what a hook writes commits with the deletion or rolls back
with it.

The service's listeners (`subscribe`) hear two things, each once, after the commit that made it
so, on the committing thread, a request's or the scheduler's: `ShowingTurned(user_id, project_id,
shown)`, a project coming to be shown by a page of the person, none of theirs having shown it, or
the last of theirs that showed it deleted or moved off it; and `WentOffline(user_id)`, their last
page deleted. Coming online is told nothing. No service subscribes a listener or registers a hook
today, and `online_until` has no caller: they stand for a later reader. Every write of a person's
pages holds their User row, reads their pages under it, deletes those ninety seconds old and
compares the pages it read with those it leaves, so that a beat, another page's away and a sweep
at once take turns there: a person goes offline once, and only when no page of theirs is left. The
sweep skips a person another transaction holds.

## An item's notification

What each member should see is derived from the record by the server, never written by the brain
(`StandingNotificationService.should_see`): a notification for each item that waits on them, while
the project is unarchived, a draft or a finished one included, and their membership is open; else
none. Nothing else of the project shows: no status line, no running work item, no pause, no plan
task.

- **What waits on the member** is the badge's set, `waiting()` in
  `backend/app/services/timeline_status.py` ([`projects.md`](projects.md)), but for an item `for`
  another person, which is not theirs. An item `for` nobody waits on every member. Every item
  alerts alike, urgent or not.
- **The `tag`** is the item's id, so that a second push of the same item replaces the first.
- **The title** is the project's name, "New project" for a draft its draft has not named yet, cut
  to 250 characters, ending in "…" (D091).
- **The body** is the item's title, or its kind's name, such as "Decision", where it has none:
  every item stands alone.
- **A link in either**, a link of the stage's that names a thing, is written as the thing's name
  cut at 80 characters, as the app draws it (`PermalinkService.worded`,
  [`permalinks.md`](permalinks.md)): a push is plain text. A link to what is gone or to nothing
  stays as written. One read names the links of every push the project's members get.
- **The `url`** is the item's full link, absolute, on the stage's `BASEURL` (D091), its folder the
  project's slug or a draft's `draft-<number>` ([`permalinks.md`](permalinks.md)):
  `<BASEURL>/projects/<folder>/items/<number>-<slug>`, or `inbox/…` for an item whose document is
  filed there. It lands as every link does; on a phone it opens the project's Timeline tab at the
  item ([`timeline.md`](timeline.md#addresses)). The reconcile compares the items, not the link,
  so that Create sends nothing again for the folder it moves, and a notification shown before it
  keeps the `draft-<number>`, which still names the project.

## The reconcile

`NotificationReconcileService` (`backend/app/services/notification_reconcile_service.py`) pushes
each member a notification of each item that waits on them that they have not been alerted of,
online or not. What a member was alerted of is their membership's Item Sightings (`item_sightings`,
[`record.md`](record.md)). A member's compare, in their turn:

- the project archived, their membership closed, or nothing waiting on them: their sightings are
  deleted and nothing is pushed, so that Archive and Leave forget what they were alerted of, and the
  last item answered pushes nothing;
- with a browser subscribed, each item that waits with no sighting is pushed, a push each, in the
  order placed; with none, nothing is pushed.

Whatever is pushed, every compare deletes the sighting of an item that no longer waits on them, so
that an item that comes to wait again alerts, as one they were never alerted of does (D157); an
item that stops waiting pushes nothing. An item turned urgent while it waits alerts again too
(D157): a publish that turns a prose item's `urgent` from false to true deletes every member's
sighting of it (`DocumentService.publish`, `backend/app/engine/documents.py`), so that a document
Pilot marks urgent with a late note ([`timeline.md`](timeline.md#pilots-note-on-an-ask)) is not
urgent in silence; an item born urgent, and a publish that keeps it urgent, drop none. A push some
browser of theirs took writes its item's sighting, and one that none took writes none, so that the
member's next reconcile pushes it again. Only the pushed items' sightings are written, so that one
the compare read sighted, which such a publish deleted while the pushes were out, stays deleted and
the next reconcile alerts for it. Each push carries what may stand on the person's devices, read
after the compare saw its item waiting, so that a device closes none of the items pushed by it. A
closed membership's sightings are deleted at every compare, so that a rejoin alerts anew. A change
of the plan alone, or a retitle of an item, pushes nothing: what waits is unchanged.

A project's reconcile is the loop `notification:<project id>` of the job `notification`, for each
person with a membership of the project open or with sightings. It runs:

- once a commit that emits `ProjectChanged` for the project is in ([`engine.md`](engine.md)): its
  items, a work item's state, a join, a leave and its transitions, Archive and Bring back among
  them. `WorkMoved` alone starts none: no notification shows a work item's line or its steps, and a
  move of its state carries `ProjectChanged`;
- at STARTUP, for every project with an open membership of it unarchived, or with a sighting, so
  that a change no reconcile reached, the server stopping in between, is found then.

**The spacing.** A member's pushes in one project go out at most once in two seconds
(`NOTIFICATION_SPACING_SECONDS`), from their last pushes tried there, taken or not, the latest
`notification_sent_at` of their memberships of the project, a closed one's included, so that the
window holds whichever process pushed last. The pushes write it on the open membership. Pushes due
inside the window roll back what their compare wrote, the sightings it deleted among them, and are
compared again at its end, reading them as they were, the run waiting with no turn and no database
connection held: the items that came to wait inside the window go out at its end, a push each, and
one that stopped waiting inside it pushes nothing. A run told to stop inside the window pushes
nothing more, and logs each member it held as left to their next reconcile. The window is measured,
and `notification_sent_at` stamped, on the service's `clock`, the UTC wall clock unless a test gives
one, so that a test holds a window open by the clock it sets, not by how long the test took.

**A member's turn.** A member's compare and pushes in one project take turns under a two-key
advisory lock, `(224, <a 32-bit key drawn from the person's and the project's ids>)`
(`advisory_turn`, `backend/app/services/advisory_turn.py`), so that two processes
([`jobs.md`](jobs.md#shutdown-and-two-processes)) push them once. A turn is one transaction, on a
database session of its own, and the lock is that transaction's (`pg_advisory_xact_lock`): the
stages reach PostgreSQL through a pooler in transaction mode, which hands each transaction whichever
server connection is free, so a lock held past its transaction would hold nothing there. The
compare, the read of what may stand, the pushes' own read and delete, and the write of what the
pushes came to run in it, so that a turn holds one connection and never waits on the pool for a
second. Before the push services' calls, what the compare and the reads did is rolled back to a
savepoint (`let_go`), the write doing again what the compare deleted: across the calls the
transaction holds its lock alone, no row or table locked, and no request or commit waits on them.

## The alarms

`AlarmService` (`backend/app/services/alarm_service.py`) pushes each person a notification of its
own for each condition that alarms, begun since they were last alerted of the conditions, online or
not, while their alarms switch is on. Pilot has none. The conditions that hold are the conditions
service's, which the gold bar shows ([`controller.md`](controller.md), [`core.md`](core.md#what-stands-now)), taken by
their codes (D089). Two of them alarm: the outage, due once it has held `OUTAGE_ALARM_AFTER_SECONDS`
from its `since`, so that a shorter blip buzzes nobody, and the week's usage halt
([`usage.md`](usage.md)), due at once. The five-hour halt and the store's update
([`store-update.md`](store-update.md)) show on the gold bar alone, since nobody can act on them. The
outage is each process's own, and off at a start.

- **The `tag`** is the condition's code, `outage` or `week_halt`, so that a later alarm of the same
  condition replaces the earlier.
- **The title** is "Pilot", and **the `url`** the app, `<BASEURL>/`.
- **The body** is the condition's title, "The controller has been unreachable" or "The week's usage
  halt".

When a person was last alerted of the conditions is their `alarm_seen_at`, one for both conditions,
which only moves forward, and only an alarm push moves it: to when the latest begun of the
conditions it named began, whether a browser took the push or not, so that none of them is pushed
again. A condition begun after that, while the push was in flight too, alerts in a push of its own;
one begun before it never alerts, so that an outage that began before a condition an alarm named,
and came due after that alarm, does not alarm. A condition's end pushes nothing. Going offline, the
switch and a browser's subscription write nothing: a condition that holds when the person turns
their alarms on again, or first subscribes a browser, alerts at the next reconcile, where it began
after their `alarm_seen_at`.

The reconcile is the one loop, `alarm`, of the job `alarm`: each person with the switch on and a
browser subscribed, in their turn, pushed each condition due that began after their
`alarm_seen_at`, a push each, in the order begun. With nothing due it reads nobody. It runs:

- at each turn of a condition: the conditions service's `tell()` calls its listeners first, the
  alarms among them;
- at STARTUP, once;
- at the timer `alarm-due`, when the conditions due, with when each began, differ from those the
  last reconcile read, as they do once the outage has held its time.

A person's alarm turns take turns as a member's do, under `(238, <a key drawn from the person's
id>)`, the read, the read of what may stand, the pushes and the write in the turn's one
transaction, the reads let go before the pushes, and take no spacing.

## Settings and metrics

| Setting | Default | |
|---|---|---|
| `VAPID_PRIVATE_KEY` | empty | the stage's VAPID key, P-256 in unencrypted PEM, which signs every push and whose public key browsers subscribe with; empty pushes nothing, and a backend with `FLASK_ENV=production`, as both deployed stages run, refuses to start so |
| `OUTAGE_ALARM_AFTER_SECONDS` | 300 | how long the controller stays unreachable before its alarm is due; 0 or more |

With no key, nothing is pushed: the jobs `notification` and `alarm` and the timer `alarm-due` are
not registered, `GET /api/projects/ui/web-push` answers `null`, and no browser can turn notifications on. A
page's beat and the switches still move the record. The two seconds between a member's pushes and a
page's ninety seconds are constants, `NOTIFICATION_SPACING_SECONDS` and `EXPIRY_SECONDS`. Each
deployed stage's key is in [`deployment.md`](../../../docs/deployment.md); the dev stack runs with none.

The metric, on the backend's `/metrics`: `pilot_web_push_sends_total{outcome}`, each push to a
browser's push service, `sent`, `gone`, `refused` or `unanswered`.

## Testing it

What the service worker shows of a push and where a tap leads is in [the shell's
suite](../../core/docs/shell-tests.md#the-browser-suite), `tests/shell/pushes.spec.ts` and `service-worker.spec.ts`. This
app's own, in `frontend/tests/`, has what goes through its backend: `shell/device-notifications.spec.ts`, the closing of
what may no longer stand, `shell/notifications-offer.spec.ts` and `people/profile.spec.ts`, the offer and the switch, and
`shell/beat.spec.ts`.

No suite reaches a real push service. `FakePushService`
(`backend/app/services/fake_push_service.py`) is a WSGI app the real `WebPushService` reaches by a
subscription's endpoint. It plays a browser and its push service at once: it issues subscriptions
whose endpoints are its own, keeps each browser's private key and secret, and decrypts what each
push carries, so that a test reads every push a subscription took, its payload's fields, `standing`
none where the payload left it out, with its `Urgency` and `TTL`. It takes a push as a push service
does: signed with the key the browser subscribed with, by a claim for the fake's origin that has a
contact and expires within 24 hours, `aes128gcm`, with a `TTL`, an `Urgency` among RFC 8030's, and a
body of one record. It answers `201`; a refusal `400`, `401`, `403` or `413`, as the push services
do; and an endpoint it never issued `404`. Where it is simpler than a push service and a browser: a
push that does not decrypt, or whose payload is not the push's JSON, is refused with `400`, where a
push service, which reads no payload, takes it and the browser drops it; a push is kept at once, as
if every browser were reachable; a push's `Topic` is not read; and nothing expires.

A test drives it through its verbs: `subscribe(application_server_key)`, which answers a
subscription in `PushSubscription.toJSON()`'s shape, its endpoint the fake's; `pushes(endpoint)`;
`fail(endpoint, failure)`, which has the subscription answer every push `gone` (`410`), `refused`
(`429`), `error` (`500`) or `unanswered`, its connection closed with nothing sent, and keep none,
`null` taking them again; and `reset()`.

- **Under pytest**, the fixture `fake_push_service` serves it on a free port
  (`ServedFakePushService`, `backend/tests/support/fake_push_service.py`), whose `browser(public_key)`
  subscribes a browser there; `vapid_key` mints a stage's key for the test, as no key is committed,
  and `web_push_service` makes the real service under it the container's (`web_push_of`). The
  served fake's `on_push` runs once, after it took the next push and before it answers it, a push
  in flight, and `hold(pushes)` holds each push in flight until that many are at once.
- **For Playwright**, it is mounted at `/api/projects/testing/push-service`
  (`backend/app/api/testing_push_service.py`), which answers only with `FLASK_ENV=testing` on a
  `STAGE` other than `prd`: the subscriptions it issues have their endpoints under the mount, and
  its verbs are `POST …/fake/<verb>` with their keyword arguments as the JSON body. `unanswered`
  closes the connection only under werkzeug's server; under a Playwright backend's waitress the
  push is answered `500`, with a `KeyError` in the backend's log, and counted `unanswered` all the
  same. `loadAppBackendEnv()` gives each Playwright backend a VAPID key minted at its start. The
  spec fixture `browserPush` (`frontend/tests/support/browser-push.ts`) gives the spec's browser
  its notifications: `install({permission?, answer?})`, before the page loads, replaces the page's
  permission, its prompt and its `PushManager` with ones of its own, the subscription issued by the
  fake and kept in the page's storage, as the suite's headless Chromium subscribes to no push
  service; `subscription()`, `pushes()` and `prompts()` read what it holds. A spec that does not
  install it never sees the offer, the headless shell's permission being denied. The fixture
  `device` (`frontend/tests/support/device.ts`) hands a push to the page's service worker once the
  page's closing of its notifications is done, since headless Chromium drops a notification
  `getNotifications()` reads while it is being displayed: the page has closed at least once, as
  every load of a person's page with the permission granted does, and the last ui state
  `shell.closing` of its current load is ready (`useNotificationClosing` reports it `loading` as a
  closing starts and `ready` once none is under way, each carrying the load's
  `performance.timeOrigin`). It waits until the push is displayed and stands under its tag, reads
  the notifications standing there, with the `read_at` each push carried, and sets the page's
  visibility (`hide()`, `foreground()`); a push shows only in a file under `test.use({ channel:
  'chromium', permissions: ['notifications'] })`, Chromium's full build. The record's testing read
  `GET /api/projects/testing/projects/<id>/sightings?handle=<handle>` ([`projects.md`](projects.md)) says
  what a member was alerted of, which the reconcile's push writes off the request that made the
  item wait.
