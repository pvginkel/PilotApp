# Sign-in and access

Pilot's people sign in at Core, through Keycloak ([Core's page](../../core/docs/sign-in.md)).
Today's app renews no sign-in and knows nothing of Keycloak: its backend checks each call by what
Core gives it, and its page has the person of [the shell](#the-page-and-its-sign-in) around it. Only an account that holds one role gets in: `editor`, a
client role of its stage's Keycloak client in the realm `homelab` at `https://auth.ginbov.nl`:
production's client is `pilot-app`, and the dev stage has one of its own
([`deployment.md`](../../../docs/deployment.md#sign-in)). PilotDeploy's Terraform declares each
stage's client and grants its `editor` to the users the stage's configuration names. The role is the
whole of access control: every holder sees and works every project and opens every environment's
editor ([below](#what-the-editors-proxy-checks)), and an account without it cannot use Pilot.

Keycloak keeps no handle, the short name that stands for a person in Pilot's files, so a person
chooses theirs at their first sign-in, before the app opens, and is a User of Pilot's from then
([below](#the-person-on-the-record)).

## What the backend checks

`AuthService` (`backend/app/services/auth_service.py`) checks a token by [Core's client
package](../../core/docs/client-package.md), with no call to anyone: it reads what a sign-in is checked
with from Core at the server's start, every five minutes after that, and for a key it doesn't know.
`CORE_URL` says where Core answers, and `SIGN_IN_ENABLED` whether people sign in there. Without either
the sign-in is off, and a server in production doesn't start ([the
settings](core.md#as-whom-it-calls)).

- **Every endpoint on the API blueprint needs `editor`**, reads included: the template's and every
  one `register_blueprints()` in `backend/app/startup.py` adds. The token is the access cookie's or,
  with no cookie, that of `Authorization: Bearer`. A request with no valid token answers `401`, one
  that has run out among them; a valid token without the role, `403`.
- **Whether a token lets somebody in is Core's to say**: the role, and where in a token it counts, the
  realm's roles and those of the stage's client, come with what Core gives. So a realm role named
  `editor` passes too.
- **Until Core has answered once, every such call is a `503`** with the code `SIGN_IN_UNAVAILABLE`,
  with a token or without one, and never a `401`, which would send the page to sign in. After that
  the backend goes on with what it read last, however long Core is away. Its readiness check `core`
  isn't critical: with Core away it reads `error` and the status `degraded`, and the pod stays in
  its Service. A caller whom this app doesn't know yet is the one it still [asks Core
  about](core.md#a-caller-whom-the-copy-doesnt-have).
- **No answer sets or clears a cookie of the sign-in.** Only Core renews one.
- **[The stream for other programs](#the-stream-for-other-programs) has the same gate**, and checks its caller itself.
- **The external API is a service's alone, and sits outside the API blueprint**, behind [a gate of its
  own](external-api.md#who-gets-in): it goes by what Core gives as this one does, but reads the
  `Authorization` header and never the cookie, and refuses a person's token with a `403`.
- **Four more surfaces are not a person's, and sit outside the API blueprint** too, where neither gate
  sees them, and work without Core: the store's sync routes, behind the store's bearer
  ([`sync.md`](sync.md)); the collector's routes, behind the collector's bearer
  ([`collection.md`](collection.md)); the tools' routes, the worker's `/tools/pilot-work/` and the
  brain's `/tools/pilot-store/`, behind the bearer Pilot minted for the session that calls
  ([`mcp.md`](mcp.md)), which no site reaches; and the tracker-events endpoint,
  `/api/projects/tracker-events/<tracker>`, behind the tracker's own token, YouTrack's
  `X-YouTrack-Token` ([`waits.md`](waits.md)).

## The page and its sign-in

**[The shell](../../core/docs/sign-in.md#the-shell-and-its-sign-in) signs a person in and keeps them signed in**, and
today's page, in its frame, does neither and asks Core for nothing. It is told who the person is, at each change of them
too (`useToldPerson()`, `frontend/src/hooks/use-person.ts`), and the shell opens it for nobody without a handle.

**Each of its calls goes by `appFetch`** (`frontend/src/lib/api/fetch-extensions.ts`), which is the [`send()` of the
shell's library](../../core/docs/frame-library.md#a-call-to-the-apps-own-backend): one that is answered `401`, as after a
laptop's sleep, waits until the shell has renewed the sign-in and is sent once more, its body with it, and one that gets
the `503` of a check that the backend can't make yet is asked again. What was opened or pressed waits meanwhile. Once it
has waited for more than eight seconds the whole page lies under [the
tint](../../core/docs/shell.md#a-connection-that-is-down-or-slow), and it goes on by itself.

**An attachment as a picture, or in a tab of its own**, is asked for by the browser and by no code
of the page's. [The shell's service worker](../../core/docs/shell.md#the-installed-app-and-the-service-worker) does the
same for it. A browser without Pilot's service worker shows the `401`.

## The stream for other programs

**`GET /api/projects/sse/stream?request_id=<id>`** is the stream of a client outside the browser
(`backend/app/api/sse.py`). It has two events and no more, [`project_changed`](timeline.md#live) and
[`work_moved`](work.md#live), of every project: each goes to every connection of every person and every service user.
The app's own page hears everything on [Core's channels](core.md#its-events-on-cores-channels), and has no stream here.

**It is the one route of the API that the gate lets through to check its caller itself** (`@public`,
`backend/app/utils/auth.py`), since it refuses in the stream: an `EventSource` does not reconnect a non-`200`. A client
opens it with the bearer that it calls the API with (`@reads_bearer`). A refusal is a `200` with one `rejected`
event, `{"status", "message"}`, and the end, never registered: `400` for a `request_id` that is missing or has a colon,
`401` with no valid token, one that has run out among them, and `403` to a token without `editor`. The check runs only
when a stream opens, so one that is open stays open after its token expires. Before Core has answered, a connect fails
with the `503`, and the client tries again.

**An accepted stream opens with the named event `ready`**, its data the heartbeat's cadence, `{"heartbeat":
<seconds>}`, and only then counts as connected. An event is an unnamed message, `{"type": …, "payload": …}`, and the
named event `heartbeat` comes after each `SSE_HEARTBEAT_INTERVAL` seconds that the stream was idle, 5 by default, so
that a client that heard nothing for longer knows that it is gone. A new stream with the `request_id` of an open one
takes its place.

## What the editors' proxy checks

Everything under `/code/`, each environment's VS Code, is outside the backend and its gate. The
editors' proxy lets in who the backend would, by the same access cookie, the same rules and the same
role, at every request and every WebSocket's opening, by Keycloak's keys, which it reads itself
([`codeproxy.md`](codeproxy.md#who-gets-in)). It reads that cookie alone and no bearer, which is how
the service user calls, and it renews nothing: only the page does, by asking Core. It
answers `401` to whoever it refuses, a signed-in account without `editor` included.

## The person on the record

**The person is Core's**: who they are, their handle, their place in the colours and their alarms switch,
and what each of the calls for them does ([Core's page](../../core/docs/people.md#a-persons-calls)). [The handle
step](../../core/docs/shell.md#the-bar) and [the profile page](../../core/docs/shell.md#the-profile-page) are the
shell's, on the shell's address. This
app's record names people by [its copy of Core's Users](core.md#the-copy-of-cores-users), and has one
thing of a person that is its own, the switch *Join projects started on my behalf*
([`projects.md`](projects.md)).

**A write in a person's name** needs a User who is a person: an endpoint that writes one refuses a
caller without a handle with `409`, "Cannot … because you have not chosen your handle yet", and the
service user with `409`, "Cannot … because you call as the service user '<handle>', which is no
person" (below).

**The first call of somebody who has just chosen their handle** has the person there already
([`core.md`](core.md#a-caller-whom-the-copy-doesnt-have)).

## The service user

A session outside Pilot calls it through `pilot-projects` ([`mcp.md`](mcp.md)) as the stage's
service user: a [User of kind `service`](../../core/docs/people.md#a-service-user), whose subject is the
service account of the stage's service-user Keycloak client, which holds the stage client's `editor`
([`deployment.md`](../../../docs/deployment.md#sign-in)). Pilot's MCP process calls under that
client's own token, which [Core gives it](../../core/docs/sign-in.md#an-apps-own-token), and so does [the
fleet's MCP server](../../mcp/docs/server.md#a-call), which is the same service user to this app. The
API's gate takes the token unchanged, as it takes a person's: the stage's client in its audience and
`editor` among its client roles. The token maps to the row by its subject alone.

- **It is made at Core**, by the command `create-service-user` there, and never at a sign-in step. This
  app has it from its first call on, or by Core's event before that. Its subject is the token's `sub`,
  which the backend logs at every authenticated request ("Request authenticated: subject=…"), so the
  client's first call, before the User exists, shows it.
- **Its reads** answer as a person's.
- **[The stream for other programs](#the-stream-for-other-programs)**, opened under its bearer, has every project's
  `project_changed` and `work_moved`, so that a client outside the browser follows every project as a page does.
- **Its two writes** are New project's create, which makes a call's draft ([`projects.md`](projects.md)),
  and a conversation with Pilot, whose routes are a service user's alone and refuse a person, `409`
  "Cannot … because you do not call as a service user" ([`conversations.md`](conversations.md)). The
  external API has the same two, for any service that a User stands for
  ([its page](external-api.md#who-gets-in)).
  Every write in a person's name refuses it (above), and so a service user is never a member;
  Undo, Resume and Retry name no person and take it as they take anyone. Pilot makes every adopted
  project in its name, its creator and the one transition's, the first service user made where the
  stage has several, and a group's first publication on a stage with none is refused
  ([`collection.md`](collection.md#the-adopted-project)). Its handle names no one in
  a file: `for` and `by` with it are parse faults ([`block-dsl.md`](block-dsl.md)). As an author it
  is drawn from its initials, with no colour of the palette.

## Without sign-in

With `SIGN_IN_ENABLED` false, as in the dev stack, or with no `CORE_URL`, every request is the local
user's, with the subject `local-user`, and so is the stream. Core's backend in the dev stack has
its sign-in off too and gives the page the same person, `Local Admin` ([Core's
page](../../core/docs/sign-in.md#the-settings)). The editors' proxy checks nobody where it is told the
same, as the dev stack and the browser suite tell it; its own default is on
([`codeproxy.md`](codeproxy.md#settings)). The local user meets the handle step as anyone does; neither
dev seed holds it, so recreating the two databases takes its handle with it.

## Testing it

**A test that needs somebody signed in signs them in at a real Core**, in its test mode, in which
the Keycloak is a fake that Core serves itself ([Core's
page](../../core/docs/sign-in.md#the-test-mode)). The backend checks those tokens as it does on a
stage, and has no way of its own to let a test in.

- **The backend's suite** ([`suites.md`](../../../docs/suites.md#the-core-beside-a-suite)): most of
  its apps have the sign-in off. `sign_in(client, …)` (`backend/tests/support/sign_in.py`) turns it
  on at the app of that client for the rest of the test, and gives the client somebody's access
  cookie; whoever calls without one is a `401` from then on. The fixtures `oidc_app` and
  `oidc_client` have it on from the start, `coreless_app` has a Core that isn't there, and `core`
  gives a token of a person or a service. A test that is about something else puts a person's row into
  the copy by itself, by the fixture `person` or `put_person()` (`tests/support/people.py`), whose
  subject is `subject-<handle>`; how one follows a real Core is in [`core.md`](core.md#testing-it).
- **The browser suite**: `auth.createSession()` signs somebody in at the worker's Core
  (`POST /api/core/testing/auth/session`), with no roles unless told, so a test that signs in passes
  `roles: ['editor']`. `auth.keycloakAway()`, `keycloakBack()` and `endSignIns()` have that Keycloak not
  answer, answer again and refuse to renew, and `people.signInRanOut()` is somebody whose access token
  has run out. `tests/shell/sign-in.spec.ts` has a call of the app's that comes too late, also while Keycloak doesn't
  answer, and an attachment whose sign-in ran out. When the shell renews, the gate and the way to the form are in [its own
  suite](../../core/docs/sign-in.md#testing-it).

A spec that swaps a signed-in page's session for one without the role, to see a
read refused, does it through `people.withoutRole()`, which waits for the page's fetches under the
old session to land, swaps the session, then waits for every fetch sent during the swap
(`PageFetches`, `frontend/tests/support/network.ts`), a fetch whose end goes unreported counted as
landed 10 s past its response; a page that marks a chat seen is first left to make its mark
(`chat.acted('read')`), whose answer reads the page's queries again. The stream for other programs is pinned by the
backend's `tests/test_sse_stream.py`.

A sign-in makes no person: a spec gets one with a handle the way production does, through
`POST /api/core/ui/people/self/handle` at the worker's Core (the suite's `people.signIn()`,
[`ui.md`](ui.md#testing-it)), and another person through [Core's testing
route](../../core/docs/people.md#the-dev-seed-and-the-testing-routes) (`people.other()`), who is waited
for until this app's backend has them.
