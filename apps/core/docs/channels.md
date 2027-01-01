# The channels

How an app's backend tells the open pages at once of what they show: it sends an event to a channel, and
Core hands it to every page that asked for that channel (D416, D417). Core keeps none and doesn't read
what is in one. What it does keep for an app, the badges and the conditions, is on [a page of its
own](what-stands.md). An event that another app's backend has to act on goes by [the apps'
events](../../../docs/events.md), of which none is lost.

Who may call each route is in [`api.md`](api.md). An app sends by Core's [client
package](client-package.md#sending-events-to-the-pages), which does by itself what this page asks of an
app. Which channels today's app sends on, and what goes on each, is on [its page on
Core](../../projects/docs/core.md#its-events-on-cores-channels). A path here that begins with `backend/` counts from
`apps/core/`.

## A channel

- **Its name begins with the name of the app that sends and a slash**, and goes on behind them, as
  `example/thing-7/log`. What stands behind them is the app's to say. Names that begin with `core/` are
  Core's own, by which it tells of [what stands](what-stands.md#how-a-page-hears-of-a-change).
- **Core reads nothing else in a name**, and has no list of the channels. Whoever is signed in may ask for
  any, also for one that nobody ever sent to. So an app sends nothing on one that some people in Pilot
  mustn't see.
- **An event may be missed.** One that no page has asked for is gone, and nothing is kept for later. A page
  catches up in one way alone: it [opens its stream again and reads its
  data](#when-a-web-socket-opens).

## What an app sends

**`GET /api/core/apps/<name>/channels` is a web socket** (`backend/app/api/channels.py`), which the app's
backend holds open. Each text message on it is one event, a `ChannelEventSchema` of the client package:

```json
{"channel": "example/thing-7/log", "name": "log_grew", "data": {"up_to": 41}}
```

- **Core hands an event on as it comes**, to every page that has the channel at that moment, and gathers
  none. The order holds within one web socket, over all of its channels.
- **An app sends as itself alone.** It is held to its own client, as where it tells [how it
  is](events.md#how-the-apps-are), and is checked as the web socket opens. So one that is open outlives
  the token. A refusal is a plain answer, before anything opens: a `401`, a `403`, a `404` for a name that
  isn't on Core's list, and a `400` for a call that asks for no web socket.
- **Core says something only where it dropped an event:** one on a channel that isn't the app's, or a
  message that it can't read as an event. That is `{"refused": "<why>", "channel": "<its name>"}`, without
  the channel where the message had none, and it is in Core's log too. The web socket stays open.
- **A message has at most 1 MiB**, `MAX_MESSAGE_BYTES` of the client package. Core ends the web socket on
  which a larger one comes.
- **Core pings the app every 20 seconds**, and gives up a web socket whose app hasn't answered for as long
  again. The page server cuts a connection on which nothing was said [for a
  minute](../../../docs/deployment.md#the-sites-door).
- **Two web sockets of one app are both good**, as while two processes of it run for a moment.
- **As Core begins to stop it ends them all** at once, with the code `1001`, and waits up to eight seconds
  for the apps to answer.

## When a web socket opens

**At each opening Core first ends the streams of all pages**, and only then hands on what comes on it
(`ChannelsService`, `backend/app/services/channels_service.py`). What the app had to say while it had no web
socket is lost, and may have been about anything that a page shows. So every page opens its stream again
and reads its data again. The first web socket after Core's own start does that too.

**An app loses nothing by it that it saved first.** It sends an event behind the commit of the change that
the event tells of. A change whose event was dropped is then in what the pages read.

Each opening costs every page a read. So an app whose web socket breaks again and again waits longer each
time, as the [client package](client-package.md#sending-events-to-the-pages) does.

## A page's stream

**A page has one stream**, for all the channels that it wants (`backend/app/api/sse.py`):

```text
GET /api/core/ui/sse/stream?request_id=<id>&channel=<name>&channel=<name>
```

`request_id` is the page's own id for it, any text without a colon. A stream with the id of an open one
takes its place, and has the channels of its own address alone. It is SSE, and speaks as [that of today's
app](../../projects/docs/sign-in.md#the-event-stream) does, with the channel on top:

| What it says | What it means |
|---|---|
| `ready`, `{"heartbeat": 5}` | the stream is accepted, and the channels of its address count. The number is how often it is heard at the least, in seconds |
| a message without a name, `{"type": "log_grew", "payload": {"up_to": 41}, "channel": "example/thing-7/log"}` | an event, `type` its name and `payload` its data. One that came by no channel, as a task's, has no `channel` |
| `heartbeat`, without data | nothing was said for `SSE_HEARTBEAT_INTERVAL` seconds, 5 by default |
| `rejected`, `{"status": 401, "message": "UNAUTHORIZED"}`, and the end | a refusal: a `401` or a `403` for whoever calls, a `400` for an id that is none or a channel without a name. The answer itself is a `200`, since a page can't read the status of a stream that is refused by one |

While no sign-in can be checked, the answer is a plain `503`.

**`POST /api/core/ui/sse/channels`** `{"request_id": …, "add": […], "drop": […]}` changes the channels of an
open stream, a `204`. One that is in both lists is added. A stream of somebody else's is a `403`, and one
that isn't there a `409` with the code `INVALID_OPERATION`: the page asks again once it has a stream.

**A page asks for a channel first, and then reads its data.** A channel of the address counts once the
stream has said `ready`, and an added one once the call is answered. So what changed before is in what the
page reads, and what changes from there on comes as an event.

**A stream ends** where Core begins to stop, where an app's web socket opens, where another one takes its
place, and where its page takes so little that 1,000 events wait for it. The page opens it again and reads
its data again. Whoever is signed in is checked as it opens, so an open one outlives the sign-in.

## The shell's stream

**[The shell](shell.md) has the one stream of Pilot's page, and hands each event to who listens to its
channel**: its own parts, and the apps in its frames, which listen by [the
library](frame-library.md#the-events). An event of a channel that nobody listens to goes nowhere, and an app out
of view goes on getting its own. In this section a path that begins with `src/` counts from
`apps/core/frontend/`.

- **All tabs of a browser share one**, through a shared worker (`src/workers/stream-worker.ts`). It has the
  channels that the tabs want together, gives each tab the events of its own, and takes a channel off with the
  last tab that wanted it. A tab holds a lock for as long as it is there, by which the worker knows that it is
  gone, however it went.
- **The page has the stream itself** where the browser has no shared worker or no locks, which it has at a
  secure address alone, and on the dev server. The same code runs there (`src/lib/stream/tabs.ts`,
  `core-stream.ts`).
- **The worker's version is its address**, in which the build has a hash of its code. A tab of before goes on
  with the old worker, and one of a newer build starts its own.
- **The address of a stream names as many channels as fit in 7,500 characters**, and a call adds the rest.
  Whoever asked for a channel is told once the stream has it, and reads its data then.
- **The stream is opened again for as long as it takes**: after 1, 2, 4 and then every 5 seconds where it broke,
  at once where nothing was heard of it for two heartbeats, and at once as the browser is back online. Each has
  an id of its own, and all channels that are wanted by then.
- **Where Core refuses it, the page reads who is signed in**, which [renews a
  sign-in](sign-in.md#the-shell-and-its-sign-in) that ran out, and has it opened again. That holds for a refused
  change of its channels too, and every tab on it hears that the stream is back. Where nobody is signed in any
  more, the page is on its way to the form.
- **Each time the stream stands again everybody reads their data again**, the shell's own parts and the apps. A
  stream that stays away [shows on the page](shell.md#a-connection-that-is-down-or-slow).

## What each one holds

**A web socket and a stream each hold one of the server's threads** for as long as they are open, of the 50
that a stage's has (`WAITRESS_THREADS`), and no connection to the database. How a route takes a web socket
is in [`api.md`](api.md#a-route-that-takes-a-web-socket).

## Testing it

In `backend/tests/`, `api/test_channels.py` pins the web socket's route and `api/test_sse.py` the stream's,
both over real connections (`support/channels.py`): the fixture `every_site` has a test run with the
sign-in on, on Flask's own server and on the one of a stage, and with it off.

**A tiny app sends as another app does** (`support/tiny_app.py`), by the client package, to a real Core. It is
an invented harbour on the list of the test's Core alone, and a page of its own listens
(`test_tiny_app_channels.py`). It does wrong what an app can do wrong: it sends to another app's channel and
sends an event over the limit. On the line between the two (`support/line.py`) a test has the web socket cut or
fall silent, and `ItsCore` is a Core that ends and comes back. It stands in the frames of [the shell's
suite](shell-tests.md#the-tiny-app) too, where `tests/shell/stream.spec.ts` has the shell's stream on both of
its ways, through the worker and in the page.

**In [the test mode](sign-in.md#the-test-mode) a test can take the pages' streams away**:
`POST /api/core/testing/sse/outage` `{silent?}` ends every stream and answers `503` to whoever opens one, or,
silent, has the open ones say nothing more, until the `DELETE` of that address.
