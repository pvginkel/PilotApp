# The editors' proxy

KubeCoder runs VS Code's web server in each environment of its fleet. `pilot-codeproxy`, the
editors' proxy, publishes each of them at `/code/<environment id>` of Pilot's own origin, to
everyone signed in to Pilot and to no one else. It is a program of its own in Go, a container of
Pilot's pod (`codeproxy/`), and Pilot's backend carries nothing of an editor. This page is what the
proxy does with a request, who gets in, what stays out of the browser and out of the environment,
what answers when an editor cannot, its settings, its image and its tests.

Nothing in the app links to an editor: a person opens one at its address.

## A request's way

A request to the site comes to Core's page server, which passes it on to the UI's nginx as it is
([`deployment.md`](../../../docs/deployment.md#the-sites-door)). The UI's nginx hands everything under
`/code/` to the proxy over the pod's loopback, on port 3504, whatever the path's extension
(`frontend/nginx.conf`). An editor's answer gets none of the headers that either puts on pages of its
own, and is changed in one way, its compression, by the UI's nginx. A WebSocket may be quiet for an
hour before either ends it. `/code` with no slash is no editor's: the shell answers it, as any address that nobody has.
In the dev stack and the browser suite Vite's proxy stands in nginx's place
(`frontend/vite-proxy-extensions.ts`), and that of Core's page, which passes `/code/` on to it, in the place of
Core's page server. Pilot's service worker answers nothing under `/code/`, so a
page load there that the network fails shows the browser's own error
([`shell.md`](../../core/docs/shell.md#the-installed-app-and-the-service-worker)).

`Proxy.ServeHTTP` (`codeproxy/internal/proxy/proxy.go`) takes each request in this order:

1. **The sign-in**, before anything is looked up ([below](#who-gets-in)).
2. **The environment**, the path's first segment after `/code/`, decoded once. What is no id of
   KubeCoder's, a DNS label of `[a-z0-9-]`, is never asked of the controller, so no address picks
   another route of the controller's.
3. **The key of the extensions' secrets**, which the proxy answers itself
   ([below](#the-key-of-the-extensions-secrets)).
4. **The editor**, which gets everything else: its address and its token, then the request
   (`exchange.go`).

**What the editor gets** is the request as sent (`headers.go`), the path and the query byte for
byte, the browser's `Host` and the `X-Forwarded-…` headers with it, but that of the cookies only the
editor's own go on, and that the proxy adds the gate's token. **What the browser gets** is the
editor's answer as sent, its `Content-Security-Policy` and `X-Frame-Options` with it, but for its
cookies' paths. VS Code's own page while its server downloads is an answer like any other.

**The lookup** (`fleet.go`) reads the stage's own KubeCoder controller under Pilot's client
credential, by two routes: `GET /environments/<id>`, for where the editor is, its state, its address
and its base path, and `GET /environments/<id>/editor/token`, for the token KubeCoder's gate in
front of the editor admits. So an address reaches an environment of the stage's fleet and nothing
else. What was read is held in memory alone, the address for 30 seconds and the token until the gate
refuses it, and a page's many requests share one read. Where a try fails, what it put in doubt is
read again, and the request is sent once more where that changed anything:

- no editor answered, or the gate says that it cannot reach its editor: the address;
- the gate refused the token, `401` `editor-token-refused`, as after a Reset: the token and the
  address, since a pod's address can pass to another environment.

A request whose body is over 1 MiB is sent once: one refused for its token is `504`, and the next
request has the new token.

**A WebSocket** is held for as long as the browser and the editor keep it. It is checked as it opens
and never again, so one that is open outlives the sign-in. The proxy's stop cuts every WebSocket at
once and gives the other answers under way 5 seconds. A roll of Pilot's pod therefore costs an open
editor one reconnect, which VS Code makes by itself, with no reload, its unsaved edits and its
terminal kept.

## Who gets in

Everyone who holds `editor` reaches the editor of every environment of the stage's fleet, Pilot's
managed ones and the store among them: nothing ties a person to an environment. The proxy checks
Pilot's access cookie, `access_token`, on every request and every WebSocket's opening (`signin.go`),
by the rules the backend checks a call of its API by ([`sign-in.md`](sign-in.md)): Keycloak's
signature, the issuer, the audience, the expiry with 30 seconds of clock skew, and the role `editor`
among the realm's roles or the client's. It differs in four ways:

- **It reads the cookie alone**, never a bearer, which is how a service user and a session call.
- **It renews nothing.** The access cookie lasts as long as Keycloak's access token, minutes, and
  only Core renews it, which [the shell asks it for](../../core/docs/sign-in.md#the-shell-and-its-sign-in) for as long as
  a page of Pilot's is open, and nothing does for someone who works in an
  editor alone. Their open WebSockets carry on, and the first load after the cookie has lapsed reads the
  sign-in line, whose *Open Pilot* brings the sign-in back.
- **A WebSocket opens from Pilot's own origin alone**, since another site's page could open one
  under the person's cookies.
- **A token with no expiry is refused.**

The proxy goes by Keycloak itself and not by what Core gives the apps (D469). Keycloak's keys
(`keys.go`) are read through the realm's discovery document at the first token that
needs one, and held in memory. They are read again once they are 5 minutes old, or when a token
names a key not held, at most once in 10 seconds. A read that fails leaves the keys held as they
are, so a sign-in still valid passes while Keycloak is down; with no keys at all, everyone is
refused.

**The editor's scripts run as Pilot's own page does.** An editor is on Pilot's origin, so a script
of its page calls Pilot's API with the person's sign-in, and the API guards nothing against it.
Whatever can write in an environment can act in Pilot as the person who opens its editor.

## The cookies and the token

- **Pilot's cookies never reach an environment.** Of the browser's cookies only those whose name
  begins with `vscode-` go on to an editor.
- **An editor's cookies reach that editor alone.** Every cookie an editor sets, a WebSocket's `101`
  included, comes back on the editor's own path, whatever path it was set on, so the browser sends
  it neither to another editor nor to Pilot's API.
- **No token reaches the browser.** The gate's token is one per environment, and travels from the
  controller to the proxy and from the proxy to the gate, in the header `X-Editor-Token`. One that a
  browser sends is replaced. The gate's own refusals stay behind the proxy, and no answer of Pilot's
  API holds the token or the editor's address
  ([`environments.md`](environments.md#the-fleet-in-the-browser)).

The webviews of an editor, a Markdown preview for one, load in the browser straight from Microsoft's
`*.vscode-cdn.net`, not through Pilot.

## The key of the extensions' secrets

VS Code keeps the secrets of its extensions, an account's sign-in for one, in one store per browser
and origin, encrypted with a key its page asks its server for, and empties the store when the key
does not open it. All the editors are on Pilot's origin, so the proxy answers that request,
`POST /code/<env id>/_vscode-cli/mint-key`, in the server's place (`mint.go`): one key per browser,
the same for every environment. A secret stored in one editor is then there in every other, and
outlives an environment's Reset.

The key is an HMAC of the browser's half under the proxy's, `EXTENSIONS_KEY_SECRET`. The browser's
half is the cookie `editor-key-half` on `/code`, `HttpOnly`, `SameSite=Strict`, and `Secure` where
Pilot's site is https, kept for 400 days from each request for the key. Another secret, another half
or another way to make the key is another key, and every browser it touches loses what its
extensions stored. A test pins one key by its value. Any method but `POST` is `405`, since a link on
another site is a `GET` that comes without the half, and a new half would take the old one's place.

**Two environments that open the same folder**, two of one repository, share its open editors in one
browser: VS Code keeps those there by the folder's path, not by the environment. Each environment's
files stay its own.

## When an editor cannot answer

The proxy answers itself, within 10 seconds of the request, everything done for it counted in
(`refusal.go`):

| Status | A page load reads | When |
|---|---|---|
| `401` | `Sign in to Pilot to open VS Code.` and *Open Pilot*, a link to Pilot's home in the whole window, out of a frame | the sign-in's check refuses |
| `404` | `<id> is not in the fleet.` | the controller holds no such environment, or it is no id |
| `504` | `VS Code in <name> does not answer.` | the environment or its editor is not running, nothing answers at its address, the controller does not answer, or 10 seconds passed |

Anything but a page load, a script's request or a WebSocket's opening, gets the status and no page.
A connection to an editor that is refused is answered at once, and one to an address nobody is at
after 3 seconds. An answer that has begun is not timed.

**The log** has one line per request for an editor, at its answer, with the environment, the status
and the time taken, and a refusal's reason, which tells the sign-in's refusals apart where the
status does not. It never holds a token, a cookie, the path or the query. nginx's access log does
hold the path and the query.

**The health**, `GET /healthz`, is the process's own. The proxy asks the controller and Keycloak
nothing until it is asked for an editor, and starts with neither answering, so an editor's trouble
never takes Pilot's pod out of its Service.

## Settings

A setting the backend has too carries the backend's name (`internal/config/config.go`). The proxy
does not start with a required one missing or any malformed, and names each in its error.

| Setting | Default | |
|---|---|---|
| `CONTROLLER_URL`, `CONTROLLER_TOKEN` | required | the stage's KubeCoder controller and Pilot's client credential on it |
| `CONTROLLER_CA_FILE` | the system's CAs | a PEM file of the CAs that alone verify the controller |
| `OIDC_ENABLED` | on | the sign-in's check, on unless told otherwise, where the backend's is off; off, no request and no `Origin` is checked, and the log warns at the start that the editors are open to anyone |
| `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `BASEURL` | required while the check is on | Keycloak's realm; Pilot's client, whom a token must be meant for; and Pilot's own address, whose origin a WebSocket opens from |
| `EXTENSIONS_KEY_SECRET` | required | the proxy's half of the key above, a secret |
| `PORT` | 3504 | the port it listens on, on every address |

What each stage gives it is in [`deployment.md`](../../../docs/deployment.md#what-runs).

## Its image

`codeproxy/Dockerfile` builds `registry:5000/pilot-codeproxy` on the Go toolchain image the tests
run on: the proxy alone, one static binary on `scratch`, with the builder's CA bundle, which holds
the public CAs and the homelab root. It runs as uid and gid 65532 and has no shell.
`PilotApp/Build-Main` tests the module in its stage `Test codeproxy` and builds the image in
`Build pilot-codeproxy image` ([`deployment.md`](../../../docs/deployment.md#the-build)).

## The fake editor

`codeproxy/cmd/fake-editor` stands in for what answers at the address the controller gives:
KubeCoder's gate, and behind it an editor with an invented page, VS Code's two cookies and a
WebSocket that echoes. One stands in for any number of environments, each under `/code/<its id>`. It
takes the token its gate admits as `FAKE_EDITOR_TOKEN`, listens on 127.0.0.1 alone, on `PORT` or
3505, and gives the last 1,000 requests that arrived at `GET /fake/arrivals`, outside its gate, each
with its headers but the token and whether it was admitted. The fake controller hands the proxy its
address and its token, by the verb `set_editor` ([`controller.md`](controller.md#the-fake)).

`codeproxy/scripts/build.sh` builds both programs into `codeproxy/bin/`, which git ignores, for the
dev stack and the browser suite, whose container has no Go. The dev stack's launcher runs it first,
as do the frontend's test verb and CI. In the dev stack an editor opens once the backend serves its
fake controller, by the recipe in `Procfile.dev`.

## Testing it

- **The module.** `kc project test --project projects:codeproxy` runs `go test -race ./...`, and
  `kc project lint --project projects:codeproxy` gofmt, `go vet` and golangci-lint. The tests
  play the controller's two routes and Keycloak's published keys in the test's own process, and the editor is
  the fake one (`internal/proxy/stage_test.go`, `keycloak_test.go`).
- **The browser suite.** Every Playwright worker runs a proxy and a fake editor of its own
  (`startAppServices()`, `frontend/tests/support/app-services-extensions.ts`) on its backend's fake
  controller, the sign-in unchecked, though the backend's is on. `tests/code/editors.spec.ts` opens
  editors through them, with the fixture `editors` ([`ui.md`](ui.md#testing-it)). A direct
  Playwright run builds neither program: `cexec go apps/projects/codeproxy/scripts/build.sh` comes
  before it, and again after a change to `codeproxy/`, since a run ends with that line where a
  program is missing and says nothing where one is old.
- **The page servers.** `frontend/src/nginx.test.ts` pins the two locations of the UI's nginx, and
  Core's `tests/nginx.spec.ts` that its page server passes them on, a WebSocket's hour with them.
