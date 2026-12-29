# Core's client package

`pilot-core-client`, imported as `pilot_core_client`, is Core's API as Python: what the backend of
another app calls Core with, and what it checks a sign-in by (D428). It is a library of Core's, in
`apps/core/libs/client/`, a uv project of its own. The routes it calls are in
[`sign-in.md`](sign-in.md), [`people.md`](people.md) and [`events.md`](events.md).

It holds the external API only, never the one of Core's own screen, and nothing that answers in
Core's place: a test that needs Core runs [the real one](sign-in.md#the-test-mode). It takes httpx,
pydantic and PyJWT along and no web framework, and logs no token.

| Module | What is in it |
|---|---|
| `core` | `Core(url)`, the calls: `sign_in_check()`, `app_token(client_id, client_secret)`, and [those an app makes as itself](#the-calls-an-app-makes-as-itself) |
| `kept` | what an app keeps of the answers: `KeptCheck` and `KeptToken` |
| `tokens` | `TokenCheck`, the check of a token, `Caller`, whom a good one is of, and what a refusal raises |
| `errors` | `RefusedError`, a name, a secret or a token that is no good, or an app that isn't let in, and `UnavailableError`, no answer that is of use |
| `sign_in`, `app_token` | the shapes of the two answers, and of the form that asks for a token |
| `people` | `UserSchema`, a User as every app knows one, and `UsersSchema`, the answer with them |
| `events` | `PERSON_CHANGED`, the kind of Core's events, and `EventsQuerySchema`, how they are asked for |
| `apps` | what an app tells of itself, and what it last told |

## Checking a sign-in

An app keeps one check for as long as its process lives:

```python
core = Core("http://pilot-core")
check = KeptCheck(core.sign_in_check)
check.start()                 # once the app serves: reads on a thread of its own
caller = check.check(token)   # asks nobody, but for a key it doesn't know
```

- **It starts without Core and goes on without it.** It reads what a sign-in is checked with every five
  minutes, two seconds after a read that failed, and keeps what it read last for as long as that goes
  on. A token of a key it doesn't know has it read again first, at most once in ten seconds, so that
  made-up tokens cost Core no more than that. The log says once that it cannot read, and once that it
  can again.
- **A good token** has the issuer, the audience and one of the algorithms that Core names, a
  signature of a key that Core gives, a subject, and an end that is not more than 30 seconds past.
  One with no end is refused.
- **`Caller`** says whose it is: `subject`, `name`, `email` and `roles`; `let_in`, whether the role
  that lets somebody in is among the roles; and `app`, the client of a service that calls, `None`
  for a person. One without the role is a good token all the same: the `403` is the app's to give.
- **What it raises:** `TokenExpiredError`; `TokenInvalidError`, of which `UnknownKeyError` is one; and
  `CannotCheckYetError` before the first read. The last is a `503` and never a `401`, which would send a
  page to the sign-in for no reason.

Core checks by the same `KeptCheck`, on what it reads from Keycloak, so that Core and every app go
by one set of rules.

## An app's own token

```python
kept = KeptToken(lambda: core.app_token(client_id, client_secret))
token = kept.token()          # for the Authorization header of a call to another app
```

One token is kept until 30 seconds before its end, counted from when it was asked for, and the next
call after that asks for another: nothing asks by itself. Calls at the same moment wait for one
asking, and share its token or its failure. A failure is not kept. It blocks while Core answers, up
to 15 seconds, so an app with an event loop calls it on a thread, as Pilot's MCP server does.

## The calls an app makes as itself

Each takes the app's own token, `None` where nobody signs in, as in the dev stack:

| Call | What it gives |
|---|---|
| `users(token)` | every User, and the number of the event up to which they are current |
| `user(subject, token)` | the one who signs in with a subject, and `None` where Core has nobody who does |
| `events_url` | where Core's events are, for a [`Follower`](../../../docs/events.md#following-an-app) |
| `tell(app, without_trouble_seconds, token)` | tells [how the app is](events.md#how-the-apps-are) |
| `apps(token)` | how every app is |

A `401` and a `403` raise `RefusedError`, and everything else that is no good answer
`UnavailableError`. So `None` says of itself alone that there is nobody. An error in reading a User names
the field and none of its values, since some are a person's own.

## Taking it, and changing it

**An app takes it** by its name and its path in the app's own `pyproject.toml`, with `core` on the
app's line in `apps/dependencies.toml`, and its image is built from the repository's root
([`change-discipline.md`](../../../docs/change-discipline.md#what-an-app-takes-from-outside-its-folder),
[`deployment.md`](../../../docs/deployment.md#the-build)). A dependency that the package gains is
locked in its own `uv.lock` and in that of each project that takes it, Core's backend and today's.

**Core's routes use its shapes**, so a change of one changes both ends. But each app rolls out by
itself, and an answer may be a newer Core's: a field or a value that the package doesn't know leaves
the rest as good as it was. So a User's `kind` is any word here, and the app that reads it says which it
knows.

**A change of it** runs its own tests at a phase's gate, by the component `core-libs:client`
([`suites.md`](../../../docs/suites.md#the-gate)), and in the build those and every suite and image of
the apps that use it ([`deployment.md`](../../../docs/deployment.md#the-parts-a-build-runs)).

## Testing it

`kc project test --project core-libs:client` runs `tests/`, in seconds and with no service: the
check of a token on keys of a realm of the test's own (`tests/realm.py`), and what is kept, on an
answer the test gives. The calls are tested where Core is, in Core's backend's
`tests/test_client_package.py`, on Core's own routes over HTTP.
