# The KubeCoder controller

Pilot works the KubeCoder fleet through its controller's API, under a named client credential. It
creates environments of its own from a repository for its work items, takes, renames, resets and
deletes them, starts and stops environments, drives headless Claude Code sessions in them, reads and
writes their files, and follows the fleet on the controller's `/stream`. This page is the client,
the outage, the fleet stream's consumer, the environments started on demand, the upkeep sweep that
stops them, Pilot's own environments, the pool's and the store, the room made at the node's cap,
the index of where each repository of the fleet sits, and the fake the suites run against. The sessions the client drives are
[`sessions.md`](sessions.md), and the threads it all runs on [`jobs.md`](jobs.md).

## The client

`ControllerClient` (`backend/app/services/controller_client.py`) is the container's
`controller_client` singleton, built at the server's start when `CONTROLLER_URL` is set
(`start_controller_client`), whether Pilot has a store or not ([the store](#the-store)). Every call
carries `Authorization: Bearer <CONTROLLER_TOKEN>` and verifies the controller's certificate
against `CONTROLLER_CA_FILE` when that is set, and against requests' own trust otherwise.

| Call | The controller's route |
|---|---|
| `list_environments()` | `GET /environments`: the environments, and those it could not describe (`unprojectable`) |
| `get_environment(env_id, wait=None, wait_ms=3_600_000)` | `GET /environments/<id>`; with `wait` (`ready` or `settled`), held until it is there, reads `error`, `stopped` or `deleting`, or `waitMs` runs out |
| `start_environment(env_id)` | `POST /environments/<id>/start`, without `wait`: a `StartOutcome(environment, started)`, `started` true on `202` (this call scheduled the bring-up) and false on `200` (it was running) |
| `stop_environment(env_id)` | `POST /environments/<id>/stop`, which takes no `wait`: the environment, `stopping` on `202`, `stopped` on `200` |
| `create_environment(repo, name=None)` | `POST /environments {repo, managed: true, name?}`, without `wait`: the environment, `provisioning`, its env id given before its bring-up ends in a running pod; `managed` makes it a managed environment of Pilot's client |
| `reset_environment(env_id)` | `POST /environments/<id>/reset`, without `wait`, of a `stopped` environment only: its folder cleared and its bring-up run again, answered `starting`, ending in a running pod as a start does |
| `restart_environment(env_id, wait, wait_ms=3_600_000)` | `POST /environments/<id>/restart`, held with `wait` (`ready` or `settled`): the running environment onto a new pod, its manifest and images read afresh. A `RestartOutcome(environment, answered)`, `answered` read off the answer's `KubeCoder-Wait`: true when `environment` is the new pod's bring-up's, there or come to rest, false when the wait ran out first, `environment` then perhaps the old pod's; any other header value raises `ExternalServiceException`. A refusal before the stop leaves it running: `409 conflict` for one not running, `409 admission-blocked`, `422 validation-error` |
| `image_drift(env_id)` | `GET /environments/<id>/image-drift`: an `ImageDrift(stale, unchecked)` of the pod's images, each `{kind, name, image}`, `kind` `container` or `image-volume`: `stale` those whose tag resolves to another digest than the pod's, `unchecked` those the registry did not answer for; both empty while it has no pod |
| `timer_run_environments()` | `GET /timers`: the env ids the controller's timers' runs in flight have picked, every project's |
| `rename_environment(env_id, name)` | `POST /environments/<id>/rename {name}`; a blank `name` clears it |
| `delete_environment(env_id)` | `DELETE /environments/<id>`, `202`; one already gone, answered `404`, is deleted |
| `read_file(env_id, path)` | `GET /environments/<id>/file?path=<path>`: a `FileContent(data, sha256)`, the raw bytes and their `KubeCoder-Content-Sha256` |
| `write_file(env_id, path, data)` | `PUT /environments/<id>/file?path=<path>`, the raw body, `204`: the file overwritten whole, or created with the folders it needs, and the SHA-256 of what was written; it sends no `expectedSha256` |
| `delete_file(env_id, path)` | `DELETE /environments/<id>/file?path=<path>`, `204`; nothing at the path, or no such environment, answered `404`, is deleted |
| `list_folder_files(env_id, path)` | `GET /environments/<id>/files?path=…&offset=…&limit=1000`, page by page and folder by folder: every file under the folder, its subfolders' included, in path order, each named through the folder as given, so a link under it is followed as a read follows it |
| `create_headless_session(env_id, HeadlessCreateRequest)` | `POST /environments/<id>/sessions/headless`; a field left None is not sent, its box among them (below) |
| `send_message(env_id, name, message)` | `POST /environments/<id>/sessions/headless/<name>/messages`, `202`: the session is busy with the turn |
| `interrupt(env_id, name)` | `POST /environments/<id>/sessions/headless/<name>/interrupt` |
| `end_session(env_id, name)` | `DELETE /environments/<id>/sessions/<name>`; ending one already gone does nothing |
| `get_session(env_id, name)` | `GET /environments/<id>/sessions/<name>`: the status snapshot, its `status`, `turn` and `session_id` |
| `get_session_holding(env_id, name, conversation_id)` | `get_session`, answered only while the name holds a headless session of the conversation `conversation_id`, any headless one for None; one holding another conversation or none, or an interactive session, raises `ControllerProblem` `not-found`, as a session gone does: KubeCoder gives a name its session's end or its environment's restart freed to the next create, and a send names no conversation |
| `list_sessions(env_id)` | `GET /environments/<id>/sessions` |
| `read_log(env_id, name, head=None, tail=None)` | `GET /environments/<id>/sessions/headless/<name>/log`: the condensed log's lines |
| `open_response_stream(env_id, name, offset, wait_ms=None)` | `GET /environments/<id>/sessions/headless/<name>/response?format=raw&offset=<n>` |
| `open_fleet_stream()` | `GET /stream` |
| `probe()` | `GET /readyz`, `200`: the gate's probe (below), with a 2 s timeout |

**The box.** A headless create is boxed when it sets `sandbox` true, `sandbox_read_only_cwd`, or a
non-empty `sandbox_writable_dirs` (sent as `sandbox`, `sandboxReadOnlyCwd`, `sandboxWritableDirs`;
false and an empty list are no box). Every turn of a boxed session runs in a kernel-enforced write
scope: `$HOME`, `/tmp`, the cwd, unless `sandbox_read_only_cwd` makes it a read-only root, and each
listed folder, an absolute path of an existing folder, are writable, and every other mount is
read-only; a write outside it fails. The box is built again at each turn's
spawn, so a turn one of whose folders is gone since the create fails there ("spawn failed: sandbox:
scope root <root>: …"), and never runs unboxed. The brain's sessions are boxed
([`sessions.md`](sessions.md)); a work item's are not.

`ControllerEnvironment` holds what Pilot reads of an environment: `env_id`, `name`, `managed_by`
(the client a managed create recorded), `repo`, `status`, `pod` (`started_at`, its `startedAt`, none when unreported; `restart_count`,
`restart_reason`; none while stopped), `setup_running`, `exempt`, its
`capabilities.capacityExempt.enabled`: the environment stands outside its node's cap, `mode`, text,
`normal` for a pod composed from the environment's own `.kubecoder/config.yaml` or `recovery` for
one composed from KubeCoder's floor, a stopped environment keeping its last bring-up's, and
`last_env_activity`, KubeCoder's last use: the read's own instant while a window, an SSH or SFTP
session or a Claude turn is in it, else the newest use KubeCoder recorded, None while it recorded
none. A `state` frame carries the last use as of that frame, which moves only when use starts or
ends, so a read of it now is the list or the environment's own read. Both fields are required on
the wire. A pod's `started_at` is its identity: a container's restart in it leaves it as it is, and
a new pod has another. `repos`, required on the wire too, is every repository the environment
declares, at least one, each a `DeclaredRepo(url, dir, shared)`, KubeCoder's `ref` beside them
unread: its own first, at `/work/<Name>`, then the extras its `.kubecoder/config.yaml` lists, in
their order, each `url` as the file writes it and `dir` the checkout's absolute folder in the pod,
`shared` the project's one clone, mounted into each of its environments. One whose manifest cannot
be read, in `recovery` mode among them, lists its own alone; KubeCoder reads the manifest on disk at
each read, so after an edit it may list what the pod has not cloned yet.

**Failures.** An answer of `404 not-found`, `409 conflict`, `409 name-conflict` (a name the
fleet holds already: KubeCoder's names are unique across it), `409 session-busy`, `409
admission-blocked` (the node at its cap), `403 namespace-not-whitelisted` (a repository whose owner
the controller does not take), `422 validation-error` (a boxed create's too: a listed folder that
is no absolute path of an existing folder, a cwd that does not exist, or a read-only cwd that is
itself a writable root), `409 capability-unavailable` (a boxed create on a pod composed without the
sandbox profile, until the environment is restarted) or `502 worker-unreachable`, as problem+json
of that type, raises `ControllerProblem`, whose `problem_type` its callers switch on; so do the file
routes' `503 environment-unreadable` (the controller cannot read the environment off its share, its
"try again"), `403 path-outside-work`, `409 not-a-file` (a folder given to `read_file`, a FIFO or a
socket), `409 not-a-directory` (a file given to `list_folder_files`) and `413 file-too-large` (past
`FILE_SIZE_CAP`, 16 MiB each way). Its `cause` reads `the controller answered <status> <type>:
<title>; <detail>`, the controller's reason whole. The file routes answer from the environment's
share, never through its pod, so a stopped environment's files are read, written and deleted too;
a path outside `/work` is refused, and so is a write or a delete while the controller brings the
environment up, resets or deletes it (`409 conflict`). A call the controller does not
answer, a connection error, a timeout, or a 5xx without the controller's own problem+json (an
ingress's page in front of it), raises `ControllerUnreachable` and turns the outage on (below). Any
other failure, another status or an answer that does not parse, raises a plain
`ExternalServiceException`. Both are one too, so a request that lets any of them through is
answered `502`. A call waits 10 s to connect and 30 s for its answer, plus the wait it asked for.

**The streams** are `ControllerStream`s, iterated once: `with client.open_…() as stream: for frame
in stream`. A stream silent for 60 s (`STREAM_READ_TIMEOUT_SECONDS`; the controller's keepalive is
every 20 s), a transport error, or a server that ends the stream before its terminal frame raises
`ExternalServiceException`; a stream that drops once its call was answered turns nothing on. `stream.close()`, from any thread, wakes a read blocked on it, and the
iteration ends without raising.

- The response stream's frames: `RawFrame(offset, line)`, a line of the session's raw file as
  `claude` printed it, verbatim, blank and non-JSON lines included, and `offset` the byte offset
  after it, which resumes the stream after the line; `ResultFrame(turn, result, is_error,
  interrupted, payload)`, the worker's end of the turn, which carries no offset; and, with
  `wait_ms` only, `IncompleteFrame(status)`. The stream is opened after the send's `202`: the
  controller holds a turn's result until the next send, so a stream opened before it delivers the
  previous turn's.
- The fleet stream's frames: `StateFrame(environment)`, a `ControllerEnvironment`, or a
  `ReportedEnvironment` for one in a status Pilot does not know, `GoneFrame(env_id)`,
  `SessionsFrame(env_id, sessions)`, an environment's whole session set, each a `SessionView`
  (`name`, `title`, `state`, `mode`, `working`, `session_id`), or a `ReportedSession` for one in a
  state or a mode Pilot does not know, and `UsageFrame(reading)`, the subscription's usage as the
  controller's poll last read it, a `ControllerUsageReading` (`taken_at`, `stale`, `stale_reason`,
  text, `windows`, each `{window, share, resets_at}`, a `ReportedUsageWindow` for a code Pilot does
  not know), which the controller sends first on every connect and then at each change of anything
  but `takenAt` ([`usage.md`](usage.md)). Each `Reported…` model is its strict twin's base, the
  closed set's field widened to text: the stream and its connect's list parse into the strict model
  first, else into it, and a frame neither takes, malformed in any other way, fails the parse. The
  REST calls, `get_environment`, the starts and stops and `list_sessions` among them, keep their
  strict models. The other channels' frames are not Pilot's and are skipped unread.

**Readiness.** The client registers the `controller` check, not critical, on the controller's own
`/readyz`, with a 2 s timeout. That route asks for no bearer, so the check shows that the
controller answers, not that the credential works; the fleet stream's connect shows that. The check
turns no outage on.

## The outage

`ControllerOutage` (`backend/app/services/controller_outage.py`) is whether the controller answers,
as this process last met it: the process's own state, never a row, off in a fresh process, so each
pod of a roll holds its own. It turns **on** at a call the client raises `ControllerUnreachable`
for, any call, and while the fleet stream is down, its open failing or its drop (below). It turns
**off** at the fleet stream's reconnect, and at the probe's answer while the fleet stream is up. A
5xx that carries the controller's own problem+json, `502 worker-unreachable` among them, is the
controller answering about one environment or one call, and turns nothing on (D035): a relay meeting
one runs again with backoff, and a start meeting one fails ([`sessions.md`](sessions.md)). The
controller's own `/readyz` `503` is JSON, not problem+json, so the probe reads it as unreachable.

**The probe** is the timer `controller-probe`: while the outage holds, `probe()` each tick, whose
`200` turns it off unless the fleet stream is down; one that fails logs at debug and keeps it on.

While it holds, the gate holds every start ([`sessions.md`](sessions.md)); a running turn's relay
passes no gate and re-polls as it would. Each turn of it logs `The controller is unreachable:
starts are held` or `The controller answers again: held starts go on`, and its listeners run in
the thread that turned it, the thread of the controller call that met it, which may hold a
connection of the pool and a row's lock across that call, so a listener opens no session there:
the start service releases the held starts at the off, and `ConditionService`
(`backend/app/services/condition_service.py`) starts its loop `conditions` ([`jobs.md`](jobs.md)),
whose run, `tell()`, tells its own listeners, the alarms' reconcile among them
([`notifications.md`](notifications.md)), then sends the conditions to the browsers, the gold
bar's (`GET /api/conditions`, [`ui.md`](ui.md)). A turn during the loop's run has it run once more,
so a blip's two turns may be told as its last alone, the state that stands. A listener subscribes
with `ConditionService.subscribe(listener)` and runs in the thread that told: the loop
`conditions` for the outage's turn, and for a halt's and the store update's turn the thread that
told after its commit.

## The fleet stream

`FleetConsumer` (`backend/app/services/fleet_consumer.py`) is the job `fleet`, its one loop started
by its reconcile at STARTUP. On every connect it opens `/stream`, then lists the environments,
applies the list, and then the frames in order: the state channel opens with no snapshot, and a list
applied after a `gone` frame would bring the departed environment back. A drop raises, and the
supervisor connects again with backoff, from 1 s doubling to 30 s. A failure to open or a drop
turns the outage on and holds it on; a connect's list applied turns it off.

It hands each `usage` frame, the connect's first among them, to `UsageService.receive`
([`usage.md`](usage.md)). It keeps the Environment rows Pilot has current, and creates none. A report sets `name` (the
environment id while the controller has none), `last_state` (the controller's `status`),
`last_seen_at` (when Pilot applied it) and `exempt`, and clears `stop_due_at` when it reports the
environment exempt. A `gone` frame sets `last_state` `gone` alone, as does a connect's list for a
row it neither describes nor names as unprojectable. In memory it keeps each environment's latest
state and session set, `environment(env_id)` and `sessions(env_id)`, each None while the stream is
down and for an environment it has not reported;
a value Pilot does not know in a closed set the stream parses, an environment's status, a session's
state or mode, a usage window's code, is logged and never fails the stream, its connect or the
outage: such an environment's row takes the controller's word as its `last_state` and is not
marked gone, so no start takes it (below), and `environment(env_id)` gives none for it (`Environment
<id> is in a status Pilot does not know: <status>`); such a session stays in its set as reported,
the watchdog reading only its name and `working` (`Session <name> of environment <id> is in a state
or a mode Pilot does not know: <state>, <mode>`); such a window is left out of the reading
([`usage.md`](usage.md)); the relays' watchdog reads them
([`sessions.md`](sessions.md)). It writes no Session, and of the claim (below) only `stop_due_at`,
which a report of the environment exempt clears.

The gauge `pilot_fleet_stream_connected` is 1 while the stream is open, and each connect logs
`Fleet stream connected; <n> environments listed`.

## Environments on demand

Pilot's environments are worked by four modules in `backend/app/services/`: the core,
`EnvironmentService` (`environment_service.py`), which every use shares, the managed create, the
claim, the start, the settle, the reset and the restart, and the claim's deadline; the pool,
`EnvironmentPool` (`environment_pool.py`), and the store, `EnvironmentStore`
(`environment_store.py`), each a use of Pilot's own ([below](#pilots-own-environments)); and the
room made at the node's cap, `EnvironmentRoom` (`environment_room.py`, [below](#room-made-at-the-nodes-cap)).
The upkeep sweep stops them ([below](#the-upkeep-sweep)).

Pilot stops what it started, under its claim, at the claim's stop; outside its claim it stops the
store at its update, whose reset stops it first ([`store-update.md`](store-update.md)), an idle
environment nobody holds (the idle stop), and one to make room at the node's cap. The claim is
`server_started_at`, set when Pilot's own start, create or reset scheduled the bring-up, and
`started_pod_at`, the `pod.startedAt` that bring-up settled on. On an environment Pilot did not
create, the claim holds only the pod its start brought up, and the claim's stop stops one only while
it still runs that pod; on one of Pilot's own every pod is Pilot's, and the claim holds whatever pod
runs there. The claim ends with its deadline: `end_claim` clears `server_started_at`,
`started_pod_at` and `stop_due_at` together.

- `ensure_environment(db, env_id)` makes the Environment row from the controller's own report on
  Pilot's first touch of the environment, in the caller's transaction. A row a report has reached
  is left as it is, and the controller is not asked. A row no report has reached, with no
  `last_seen_at`, takes the report as a missing one would (D260): a transcript's publication or a
  conversation's opening wrote it, named by its id and not exempt
  ([`collection.md`](collection.md#a-publication), [`conversations.md`](conversations.md)).
  `start` makes its row through it, the sync's gate, a brain session's start and the
  store's update the store's ([`sync.md`](sync.md), [`chats.md`](chats.md)), and the MCP surface `pilot-store`'s copy of
  outside material its source's ([`mcp.md`](mcp.md)). `ensure_reported(db, env_id)`, which a placement by
  name calls, asks the controller whether Pilot has the row or not, and writes the report the same
  way, into a missing row or one no report has reached; it locks no row a report has reached. The
  controller's `404` raises `ControllerProblem` `not-found`.
- `CallerEnvironmentService.name(env_id)` (`backend/app/services/caller_environment_service.py`)
  names the environment a call to `pilot-projects` came from, for its draft's brief
  ([`projects.md`](projects.md)): its Environment row's name, else the name the controller reports,
  else the id itself, for an environment neither knows, one the controller reports without a name,
  and any while no controller is configured or the controller does not answer. It writes no row, and
  no call is refused for where it came from. A conversation's opening writes one
  ([`conversations.md`](conversations.md)): `reported(env_id)` asks the controller, before any lock,
  for an environment Pilot has no row of, and `row(env_id, report)` writes the row from the report,
  else named by its id, and leaves one that exists as it is; the fleet stream keeps it current. A
  placement by name writes its environment's row from the controller's report alone, and refuses
  one the controller does not have ([`sessions.md`](sessions.md)).
- `create(repo, name) -> ControllerEnvironment` creates an environment of Pilot's own from `repo`,
  `owner/Name`, named `name` exactly or with no name, a managed one of Pilot's client, without
  `wait`: its answer, `provisioning`, carries its env id before its bring-up ends in a running pod.
  A `409 name-conflict`, the fleet holding the name, is raised as it came; the pool's create
  labels a name the fleet holds (below). `record_created(db, created, repo, use)` writes its row,
  Pilot's own of that use, its claim taken from the create's `202`, its pod unknown until its
  bring-up settles (`Created environment <id> from <repo>, <use>`). A create whose answer was lost
  before its row costs an environment no rule deletes, listed under Pilot's client at the
  controller.
- `start(env_id) -> ControllerEnvironment` brings the environment up and waits until it settles.
  The `start` goes without `wait`, since only then does its answer say whether this call
  scheduled the bring-up: on `202` it commits `server_started_at`, `started_pod_at` none until it
  settles (`Started environment <id>`); on `200` it sets nothing (`Environment <id> was running
  already`). Then `settle(env_id)`, the single `GET` with `wait=settled`, held up to an hour, whose
  pod settles the claim: a claim with no pod yet takes the settled one, the `202`'s, or that of a
  bring-up cut between its `202` and its settle and run again; one with no pod yet ends where the
  environment came to rest (`running`, `error`, `stopped`, `deleting`) with no pod of known start;
  a claim on another pod ends on an environment Pilot did not create, and takes the pod it reads on
  one of Pilot's own. A wait run out before a pod leaves the claim without one. Then it arms the
  shutdown timer (below). A `running` environment is returned; `409 admission-blocked` once the
  room made at the node's cap has not sufficed, or one that settled `error`, `stopped` or
  `deleting`, raises `EnvironmentStartFailed`; one still settling when the wait ran out raises
  `ExternalServiceException`; a call the controller does not answer raises
  `ControllerUnreachable`. Each of its writes is a transaction of its own. It is safe to repeat: a
  start resumed from its rows calls it as it is. A brain session's start calls it on the store,
  which is exempt and which the claim's stop never stops, so the store is started on demand.
- `reset(env_id)` brings an environment up in a tree made anew: one of the pool's for a start on a
  new conversation, and the store at its update ([`store-update.md`](store-update.md)). The one
  environment Pilot did not create that it resets is the store `STORE_ENVIRONMENT_ID` names while
  the record names none. The controller resets a `stopped` environment only, and its stop takes no
  `wait`: the stop goes first, whatever the row says, answered `200` when it is stopped already,
  and a `202`'s settle is awaited; one settled other than `stopped` raises
  `EnvironmentStartFailed` ("it settled <status> after its stop"), and one still stopping when the
  wait ran out `ExternalServiceException`. Then `POST …/reset`, whose `409 admission-blocked`, once
  the room made has not sufficed, raises `EnvironmentStartFailed` ("the controller refused its
  reset: …"). A reset ends in a running pod, as a start does, so no start follows it: its `202`
  takes the claim (`Reset environment <id>`), and `settle` awaits it. A created environment needs
  no reset, and a resume never resets: a work item that continues its conversation does so in the
  tree as its session left it.
- `restart(env_id)` brings the running environment onto a new pod, its images read afresh, for the
  store's refresh ([`store-update.md`](store-update.md)): one `restart_environment` with
  `wait=settled`, since without it the answer is the old pod's snapshot. The claim is checked
  against the pod it settles on as `settle` checks it. An answer whose wait ran out raises
  `ExternalServiceException` ("the wait for its new pod ran out"), and so does a new pod settled
  other than `running`, and the controller's refusal, `409 conflict` for one not running
  (`Restarted environment <id>`). It asks for no room at the node's cap: KubeCoder admits the
  restart of an environment exempt from the cap, as the store is.

**The shutdown timer.** `stop_due_at` is the deadline at which the claim's stop stops an environment
Pilot started.

- `arm_shutdown_timer(db, env_id)` sets it to now plus `ENVIRONMENT_STOP_AFTER_SECONDS`, renewing
  one already set, when the claim's stop may stop the environment (`claim_stoppable`):
  `server_started_at` set, not exempt, neither the store nor the one a create replaced, and no
  Session `running` or `starting` there. It reads the Sessions under the Environment row's lock, so
  of two Sessions whose turns end at once, the later call arms it. It runs after a bring-up's wait
  has answered, whatever the environment settled to, after a turn's end commits, when a session
  start fails, and when a Session there is stopped ([`sessions.md`](sessions.md)).
- `clear_shutdown_timer(db, env_id)` clears it, under the same lock, in the transaction that makes
  a Session there `running` or `starting`.

Only the core writes the claim; the fleet consumer never writes `server_started_at` or
`started_pod_at`.

## The upkeep sweep

`EnvironmentUpkeep` (`backend/app/services/environment_upkeep.py`), the container's
`environment_upkeep`, is one timer, `environment-upkeep`, over the environments Pilot may stop, a
rule per kind:

| Kind | Rule |
|---|---|
| under Pilot's claim: the pool's, and one a placement by name started ([`sessions.md`](sessions.md)) | the claim's stop, `claim-stop`, every round |
| the store | never stopped; restarted when its images drift, `store-refresh`, every hour ([`store-update.md`](store-update.md#the-stores-refresh)) |
| managed by another client, or exempt | never touched |
| any other running one Pilot does not hold | the idle stop, `idle-stop`, every 5 minutes, while `ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` is set |

A rule registers itself on the sweep when it is built, before STARTUP,
`register_rule(name, run, every=None)`: run at the sweep's first round, then once `every` has
passed, on a clock that only moves forward, or at every round without it. A round runs the rules
that are due in their registration order, `claim-stop`, `idle-stop`, `store-refresh`, each on the
timer's database session, committed after it. A rule that raises is rolled back, logged (`Upkeep
rule <name> raised`) and counted, and the rules after it still run: a claim's stop the controller
refuses raises at every round until the environment is gone, and would otherwise starve every rule
after it. `pilot_environment_upkeep_rule_runs_total{rule, outcome}` counts each rule's runs, `ok`
or `error`.

**The claim's stop**, `ClaimStop` (`environment_claim_stop.py`), takes each overdue row in order of
its deadline `FOR UPDATE SKIP LOCKED`, so a row another process's round holds is skipped, and checks
it again: still overdue, and one the claim's stop may stop (`claim_stoppable`). A claim with no pod yet is kept
while a Session `held` or `starting` there waits to resume its start. On an environment Pilot did
not create, a claim with no pod ends with no stop and no call (`Environment <id> has no pod of
Pilot's start: its claim, due <iso>, ends with no stop`). Otherwise it reads the environment afresh,
with no wait: a `404` clears the deadline (`Environment <id> is gone: its shutdown, due <iso>, is
cleared`); on one Pilot did not create, a pod gone, another's or with no `startedAt` is left running
(`Environment <id> no longer runs the pod Pilot's start brought up: its claim, due <iso>, ends with
no stop`); one someone is in now is left overdue, its claim kept, for a later round (`in_use_now`:
its last use reads within 60 s of the read, a window, an SSH session or a Claude turn there making
it the read's own instant, the margin taking in the second's truncation and the two clocks' skew);
any other is stopped, one of Pilot's own whatever pod runs there (`Stopped environment <id>, due
<iso>`; a `404` on the stop, `Environment <id> is gone: …`). Each of these but the wait ends the
claim, one commit per row. A refused stop, or a read that fails but for a `404`, raises, and the
rows after it wait for the next round. Then it arms every environment Pilot started that has no
deadline, is not exempt and where no Session is `running` or `starting`, as
`arm_shutdown_timer` arms one, so an arm a restart lost is made within a round (`Armed the shutdown
of environment <id>, due <iso>`). The rule reads the Sessions as committed.

**The idle stop**, `IdleStop` (`environment_idle_stop.py`), is registered only while
`ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` is set; unset, the backend's start logs `The idle stop is off:
ENVIRONMENT_IDLE_STOP_AFTER_SECONDS is unset`. Every 5 minutes it reads the fleet's list, whose last
use is as of the read. Of each environment `running` there, not exempt, neither the store nor the
one a create replaced, whose last use, KubeCoder's, is set and at least the threshold old, and whose
pod's start, where the list gives one, is the threshold old too, it stops the one in its reach:
Pilot does not hold it (`pilot_holds`: no claim of Pilot's there, and no Session `running`,
`starting` or `held` there, read under its row's lock where Pilot has a row, a row another
transaction holds counting as held), and no other client manages it, its `managedBy` null or its
row one of Pilot's own. One of Pilot's own that another client starts again once the
claim's stop has stopped it takes no claim, so the shutdown timer is never armed on it: it is in the
idle stop's reach, and stopped once it has stood unused for the threshold (D322).
KubeCoder records no use at a start, so the pod's start counts with its last use (D323): an
environment last used days ago that someone starts outside Pilot, from KubeCoder's UI, `kc`, the
fleet tools or a KubeCoder timer's run, stands the threshold from its start before the idle stop
reaches it, where it would otherwise be stopped at the next round, before anyone is in it. A new pod
delays the stop the same way; a container's restart in the same pod moves nothing. The room made at
the node's cap keeps its order by KubeCoder's last use alone.
Just before the stop it reads the environment's sessions: one `working` leaves it running
(`Environment <id> idle since <iso> is left running: <names> working`), and so does a read the
controller refuses. Each stop is logged (`Stopped idle environment <id>, last used <iso>`; a `404`,
`Environment <id> is gone before its idle stop`), counted in `pilot_environment_idle_stops_total`,
and recorded nowhere. A refused stop but a `404`, or a controller that does not answer, ends the
round, and the next reads the list afresh. An environment Pilot has no row of holds no Session of
Pilot's, and is stopped with no lock.

## Pilot's own environments

An environment is Pilot's own while its row has a use, `use_code`, `pool` or `store`, which the
server's create sets with `server_created_at` and `repo`, the repository it was made from, and
which never changes ([`record.md`](record.md)). Pilot knows its own from its rows; the create also
makes it a managed environment of Pilot's client at the controller, its `managedBy`, by which the
controller's list filters. Each use is a module of its own, the core's create, start, reset and
claim beneath both.

### The pool

`EnvironmentPool` (`environment_pool.py`), the container's `environment_pool`: the work
environments the server creates from a repository for its work items, of use `pool`, placed by
that repository ([`sessions.md`](sessions.md)). Pilot takes, renames and deletes only the pool's:
never an operator's environment of the same repository, nor the store, whose use keeps it out of
every rule below. An environment a work item was placed in by name, the pool's or not, its start
starts where it is stopped and leaves as it stands, and while that work is under way no start
takes it and the delete timer leaves it ([`sessions.md`](sessions.md)).

**Free.** One of the pool's is free while it is neither `deleting` nor `gone`, no Session there
is `running`, `starting` or `held`, nor an open work item's `stopped` or `failed`, nor `idle` an
open work item owed its nudge, whose run goes on there ([`usage.md`](usage.md)), and no document a work item's run
registered there is still open: the run's conversation goes on there once each is closed
([`round-trip.md`](round-trip.md)), and the last close's continuation names the environment from
its placement on, so it is never free between the two. A work item that shows Resume keeps
its environment for as long as it does, with no expiry: nothing takes, resets or deletes it, its
project's Archive included, since Bring back offers the Resume again (D042). A done work item's
Session holds it no more, whatever its state: one closed for good ([`work.md`](work.md)), and one
Finish closed, so that a finished project's stopped work items free theirs. The
claim's stop still stops it, and it holds no slot of the gate's ([`sessions.md`](sessions.md)).
Freedom is derived wherever it is read; no column holds it.

- `take(db, repo)`, in the start's transaction, which commits before any controller call: of the
  free environments of the repository that are `stopped`, `stopping`, or `running` under Pilot's
  claim, the most recently freed, its row locked `FOR UPDATE SKIP LOCKED` and its freedom read
  again once locked, so of two starts the later sees the earlier's Session there; its claim and its
  `delete_due_at` cleared, so that its rows say its bring-up is still to make. One in `error`,
  `provisioning` or `starting`, or running outside Pilot's claim, is passed over; with none left,
  the start creates one. `retake(db, env_id)` takes back a fresh-start Resume's own environment the
  same way, and leaves one `deleting` or `gone`, which the start lets go.

- `create(repo, slug)` creates one through the core's create, named `slug`, or on a `409
  name-conflict` the first of `slug-2`, `slug-3`, … the fleet does not hold, each refused create
  making its own room at the node's cap (below); `record_created(db, created, repo)` writes its row,
  of use `pool` (`Created environment <id> from <repo>, pool`). `stop_untaken(env_id)` stops one
  created for a start that moved on, its claim ended, while it is still free under its row's lock
  (`Stopped environment <id>, which no Session took`).
- `name(env_id, slug)` renames a taken one after the taking project as the create names one, after
  the take's commit, and sets the row's name from the answer. The name is the operator's reading
  aid: nothing of Pilot's reads it, and the env chip shows the row as it stands, so that a finished
  item's chip names the project now using that environment, or its id while it is free.
- `reclaim(db, env_id)` claims one of the pool's that has no claim, for a start that stops or fails
  before its reset, so that the claim's stop stops it.

**The delete timer.** The timer `environment-delete` (`run_delete_timer`) takes each row `FOR
UPDATE SKIP LOCKED`, a transaction each:

- an overdue `delete_due_at` on one still free is deleted, `DELETE` (a `404` counts as deleted), its
  row kept `gone`, its claim ended and its deadline cleared (`Deleted environment <id>, due <iso>`);
  one no longer free loses its deadline, nothing deleted (`Environment <id> is no longer free: its
  delete, due <iso>, is cleared`);
- then every free one with no deadline, freed since the last tick, has its name cleared at the
  controller and its `delete_due_at` set to now plus `ENVIRONMENT_DELETE_AFTER_SECONDS`, both or
  neither (`Environment <id> is free: its name cleared, its delete due <iso>`); a rename answered
  `404` marks the row `gone`.

An environment is freed by this tick's reading alone: a Session that lets one go calls nothing.


### The store

`EnvironmentStore` (`environment_store.py`), the container's `environment_store`, says which
environment the store is: the one the record names, the Environment of use `store` that is not
`gone` (`recorded_store`; at most one, `ix_environments_store`), else the environment
`STORE_ENVIRONMENT_ID` names, the hand-made store a stage ran before Pilot created its own; with
neither, Pilot has no store. Every reader asks at its use and keeps nothing: a brain session's
start ([`sessions.md`](sessions.md)), a job's or a chat's placing and a work item's grants, the
sync's gate ([`sync.md`](sync.md)), the store's update and its refresh
([`store-update.md`](store-update.md)). With no store, a brain session's start and the store's
update's reset and restart refuse with "Pilot has no store environment", and so does a place that
needs the store, a job's or a chat's.

The store the record names is the environment `pilot-store`, created from `pvginkel/PilotProjects`
by the store's update where the record names none, its row recorded of use `store` from the create's `202`
([`store-update.md`](store-update.md#the-switch)). The store it replaced, the one the setting names,
is then never started, reset or stopped by the server again: `is_a_store` names both, no work item
is placed by name in either ("it is the store's environment, where no work item runs"), the claim's
stop neither arms nor stops either whatever its claim or `exempt` reads, and neither the idle stop
nor the room made at the node's cap stops either. The pool's rules key on the use `pool`, so the
store is never taken, renamed, freed or deleted.

## Room made at the node's cap

`EnvironmentRoom.admitted(bring_up)` (`backend/app/services/environment_room.py`, the container's
`environment_room`) wraps the core's controller call in its create, its start and its reset, so
that every caller has it: a work item's start, and the store's create at its update. On KubeCoder's
`409 admission-blocked` it stops one environment, waits until that one reads `stopped`, its pod gone
and its slot with it (a settled `GET` where the stop answered `stopping`), and makes the call once
more. Nothing to stop (`Nothing to stop to make room at the node's cap`), a stop that came to rest
otherwise (a warning, `… the refused bring-up is not made again`), or a second refusal leaves the
refusal as it came: `EnvironmentStartFailed` for a start or a reset, a work item's failed start
([`sessions.md`](sessions.md)), and the raw `ControllerProblem` for a create, the store's update's
error. The hook sits at the controller call, so a retry redoes neither a start's claim nor a reset's
stop. The restart asks for none: the store it restarts is exempt.

The one stopped is, first, one of the pool's idle under the claim: of use `pool` with a deadline, the
one due soonest, its row locked `FOR UPDATE SKIP LOCKED`, one the claim's stop may stop, read
afresh `running` and nobody in it now; its claim ends with the stop. Else it is one of the operator's
that KubeCoder's timer pick would find available, read off the fleet's list: managed by no client,
`running`, its `mode` `normal`, no setup running, not exempt, neither the store nor the one a create
replaced, then no timer's run on it (`timer_run_environments`), and not held by Pilot
(`pilot_holds`); the one used longest ago first, one KubeCoder records no use of before any, then by
id. A window or an SSH session there makes its last use read now, which puts it last. Where
KubeCoder's own pick differs, by its order by name and by reading the exemption only of a stopped
one, these conditions and this order govern. Of either, its sessions are read just before its stop:
one `working` passes it over (`Environment <id> is passed over: <names> working`), as does a read or
a stop the controller refuses; a refused list or timers read ends the pick with nothing stopped. A
call the controller does not answer raises `ControllerUnreachable`, which holds a work item's start.

The picks take turns across processes, an advisory lock (`advisory_turn`, key `649`, `0`) held for a
pick and its stop alone, so that bring-ups refused at once each stop a different one; the wait for
`stopped` is outside it. Each stop is logged (`Stopped environment <id> to make room at the node's
cap, last used <iso>`, `never` for none), and recorded nowhere.

## Where each repository sits

`RepositoryIndexService.index(text=None)` (`backend/app/services/repository_index_service.py`, the
container's `repository_index_service`) answers where each repository of the fleet sits, so that
Pilot knows where to place work on a repository and where to read it. It keeps nothing: each call
is one `list_environments()`, every environment whatever its status, so a stopped one is in it, a
deleted one is gone at once, and an edited `config.yaml` shows as soon as KubeCoder reads it on
disk. Its repository is `owner/Name`, as GitHub names it, never the record's Repository, a
checkout's folder name ([`record.md`](record.md)), and its types are named apart from the record's
and the collector's.

- **A repository** is each one an environment declares: its own, keyed from its `repo` and held at
  its first `repos` entry's `dir`, and each extra, keyed from its `url`. A GitHub URL,
  `https://github.com/`, `ssh://git@github.com/` or `git@github.com:`, case-blind, with or without
  `.git` and a trailing `/`, is `owner/Name`; any other URL is a repository as written. Keys compare
  case-blind, and a repository is named in the case of the environment whose own it is, else of the
  first that holds it.
- **Its holders** are grouped by their environments' own repository, `{repo, own, environments}`:
  the group whose own it is first, `own` true, then the others by repository, case-blind. Each
  environment, in the controller's order, is `{env_id, name, status, managed_by, dir, shared}`, its
  `status` in KubeCoder's words, one Pilot does not know included. An environment that declares one
  repository twice holds it twice, each with its `dir`.
- **The index** is `{repositories, unprojectable}`: each repository `{repo, holders}`, by name,
  case-blind, and the ids of the environments the controller could not describe, in which a
  repository not answered may sit. With `text`, the repositories whose key holds it, case-blind,
  the slash included, each with all its holders; none where it matches nothing.

`GET /api/repositories` (`backend/app/api/repositories.py`), with `q` for the text, answers it to
any caller the API's sign-in gate admits ([`sign-in.md`](sign-in.md)), the projects surface's
service user among them: it is what `find_repositories` reads
([`mcp.md`](mcp.md#the-projects-surface)), and no screen reads it. With no controller configured it
is refused `409`, "Cannot read the index of the fleet's repositories because no controller is
configured"; a controller that does not answer is the client's `ControllerUnreachable`, a `502` that
turns the outage on ([above](#the-outage)), and its other failures are `502`s too: nothing old is
answered. The suites' app sets no `CONTROLLER_URL`, so a test that reads the index overrides the
container's `repository_index_service` with one built `controller_configured=True` on the fake's
client (`backend/tests/api/test_repositories.py`'s `configured`, and the OIDC app's in
`backend/tests/pilot_mcp/test_tools.py`).

## Settings

| Setting | Default | |
|---|---|---|
| `CONTROLLER_URL` | empty | the controller's base URL; empty runs the app with no controller, and a backend with `FLASK_ENV=production`, as both deployed stages run, refuses to start so |
| `CONTROLLER_TOKEN` | empty | Pilot's named client credential, a secret; with `FLASK_ENV=production` the backend refuses to start without it |
| `CONTROLLER_CA_FILE` | empty | a PEM file of the CAs that verify the controller's certificate; empty leaves it to requests' own trust, and a path that is no file fails the app's start |
| `ENVIRONMENT_STOP_AFTER_SECONDS` | 1800 | how long an environment Pilot started stands with no Session running or starting there before the claim's stop stops it; above 0 |
| `ENVIRONMENT_DELETE_AFTER_SECONDS` | 604800 | how long an environment of the pool stands free before the delete timer deletes it, 7 days; above 0 |
| `ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` | unset | how long a running environment Pilot does not hold stands unused, by KubeCoder's last use and its pod's start, before the idle stop stops it; above 0; unset, the idle stop is off |

Each deployed stage's are in [`deployment.md`](deployment.md). The dev stack runs with no controller
unless `backend/.env` sets one, as the fleet's live check does against KubeCoder's dev stage
([`slice-test-plan.md`](slice-test-plan.md) §2).

## The fake

`FakeController` (`backend/app/services/fake_controller.py`) is a WSGI app that the real client
reaches by URL. It holds environments and headless sessions with the controller's state machines,
answers with its status codes and problem+json, and serves the response stream and the fleet stream
in its SSE framing: `raw` frames with the offset as their `id:`, and the worker's `result` and
`incomplete`. It serves the file routes, a read, a write, a delete and a folder's listing, over each
environment's `files`. It serves the subscription's usage reading as a test last set it, with no
poll behind it, on `GET /usage` and as the fleet stream's `usage` frame: the first frame of every
connect, latest-wins, pushed at any change but its `takenAt`'s; a fresh fake's is `no-reading-yet`. An environment's pod has a `startedAt` from its move out of `stopped` until it
stops, in whole seconds and later than every pod's before it. It serves the create, the reset,
the restart, the rename and the delete with the controller's refusals in its order, and the list
filtered by `managedBy`, `repo` and `status`. Each environment's `repos` lists its own repository
first, `<CLONE_HOST>/<owner>/<Name>.git` (`CLONE_HOST`, `https://clone.example`) at
`/work/<Name>`, then the extras a test gave it, each with a null `ref`, none while its mode is
`recovery`. Its restart, of a `running` environment alone (`409
conflict` otherwise), brings up a new pod with a later `startedAt`, its sessions gone and its drift
cleared, held with `wait` and answered with `KubeCoder-Wait`; `GET …/image-drift` answers the drift
a test set, empty with no pod; `GET /timers` lists the timers' runs a test set. Its node's cap is a
count: an environment not exempt holds a slot while it is `provisioning`, `starting` or `running`
or has a pod; at the cap a start, a reset or a restart that would take one more slot, its own left
out, is `409 admission-blocked`, an exempt environment's never, and so is every create, counted
before any exemption is read; a stop frees its slot as it answers, reading `stopped` at once. An environment a create makes has an id minted from its
repository, lowercased, each run of other characters than letters and digits a `-`, then `-` and 6
hex digits, and `managedBy` `pilot`, the client its one credential authenticates as. A headless session takes the lowest free name, as
KubeCoder's do, from `claude-1` where KubeCoder's first is `claude`: a session's end, its
environment's restart and the loss of its pod free its name for the next create, so that a name
can come back holding another conversation. A session's conversation is the one its create
resumed, else the first one a line it plays names. Where it is simpler than the controller: a
session keeps the first conversation it is bound to, where the worker takes the last one a turn's
stream reports; an environment that is not `running` holds no headless session, `wait=settled` is `wait=ready`, the create and the reset answer at once and
take no `wait`, a stop ends as it is answered, and a delete's teardown ends as it is answered,
`deleting` then `gone`. An environment's `/work` holds files alone, with no link, a folder being
there while a file is under it; a write takes no `expectedSha256` (`422`), and a write or a
delete is refused `409 conflict` while the environment reads `provisioning`, `starting` or
`deleting`; a reset clears the tree, a stop keeps it.

A boxed create keeps the worker's rules in its order: its fields' types, then the profile, `409
capability-unavailable` "sandboxing is not enabled for this environment: …" on an environment its
verb `no_sandbox_profile` marks, which no restart clears; then its cwd and each listed folder,
`422 validation-error` "invalid sandbox scope: …" for one that is no absolute path, is not a folder
on the environment's tree or does not exist there; then a read-only cwd that is also a listed
folder. Its tree being `/work` alone, the fake checks no `$HOME` or `/tmp` root, and resolves no
link. So a boxed create needs its cwd on the tree, a file under it, as well as each listed folder.
A send to a boxed session one of whose roots is no longer a folder there is answered `202` and its
turn resolves at once, in error, its result "spawn failed: sandbox: scope root <root>: lstat
<root>: no such file or directory". A session's `box` holds its
roots, none unboxed, and its `create_body` the create's fields as sent.

- **Under pytest**, the fixture `fake_controller` serves it on a free port of 127.0.0.1
  (`ServedFakeController`, `backend/tests/support/fake_controller.py`; over HTTPS with
  `tls=invent_ca(dir)`, from `backend/tests/support/tls.py`), and `controller_client` (or
  `committed_controller_client`, for `committed_app`) makes the real client on it the container's.
  `client_of(container, fake)` does the same for any served fake, a subclass that hooks a route
  included.
- **For Playwright**, it is mounted at `/api/testing/controller/<path>`
  (`backend/app/api/testing_controller.py`), which answers `400` `ROUTE_NOT_AVAILABLE` unless the
  server runs with `FLASK_ENV=testing` on a `STAGE` other than `prd`: a backend whose
  `CONTROLLER_URL` is its own `/api/testing/controller` drives the fake with no process added.
  Playwright's backends do: `loadAppBackendEnv()`
  (`frontend/tests/support/backend-env-extensions.ts`) sets each one's `CONTROLLER_URL` so, with an
  invented `CONTROLLER_TOKEN`, which the fake checks, and no `STORE_ENVIRONMENT_ID`: each worker's
  backend has its store, `playwright-store`, put running and exempt in its fake and recorded as the
  store its record names before its first test (`recordStore()`, `frontend/tests/support/chats.ts`,
  [`chats.md`](chats.md)); the `controller` fixture drives it ([`work.md`](work.md)).

A test drives it through its verbs, in process, or over HTTP as `POST <base>/fake/<verb>` with the
verb hyphenated and its keyword arguments as the JSON body: `add_environment` (its `managed_by`,
the client that manages it, none by default, and its `extras`, each `{url, dir, shared}`, the
repositories its `config.yaml` lists beside its own), `set_extras` (an edit of its `config.yaml`:
the extras its next read lists, whatever its status, with no restart and no `state` frame),
`remove_environment`, `set_status` (`stopping` keeps
a pod's slot held), `set_exempt`, `set_mode`, `setup_running`, `last_use` (KubeCoder's last use:
`at`, None while none is recorded, or `in_use`, each read answering its own instant),
`image_drift` (`stale` and `unchecked`, until the pod is gone or replaced), `exempt_repository` (an
environment a create makes of the repository reads not exempt in the create's answer, counted
there, and exempt from then on), `timer_run` (a run of a timer in flight, on `env_id` once it has
picked one; `on=False`, over), `settle_starts` (what a start or a reset brings the environment to at
once; None holds it `starting`), `settle_creates` (what a create brings its environment to at once,
`running` by default, and that environment's starts and resets after it; None holds it
`provisioning` until `set_status`), `restart` (the pod's containers restart: its restart count moves, its sessions
go, it reads `starting` until `set_status`, and the pod and its `startedAt` stay), `recreate_pod` (a
new pod, with a later `startedAt`, its sessions gone, the environment `starting` until
`set_status`), `unreachable` (`502 worker-unreachable`), `outage` (`on`, `answer`: every call but
the verbs, `/readyz` among them, has its connection closed with no answer, `none`, which needs
werkzeug's server, or an ingress's `502` page, `ingress`, and every open stream ends; `on=False`
answers again), `capped` (with an `env_id`, that environment's start, reset and restart are `409
admission-blocked` whatever the count, unless it is exempt; with none, the node at its cap, its
`maxEnvironments` `max_environments`, else the slots held at the call, so that one stop admits one
bring-up more, and 0 a cap no stop lifts; `on=False` lifts it),
`not_whitelisted` (a create of a repository of that owner is `403 namespace-not-whitelisted`),
`no_sandbox_profile` (with `env_id`, `on`: that environment's boxed creates are `409
capability-unavailable` until `on=False`),
`unprojectable`, `serve_status` (the environment reported in a `status` Pilot may not know, in
its list, its reads and its `state` frames, one of which announces it; None its own again),
`serve_session` (the session's view reported in a `state` and a `mode` Pilot may not know, in its
list and its `sessions` frames, one of which announces it), `session_env` (the variables the session's create gave its process, by name, a
work item's `PILOT_MCP_URL` and `PILOT_TOKEN` among them, so that a check calls Pilot's MCP server as
the session does), `busy`, `play` (the lines `claude` prints, answered with their offsets), `finish`
(the turn's outcome: `success`, `error`, `interrupted`, `spawn-failure` or `ended`), `write_log`,
`publish_state`, `publish_sessions`, `drop_streams`, `usage` (the poll answered, taken at
`taken_at`, now by default: each window given a share, `five_hour` and `seven_day`, a window given
none left out, and after them each of `other_windows`, a code Pilot may not know with its share,
resetting at `five_hour_resets_at` or `seven_day_resets_at`, else where the last answer had it,
else its length past `taken_at`, a week for another code), `usage_stale` (the poll's latest call
unanswered, for a `reason`, `token-expired` by default, any but `no-reading-yet`, one Pilot does
not know among them: the last answer's figures, stale),
`controller_restarted` (every stream ends, and the reading is `no-reading-yet` until a verb sets
another; a window's reset is kept), `put_file` (a process in the environment
writes the file, whatever its status; over HTTP its `content` is text), `remove_file`, `file_text`
(the file's text, None when there is none: over HTTP a `204`), `unreadable` (the environment's read
and its file routes `503 environment-unreadable`) and `reset`, which forgets everything, an
outage, the node's cap, the refused owners, the exempt repositories, the timers, how creates settle
and the usage reading included; it is not the controller's reset route. `environment()` (its `resets` counting the resets that cleared its
folder, its `files` the bytes by path), `session()`, `sessions()` and `calls` read its state.

The turns a test plays are invented, in `backend/tests/fixtures/raw/turn_text.jsonl`,
`turn_tool.jsonl` and `turn_subagent.jsonl`, `turn_wall.jsonl`, a turn at the quota wall, and
`turn_resumed.jsonl`, a turn that carries `turn_text.jsonl`'s conversation on, and
`turn_background.jsonl`, a turn the worker holds open: the model's turn that leaves a command in
the background, its answer to the worker's nudge and the turn the command's notification starts,
read by `raw_turn(name)`, and in the browser suite by `rawTurn(name)`, with `modelTurns(name)` its
lines by the model's turns in it, each ending on `claude`'s own `result` line
(`frontend/tests/support/controller.ts`): bare `claude` lines in the shapes of its stream-json, which the fake frames as
the controller does, each `result` line with its `modelUsage` and each `rate_limit_event` with its
`unifiedWindows` ([`usage.md`](usage.md)). No line of them is a real
session's.
