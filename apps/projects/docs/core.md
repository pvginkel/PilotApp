# Core, as today's app uses it

Core has the Users of Pilot ([its page](../../core/docs/people.md)), and today's backend keeps a copy of
them, so that its record points at rows of its own. The backend calls Core for that as itself, follows
Core's events, asks about a caller whom the copy doesn't have, and tells Core how it is. It also sends Core
what a page of Pilot shows of it: [each event](#its-events-on-cores-channels) as it happens, by which this app's own
page hears of everything, and [what stands now](#what-stands-now), the dot of Chat and the conditions of the gold bar,
which [the shell](../../core/docs/shell.md) draws. How the backend checks a sign-in,
which is Core's too, is in [`sign-in.md`](sign-in.md#what-the-backend-checks), and what is the same for every
app that follows another one on [the root's page](../../../docs/events.md).

## As whom it calls

`CoreService` (`backend/app/services/core_service.py`) makes the calls and the senders below, by [Core's
client package](../../core/docs/client-package.md#the-calls-an-app-makes-as-itself), under a Keycloak client
of this app's own. Core gives it a token for that client's name and secret, and knows the app by it. The
client is no User.

| Setting | Default | |
|---|---|---|
| `CORE_URL` | none | where Core answers. Without it there is no Core: nobody signs in, nothing is followed, nobody is asked and nothing is sent |
| `CORE_CLIENT_ID`, `CORE_CLIENT_SECRET` | none | the app's own client |
| `SIGN_IN_ENABLED` | on | whether people sign in, at Core. Off, every caller is the local admin, and the backend calls Core without a token, for a Core whose sign-in is off too |

In production the backend refuses to serve without the address, without the name or the secret, and with
the sign-in off. It starts while Core is away. Its commands, the migrations' among them, need none of the
four. What each stage sets is in [`deployment.md`](../../../docs/deployment.md#what-runs).

## The copy of Core's Users

The table `users` is the copy, by Core's ids ([`record.md`](record.md)). Two of its columns are this app's
own, `join_calls`, the switch *Join projects started on my behalf*, and `alarm_seen_at`, and nothing that
Core tells writes them. All else of a row is as Core told last. No migration, command or route of this app
makes a User, Pilot's own among them: in a new database there is nobody until the copy is begun, and the
app serves meanwhile.

**The job `core` follows Core** (`backend/app/services/core_following.py`, [`jobs.md`](jobs.md)). It begins
with every User, says so in the log, `Took Core's 4 Users, current up to event 0`, and then takes each
`person_changed` from there on. The number of the last event is in the table `followed_apps`. Another name,
another email and a turned alarms switch are here within about a second. While Core is away the app works
on with the copy, and the job goes on where it stood once Core is back.

**The copy takes only what fits it** (`PeopleCopy`, `backend/app/services/people_copy.py`). Core never
takes a User away, and nobody's handle, sign-in or place in the colours ever goes to somebody else. So
where Core lacks a User of the copy, or gives another one what is theirs, one of the two databases was
lost, made anew or put back from a dump. A copy that went along would have the record name the wrong
people. So nothing is taken then:

- the app goes on with the Users that it has, and is stuck by [the rule for every
  follower](../../../docs/events.md#following-an-app): the problem `core_event` is in `/health/readyz`, and
  `pilot_stuck_event_seconds{follows="core"}` rises;
- the problem's words name the Users by their handles and say what to do. On a stage that is [putting
  Core's Users back from this copy](../../../docs/data-moves.md#where-cores-database-was-lost-or-set-back),
  and in a development environment [making both databases
  anew](../../../docs/slice-test-plan.md#the-dev-stack).

A database made anew can show late, by the first event that doesn't fit, where it has already given out
the number that this app asks with. A User of a kind that this version doesn't know isn't taken either, and
the words say that a newer version is needed.

## A caller whom the copy doesn't have

Somebody who has just chosen their handle at Core calls this backend before the event is here. So
`PeopleService.find()` (`backend/app/services/people_service.py`), by which a route looks up who calls,
asks Core about a caller without a row, saves the answer in the copy in the call's own transaction, and
goes on. A service user is known at its first call in the same way. The answer adds a User who isn't there
and changes none, since an event that came before it may be the newer one.

- **Where Core knows nobody either**, the call is answered as [for anyone without a
  handle](sign-in.md#the-person-on-the-record), and Core is asked again at the next one.
- **Where Core has no answer of use**, because it is away, doesn't let the app in, or has somebody who
  doesn't fit the copy, the call is a `503` with the code `SIGN_IN_UNAVAILABLE`, and the page asks again.
  It is never said that somebody has no handle, since they may have one.

## How this app is

The job `core-telling` (`backend/app/services/core_telling.py`) [tells
Core](../../core/docs/events.md#how-the-apps-are) once a minute for how long this app has been [without
trouble](../../../docs/health.md), the first time a minute after the start. While there is any trouble, a
controller or a collector that is away among it, it tells nothing. A Core that doesn't take it is a line in
the log, `Cannot tell Core how this app is: …`, and no trouble of its own.

## Its events on Core's channels

**Whatever this backend tells a page at once goes on [a channel of Core's](../../core/docs/channels.md)**, to every
page of Pilot that asks for the channel. [Each part of this app's page](ui.md#what-the-page-hears) asks for those of
what it shows:

| Channel | Its events | The page that wants them |
|---|---|---|
| `projects/projects` | `project_changed`, of every project ([`timeline.md`](timeline.md#live)) | one that shows the projects |
| `projects/project-<id>/feed` | `work_moved`, of that project's work items ([`work.md`](work.md#live)) | one that shows its timeline |
| `projects/session-<id>` | `session`, each frame of that Session ([`sessions.md`](sessions.md#the-stream)) | one that shows the session |
| `projects/chats` | `standalone_chat_changed`, but for a read mark's ([`standalone-chats.md`](standalone-chats.md#chats-event)) | one that shows Chat's list or a chat |
| `projects/chats/<handle>` | `standalone_chat_changed` with the change `read`, of that person's marks | the person's own |
| `projects/usage` | `usage_changed` ([`usage.md`](usage.md#the-weeks-usage)) | one with the usage ring |
| `projects/conditions` | `conditions_changed`, [the conditions as they stand](#the-conditions) | one that closes notifications by it |
| `projects/environments` | `fleet_changed` and `environment_start_ended` ([`environments.md`](environments.md#the-fleet-in-the-browser)) | one that shows the environments |
| `projects/collection` | `collection_changed` ([`collection.md`](collection.md)) | the dashboard's |
| `projects/page-<request_id>/tasks` | `task_event`, of the tasks that were asked for with that id ([`dashboard.md`](dashboard.md#the-two-counts)) | the one that asked |

- **Whoever has an event sends it by `CoreChannels.send(channel, name, payload)`** and names its channel there. It goes
  out once, whether a page has the channel or not. Two of them, `project_changed` and `work_moved`, go on [the stream
  for other programs](sign-in.md#the-stream-for-other-programs) too, and nothing else does.
- **A task's events go by the `request_id` that the page gave as it asked** (`TaskEvents`,
  `backend/app/services/task_events.py`), and to nobody without one.
- **An event over 1 MiB isn't sent**, which is more than Core takes, and `send()` says so. Of [a session's
  record](sessions.md#the-stream) that is as large its number goes in its place.
- **Whoever is signed in may ask for any of them** ([a channel](../../core/docs/channels.md#a-channel)). So
  the one with a handle in it tells whoever asks that this person read a chat to its end, and which one, and
  no more. What a task found goes to its own page alone, since the page drew its `request_id` at random and
  nobody else knows it.
- **An event of a change goes behind its commit**, so nothing is lost with one that is dropped: Core has
  every page read its data again as the web socket opens.

**`CoreChannels` (`backend/app/services/core_channels.py`) holds the web socket**, by the client package's
[`ChannelSender`](../../core/docs/client-package.md#sending-events-to-the-pages), from STARTUP on. It ends at
AFTER_SHUTDOWN, behind the jobs, so that what they say as they stop goes out too. While it isn't open the app
has the problem `core_channels` in its [health](../../../docs/health.md), from its start until the first is
open and from each loss until the next is. It is ready all the same.

## What stands now

Core has [two whole lists](../../core/docs/what-stands.md#a-list) of this app's, each a source of its own:

| Source | What is in it | When it goes |
|---|---|---|
| `projects/chats` | a badge at the entry `chat` for each person for whom [a chat is unread](standalone-chats.md#the-list-and-a-chat) | at each `standalone_chat_changed`, for a read mark that person's list alone |
| `projects/holding` | the conditions that hold all work, for the gold bar | whenever the pages are told of the conditions |

Both go at STARTUP and every three minutes too, and end at SHUTDOWN. One that Core doesn't take, or that can't
be read, is a line in the log and no problem of the app's. The client package [sends it
again](../../core/docs/client-package.md#sending-what-stands).

**A reply gives its dot two seconds after its end** (`CoreBadges`, `backend/app/services/core_badges.py`). A
page that shows the chat as the reply lands has it read by then, and such a reply never gives one. No list has
a younger reply in it, whatever it goes for, and where one leaves a reply out the list goes once more as soon
as that is old enough.

**A condition goes in finished words** (`CoreConditions` in `core_conditions.py`, `condition_at_core()` in
`condition_words.py`). Its key is the code that `GET /api/projects/ui/conditions` has, and its weight keeps the
gold bar's order: `outage` 40, `store_update` 30, `week_halt` 20 and `five_hour_halt` 10. A stale figure's time
goes as a moment, which the page writes in its reader's clock. The week's halt has the button of the overrule
that it offers, whose [press has an address of its own](usage.md#the-overrule).

### The conditions

**Four things hold all work**, and each stands for as long as it does:

| The code | The badge | The whole line |
|---|---|---|
| `outage` | "Controller unreachable" | "The controller has been unreachable since <time>. Nothing starts until it answers." ([`controller.md`](controller.md)) |
| `store_update` | "Pilot is updating" | "Pilot is updating its store since <time>. No chat answers and no job of Pilot's starts until it is done; work items go on." ([`store-update.md`](store-update.md)) |
| `week_halt` | "Halted at the week's limit" | "Work items have been halted at the week's usage limit since <time>. 92% of the week's quota is used. …", with what the halt does to running work by its window's halt setting, and ", as of <time>" after the share while the reading is stale ([`usage.md`](usage.md#the-halts)) |
| `five_hour_halt` | "Halted at the five-hour limit" | the week's words for the five-hour window |

The button of the week's halt says "Go on to 97%" for the allowance and "Run it out" at the second limit. What it does is
its tooltip, and the toast once it is done: "Work items go on until 97% of the week's quota is used." or "Work items go
on until the week's quota runs out."

**`GET /api/projects/ui/conditions`** answers them as this app has them, `{conditions: [{code, since, share, taken_at,
stale, setting, offer, target}]}`, in the order of the table: `since` when it began, as this server met the controller, as
the update was made, or as it received the readings; a halt's `share` of its window's quota, its reading's `taken_at`,
whether it is `stale` and its `setting`, `no_new_work`, `cooperative_stop` or `hard_stop`, each null for the two others;
and the week's halt's `offer`, `allowance` or `run_out`, with the allowance's `target`, a fraction, null at the wall and for
the other conditions. The event `conditions_changed` has the same body at each turn of a condition and as a halt's figures
move. No screen draws them from here: the app's page hears of a turn, by which it [closes
notifications](notifications.md#what-may-stand-on-a-device), and asks this read [whether its server
answers](ui.md#what-the-page-hears).

## In the dev stack

Both backends run with the sign-in off, and this one has Core's address (`Procfile.dev`). So it follows
Core there as on a stage, holds its web socket, sends its lists, and does it all without a token. A browser
is the local admin in both, and a User once it has chosen its handle at Core.

The dev seed has the people of Core's seed with the same ids and values, and Pilot under the id that it
has in every new database of Core's (`backend/app/services/test_data_service.py`). So the two databases
fit, whichever of them was loaded first.

## Testing it

- **Whom the copy has** is what `GET /api/projects/testing/people` answers, on every stage but production
  ([`projects.md`](projects.md#testing-it)). Whoever makes somebody at Core who never calls here waits on
  it before naming them on the record.
- **In the backend's suite** most apps have no Core, and [each database has Pilot's row from the
  start](../../../docs/suites.md#the-backends-databases). A test that changes Core's Users, stops Core or
  sets it back has `own_core`, a Core of its own at one address, and `app_of_own_core`, the app that stands
  on it. `tests/services/test_core_following.py` follows a real Core so, through breaks of either side and
  where the two don't fit; `test_people_copy.py` has what the copy takes, `test_people_service_at_core.py`
  the caller whom it doesn't have, and `test_core_telling.py` the telling.
- **What goes to the pages** is looked at where a page gets it. `tests/support/core_pages.py` has an app with
  its web socket open, `SendingApp`, and a page on Core's stream, `page_of_core()`.
  `tests/services/test_page_channels.py` has each event on its channel, and that the stream for other programs has the
  projects' two alone; `test_session_channel.py` has a session's, and `test_core_channels.py` the web socket
  and its problem. What the app sends and when is read without a page by `tests/support/heard.py`, which keeps it.
- **The lists** are read as Core has them, in `test_core_badges.py`, whose seconds pass by a clock that the
  test moves, and `test_core_conditions.py`. The sentences are written out in `test_condition_words.py`.
- **In the browser suite** each worker's backend follows the worker's Core ([`ui.md`](ui.md#testing-it)).
