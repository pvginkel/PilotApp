# The app's own rules for a change

What a change to this app obeys beside the rules of every app, which are the root's, in
[`change-discipline.md`](../../../docs/change-discipline.md). They bind as those do, and a change is
planned, written and reviewed under both pages. The last section is for the doc phase, which the root's
[`slice-doc-plan.md`](../../../docs/slice-doc-plan.md) sends here.

## The server's own jobs

The server's own jobs are deterministic: the record, ingest and projection, the turn and response
streams, the usage limits, push checks, the resume recipe, the block DSL's parser and renderer,
starting environments on demand, and the waits — matching a tracker's posted card transitions, the
timer, the batching — which the server fires and only the brain judges. That a change never moves
judgment into the server is [every app's
rule](../../../docs/change-discipline.md#the-server-decides-when-the-brain-decides-what).

## The projection, the engine and the ids

The record is in PostgreSQL alone, [as every app's
is](../../../docs/change-discipline.md#postgresql-is-the-one-record). The store environment's tree of
Markdown and JSON files is a projection of the record, kept live in both directions by the sync
sidecar, and is disposable: deleting it must cost a re-materialisation and nothing else. The engine
(parsing, ownership, splicing, the projection, the sidecar protocol) is a module of the server, not a
separate app; of it only the sidecar is Go.

Ids are minted by the server: an item's and an attachment's are GUIDs, and a block's is composed
from its item's id and its local id, a draft's from its file's path, `project.md`, which has no
item. Every surface addresses by them.

## The API's addresses

The API is under `/api/projects`, and who calls a route decides where under it the route stands
(`apps/projects/backend/app/api/__init__.py`, D450, D451). What another program calls is in two forms: the
[external API](external-api.md), which is for the other apps and the tools, and the old form, which the
programs written before it call:

| Address | Who calls it | Registered on |
|---|---|---|
| `/api/projects/ui` | the app's own screen, and [the shell](../../core/docs/shell.md#what-the-shell-has-of-todays-app) for the few things that it has of this app | `ui_bp` |
| `/api/projects` | another app or a tool, as a service and by [the client package](client-package.md) | `external_bp`, a [gate of its own](external-api.md#who-gets-in) over it |
| `/api/projects` | another program, in the old form: this app's own MCP server and the status-matrix glue, and [the fleet's MCP server](../../mcp/docs/server.md#the-six-calls-that-no-package-has) for the repositories and the dashboard; and the collector, the store's sidecar and the tracker | `api_bp`, or the app itself where the route checks a bearer of its own ([`sign-in.md`](sign-in.md#what-the-backend-checks)) |
| `/api/projects/testing` | the suites, and the checks on `pilot-dev` | none of it answers on production |

- **A new call of another app or a tool goes into the external API**, whose page says [what one
  needs](external-api.md#a-new-call).
- **In the old form, what the screen and another program both call stands at the address of each**, one
  handler with a decorator of both blueprints. There are three: the project list, one project's head and
  the start of a project.
- **A new route of another program's is a line in `apps/projects/backend/tests/api/test_addresses.py`**,
  which lists them all, the external API's by themselves, and is red without it and where two routes have
  one address.
- **There is no anonymous part.** People sign in at [Core](../../core/docs/sign-in.md). A route that
  anyone may call would be the first at `/api/projects/public`, where an app has that part of its
  API, and would bring the blueprint for it.
- **The app's page calls `/api/projects/ui/` and no other address.** The sign-in and the person are [the
  shell's](../../core/docs/sign-in.md#the-shell-and-its-sign-in), which tells the page who is signed in, so
  the page asks Core for nothing, and each of its calls goes by [the shell's
  library](../../core/docs/frame-library.md#a-call-to-the-apps-own-backend).
- **A caller at the wrong address fails its test**, though the answer would be the same: a request of the
  app's page outside `/api/projects/ui/` its Playwright test ([`ui.md`](ui.md#testing-it)), and one of this
  app's MCP server's inside it its backend test. The server itself refuses neither.
- **A request to an address that no route has fails its test too**, in the backend's suite and in
  Playwright's ([`suites.md`](../../../docs/suites.md#what-a-tests-teardown-checks)). The
  server answers one with a JSON `404`, `Resource not found`.
- **The names in the frontend's generated client come from the addresses**
  (`apps/projects/frontend/scripts/generate-api.js`): a screen's by what follows `/api/projects/ui`,
  another program's of the old form by what follows `/api`. So a route that moves renames its hook, its
  query key and its types. The external API is in [a description of its
  own](external-api.md#the-description), and that client has none of it.

What the site's page servers pass on is in
[`deployment.md`](../../../docs/deployment.md#the-sites-door).

## The surfaces

Pilot's MCP tools, the sidecar protocol, the collector's protocol and its reading, the REST endpoints,
the client package of the external API and the block DSL's library, `pilot-dsl`, are what other code is
written against: the brain's skills and scripts in `pvginkel/PilotProjects`, the sessions Pilot injects
its tools into, the Go sidecar, the collector, the other apps and the UI. A change of an answer that [the
fleet's MCP server](../../mcp/docs/server.md) reads, of the words of a refusal too, shows in that app's
suite, which a plan names beside today's app. A running session keeps the tool definitions it loaded when
it started, and the external API [only grows](external-api.md#the-calls). So a change to any of them is
deliberate, pinned by a test and said in the slice's close-out report, [as every app's rule has
it](../../../docs/change-discipline.md#the-surfaces-are-contracts).

## The dashboard and the main app import nothing of each other

The dashboard is to become an app of its own, so its code and the main app's do not import each
other, in the backend and in the frontend. `kc project lint` holds it, with a list in each half that
says whose each module is and names the crossings there are:

| Half | The list | The check | What it judges |
|---|---|---|---|
| The backend | `apps/projects/backend/crossings.toml` | `apps/projects/backend/tools/crossings.py` | `apps/projects/backend/app/`, every import, in a function or under `TYPE_CHECKING` too, a name a package hands on by the module it comes from |
| The frontend | `apps/projects/frontend/eslint.app.crossings-list.js` | `apps/projects/frontend/eslint.app.crossings.js`, two ESLint rules | `apps/projects/frontend/src/`, the unit tests and `src/testing/` with it, every import, a type's too |

- **A module is the dashboard's, shared by both, or the main app's**, which it is where the list names
  it nowhere. The transcripts' collection is the dashboard's. A new module of the dashboard's outside
  its folders, or one that both use, is named there in the same change. Shared is what is neither's
  by its nature: a module does not become shared because an import of it is refused.
- **The list of exceptions only gets shorter.** It holds the crossings from before the rule, one by
  one. A change that needs something of the other side's does without the import, and adds no line. An
  exception whose import is gone fails lint until its line is taken out.
- **Shared code does not import the dashboard's.** That it imports the main app's, as
  `apps/projects/frontend/src/components/shared/` does, lint does not refuse.

The tests in `apps/projects/backend/tests/` and `apps/projects/frontend/tests/` are not judged, and neither are the backend's
tools.

## Agents' side and the rest import nothing of each other

Agents, the app that is to do environments, sessions and chats for the whole of Pilot, is built inside
this app first, behind a line as strict as one between two apps. Its side is a package of its own,
`apps/projects/backend/app/agents/`. The rest of `apps/projects/backend/app/`, the dashboard too, gets
what it needs of that side by a call, as it would of another app.

**Whose each part is:**

| Agents' side | The rest |
|---|---|
| An environment's start, reset and stop, the pool, the claim's stop, the room made at the node's cap, the idle stop and their sweep | The store: which environment it is, its update, its refresh by its images |
| A start for a person, the acts of the Environments popup, the folders, the fleet as a page shows it, where a repository sits | The routes of all of these, at their addresses, which call Agents as any caller does |
| KubeCoder's stream of the fleet | The sets of sessions and the usage that it carries, which are handed on |
| The files in an environment | Which file, when, and what is done about it, the mark of the halt file too |
| Which environment is free, and what may be stopped | What an environment is needed for: a Session, a work item, a document, a chat. And what one that stopped does to its Session |
| KubeCoder's client, its half on environments and files, with the reads of sessions that a stop needs | Its half on sessions, until Agents has them |

Both use the transport of KubeCoder's client with its problems and its outage, the supervisor, the
health service, the settings and what the app reaches its database by. The two container modules and
`startup.py` put the two together.

- **The rest imports one module of Agents' side, `apps/projects/backend/app/agents/calls.py`**: the
  calls and their shapes, which is what Agents' client package holds later. That side imports nothing
  of the rest. What it needs of it, such as telling the pages, is handed to it as a function where the
  two are put together, and it names neither the store nor a work item (D427).
- **A call to Agents comes before the caller's transaction or behind its commit, never within it.** It
  has a transaction of its own. Within the caller's it would not see what the caller has not
  committed, could wait for ever on a row that the caller has locked, and would take a second
  connection while the caller holds one. A handler that has to ask in the middle asks first, and
  checks again under its lock what the lock is to keep true. A call that touches no table, on a file
  or a read of KubeCoder alone, may stand in a transaction.
- **One transaction stays open around calls, the turn of the store's act** (`StoreUpdater._act`), by
  which two processes never act on the store at once. It holds its one advisory lock and touches no
  table, and Agents never takes that lock. What the act reads and writes is in transactions of their
  own inside it, and none of those is open across a call either.
- **The store is an environment like any other to Agents.** What the store's update does with it goes by
  the calls that Agents has for an app that runs an environment itself (`create_for_holder` and those
  behind it in `calls.py`). Nothing else uses them, and a start in the store goes by its lease.
- **No foreign key leads from a table of one side to one of the other, and no query goes across**:
  none reads tables of both, no transaction touches both, and neither side reads or writes the
  other's. Agents' tables are those in the schema `agents`, whose classes are in
  `apps/projects/backend/app/agents/models/`, and all of `public` is the rest's.

What holds each of these:

| The rule | What holds it |
|---|---|
| The imports | `kc project lint`, by the check that holds the dashboard's line, `apps/projects/backend/tools/crossings.py`, with a list of its own, `apps/projects/backend/crossings-agents.toml` |
| A call and the caller's transaction | The pool guard (`apps/projects/backend/app/utils/pool_guard.py`): a test goes red where a thread takes a second connection while it holds one. Its exceptions, `EXEMPT`, have the turn of the store's act alone, and none is added for a call to Agents |
| The queries and the keys, as the code has them | `kc project lint`, by `apps/projects/backend/tools/crossing_queries.py`: it refuses raw SQL and a key given as text that name a table of the other side. A table's class is an import, and the first row's |
| The queries, as they are sent | The line guard (`apps/projects/backend/app/utils/line_guard.py`), in the backend's suite and in the browser's: a test goes red where the app sends a statement with tables of both sides, or has touched both in one transaction |

- **The list says whose each module is, as the dashboard's does**: Agents', shared by both, wiring, or
  outside, which it is where the list names it nowhere. A new module that both use is named there in
  the same change. Shared code imports nothing of Agents' side.
- **Nothing about environments or files is among its exceptions, and no line is added.** One import is
  left, of the shape in which the fleet's stream carries the usage reading, and it goes once Agents has
  the usage. The queries have no exception. Lint names a crossing by the importer and the module, or by
  the module and the table that a text of it names. The line guard names the function that sends a
  statement across, or the last one that has a hand in both statements of a transaction.
- **What a module takes off the container is no import, so the check does not see it.** The rule is the
  same for it: outside, `container.controller_environments()` is a crossing as much as the import of
  its class.
- **A test of what calls Agents is on `committed_app`**, whose sessions are real. On `session` they are
  all one, so a call within the caller's transaction passes there, the pool guard sees nothing, and the
  line guard looks at each statement alone.

## The usage skill and the view's tutorial

One surface in another repo the doc phase checks whatever the slice's phases touched: the skill
`kubecoder:pilot-usage`, in KubeCoderConfig's `kubecoder` plugin
(`kubecoder/skills/pilot-usage/SKILL.md`), which a session loads before it uses `pilot-projects`
([`mcp.md`](mcp.md#the-projects-surface)). It carries what the tools and the files do not say: what
a project and its items are, each path of a project's folder with what it holds, the meanings no
file gives, the done causes' among them, recipes by question, which data tool answers which
question and a thing's token, the tutorial of a view's state, and when `start_project` is the call.
A slice that changes any of it — a new path of a project's folder, a meaning a file does not carry,
a new tool or a field a recipe would use — owes the skill the change, repeating none of the tools'
parameters, caps or errors, which their descriptions carry, nor a file's fields or codes, which a
session reads off the file. Where a phase of the slice changed KubeCoderConfig, the doc phase makes the
edit there and bumps the plugin's version with it, as that repo's `CLAUDE.md` asks. Where none did,
which is the rule, it edits nothing there: the close-out report gets an entry with the file, the
passage and the new text whole, so that whoever takes it has only to make it.

The tutorial of a view's state, the dashboard's query language the data tools read
([`dashboard.md`](dashboard.md#a-views-state), [`data-tools.md`](data-tools.md)), is held twice
and taught the same: in that skill, for a session outside Pilot's store, and in PilotProjects'
`rules/views.md`, for Pilot's own sessions. A slice that changes the state's grammar, a part, its
form or its normal form, or how a data tool's answer hands a view back, owes both the change, each
made by the doc phase or entered in the report, by the rule above. Neither lists a dimension, a
measure, a value or a time range, which `describe_data` hands back at the call.
