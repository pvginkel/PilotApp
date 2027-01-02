# Sign-in in Core

Core signs Pilot's people in. It leads them to Keycloak and takes them back, renews a sign-in and ends
it, tells every other app what a sign-in is checked with, and gives an app a token of its own. No other
app deals with Keycloak, but for two that still do: the editors' proxy, which reads Keycloak's keys by
itself ([`codeproxy.md`](../../projects/docs/codeproxy.md#who-gets-in)), and the status-matrix glue, a
program outside Pilot's apps ([`deployment.md`](../../../docs/deployment.md#what-runs)) (D469).

Who gets in is in [today's app's page](../../projects/docs/sign-in.md), and who a person is in Pilot, with
the handle that they choose, in [`people.md`](people.md). Where the routes stand and who may call each is
in [`api.md`](api.md). A path here that begins with `backend/` counts from `apps/core/`.

## In, out and back

The browser goes by three addresses (`backend/app/api/auth.py`):

- **`GET /api/core/ui/auth/login?redirect=<path>`** leads to Keycloak's form, by the authorization code
  flow with PKCE. The path must be one on Pilot's own site, else it is a `400`. Where to go afterwards
  and the PKCE secret travel in the `state`, encrypted under Core's `SECRET_KEY` and good for ten
  minutes, so nothing is kept in Core or in a cookie meanwhile.
- **`GET /api/core/public/auth/callback`** is Keycloak's way back. Core gives the code for the tokens,
  checks the access token, leaves the sign-in's cookies and leads to the path. A code that Keycloak
  refuses is a `401`, and a missing code or a `state` that Core did not write a `400`.
- **`GET /api/core/ui/auth/logout?redirect=<path>`** clears the three cookies and leads to
  Keycloak's own sign-out, which leads back to the path, `/` where none is given. With the ID
  token's cookie Keycloak ends the sign-in at once; without it, it first asks the person. A person
  without the role can sign out too.

The way back is on the host that the browser used, by the forwarded host and scheme, so Keycloak's
client has to admit every host that Pilot answers at.

**A sign-in is three cookies**, each `HttpOnly`, `SameSite=Lax` and `Secure` where `BASEURL` is `https`,
for every path of the one host, so that every app on Pilot's address gets them:

| Cookie | What it holds | How long it lasts |
|---|---|---|
| `access_token` | the token that every app checks | as long as the token, five minutes in Pilot's realm |
| `refresh_token` | what a renewal is asked for with | as long as the token |
| `id_token` | what a sign-out tells Keycloak who leaves by | as long as the first access token: no renewal renews it |

**`GET /api/core/ui/auth/self`** says who is signed in: `subject`, `name`, `email`, `roles` and
`renew_in`. It is a `401` with nobody signed in and with a token that has run out, and a `403` for an
account without `editor`. It renews nothing.

## Renewing

**`POST /api/core/ui/auth/renew`** is the one call that renews a sign-in. It asks for the refresh cookie
alone, and its answer says what became of it:

| Answer | What it means | The cookies |
|---|---|---|
| `200` `{"renew_in": 240}` | renewed; the next one is due in so many seconds, a minute ahead of the end | `access_token` and `refresh_token` new |
| `401` | there is no sign-in to renew, or Keycloak says that it is over | the three cleared where Keycloak said so |
| `503` | nobody can say at this moment: ask again | as they were |

- **Only Keycloak's word ends a sign-in**, its `invalid_grant`. An error of Keycloak's own, no answer
  within ten seconds, a refusal of Core's own client and a new token that is no good say nothing of the
  person, and are the `503`. So nobody is signed out while Keycloak is away.
- **Whoever asks for the same sign-in at the same moment, or within ten seconds, gets the same answer**
  (`RenewalService`, `backend/app/services/renewal_service.py`): a browser's tabs share its cookies, and
  each finds by itself that the sign-in ran out. It is known by the whole text of the refresh token, the
  one that was given or the one that came of it, never by what a token says of itself. The memory is
  this process's alone, and where a token lives less than twenty seconds, it is half that life. A
  failure is not remembered.
- **When to ask is the page's to decide**, by `renew_in`, which `self` has too: [the
  shell's](#the-shell-and-its-sign-in), for itself and for every app in its frames.

## The shell and its sign-in

**[The shell](shell.md) signs a person in and keeps them signed in, and no app in its frames does either**
(D421). In this section a path that begins with `src/` counts from `apps/core/frontend/`.

- **Who gets in** (`src/components/auth/auth-gate.tsx`). Nobody signed in is led to the form, and back to the
  address that they asked for, with what is behind its `#`. An account without `editor` sees "No Access", with
  Log Out the only thing to do. Where the read of who is signed in fails for another reason, the page says so,
  with a Retry. An open page stays open where a later read alone fails.
- **The shell renews the sign-in for as long as it is open, whether or not anybody uses it**
  (`src/lib/sign-in.ts`, `src/lib/awake.ts`). It looks at the date every five seconds, and as the page wakes, by
  the browser's words that it is in sight, runs again, is shown anew, has the focus or the network. So a page
  that slept past the end renews at once. Each look goes as far ahead as the last one took, since a browser lets
  a page out of sight look once a minute or not at all.
- **A call that came too late**, answered `401`, waits for a renewal and is sent once more, its body with it.
  All that wait share the one, the apps' calls among them: an app in a frame [asks the
  shell](frame-library.md#a-call-to-the-apps-own-backend).
- **While nobody can say whether the sign-in is good**, the page asks again after 1, 2, 4 and then every 5
  seconds. What waits lies under [the tint](shell.md#a-connection-that-is-down-or-slow) once it has waited for
  long.
- **Only a refusal leads to the form**, Core's `401` to a renewal.
- **What no code of a page's asks for**, a picture of an app's or a tab of its own, as an attachment, has its
  sign-in renewed by [the service worker](shell.md#the-installed-app-and-the-service-worker).
- **Sign out** is in the avatar's menu, at the handle step too, and goes to Core's sign-out, once [this browser is
  off the notifications](../../projects/docs/notifications.md#a-browsers-subscription).

## What a sign-in is checked with

**`GET /api/core/public/sign-in`** gives all that an app needs to check a token by itself, as plain JSON
(`SignInCheckSchema` of the [client package](client-package.md)). Nothing in it is a secret:

| Field | What it says |
|---|---|
| `issuer`, `audience` | who issued a good token, and whom it is for |
| `client` | the sign-in's own client: a token given to it is a person's, and any other a service's |
| `role`, `role_claims` | the role that lets somebody in, `editor`, and the places in a token where a role counts: the realm's and those of the audience's client |
| `algorithms`, `keys` | the signatures that count, and the keys Keycloak publishes, so that the answer is a JSON Web Key Set too |

**Core reads it from Keycloak once a minute** (`backend/app/services/auth_service.py`), two seconds
after a read that failed, and checks by it itself. A token of a key that Core doesn't have makes it
read again at once, at most once in ten seconds. Every token that Core gives out is checked first,
so Core has a new key of Keycloak's before an app meets the first token that is signed with it.

## An app's own token

**`POST /api/core/token`** gives an app a token to call another app with, for its name and its secret at
Keycloak (`backend/app/api/app_token.py`). The form and the answers are those of Keycloak's own token
endpoint (RFC 6749, client credentials), so a program that knows that grant changes an address and no
code. Its callers are the MCP server in today's app
([`mcp.md`](../../projects/docs/mcp.md#the-projects-surface)) and [the fleet's MCP
server](../../mcp/docs/server.md#a-call), both by the client of the one service user, and today's
backend ([`core.md`](../../projects/docs/core.md#as-whom-it-calls)), by a client of its own.

| Answer | When |
|---|---|
| `200` with `access_token`, `expires_in` and `token_type` | the name and the secret are good |
| `401` `invalid_client` | they are not, by Keycloak's word, or the form lacks one, for which Keycloak is not asked |
| `400` with Keycloak's error | Keycloak refuses the call for another reason; another `grant_type` than `client_credentials` is `unsupported_grant_type`, and never goes to Keycloak |
| `503` | there is none to be had at this moment: ask again |

A `400` or a `401` stands until the caller is put right, and nothing but a refusal is one. Any other
status of Keycloak's, no answer, and a token that is no good for Pilot are the `503`. The form is not
validated by the routes' validator, which would log the secret of one that it refuses. Neither the
secret nor the token is ever logged; the client and its subject are, at every token given.

## While Keycloak is away

- **Whoever is signed in stays so.** Tokens are checked by what Core read last, and a renewal is the
  `503`, after which the page asks again.
- **Nobody can sign in, and no app gets a token.** The way back and the call for a token are a `503`.
  The way to the form leads there still, unless Keycloak has not answered since Core started: then it
  is a `503` too, and so are `public/sign-in` and every call whose token Core would have to check.
- **Core starts without Keycloak**, and its readiness check `keycloak` isn't critical: it reads `error`,
  the status `degraded`, and the pod stays in its Service, since it is the door to all of Pilot.

Each such `503` has the code `SIGN_IN_UNAVAILABLE`.

## The settings

| Setting | Default | |
|---|---|---|
| `OIDC_ENABLED` | off | the sign-in |
| `OIDC_ISSUER_URL` | none | the realm, from whose description Core takes every other address of Keycloak's |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | none | the sign-in's own client |
| `OIDC_AUDIENCE` | the client's id | whom a token must be for, and whose roles count beside the realm's |
| `BASEURL` | `http://localhost:3520` | Pilot's address; `https` has the cookies `Secure` |

`backend/.env.example` has the rest: the scopes and the cookies' names and attributes. **In production
Core refuses to serve** with the sign-in off, since every caller would be the local admin; without the
issuer, the client or its secret; and with cookies that are not `Secure`, as a `BASEURL` without `https`
makes them. It asks for [the other apps' clients](events.md#how-the-apps-are) too. Its commands, the
migrations' among them, need none of it. What each stage sets is in
[`deployment.md`](../../../docs/deployment.md#what-runs).

**With the sign-in off**, as in the dev stack, every caller is the local admin, `Local Admin` with the
subject `local-user`: `self` says so with `renew_in` null, and `renew` answers the same null. The way to
the form, the way back and the call for a token are a `400`, the sign-out leads straight to its path,
and `public/sign-in` is the `503`.

The metrics count each outcome, `success`, `refused` or `unavailable`:
`oidc_token_exchange_total`, `auth_token_refresh_total` and `auth_app_token_total`.

## The test mode

**With `FLASK_ENV=testing` Core serves a Keycloak of its own**, a fake, under
`/api/core/testing/keycloak` (`backend/app/services/fake_keycloak.py`), the one part of a sign-in
that is outside Pilot. A Core whose `OIDC_ISSUER_URL` is that address of its own signs people in
with no other process beside it. The tokens are real ones, signed with a key that the fake makes as
it starts, so Core and every app check them as they do on a stage, and no app has a way of its own
to let a test in.

So the suites of today's app run a real Core, each process or worker one of its own on a database of
its own (D426; [the backend's](../../../docs/suites.md#the-core-beside-a-suite), [the
browser's](../../projects/docs/ui.md#testing-it)). One is started with
`backend/scripts/testing-server.sh`, and is ready once `public/sign-in` answers `200`: it reads the
fake's keys over its own port, which it hears only once it is up.

A test has it do what no caller can, under `/api/core/testing`:

| Call | What it does |
|---|---|
| `POST auth/session` `{subject, name?, email?, roles?, expires_in?}` | signs somebody in with no form, by the cookies of a real sign-in, and answers the two tokens. `expires_in` is the first access token's life, below zero for one that ran out |
| `POST auth/clear` | ends the browser's sign-in |
| `POST auth/force-error?status=<n>` | has the next `self` answer that status, once |
| `POST keycloak/outage` `{silent?}`, `DELETE keycloak/outage` | has Keycloak answer every call with an error, or, silent, not at all, and has it back |
| `DELETE keycloak/sign-ins` | ends every sign-in, so that Keycloak refuses to renew any |
| `POST keycloak/key` | has Keycloak sign with a new key |
| `POST keycloak/services` `{client_id, client_secret, roles?, expires_in?}` | gives Keycloak a client that a service signs in as itself with |
| `POST sse/outage` `{silent?}`, `DELETE sse/outage` | takes the pages' streams away, and gives them back ([`channels.md`](channels.md#testing-it)) |

The fake's form has the fields Subject, Name, Email and Roles, and whoever fills it in is who they say.
How else it is simpler than Keycloak is at the head of its module.

## Testing it

`kc project test --project core:backend` runs the suite. A test takes the fixture `signing_core`, a Core with
the sign-in on that answers over a port of its own (`backend/tests/support/signing_core.py`), whose `browser()`
is somebody with no sign-in and `signed_in()` one who has. `tests/api/test_auth.py` pins the routes,
`test_app_token.py` the call for a token, `test_oidc_hooks.py` the check of a caller, `tests/services/` the
renewal, the read from Keycloak and what counts as a refusal, and `tests/test_config.py` what production asks
for. The whole way with a browser, against a sign-in that runs out under an open page, is in
`tests/shell/sign-in.spec.ts`, `auth-gate.spec.ts` and `late-calls.spec.ts` of [the shell's
suite](shell-tests.md#the-browser-suite), and in [today's app's](../../projects/docs/sign-in.md#testing-it).
