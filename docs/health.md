# An app's health

What each backend says of itself at `/health/readyz`, and what counts as trouble there. It is
`HealthService` (`app/services/health_service.py`), the same file in Core's backend and in today's.
Kubernetes asks for readiness on the backend's own port, and [no address of Pilot's leads
there](deployment.md#the-sites-door).

- **A check** is for a system outside the app: `register_check(name, check, critical=…, timeout=…)`. A
  check that fails is `error` in the answer, and only a critical one makes it a `503`, which takes the
  pod out of its Service. The one critical check is the `database`, in both apps. Beside it Core has
  `keycloak`, and today's app `core`, `controller` and `collector`.
- **A problem** is a part of the app's own, such as a connection that it is opening again:
  `report_problem(name, words)` until `end_problem(name)`. The answer names each under `problems`, in
  words by its name, and has no such key while there is none. No problem makes the app not ready, since a
  `503` would take away all that works. Both calls may be made at each try: reported again under its
  name a problem gets the new words, and the end of one that isn't there does nothing. Two problems that
  can be there at once need two names. Today's app can have five. Three are about
  [Core](../apps/projects/docs/core.md): `core_connection` while the stream of Core's events isn't open,
  `core_event` while it can't take what Core told it, and `core_channels` while the web socket isn't open
  on which its own events go. Two are about [Agents' side of that
  app](../apps/projects/docs/agents.md#its-events), `agents_connection` and `agents_event`, of the same kinds
  as Core's first two.

| `status` | HTTP | When |
|---|---|---|
| `ok` | `200` | nothing is wrong |
| `degraded` | `200` | a check that isn't critical fails, or there is a problem |
| `not_ready` | `503` | a critical check fails |
| `shutting_down` | `503` | the app is about to stop |

## For how long there was no trouble

**A failing check and a reported problem are trouble, each of them**, whatever it is about.
`seconds_without_trouble()` says for how long the app has had none, and `None` while it has any. The
count begins at zero as the app starts and whenever trouble is over. Each app tells it to
[Core](../apps/core/docs/events.md#how-the-apps-are) once a minute, and the apps' [old
events](events.md#the-clean-up) go by it.

**An app that serves looks at its checks by itself**, every ten seconds on a thread of its own, since it
may be that nobody asks for its readiness. A passing result is kept for 30 seconds, for that look as for
an answer, so a check that begins to fail is found out within some 40 seconds. A failing result isn't
kept.

An app of the backends' suites has no such look of its own, since it runs nothing in the background: a
check there is looked at when the test asks for `/health/readyz`.
