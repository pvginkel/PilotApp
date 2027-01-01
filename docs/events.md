# Events between the apps

How an app tells the others of a change of its data, and how an app that keeps a copy of that data
follows it. No app reads another's database. Core gives out events, on [its
Users](../apps/core/docs/people.md), and [today's app follows
it](../apps/projects/docs/core.md#the-copy-of-cores-users). Agents, which is built inside today's app first,
gives them out on the environments, and [the rest of that app follows
it](../apps/projects/docs/agents.md#its-events). What an app tells the open pages at once goes by
[Core's channels](../apps/core/docs/channels.md), where one can be missed.

It is all in `pilot-platform`, the Python library in `libs/python/pilot-platform`, imported as
`pilot_platform`. It takes from no app and names none. So an app hands it whatever is its own: its
engine and its sessions, where the other app is, what it signs in with there, and its [health
service](health.md).

| Module | What is in it |
|---|---|
| `events.saved` | `Events`, an app's own events in its database |
| `events.stream` | `EventStream`, by which it gives them out |
| `events.following` | `Follower`, by which an app follows another one, and `FollowedApps`, how far it has come |
| `events.clean_up` | `CleanUp`, by which an app's old events go |

## Saving an event

An app makes `EVENTS = Events(db.metadata)` once, beside its models, and saves an event with
`EVENTS.save(session, kind, data)`. The two are one transaction, the change and the event that tells of
it, so there is nothing to send that could fail.

- **An event tells how the thing is after the change, whole**, and not what was different before.
  `kind` is a word of the app's for the sort of change, and `data` a dict that JSON can hold.
- **The table is `app_events`**, the same in every app: `id`, a number that rises, `kind`, `data` and
  `saved_at`. The app's own migration makes it. It stands in the schema that the app names,
  `Events(db.metadata, schema="agents")`, and else in that of the `MetaData`. A database has one such table,
  in whichever schema, since the locks below don't tell one from another.
- **Nobody writes into the table in another way.** `save()` takes a lock before the transaction's first
  number, and an event without it can be passed over (below).
- **An app saves it last, right before the commit.** A transaction that goes on working behind a saved
  event holds back every event numbered after it, those of other transactions too. And the
  [clean-up](#the-clean-up) looks at an event's age alone, so one that was held back for over an hour
  can go before anybody was given it.

**No follower ever passes over an event.** The numbers are given out as events are saved and not as
they are committed, so of two transactions that write at once the one with the higher number can be
over first. The lock is an advisory one that nobody waits for, with the last number given out by then
in its key. A look at the events gives out nothing above the lowest of these, so whoever has been given
41 has been given 40, or 40 never comes to be. Nothing of it outlives a transaction, as the
[pooler](deployment.md#the-databases) asks.

## The stream

An app has one stream, of all its events. It makes `EventStream(engine, EVENTS)` once, and a route of
its external API gives back `answer(after)`, with the number of the last event that the caller handled:

- **Every event after that number, in order, and then each new one** within about a second of its
  commit. It is SSE, with three fields: `id`, the number; `event`, the kind; `data`, the data as JSON.
- **A sign of life every 15 seconds** where there is nothing to say, a comment, and one as it opens. A
  page server on the way cuts off a stream that is quiet for a minute.
- **A number that the app never gave out is a `409`** with the code `EVENT_NEVER_GIVEN_OUT`: its
  database was made anew or set back since. That the clean-up took the event itself is no reason to
  refuse.
- **It has no end but the app's own.** `end()`, called as the app begins to stop, ends every open
  stream at once, so that none holds up the end of its pod.

**Asked without a number, it gives everything as it stands first** (D477), where the app says what there is:
`EventStream(engine, EVENTS, everything=…)`, a function that gets a session and gives each thing as the event
that would tell of it. These come as events too, each marked: it has `as_it_stands` in the place of `id`, with
the number of the event up to which it is current. An `id` alone, with that same number, ends them, and every
event behind it follows in the same stream. So nobody has a number to go on from before they were given
everything, and nothing falls in between. All of it is read before the first line goes out. An app that gives no
`everything` takes no request without a number.

**A part of the app itself reads the stream with no address**, by `opened(after)`: the same lines on its own
thread, without HTTP.

An open stream holds one of the server's threads, and a connection to the database only while it looks.

## Following an app

The app that follows makes `FOLLOWED_APPS = FollowedApps(db.metadata)` beside its models, the table
`followed_apps` with a row for each app that it follows: its name and the last event handled. A
`Follower` has the address of the stream, or the `EventStream` itself where the two are one app, and what to do
about an event of each kind, and `run()` follows on a thread that the app gives it, until `close()`.

- **An event is acted on once.** What the app does about it and its number are saved in one
  transaction, under a lock on the number's row. That holds where the process dies halfway, and where
  two processes of the app follow at the same time for a while.
- **It begins with the whole** (D472). With no number yet it asks the other app for all that there is,
  which says up to which event it is current, and saves both in one transaction. It asks in one of two ways:
  by a call of the other app's, its `ask_for_all`, or, without one, by the stream, which gives everything as it
  stands. In a call the other app reads the number first, `up_to(session)`, and then the whole. A number that
  is refused as never given out is forgotten, and the app begins so again.
- **What it hands on goes by that way.** With an `ask_for_all` the app's functions get the data of an event. By
  the stream they get the event, with its number and whether it was marked, `as_it_stands`.
- **An event of a kind that it doesn't know is passed over**, since the other app may be the newer one.
- **An event that it can't handle is tried again until it works**, and nothing behind it is handled
  meanwhile. So is a whole that it can't take, of which nothing is saved.
- **It starts without the other app, and goes on trying**, after a second at first and at most half a
  minute. Neither the app's start nor its readiness waits for it. A stream at an address that has said
  nothing for 45 seconds is taken for lost.

**What goes wrong is one of two [problems](health.md)** in the app's health, by the name of the app that
is followed, as `core`:

| Problem | What it is | It is over |
|---|---|---|
| `core_connection` | The stream isn't open. The app works on with the data that it has | once the stream is open, or the whole was given |
| `core_event` | The app is stuck: it can't handle an event, or can't take the whole | once it is past that event, whichever of its processes got it there |

Each is there from the first failure on, and its words say what failed. They are in the log too, once
for as long as they stay the same.

**`pilot_stuck_event_seconds`, with the label `follows`,** is on the app's `/metrics`: for how long it has
been stuck on the same event, or on the whole that it begins with, and `0` while it isn't. A lost
connection leaves it at `0`. The figure is there for an alert: an app that is stuck shows nothing on
the gold bar (D495).

## The clean-up

**An event has no age at which it goes** (D429). Whoever gives out events makes `CleanUp(engine, EVENTS,
how_the_apps_are)`, whose `run()` looks as it begins and every five minutes after that:

- **The cutoff** is an hour before the oldest of the moments at which the apps last told how they are.
- **Where every app was without trouble since the cutoff or longer**, the events saved before it go. An
  app works off any backlog within that hour, so each has then handled what it was to handle, however
  long it was away before.
- **Otherwise nothing goes:** where one app had trouble within that hour, where one never told
  anything, or where nobody can say how the apps are.

`how_the_apps_are` gives that for every app that there is. [Core keeps
it](../apps/core/docs/events.md#how-the-apps-are), and reads its own table.

## Taking the library

A backend names `pilot-platform` with its path in its `pyproject.toml`, as [any
library](change-discipline.md#what-an-app-takes-from-outside-its-folder), and its image copies the
library's `pyproject.toml` and `src`. The driver of the database is the app's own. An app that gives out
events makes `app_events` in a migration of its own, and one that follows another `followed_apps`, as
the library has them. The backend's own test of its models against its migrations holds the two
together.

## Testing it

`kc project test --project pilot-platform` runs the library's suite, in seconds and on one process. It
makes its databases on the environment's PostgreSQL, each under a role that owns that database and has
no other right, as on a stage, and serves its streams over HTTP. A test of a stream or of a follower in
an app needs commits that others see: the fixture `committed_app` of a backend's suite, not `session`.
