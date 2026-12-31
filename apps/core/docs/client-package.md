# Core's client package

`pilot-core-client`, imported as `pilot_core_client`, is Core's API as Python: what the backend of
another app calls Core with, what it checks a sign-in by, and what it sends the pages by (D428). It is a
library of Core's, in `apps/core/libs/client/`, a uv project of its own. The routes it calls are in
[`sign-in.md`](sign-in.md), [`people.md`](people.md), [`events.md`](events.md),
[`channels.md`](channels.md) and [`what-stands.md`](what-stands.md).

It holds the external API only, never the one of Core's own screen, and nothing that answers in
Core's place: a test that needs Core runs [the real one](sign-in.md#the-test-mode). It takes httpx,
pydantic, PyJWT and websockets along and no web framework, and logs no token.

| Module | What is in it |
|---|---|
| `core` | `Core(url)`, the calls: `sign_in_check()`, `app_token(client_id, client_secret)`, and [those an app makes as itself](#the-calls-an-app-makes-as-itself) |
| `kept` | what an app keeps of the answers: `KeptCheck` and `KeptToken` |
| `tokens` | `TokenCheck`, the check of a token, `Caller`, whom a good one is of, and what a refusal raises |
| `channel_sender` | `ChannelSender`, by which an app [sends its events](#sending-events-to-the-pages) |
| `list_sender` | `badges_sender` and `conditions_sender`, by which it [sends its lists](#sending-what-stands) |
| `errors` | `RefusedError`, a name, a secret or a token that is no good, an app that isn't let in or a list that can't be taken, and `UnavailableError`, no answer that is of use |
| `sign_in`, `app_token` | the shapes of the two answers, and of the form that asks for a token |
| `people` | `UserSchema`, a User as every app knows one, and `UsersSchema`, the answer with them |
| `events` | `PERSON_CHANGED`, the kind of Core's events, and `EventsQuerySchema`, how they are asked for |
| `apps` | what an app tells of itself, and what it last told |
| `channels` | an event as it goes over the web socket, what Core says of one that it dropped, and `MAX_MESSAGE_BYTES` |
| `lists` | the lists of badges and of conditions, with all that is in them |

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
to 15 seconds, so an app with an event loop calls it on a thread, as [the fleet's MCP
server](../../mcp/docs/server.md#a-call) does.

## The calls an app makes as itself

Each takes the app's own token, `None` where nobody signs in, as in the dev stack:

| Call | What it gives |
|---|---|
| `users(token)` | every User, and the number of the event up to which they are current |
| `user(subject, token)` | the one who signs in with a subject, and `None` where Core has nobody who does |
| `events_url` | where Core's events are, for a [`Follower`](../../../docs/events.md#following-an-app) |
| `tell(app, without_trouble_seconds, token)` | tells [how the app is](events.md#how-the-apps-are) |
| `apps(token)` | how every app is |
| `channels_url(app)` | where the app's web socket for its events is |
| `send_badges(app, badges, token)`, `send_conditions(app, conditions, token)` | sends [a whole list](what-stands.md#a-list) of what stands |

The last two rows are for the senders below, which know when it is time.

A `401` and a `403` raise `RefusedError`, and so does the `400` of a list, with what is wrong with it.
Everything else that is no good answer raises `UnavailableError`. So `None` says of itself alone that there
is nobody. An error in reading a User names the field and none of its values, since some are a person's own.

## Sending events to the pages

An app that has something for a page at once makes one `ChannelSender` for its process:

```python
channels = ChannelSender(core, "example", token=kept.token)
channels.start()    # once the app serves: holds the web socket on a thread of its own
channels.send("example/thing-7/log", "log_grew", {"up_to": 41})
channels.stop()     # last of all: sends what still waits, for up to five seconds
```

`token` gives the app's own token, for which it is asked at each opening, and is left out where nobody signs
in. `report_problem` and `end_problem` take the two calls of the same names of the app's [health
service](../../../docs/health.md). What a channel is, and what Core does with an event, is in
[`channels.md`](channels.md).

- **An app calls `send()` behind the commit of the change that the event tells of.** It never waits for Core.
  An event that comes while no web socket is open or opening is dropped, and since Core has every page read
  its data again at each opening, the change is there then. That holds only for one that was saved before.
- **It opens the web socket again by itself:** two seconds after a try that opened none, however often it
  fails, and after one that ended in a second at first, twice as long each time up to 30, since [each opening
  costs every page a read](channels.md#when-a-web-socket-opens). The pause is a second again once a web
  socket has been open for a minute.
- **A web socket that is dead or too slow is given up:** one on which Core answers no ping for 20 seconds or
  takes no message for as long, and one for which more than 8 MiB of events wait.
- **It drops an event that makes a message of over 1 MiB**, says so in the log, and answers the `send()` with
  `False`, open or not, so that the app can send a smaller one in its place. Every other answer is `True`, also
  for an event that is dropped since no web socket is open. An event that Core drops is in the log too, with
  Core's words.
- **`data` is any JSON.** What isn't raises in the app, as an object of a class does.
- **That none is open is a problem of the app's**, `core_channels`, for an app that gave the two calls: from
  `start()` until the first is open, and from each loss until the next is. `is_open` says whether one is. The
  log says once that it is lost or can't be opened, and once that it is open.

## Sending what stands

An app makes one sender for each of its [sources](what-stands.md#a-list):

```python
replies = badges_sender(core, "example", "example/replies", unread, token=kept.token)
replies.start()             # sends the whole list, and goes on on a thread of its own
replies.changed(user_id)    # behind the commit of a change of one person's, changed() for everybody's
replies.stop()
```

**The app gives the function that reads the list as it is now**, and the sender calls it whenever one is due.
`unread(user_id)` gives each `BadgeSchema` that the source has, or for one person all that it has for them.
`conditions_sender` takes a function without an argument, which gives each `ConditionSchema`. Both run on the
sender's thread, so one that reads the app's database has a session of its own.

- **A list goes at the start, after every change and three minutes after the last whole one.** For a change of
  one person's it is that person's alone.
- **It makes one call at a time**, and reads each list once the call before is over. So no older list takes the
  place of a newer one.
- **Neither `start()` nor `changed()` waits for Core.** While Core is away, or where the function raises,
  nothing is sent and Core goes on with what it had. The whole list is read and sent again every five
  seconds until it goes through.
- **A list that Core refuses isn't sent again** before the next change or the next of the three minutes, and
  Core's words are in the log.

## Taking it, and changing it

**An app takes it** by its name and its path in the app's own `pyproject.toml`, with `core` on the
app's line in `apps/dependencies.toml`, and its image is built from the repository's root
([`change-discipline.md`](../../../docs/change-discipline.md#what-an-app-takes-from-outside-its-folder),
[`deployment.md`](../../../docs/deployment.md#the-build)). A dependency that the package gains is
locked in its own `uv.lock` and in that of each project that takes it, Core's backend, today's and the
fleet's MCP server.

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
answer the test gives, and what the two senders do by themselves, without a Core. The calls are tested
where Core is, in Core's backend's `tests/test_client_package.py`, on Core's own routes over HTTP, and the
senders in its `tests/test_tiny_app_channels.py` and `test_tiny_app_lists.py`, by [a tiny
app](channels.md#testing-it) that uses them as another app would.
