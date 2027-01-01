# Core's events, and how the apps are

Two things that Core gives the backends of the other apps: a stream of what changed of its data, and for
how long each app has been without trouble, by which old events go. How an event is saved, streamed,
followed and cleaned up is the same in every app, and is on [the root's page](../../../docs/events.md).
This page is what is Core's own. A path here that begins with `backend/` counts from `apps/core/`.

## The events

**There is one kind, `person_changed`.** Core saves one for a new User, whoever makes it, and for another
name, another email or a turned alarms switch of one ([`people.md`](people.md#the-table)). Its data is the
User whole, a `UserSchema` of the [client package](client-package.md).

None is saved for a page that somebody opens with the name and the email that they had, nor for the Users
that a new database begins with or that were [moved in](../../../docs/data-moves.md). An app that follows
Core begins with all of them.

**`GET /api/core/events?after=<number>`** is [the stream](../../../docs/events.md#the-stream)
(`backend/app/api/events.py`), from behind that number on, `0` for all of it. The caller is checked as it
opens. A number that Core never gave out is a `409` with the code `EVENT_NEVER_GIVEN_OUT`. Each stream
ends as Core begins to stop.

## How the apps are

Each app that has a backend tells Core once a minute for how long it has been [without
trouble](../../../docs/health.md#for-how-long-there-was-no-trouble), and nothing while it has any.

- **`PUT /api/core/apps/<name>`** `{without_trouble_seconds}` tells it, a `204`
  (`backend/app/api/apps.py`). Core keeps what each app told last, with the moment by its own database's
  clock, in the table `apps`.
- **`GET /api/core/apps`** answers `{apps: [{name, told}]}`, every app of the list, `told` its last
  telling, `{at, without_trouble_seconds}`, or null for one that never told anything. Core hands it on as
  it stands: an app that is away or has trouble told nothing since, so what is there is of before.

**An app can tell of itself alone.** It is known by the client in its token, and another caller gets a
`403`, one with `editor` too. A name that isn't on the list is a `404`. With the sign-in off, as in the
dev stack, nobody has a client, and whoever calls may tell.

**The apps are Core itself, which calls nobody and has no client, and those of [the
list](shell.md#the-list-of-the-apps) that name a setting for theirs**, `client_setting`, in the list's order.
Today that is `projects`, with `PROJECTS_CLIENT_ID`. Core's backend reads the list as it loads
(`backend/app/app_config.py`) and says nothing else of another app (D427), so a new app with a backend is an
entry there and its setting on each stage, and no line of the backend's code. In production Core refuses to
serve while such a setting is empty, since whatever that app told would be refused, and no event would ever go.
Its commands need none.

**Core tells of itself in the same way**, but with no call and no client (`CoreTelling`,
`backend/app/services/core_telling.py`), the first time a minute after its start.

## Core's own clean-up

`EventCleanUpService` (`backend/app/services/event_clean_up_service.py`) deletes Core's old events by
[the rule of every app](../../../docs/events.md#the-clean-up), on what the table `apps` says. So none goes
before today's app has told something once. And while that app has trouble or is away, what was saved
since an hour before it last told stays.

## Testing it

In `backend/tests/`, `api/test_events.py` pins the stream's route, `api/test_apps.py` who may tell and
what is answered, and `services/test_apps_service.py`, `test_core_telling.py` and
`test_event_clean_up_service.py` the rest. A stream gives out what is committed, so a test of one is on
`committed_core`, a Core that signs people in on a database of the test's own. Today's app's
`tests/services/test_core_following.py` has the clean-up beside an app that follows.
