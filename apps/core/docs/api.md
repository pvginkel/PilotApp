# Core's API

Where a route of Core's stands, who may call it, and the two descriptions it is in. What the routes of
the sign-in do is in [`sign-in.md`](sign-in.md), and how another app's backend calls Core is in
[`client-package.md`](client-package.md). A path here that begins with `backend/`, `frontend/` or
`libs/` counts from `apps/core/`.

## The addresses

The API is under `/api/core`, and who calls a route decides where under it the route stands (D450;
`backend/app/api/__init__.py`):

| Address | Who calls it | What it asks for | Registered on |
|---|---|---|---|
| `/api/core/ui` | Core's own screen, and [today's app's page](../../projects/docs/sign-in.md#the-page-and-its-sign-in) for the sign-in | the access cookie of a person who has the role `editor` | `ui_bp` |
| `/api/core` | another app or program | a service's token in the `Authorization` header, with `editor` among its roles | `api_bp` |
| `/api/core/public` | anyone | nothing | `public_bp` |
| `/api/core/testing` | the suites | nothing; it answers `400` outside [the test mode](sign-in.md#the-test-mode), and on `STAGE=prd` whatever the mode | `testing_bp` |

**The address says how a caller is checked**, and no route has to (`backend/app/api/oidc_hooks.py`):

- **Each takes its own credential and no other.** The screen's routes read the cookie alone and never
  the header. Another app's routes read the header alone and never a cookie, so that no page of the
  site calls one with its person's sign-in.
- **A refusal** is a `401` without a good token, and a `403` for a person or a service without
  `editor`, and for a person's token at another app's address. While Core cannot check a token yet,
  whoever brings one gets a [`503`](sign-in.md#while-keycloak-is-away).
- **A route that says nothing of its callers is another service's**, so one that was registered on the
  wrong blueprint by mistake is open to no page and to nobody without a token.
- **`@public`** (`backend/app/utils/auth.py`) takes one route out of the check. It is for one that
  checks its caller itself, or that anybody may call: `self`, `renew`, `login` and `logout` of the
  screen's, and the call for a token.

Pilot's address leads to all of it, so any caller may be somebody on the internet: Core's page server
passes `/api/core/` on to the backend beside it, and nothing else of that backend, neither its health
nor its metrics nor its drain ([`deployment.md`](../../../docs/deployment.md#the-sites-door)).

**The routes** are the sign-in's; and at the screen's address also the stage's facts, `ui-setup`, and
the template's calls on a task, which belongs to whoever started it.

## The two descriptions

Each of the two APIs has an OpenAPI description of its own (`backend/app/utils/spectree_config.py`):

| | The external API | The screen's |
|---|---|---|
| Answered at | `/api/core/docs/openapi.json` | `/api/core/ui/docs/openapi.json` |
| Committed as | `backend/openapi-cache/external.json` | `backend/openapi-cache/ui.json` |
| Holds | what is at `/api/core` and at `/api/core/public` | what is at `/api/core/ui` |

- **A route's address alone decides which one it is in.** One validator, `api`, serves the routes of
  both, and each description has the shapes that its own routes use. The probes, the metrics and the
  suites' endpoints are in neither.
- **Anyone may read both**, with the pages that show them, at `/api/core/docs` and
  `/api/core/ui/docs`.
- **Core's page is made from `ui.json`**, and so are the types by which today's page calls Core:
  today's frontend has a copy, `apps/projects/frontend/openapi-core/ui.json`, since an app takes
  nothing from another's folder but [a
  library](../../../docs/change-discipline.md#what-an-app-takes-from-outside-its-folder).
- **`scripts/regenerate-openapi.py --app core`** writes the two files and the copy, and with
  `--frontend` Core's client after them. `backend/tests/test_openapi_cache.py` is red while one of the
  three is stale.

## A new route

It goes on the blueprint of who calls it, in `register_blueprints()` (`backend/app/startup.py`), and
`api.validate` describes it. Then:

- **`backend/tests/api/test_addresses.py`** lists every route of the external API, `EXTERNAL`, and every
  one that asks for no credential, `PUBLIC`, and is red without a line for a new one.
- **`backend/tests/api/test_every_route.py`** needs no line. It calls every route with nothing, with
  something made up, with a page's sign-in, with a service's token and as a person without the role,
  and holds that each is refused where it should be. Its table `OPEN` has what answers anyone, each
  with its status.
- **Its description** is written again, by the script above.
