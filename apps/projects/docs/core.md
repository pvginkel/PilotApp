# Core, as today's app uses it

Core has the Users of Pilot ([its page](../../core/docs/people.md)), and today's backend keeps a copy of
them, so that its record points at rows of its own. The backend calls Core for that as itself, follows
Core's events, asks about a caller whom the copy doesn't have, and tells Core how it is. How it checks a
sign-in, which is Core's too, is in [`sign-in.md`](sign-in.md#what-the-backend-checks), and what is the
same for every app that follows another one on [the root's page](../../../docs/events.md).

## As whom it calls

`CoreService` (`backend/app/services/core_service.py`) makes the calls, by [Core's client
package](../../core/docs/client-package.md#the-calls-an-app-makes-as-itself), under a Keycloak client of
this app's own. Core gives it a token for that client's name and secret, and knows the app by it. The
client is no User.

| Setting | Default | |
|---|---|---|
| `CORE_URL` | none | where Core answers. Without it there is no Core: nobody signs in, nothing is followed and nobody is asked |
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
`PeopleService.find()` (`backend/app/services/people_service.py`), by which every route looks up who calls,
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

## In the dev stack

Both backends run with the sign-in off, and this one has Core's address (`Procfile.dev`). So it follows
Core there as on a stage, and calls it without a token. A browser is the local admin in both, and a User
once it has chosen its handle at Core.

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
- **In the browser suite** each worker's backend follows the worker's Core ([`ui.md`](ui.md#testing-it)).
