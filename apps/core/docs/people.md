# The people

Core has the Users of Pilot: the people who sign in, Pilot itself, and the service users that programs
outside Pilot call as (D416). It makes every one of them and makes every change, Pilot's own among
them, and no other app has a User of its own (D498). An app that needs them keeps a copy under the same
ids, which follows [Core's events](events.md). Today's app does ([its page](../../projects/docs/core.md)).

A path here that begins with `backend/` counts from `apps/core/`.

## The table

`users` (`backend/app/models/user.py`) has a row for each User:

| Column | What it is |
|---|---|
| `id` | the same in every app's copy |
| `kind_code` | `person`; `agent`, which is Pilot; or `service`, a service user |
| `subject` | whom a token names, its `sub`: the person at Keycloak, or the service account of a service user's client. Pilot has none |
| `handle` | the short name: lower-case letters, digits and hyphens. `agent` is Pilot's and nobody else's |
| `name` | the full name |
| `email` | a person's, where their token has one |
| `avatar_slot` | a person's place in the colours, from 1 |
| `alarms` | whether alarms are pushed to them, on for a new User |
| `created_at` | when the User was made: for a person, when they chose their handle |
| `last_seen_at` | when a person's page last asked who they are. Never set for Pilot and a service user |

No two Users have the same handle, subject or place in the colours, and the database holds which of
these each kind has. The id, the kind, the subject, the handle, the place and the date never change. The
other apps know all of a User but `last_seen_at`.

**Pilot's own row is made with the table**, by the revision `0002`, under one id that is the same in
every new database. Where the Users were [moved in from today's app](../../../docs/data-moves.md),
Pilot has the id that it had there. No code goes by the id.

**Every other User is made, and each is changed, by `PeopleService`**
(`backend/app/services/people_service.py`): `make()` and `change()` save the event that tells the other
apps in the same transaction. A row that is written in another way is one that no copy hears of. The
people of the [dev seed](#the-dev-seed-and-the-testing-routes) are written so, since an app that follows
Core begins with everybody there is.

## A person's calls

[The shell](shell.md#the-bar) calls these for the person who is signed in (`backend/app/api/people_self.py`), and
tells the apps in its frames [who that is](frame-library.md#what-the-app-has):

- **`GET /api/core/ui/people/self`** answers `{handle, handle_prefill, name, initials, avatar_slot,
  alarms}`, and records the sign-in: the email becomes the token's, or none, `last_seen_at` this moment,
  and the name the token's, which one without a name leaves as it was. The other apps are told where the
  name or the email is another one then. An opened page that changes neither tells nobody.

  Before somebody has a handle nothing is written. `handle`, `avatar_slot` and `alarms` are null then,
  `name` and `initials` too where the token has no name, and `handle_prefill` is what the handle step
  offers: the name's first word in lower case, without accents and without whatever fits no handle
  ("Émile" gives `emile`), or empty.
- **`POST /api/core/ui/people/self/handle`** `{handle}` makes the person's User and answers `201` with the
  same body. The User gets the token's name, or the handle where the token has none (D014), and the
  lowest free place in the colours. Whoever chooses at the same moment waits for the one before, so that
  no two get one handle or one place.

  A handle that isn't lower-case letters, digits and hyphens is a `400`. One that is Pilot's or another
  User's is a `409`, and so is a second choice, since a handle never changes, and a service that calls,
  which is no person. The reason is the answer's `error`, worded to be shown.
- **`PUT /api/core/ui/people/self/alarms`** `{alarms}` turns the alarms and answers `200` with the same
  body. It is a `409` for whoever has no handle yet and for a service user. What an alarm is, and when one
  goes out, is [today's app's](../../projects/docs/notifications.md#the-alarms).

**Initials** are the first two capitals of the name. A name with fewer gives the first letters of its
first two words, in capitals ("jan-piet" gives `JP`), else its first character.

## A service user

A program outside Pilot calls as a service user: a User of the kind `service`, whose subject is the
service account of the Keycloak client that the program signs in with. An app of Pilot's that calls
another one [as itself](sign-in.md#an-apps-own-token) is no User, and gets none by calling.

**The command `create-service-user --handle <handle> --name <name> --subject <subject>`** makes one
(`backend/app/service_user_cli.py`), run [in Core's pod](../../../docs/deployment.md#sign-in) on a stage.
It refuses a handle that a person couldn't have either, a blank name or subject, a handle or a subject
that a User has, and then writes nothing and exits with 1. No sign-in makes a service user or changes
one, and `people/self` answers it with its handle and its name, and writes nothing.

## For the other apps

**`GET /api/core/people`** gives every User, the oldest first, and with `subject` in the query the one who
signs in with it, or nobody (`backend/app/api/people.py`). The answer is `{up_to, users}`: `up_to` is the
number of the event up to which it is current, from which on an app follows [Core's
events](events.md#the-events). A User has one shape here and in an event, `UserSchema` of the [client
package](client-package.md).

An app asks for all of them to begin its copy, and for one where somebody calls it whom the copy doesn't
have yet.

## The dev seed and the testing routes

**`cli load-test-data --yes-i-am-sure`** makes the database anew with two invented people, `ada` and `ben`
(`backend/app/services/test_data_service.py`). Each value of theirs is fixed, the ids and the dates among
them, since the seed of every app with a copy has the same ones, so that the databases fit. They are
made anew [together, while the stack is down](../../../docs/slice-test-plan.md#the-dev-stack).

**Two testing routes make somebody whom nobody signs in as** (`backend/app/api/testing_people.py`). They
answer on every `STAGE` but `prd`, whatever `FLASK_ENV` says (D027), since the checks on `pilot-dev` use
them too, and ask for the access cookie of a person with `editor`:

- `POST /api/core/testing/people` `{handle, name?}` makes a person as the handle step does, and answers
  `201` `{handle, name, avatar_slot}`;
- `POST /api/core/testing/service-users` `{handle, name, subject}` makes a service user as the command
  does, and answers `201` with the same body.

Each refuses what the handle step or the command refuses. On `prd`, which an unset `STAGE` is too outside
testing and development, both are a `400` with the code `ROUTE_NOT_AVAILABLE`, whoever asks.

## Testing it

In `backend/tests/`, `models/test_user.py` pins what the database holds of a User,
`services/test_people_service.py` the call for the other apps and that each change is told once,
`services/test_people_service_callers.py` the sign-in, the handle, the alarms and the service user,
`test_service_user_cli.py` the command, and `api/test_people.py`, `test_people_self.py` and
`test_testing_people.py` the routes. `support/people.py` makes a person or a service user for a test.
