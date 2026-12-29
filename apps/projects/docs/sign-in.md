# Sign-in and access

Pilot signs its users in through Keycloak with the template's OIDC login, and admits only an account
that holds one role: `editor`, a client role of its stage's Keycloak client in the realm `homelab`
at `https://auth.ginbov.nl`: production's client is `pilot-app`, and the dev stage has one of its
own ([`deployment.md`](../../../docs/deployment.md#sign-in)). PilotDeploy's Terraform declares each stage's client
and grants its `editor` to the users the stage's configuration names. The role is the whole of
access control: every holder sees and works every project and opens every environment's editor
([below](#what-the-editors-proxy-checks)), and an account without it cannot use Pilot.

Keycloak keeps no handle, the short name that stands for a person in Pilot's files, so a person
chooses theirs at their first sign-in, before the app opens, and is on Pilot's record from then
(below).

## What the backend checks

`AuthService` is wired with `editor` as both its read and its write role, and no admin role
(`backend/app/services/container_process.py`). With sign-in on (`OIDC_ENABLED`, as in both deployed stages):

- **Every endpoint on the API blueprint needs `editor`**, reads included: the template's and every
  one `register_blueprints()` in `backend/app/startup.py` adds. A request with no valid token
  answers `401`; a valid token without the role, `403`.
- **The sign-in routes are public**: the screen's under `/api/projects/ui/auth/`, `self`, `login` and
  `logout`, and the way back from Keycloak, `/api/projects/public/auth/callback`.
  `/api/projects/ui/auth/self` answers `401` with no valid session and `403` to a signed-in account
  without `editor`; the UI shows its "No Access" screen on that `403`, with signing out the only
  action.
- **Roles come from the token's realm roles and its client roles** for the audience
  (`resource_access.<audience>`; with `OIDC_AUDIENCE` unset the audience is the client id). A realm
  role named `editor` passes too.
- **The event stream has the same gate**, at the browser's address, `/api/projects/ui/sse/stream`,
  and at another program's, `/api/projects/sse/stream`, one handler for both. The backend serves it,
  and the UI's nginx proxies it with the rest of `/api/`. It reads the token from the access-token
  cookie, the one an `EventSource` sends, or, with no cookie, from `Authorization: Bearer`, as the
  rest of the API does, so that a client outside the browser opens it with the token it calls the
  API with; and it refreshes an expired one from the refresh cookie. It is the one `@public` route
  that reads the header (`@reads_bearer`, `backend/app/utils/auth.py`): every other leaves it
  unread, so that a route checking a bearer of its own keeps it to itself. It refuses in the stream,
  since an `EventSource` does not reconnect a non-`200`: a `200` with one `rejected` event, status
  `401` with no valid token and `403` to a token without `editor`, the cookie's and the bearer's
  alike, and the stream ends, never registered. The check runs only when a stream opens, so a stream
  already open stays open after its token expires.
- **Four surfaces are not a person's, and sit outside the API blueprint**, where the OIDC gate
  never sees them: the store's sync routes, behind the store's bearer ([`sync.md`](sync.md)); the
  collector's routes, behind the collector's bearer ([`collection.md`](collection.md)); the
  tools' routes, the worker's `/tools/pilot-work/` and the brain's `/tools/pilot-store/`, behind the
  bearer Pilot minted for the session that calls ([`mcp.md`](mcp.md)), which no site reaches; and
  the tracker-events endpoint, `/api/projects/tracker-events/<tracker>`, behind the tracker's own token,
  YouTrack's `X-YouTrack-Token` ([`waits.md`](waits.md)).

On a `rejected` event the UI closes the stream and asks `/api/projects/ui/auth/self`, which refreshes an
expired token: on `200` it opens a new stream, on `401` it goes to the login page, and on anything
else it opens a new one after the backoff below, which checks the session again should it be
refused; nothing asks for a reload. The shared worker and the plain `EventSource` that a browser
without `SharedWorker` and the Vite dev server use both recover this way.

An accepted stream opens with the named event `ready`, its data the heartbeat's cadence,
`{"heartbeat": <seconds>}`, and only then is the page connected; it sends the named event
`heartbeat` after each `SSE_HEARTBEAT_INTERVAL` seconds it was idle, 5 by default
(`backend/app/api/sse.py`, `backend/app/config.py`). A stream that hears no frame for two cadences
has died without saying so, and is closed and opened again; a `ready` that names no cadence leaves
the stream untimed. A stream that fails is closed and opened again by the app's backoff, from 1 s
doubling to at most 5 s, for as long as it takes, and at once when the browser comes back online,
never by the browser's own reconnect, which a `502` or `503` ends for good. While it is down, the
page lies under the dropped connection's tint ([`ui.md`](ui.md)), so a connection that died silently
tints at most 13 s after its last frame.

## What the editors' proxy checks

Everything under `/code/`, each environment's VS Code, is outside the backend and its gate. The
editors' proxy lets in who the backend would, by the same access cookie, the same rules and the same
role, at every request and every WebSocket's opening
([`codeproxy.md`](codeproxy.md#who-gets-in)). It reads that cookie alone and no bearer, which is how
the service user calls, and it renews nothing: only a call of the API renews an expired sign-in. It
answers `401` to whoever it refuses, a signed-in account without `editor` included.

## The person on the record

A person is a `users` row of kind `person` ([`record.md`](record.md)), keyed by the token's
subject, made when they choose their handle. The endpoints are `backend/app/api/people.py`, on
`PeopleService` (`backend/app/services/people_service.py`).

- **`GET /api/projects/ui/people/self`** answers the signed-in person, `{handle, handle_prefill, name, initials,
  avatar_slot, alarms, join_calls}`, and is the sign-in on the record too, since the
  template's OIDC callback has no hook for the app: for a person with a row it refreshes the email
  (the token's, or none), the last seen time, and the name, which a token without one leaves as it
  was. Before the row, `handle`, `avatar_slot`, `alarms` and `join_calls` are null, and
  `handle_prefill` is what the handle step offers: the name's first word, case-folded, folded to
  ASCII and stripped of everything but lower-case letters, digits and hyphens ("Émile" gives
  `emile`), or empty. `name` and `initials` are null for a token with no name or a blank one. Once
  the handle is chosen, `handle_prefill` is null.
- **`POST /api/projects/ui/people/self/handle`** `{handle}` makes the row and answers `201` with the same body.
  A handle is lower-case letters, digits and hyphens (else `400`), not `agent`, which is Pilot's,
  not another person's, and chosen once: each of those is a `409`. The refusal's reason is the
  error envelope's `error`, worded to be shown. The row takes the token's name, or the handle when
  the token carries none (D014), and the lowest free avatar slot, counting from 1. Choosers take
  turns: the choice locks `users` before its checks, so a second chooser sees what the first
  committed.
- **Initials** are the first two capitals of the name; a name with fewer gives the first letters of
  its first two words, upper-cased ("jan-piet" gives `JP`), else its first character.
- **A write in a person's name** needs the row: an endpoint that writes one refuses a caller
  without a handle with `409`, "Cannot … because you have not chosen your handle yet", and the
  service user with `409`, "Cannot … because you call as the service user '<handle>', which is no
  person" (below).

**The handle step** (`frontend/src/components/people/handle-step.tsx`). Until the person has a
handle, no screen opens: the step stands under the top bar, on a phone under the home's head, the
top bar's block of colour ([`ui.md`](ui.md)), whose avatar's menu holds the name, the theme and
Sign out, so a person can leave before choosing (D013). It reads "Choose your handle", "The short
name that stands for you in Pilot's files." and "Lower-case letters, digits and hyphens. Once
chosen, it cannot be changed.", over a one-line field prefilled from `handle_prefill`, where Enter
chooses, and the Choose button. A refusal shows as a toast and keeps the typed text. Once the
handle is chosen, the address the person asked for opens.

**The profile page**, `/profile` (`frontend/src/routes/_shell/profile.tsx`), opened from Profile in
the same menu, shows the person's avatar, their name and their handle, which never changes, and
under it the page's only fields: under "Notifications" this browser's notifications switch and
their alarms switch, with their endpoints, on [`notifications.md`](notifications.md), and under
"Projects" their switch *Join projects started on my behalf*, with its endpoint, on
[`projects.md`](projects.md). The self read's `alarms` and `join_calls` say where the person's two
switches stand; what this browser's switch shows is the browser's own.

## The service user

A session outside Pilot calls it through `pilot-projects` ([`mcp.md`](mcp.md)) as the stage's
service user: a `users` row of kind `service` ([`record.md`](record.md)), whose subject is the
service account of the stage's service-user Keycloak client, which holds the stage client's
`editor` ([`deployment.md`](../../../docs/deployment.md#sign-in)). Pilot's MCP process calls under that client's
client-credentials token, and the API's gate takes it unchanged, as it takes a
person's: the stage's client in its audience and `editor` among its client roles. The token maps
to the row by its subject alone.

- **The row** is made by the command `create-service-user --handle <handle> --name <name> --subject
  <subject>` (`backend/app/service_user_cli.py`, on `PeopleService.make_service_user`), and on every
  stage but prd by `POST /api/projects/testing/service-users` too ([`projects.md`](projects.md)), never at a
  sign-in step. Each refuses a handle that is not lower-case letters, digits and hyphens, a blank
  name or subject, Pilot's handle, a taken handle and a subject a row holds, writing nothing; the
  command exits 1. The subject is the token's `sub`, which the backend logs at every authenticated
  request ("Request authenticated: subject=…"), so the client's first call, before the row exists,
  shows it.
- **Its reads** answer as a person's. The self read answers its handle and name, `avatar_slot`,
  `alarms` and `join_calls` null, and writes nothing: no sign-in refreshes the row. The handle step
  refuses it as a caller whose handle is chosen.
- **Its stream**, opened under its bearer (above), hears every project's `project_changed` and
  `work_moved` as a person's does ([`timeline.md`](timeline.md#live)), so that a client outside the
  browser follows every project as a browser does. The other events every person hears,
  `fleet_changed`, `conditions_changed`, `standalone_chat_changed`, `collection_changed` and
  `environment_start_ended`, go to persons alone (`tell_every_person`,
  `backend/app/services/every_person.py`).
- **Its two writes** are New project's create, which makes a call's draft ([`projects.md`](projects.md)),
  and a conversation with Pilot, whose routes are a service user's alone and refuse a person, `409`
  "Cannot … because you do not call as a service user" ([`conversations.md`](conversations.md)).
  Every write in a person's name refuses it (above), and so a service user is never a member;
  Undo, Resume and Retry name no person and take it as they take anyone. Pilot makes every adopted
  project in its name, its creator and the one transition's, the first service user made where the
  stage has several, and a group's first publication on a stage with none is refused
  ([`collection.md`](collection.md#the-adopted-project)). Its handle names no one in
  a file: `for` and `by` with it are parse faults ([`block-dsl.md`](block-dsl.md)). As an author it
  is drawn from its initials, with no colour of the palette.

## Without sign-in

With `OIDC_ENABLED` false, the default and the dev stack's setting, a request with no test session
is not gated, `/api/projects/ui/auth/self` answers a fixed local user, and the event stream is opened for that
user. The editors' proxy checks nobody where it is told the same, as the dev stack and the browser
suite tell it; its own default is on ([`codeproxy.md`](codeproxy.md#settings)). The local user,
`Local Admin` with the subject `local-user`, meets the handle step as anyone does; the dev seed does
not hold it, so recreating the database takes its handle with it.

In testing mode a test session (`POST /api/projects/testing/auth/session`) is checked like a token,
by the API and the event stream alike: it passes only if its roles include `editor`. The Playwright
suite's `auth.createSession()` gives a session no roles unless told, so a test that signs in passes
`roles: ['editor']`. A spec that swaps a signed-in page's session for one without the role, to see a
read refused, does it through `people.withoutRole()`, which waits for the page's fetches under the
old session to land, swaps the session, then waits for every fetch sent during the swap
(`PageFetches`, `frontend/tests/support/network.ts`), a fetch whose end goes unreported counted as
landed 10 s past its response; a page that marks a chat seen is first left to make its mark
(`chat.acted('read')`), whose answer reads the page's queries again. `POST
/api/projects/testing/sse/force-callback-error?status=401` (or `403`) makes the next stream's
connect callback refuse it, once, and `POST /api/projects/testing/sse/outage` answers every stream's
connect `503`, with `?silent=true` the open streams sending nothing either, until `DELETE
/api/projects/testing/sse/outage` (the `outage` fixture, [`ui.md`](ui.md)); the direct path's
`heartbeat` is the test event `heartbeat` of `streamId` `connection`.

A test session writes no person row: a spec gets a person with a handle the way production does,
through `POST /api/projects/ui/people/self/handle` (the suite's `people.signIn()`, [`ui.md`](ui.md)), and
another person through `POST /api/projects/testing/people` ([`projects.md`](projects.md)).
