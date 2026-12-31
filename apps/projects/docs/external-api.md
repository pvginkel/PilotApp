# The external API

What Pilot's other apps and the tools call of this app, by a service's token alone: the projects, their
items, their files and their work as it stands now, the start of a project, and the conversations with
Pilot. The routes are in `backend/app/api/external/`, and how a program calls them from Python is in
[`client-package.md`](client-package.md).

[The fleet's MCP server](../../mcp/docs/server.md) calls it, for each of its tools on a project, a work
item, a file or a conversation. The set `pilot-projects` of [this app's own MCP
server](mcp.md#the-projects-surface) and the status-matrix glue call other routes under `/api/projects`,
the API's old form, with another gate and another description
([`change-rules.md`](change-rules.md#the-apis-addresses)). Where the two do the same they stand on the
same functions, each with shapes of its own, and they share no address.

## The calls

Each has an address of its own directly under `/api/projects`, which was never another call's:

| Call | Asked with | What it gives |
|---|---|---|
| `GET /list` | `archived` | every project but the archived ones, or those alone |
| `GET /project` | `project` | [one project](#the-projects) with its open work |
| `GET /project-items` | `project`, `open_only`, `kind` | its items: the open ones unless `open_only` is false, and of one kind where `kind` names it |
| `POST /start` | `brief`, `title`, `person`, `autopilot`, `unattended` | [a project started](#the-start-of-a-project), `201` |
| `GET /work-item` | `link`, or `project` and `number` | [one work item as it stands now](#a-work-item-as-it-stands-now) |
| `GET /files` | `path` | what is in a folder of [the projects' files](#the-files), in their root without a path |
| `GET /files/matches` | `pattern` | the files whose path matches |
| `GET /files/text` | `path`, and `start_line`, `end_line` or `tail_lines` | the text of a file |
| `POST /pilot-conversations` | `project`, `message` | [a conversation](#the-conversations) started, `201` |
| `GET /pilot-conversations` | `project` | those that the calling environment opened, about one project or any |
| `GET /pilot-conversations/<id>` | | where one stands |
| `POST /pilot-conversations/<id>/messages` | `message` | the next message sent, `201` |
| `GET /pilot-conversations/<id>/response` | | what Pilot said to the last message |
| `POST /pilot-conversations/<id>/interrupt`, `…/end` | | the conversation, its turn stopped, or closed |

What every field means is in [the description](#the-description). For all of them holds:

- **The API only grows.** It has no version, and an address and a field stay for good. So a caller
  ignores a field that it doesn't know, and copes with a value that it doesn't know.
- **An answer has facts and no words made for a screen.** A code of the record's is that word, a moment
  is a time in UTC, a time left is a number of minutes, and a person is a handle.
- **What an answer names, the next call takes.** A project, an item, a work item, an open document, an ask
  and a conversation each have their id and their full link. A file has neither: its path from the root
  of the projects' files is its name.
- **`project` is whatever names one**: its id, its folder, the folder that it had as a draft, or a link to
  it or to anything of it (`ProjectService.at_address`, D339).
- **A list is whole.** Only the text of a file has a limit.
- **Everybody gets the same answer**, but for the conversations, which are their caller's own. Every other
  read asks nobody who the caller is, so it answers a service that no User stands for too.
- **Every call is answered at once**, from the record as it is then. Nothing waits for Pilot, and none of
  it is kept in a cache (D162).

## Who gets in

The gate is `admit_a_service` (`gate.py`), over the one blueprint that all of these routes are on. It is
registered on the app and not on the API's own, whose gate lets a person in. It reads the token of the
`Authorization` header and never a cookie, so no page of the site calls a route with its person's sign-in.
The token is checked as [every sign-in is](sign-in.md#what-the-backend-checks), by what Core gives.

| The caller | gets |
|---|---|
| brings no token, or one that is no good or has run out | `401` |
| is a person, whatever their roles, or a service without the role `editor` | `403` |
| brings a token while none can be checked yet, since Core hasn't answered once | `503`, `SIGN_IN_UNAVAILABLE` |

- **Which app calls** is the client in its token, `caller().app`, and the log says it at each call.
- **A start and a conversation need the User behind it**, since the record names whoever started a project
  or wrote a message: a [service user](../../core/docs/people.md#a-service-user) for each program, so that
  the record tells them apart. `PeopleService.require_calling_service` finds it, and [asks
  Core](core.md#a-caller-whom-the-copy-doesnt-have) about one that the copy lacks. Without one the call is a
  `409`, "Cannot start a project because Pilot has no User for the service 'the-ferry', by which the record
  could name it", and nothing is made.
- **Where a call comes from** is in two headers, `X-Pilot-Environment`, the environment's id, and
  `X-Pilot-Session`, the session's name there. A start names the environment to Pilot, a conversation is that
  environment's, and no other call reads them.
- **Where nobody signs in**, as in the dev stack, everybody is let in as the local admin. They are no
  service, so a start and a conversation refuse them.

## A refusal

It has its status, a `code` and its reason in words, `error`, in the envelope of the whole app
(`ApiErrorResponseSchema`):

| Status | When |
|---|---|
| `400` | the request is wrong in itself: a value is missing or isn't one that the call takes, which the words name, or the body is no JSON object |
| `401`, `403`, `503` | the gate's, and the `503` of a Core that is asked about the caller and has no answer |
| `404` | nothing is there, or the conversation is another caller's |
| `409` | it is there, and what is asked can't be done as things stand |

The words are the service's own, a name in brackets such as `[not-a-file]` among them, so that a tool can
hand them on whole.

## The projects

`GET /project` reads one by `ProjectReadService` (`backend/app/services/project_read_service.py`): what the
list says of it, whether it is archived, its two switches, its members, how far its plan is, its open work
and how many items it has open. Of a finished project the switches are those that it finished with. No
task's text, no note and no file's content is in it.

**`work` is every open work item**, Pilot's own jobs too, each as the call on that one says it, but for its
documents. So work that was stopped or failed is there, and work that a usage limit cut off and that Pilot
carries on by itself. `state` tells them apart.

**`open_items`** counts what [the head](projects.md#reading-them) counts: neither the opening nor work whose
session runs, starts or is held. Work between two of its turns is counted, though its `state` is `running`.

A `kind` of `GET /project-items` that there isn't is a `400` that names those there are. An item's `path` is
what `GET /files/text` takes, and is null where it has no file.

### The start of a project

`ProjectCallService.start` (`backend/app/services/project_call_service.py`) makes the draft and sends the
brief, as [a start by a call](projects.md#changing-them) does. `person` is the handle of the person it is
for, who is a member from the start, and a handle of nobody's is a `404`. `unattended` is a `409` where the
project would have no member, and what else refuses that start refuses this one. Each call starts a project,
one with the same words as the last too.

## A work item as it stands now

It is named by its project and its number there, or by a link alone: its own, or that of its session log,
`/projects/<folder>/sessions/<id>`, as [`find_work`](data-tools.md#where-a-row-leads) hands it out. Either link
is taken in full or as its path. A link or a number of something else is a `409` that says what it names, and
a link that is none of this stage's a `400` (`WorkItemService`,
`backend/app/services/work_item_service.py`).

Where it stands comes from `WorkNowService` (`backend/app/services/work_now.py`), which reads the [status that
its line on the timeline shows](work.md#its-status), for any number of work items at once:

| `state` | What it is | `since` | `why.code` |
|---|---|---|---|
| `queued` | its start waits for its turn | when that hold began | `slot`, with how many run; `queue`, behind another job of its project; `conversation`, behind another run on its conversation; none once nothing is before it |
| `held` | something else keeps its start, or its turn stopped halfway and Pilot has still to carry it on | when that hold began, else the end of its turn | `week_halt`, `five_hour_halt`, `paused`, `store_update` or `controller_unreachable`; `usage_limit`, with `until`; `waiting_for_pilot`, where nothing that has a name keeps it any more |
| `running` | it starts or runs, or is between two of its turns | its start | none |
| `waiting_on_person` | its run is over, and a document of it is a person's, to answer or to close | when the first of those documents' asks came to them, but not before the end of its turn | none: its documents say it |
| `stopped` | it was stopped | when it was | `stopped_by_person` or `stopped_by_pilot`, with `by`; `environment_stopped`, `environment_deleting`, `environment_gone` or `environment_error`; `week_halt`, `five_hour_halt` or `usage_limit`; `store_update`; `interrupted_outside_pilot`, where nobody whom Pilot knows of did it |
| `failed` | its start or its turn failed | the end of that turn | `error`, with the words of it |
| `done` | in any other way | when it was done | its done cause, with who closed it |

- **Work that is `held`, `stopped` or `failed` always has a why**, and work that a usage limit cut off is
  never said to run.
- **`until`** is there only where held work waits by the clock: for the `reset` that its run named, or for
  Pilot's next try, `retry`. One of Pilot's own usage halts has no time, since it goes by the next reading of
  the usage and by an overrule ([`usage.md`](usage.md)).
- **`carried_on`** says that Pilot carries it on by itself, its nudge owed. That can be so of work that was
  stopped at a usage halt or failed at a limit too. A job that the store's update stopped isn't carried on:
  Pilot places a new one in its stead ([`store-update.md`](store-update.md)).
- **`steps`** are as the run gave them (D159), and **`time_left`** is there for running work alone, its
  minutes [rounded as the badge has them](progress-and-debrief.md#the-time-it-still-takes) and null where
  the badge shows no number.
- **`documents`** are the open ones that its run registered, a done work item's too. The last run on a
  conversation has those of the runs before it as well. One with nothing left to answer is there, since it
  stays open until a person closes it.
- **An ask's `holder`** is `pilot`; `person`, the one its document is for; or `member`, any member, where the
  document is for nobody. `since` is when the ask came to them from Pilot, or the end of the run's turn where
  it was a person's from the start. It is null while Pilot has it.

## The files

They are the projects' files as the record has them, an archived project's too, read by the same functions as
[by the old routes](projection.md#read-by-path) (`TreeReadService`): the same order, the same patterns, the
same limits and the same words for a refusal. `GET /files/text` takes a link to a thing too, and reads the
file that has it.

**The text is a list of lines**, each as it stands in the file without the newline that ends it, and the number
of the first. Where no line was read, that is the number where they would begin. A whole file of more than
128 KB is refused. A range and the last lines are cut at 2,000 lines and at 128 KB, which are measured on the
lines each under its number, as the old route gives them.

## The conversations

They are [the conversations](conversations.md) that a session outside Pilot has with it, by the same service
as the old routes (`ConversationCallService`, `backend/app/services/conversation_call_service.py`). One answers
the service and the environment that opened it, and to anybody else it is a `404`.

- **A call that names no environment** starts none, a `400`, lists none and finds none.
- **A start answers with the first turn under way.** Whoever waits for Pilot asks `GET
  /pilot-conversations/<id>` until `running` is false, and then the reply. While a turn runs the reply is
  `running`, with the text so far.
- **A message whose send failed** is in the conversation all the same, so it is a `201` too, with the `error`
  in it.
- **The UI's nginx gives these calls 300 seconds**, where a call under `/api/` has the 60 that nginx has
  by itself, but for [two of the dashboard's](dashboard.md#the-bounds) (`frontend/nginx.conf`, pinned by
  `frontend/src/nginx.test.ts`). A message is answered once KubeCoder has taken it, and an interrupt or an
  end waits for one that is on its way in the same conversation.

## The description

These calls have an OpenAPI description of their own, at `/api/projects/docs/external/openapi.json`, with its
pages at `/api/projects/docs/external`. Anyone may read it. It is committed as
`backend/openapi-cache/external.json`. The rest of the API is in the description beside it, `openapi.json`, from
which [the page's client](change-rules.md#the-apis-addresses) is made, and neither has a route of the other's.

`external_api` makes it (`backend/app/utils/spectree_config.py`): it describes the routes that it validates and
no others. It has a value that a call doesn't take refused in the envelope above, where the validator by
itself answers a bare list.

`scripts/regenerate-openapi.py` writes both files, and `backend/tests/test_openapi_cache.py` is red while one
is stale.

## A new call

- **Its shapes** go into a module of [the client package](client-package.md), and the route takes and returns
  them.
- **Its route** goes into a module of `backend/app/api/external/`, on a blueprint that `__init__.py` there
  registers, under `@external_api.validate`. The gate is over it by that.
- **Its address** is a new one and a line in `SERVICES` of `backend/tests/api/test_addresses.py`, which is red
  without it, and red where two routes have one address. An address that another call ever had isn't free,
  since a program may still ask there: `/api/projects/items` is such a one.
- **Its method** goes on `Projects` in the package, with its proof in `backend/tests/test_client_package.py`.
- **Its description** is written again by the script above.

## Testing it

The tests are in `backend/tests/api/external/`, a file for each kind of call, on tokens that [the suite's real
Core](sign-in.md#testing-it) gives:

- **`test_gate.py`** takes the routes off the app and calls each as everybody who is kept out and as a service
  that is let in, so a new one is held to it without a line.
- **What the old set of tools says can be said from the new answers.** `old_tools()` and `answer_of()`
  (`support.py`) run a tool of `pilot-projects` on the old routes of the same record, and the test makes its
  words from the new answer.

Where a work item stands is pinned in `backend/tests/services/work_now/`, every state of a Session with its
item open and done among it, and how one is found, with its documents and asks, in
`backend/tests/services/test_work_item_service.py`. `test_project_read_service.py`, `test_project_call_service.py` and
`test_conversation_call_service.py` beside it have the other three services, and
`backend/tests/api/test_calling_session.py` the two headers.
