# The fleet's MCP server

`pilot-tools` is the MCP server with the tools that any Claude session of KubeCoder's fleet can use: to read
the projects that Pilot manages, their items, their files and their work, to see what that work cost, to find
a repository, to start a project and to talk with Pilot about one. It is an app of its own, in
`apps/mcp/server/`, the component `mcp:server`: a small Python service, the package `pilot_tools`, with no
database and no page, and on no template. Each of its tools is a call to [Projects](../../projects/docs/external-api.md),
today's app, and Core gives it the token for that. Neither of the two calls it or knows its address, and it
is on no list of Core's.

**Today's app serves a set of the same name**, [the projects surface](../../projects/docs/mcp.md#the-projects-surface),
at another address, and that one is the one that the fleet's settings name. The two stand beside each other,
as one service to Pilot, and [differ in little](#what-differs-from-the-set-of-todays-app). The tools that
Pilot hands to the sessions it starts itself, `pilot-work` and `pilot-store`, are today's app's and are not
here (D484).

A path on this page that begins with `src/` or `tests/` counts from `apps/mcp/server/`.

## The tools

The set is named `pilot-projects` and has 21 tools, a module for each subject in `src/pilot_tools/tools/`:

| Tool | What an agent uses it for | The call to Projects |
|---|---|---|
| `list_projects` | the projects, or the archived ones | `projects` |
| `get_project` | one project's head, with its work that runs and its work that was stopped or failed | `project` |
| `list_items` | a project's items, the open ones unless asked for all | `items` |
| `start_project` | starting one, as a draft | `start_project` |
| `get_work_item` | [how one work item stands now](#how-a-work-item-stands) | `work_item` |
| `list_files`, `find_files`, `read_file` | the projects' files | `folder`, `matching_files`, `file_text` |
| `start_conversation`, `send`, `get_conversation`, `list_conversations`, `interrupt`, `end_conversation` | a conversation with Pilot about a project | the method of that name, `conversation` and `conversations` for the two that read |
| `get_response` | Pilot's reply, [waited for](#the-wait-for-a-reply) | `conversation`, until no turn runs, then `reply` |
| `find_repositories` | where a repository of the fleet sits | `GET /api/projects/repositories` |
| `find_work` | a project, a session of Pilot's or a part of the work, by its words | `GET /api/projects/dashboard/things` |
| `analyze_work` | what a piece of work cost, why it was slow and what went wrong | `GET /api/projects/dashboard/digest` |
| `query_analytics` | what a view of the dashboard shows | `GET /api/projects/dashboard/words` |
| `describe_analytics` | which dimensions, measures and values such a view can name | `GET /api/projects/dashboard/master-data` |
| `load_workflow_views` | the workflow's views and ratios, loaded into the dashboard | `PUT /api/projects/dashboard/workflow` |

A method is one of [Projects' client package](../../projects/docs/client-package.md), and what is behind an
address without one is [below](#the-six-calls-that-no-package-has).

- **It has no logic about a project or a piece of work.** It checks the form of what an agent passes, cuts a
  long list into pages (`page_of`, `src/pilot_tools/tools/shared.py`) and says an answer in its own words. A
  value that Projects would refuse is Projects' to refuse.
- **A list goes out in pages.** Projects gives it whole, and the server cuts it by `offset` and `limit`: 100
  by default and 1,000 at most for `list_items` and `list_files`, 50 and 200 for `find_files`. A larger
  `limit` is cut down to the most, and `totalCount` counts every row.
- **`read_file` numbers the lines** that Projects gives it, as KubeCoder's own file tools do.
- **The answers of `find_work`, `analyze_work`, `query_analytics` and `describe_analytics` are sent as compact
  JSON**, which is how the dashboard counts [the 16 KB](../../projects/docs/data-tools.md#the-cap) that it
  keeps one within. The MCP SDK would indent it.

### What differs from the set of today's app

| Here | There |
|---|---|
| `analyze_work`, `query_analytics`, `describe_analytics` | `read_work`, `read_view`, `describe_data` (D480) |
| `get_work_item` | no such tool (D478) |
| `get_project` has `stopped_work` beside `running_work` | it has `running_work` alone |
| `analyze_work` has no open asks, and of a run that still goes its name and its page alone. For the asks, the steps and the time left it sends an agent to `get_work_item`, which takes the run's `open` | `read_work` has all of these in its section `now` |

Two smaller things come with the calls:

- **Where KubeCoder doesn't answer Projects**, this server puts [words of its own](#what-goes-wrong) before
  Projects' reason, which the other set gives alone.
- **Most answers have less time here**, [60 seconds](#a-call), where the other set, in the pod of today's app,
  has 300 for each.

### How a work item stands

**`get_work_item` takes a link alone, or a `project` with a `number`** (`src/pilot_tools/tools/work.py`). The
link is the page that `find_work` hands out as `open`, and `analyze_work` for a run that still goes, in full or
as its path. The number is what `get_project` and `list_items` call `seq`, and so does this answer.

- **Its `state`** is `queued`, `held`, `running`, `waiting_on_person`, `stopped`, `failed` or `done`, with
  `since` in UTC.
- **`why` has the record's own code**, and no sentence made of it: `slot`, `paused`, `usage_limit`,
  `stopped_by_person` and the like, which the field's description explains to the agent. Beside the code is
  what belongs to it: how many work items run, who stopped or closed it, or the words that it failed on.
- **`until`** is there for held work that waits by the clock, and **`carried_on`** where Pilot goes on with it
  by itself.
- **`steps`** are as the run gave them, and **`eta`** is the time left in the words of the badge in Pilot's app,
  "25 min left" or that the step runs longer than usual, which the server makes of Projects' figures
  (`eta_of`).
- **`documents`** are the open ones that its run handed in, each with the asks still to answer, who has them
  and since when. One without such an ask is there too, since the work item waits until somebody closes it.
- **A field with nothing to say is left out**, one that is none or false (`Sparing`,
  `src/pilot_tools/tools/shared.py`).

What each state means, and when it begins, is
[Projects'](../../projects/docs/external-api.md#a-work-item-as-it-stands-now) to say.

**`stopped_work` of `get_project`** says of work that was stopped or failed since when and why, in the same
words. Work that Pilot carries on by itself after a usage limit or a halt cut it off is in neither of the two
lists, and `get_work_item` says so of it.

## A call

A tool asks Projects through `Apps.answer` (`src/pilot_tools/calls.py`):

- **On a thread.** The client packages block, so each call has one of the server's 64 threads while it waits,
  and the server goes on answering everybody else. A 65th call waits until one of them is free.
- **As the server itself.** It signs in to Core with a name and a secret of its own (D487), and Core's client
  package [keeps the token](../../core/docs/client-package.md#an-apps-own-token) until shortly before its end.
  The name is that of [the service user](../../../docs/deployment.md#sign-in) that today's set of tools calls
  as too, so that a conversation opened with one of the sets goes on in the other. Core's log and the record
  can't tell the two apart.
- **From where the agent calls.** Its headers `X-Pilot-Environment` and `X-Pilot-Session` go on to Projects
  as they came, and an empty one doesn't. Nothing checks them. Projects reads them for a start and for [a
  conversation](../../projects/docs/external-api.md#who-gets-in), which belongs to the environment that opened
  it.
- **Once.** No call is made a second time by itself, since one without an answer may have been done.

**How long an answer may take** is 300 seconds on this side, but Projects is called through the nginx of its
page, which waits as long only for [the calls on conversations](../../projects/docs/external-api.md#the-conversations)
and for [the two that can take longer](../../projects/docs/dashboard.md#the-bounds) of those on the dashboard's
data, `analyze_work`'s and `query_analytics`'s, and 60 seconds for every other.

### The six calls that no package has

`find_repositories`, `load_workflow_views` and the four tools on the dashboard's data call Projects at the
addresses that the other set calls too. Those calls are to leave Projects, while an address in its client
package stays for good, so the package has no method for them and the server makes them itself
(`UnpackagedCalls`, `src/pilot_tools/unpackaged.py`): with the package's own `Call` and its errors, so that they
go out and go wrong as any other.

- **A `401` or a `403` has no code** at these addresses, and is a refusal in Projects' words all the same.
- **The dashboard's refusals name `describe_data`**, which an agent of this set doesn't have. `ask_dashboard`
  (`src/pilot_tools/tools/analytics/shared.py`) puts `describe_analytics` in its place, and changes nothing
  else of what Projects says.
- **The dashboard tells `analyze_work` of the open asks too**, and may cut some to keep within its 16 KB. The
  tool leaves out what the answer's `cut` says of them.

### What goes wrong

| What happened | What the agent is told |
|---|---|
| Projects refuses what is asked, or doesn't let the server in | Projects' words, whole, a name in brackets such as `[not-a-file]` among them |
| Projects gives no answer of use: no connection, none in time, a status from 500 on, or one that can't be read | "Cannot do this while Projects gives no answer of use." and what happened, with Projects' reason where it gave one, as when KubeCoder doesn't answer it |
| Core gives no token, and there is none left | "Cannot do this while Core gives the MCP server no token for its calls." and what happened |
| Core refuses the name or the secret | "Cannot do this, since Core refuses the name or the secret of the MCP server." and Core's reason |
| Pilot didn't get a message | why, as the error of `send`. It is [a good answer](../../projects/docs/external-api.md#the-conversations) of Projects' |
| An argument has the wrong form | what the MCP SDK says of it, with no call made |

**While Core is away the tools go on** under the token that the server has, until shortly before its end.
While Projects is away none of them works. The server stays up through both.

## The wait for a reply

**`get_response` asks Projects every two seconds until Pilot's turn is over** (`_reply_within`,
`src/pilot_tools/tools/conversations.py`, D485). No call of Projects' waits for Pilot, so the wait is this
server's.

- **It holds for 15 minutes**, or as long as `wait_ms` asks, an hour at most. Where that is over first, the
  answer is `running`, with the text so far, and the agent calls again. 0 answers at once.
- **It takes a thread only for each ask**, and none between two of them, so more agents than there are threads
  can wait at once, and keep nobody else waiting.
- **Twice a minute it tells its caller that it goes on**, since Claude Code ends a call that said nothing for
  300 seconds.
- **An ask has 20 seconds for its answer.** One that gets none, or an error, ends the wait with that error.
- **A turn that begins between the last ask and the read of the reply** is waited for too.
- **A caller that goes away ends the wait**, since the MCP SDK cancels its call.

It goes by a `Clock` (`src/pilot_tools/clock.py`), which a test steps.

## The process

`python -m pilot_tools` serves the set over HTTP, by MCP's Streamable HTTP, at `/mcp` (`src/pilot_tools/server.py`).
It holds nothing from one call to the next but its own token, so any call can be an agent's first, with no
`initialize` before it, and a new pod is as good as the one before.

- **The door** lets a request in with the fleet's one token as its bearer, compared in constant time, and
  answers every other with a `401`, whatever its path. The token is the one that opens the other set. Whoever
  has it may call every tool, so the server is reached on the intranet alone.
- **`/health/healthz` and `/health/readyz`** ask for no token. Both speak of the process alone: a health that
  went by Projects or Core would take the server away with them.
- **Its settings** are environment variables. It doesn't start while one of the first five is missing or empty,
  and names it, with no value of any (`src/pilot_tools/settings.py`):

| Setting | Default | |
|---|---|---|
| `PILOT_TOOLS_TOKEN` | | the token at the door |
| `PILOT_TOOLS_CORE_URL` | | where Core answers |
| `PILOT_TOOLS_PROJECTS_URL` | | where Projects answers |
| `PILOT_TOOLS_CLIENT_ID`, `PILOT_TOOLS_CLIENT_SECRET` | | the name and the secret that it signs in to Core with |
| `PILOT_TOOLS_HOST`, `PILOT_TOOLS_PORT` | `0.0.0.0`, `3506` | where it listens |
| `PILOT_TOOLS_LOG_LEVEL` | `INFO` | the least that it logs |

Its pod, its address on each stage and its image, `pilot-tools`, are in
[`deployment.md`](../../../docs/deployment.md#what-runs). The dev stack doesn't run it: nobody signs in there,
so Core gives no token.

## Its words

**What a tool says to an agent is this app's own**: its name, its description, and the names and descriptions of
its fields and of its answers' models. So it has models of its own, and hands out none of a client package's. The
SDK makes all of it of the code, a tool's docstring its description.

- **`tests/words/` has every word of the set as a literal**, so a change of one is seen. A running session keeps
  the words that it loaded when it started.
- **They are the outside's.** None is a word of Pilot's inside, "the store" or "the record" say, and a description
  says before its first comma what the tool is on, by which an agent finds it among many
  (`tests/test_words.py`).
- **What the tools don't say** is in the skill `kubecoder:pilot-usage`, to which the set's instructions send an
  agent: the map of a project's folder, and which tool answers which question. The skill has the names of the
  other set ([the rule for it](../../projects/docs/change-rules.md#the-usage-skill-and-the-views-tutorial)).

## A new tool

- **It is a function** in the module of its subject in `src/pilot_tools/tools/`, with its answer's models beside
  it. A new module has a `register_…`, which `build_app` calls (`src/pilot_tools/server.py`).
- **It calls by a client package's method.** A call that Projects doesn't have yet is [a new one of its external
  API](../../projects/docs/external-api.md#a-new-call) first.
- **Its words** go into a module of `tests/words/`, which `TOOLS` there joins, and its tests into `tests/tools/`:
  a call that works and one that is refused at least.

## Testing it

`kc project test --project mcp:server` runs the suite whole, on one process, in some two minutes. It takes no
lock. In the build it is the suite `mcp-server`, in the stage `Test mcp`.

**It runs a real Core and a real Projects** (D426), once for the whole run, each a process in the environment that
`kc project setup` makes for its backend, on databases that the suite makes on the environment's PostgreSQL
(`tests/support/pair.py`). Nothing of either is imported. Both are in their test mode, in which they serve what is
outside Pilot as fakes of their own: Keycloak, KubeCoder and the collector. No test answers in the place of an
app.

- **`agent`** is a real MCP client on the server, over HTTP. **`alone`** is one on a server with no app behind it,
  for what the server says by itself.
- **`fleet`** makes what a test reads, by Projects' testing addresses alone (`tests/support/fleet.py`): projects,
  files, work items in each state, and the [invented fleet](../../projects/docs/collection.md#testing-it) for the
  dashboard's tools. All tests share the pair, so each works in projects of its own. The time left comes from all
  steps of a kind, so a test that reads one gives its steps a kind of its own.
- **`line`** stands between the server and an app and passes on what comes, unchanged (`tests/support/serving.py`).
  A test sees on it what was asked, and can hold a call up there.
- **`SteppedClock`** (`tests/support/clock.py`) steps the wait for a reply, whose every ask still goes to
  Projects. A test starts and ends Pilot's turn between two of them.

**`tests/test_against_the_old_set.py` holds the two sets against each other.** It starts that of today's app as a
process, asks both the same, as one service and from one environment, and expects the same but for [what
differs](#what-differs-from-the-set-of-todays-app). It goes when that set goes, so nothing else uses it, and what it
holds a test of its own holds too.
