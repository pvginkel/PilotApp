# The KubeCoder controller

Pilot works the KubeCoder fleet through its controller's API, under a named client credential. It
creates environments of its own from a repository for its work items, takes, renames, resets and
deletes them, starts and stops environments, starts any environment for a person, drives headless
Claude Code sessions in them, reads and writes their files, and follows the fleet on the
controller's `/stream`. This page is the client, the outage, the fleet stream's consumer, the
environments started on demand, the start for a person, the upkeep sweep that stops them, Pilot's
own environments, the pool's and the store, the room made at the node's cap, the index of where
each repository of the fleet sits, and the fake the suites run against. The sessions the client
drives are [`sessions.md`](sessions.md), the threads it all runs on [`jobs.md`](jobs.md), and what
a person sees of the fleet and does to it, the environment picker and the Environments popup,
[`environments.md`](environments.md).

## The client

`ControllerClient` (`backend/app/services/controller_client.py`; the shapes it reads and the problems it raises in
`controller_shapes.py`, its streams in `controller_stream.py`) is the container's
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
| `kill_environment(env_id)` | `POST /environments/<id>/kill`: a stop from any status, its pod deleted at once with no grace; a stop's answers and refusals otherwise |
| `create_environment(repo, name=None, managed=True)` | `POST /environments {repo, managed: true, name?}`, without `wait`: the environment, `provisioning`, its env id given before its bring-up ends in a running pod; `managed` makes it a managed environment of Pilot's client, and `managed=False` sends `{repo}` alone, an environment no client manages, the Environments popup's Create |
| `reset_environment(env_id)` | `POST /environments/<id>/reset`, without `wait`, of a `stopped` environment only: its folder cleared and its bring-up run again, answered `starting`, ending in a running pod as a start does |
| `restart_environment(env_id, wait, wait_ms=3_600_000)` | `POST /environments/<id>/restart`, held with `wait` (`ready` or `settled`): the running environment onto a new pod, its manifest and images read afresh. A `RestartOutcome(environment, answered)`, `answered` read off the answer's `KubeCoder-Wait`: true when `environment` is the new pod's bring-up's, there or come to rest, false when the wait ran out first, `environment` then perhaps the old pod's; any other header value raises `ExternalServiceException`. A refusal before the stop leaves it running: `409 conflict` for one not running, `409 admission-blocked`, `422 validation-error` |
| `schedule_restart(env_id)` | the same route with no `wait`: the snapshot before the bring-up, still `running` while the old pod goes; the Environments popup's Restart |
| `image_drift(env_id)` | `GET /environments/<id>/image-drift`: an `ImageDrift(stale, unchecked)` of the pod's images, each `{kind, name, image}`, `kind` `container` or `image-volume`: `stale` those whose tag resolves to another digest than the pod's, `unchecked` those the registry did not answer for; both empty while it has no pod |
| `timer_run_environments()` | `GET /timers`: the env ids the controller's timers' runs in flight have picked, every project's |
| `recent_repositories()` | `GET /repos/recent`: the last repositories an environment was created for, `owner/Name`, the latest first, ten at most |
| `search_repositories(query)` | `GET /repos?q=<query>`: the repositories of the owners KubeCoder takes that its fuzzy match on the owner and the name finds, `owner/Name`, the best first; none for a blank query; GitHub not answering is `502 github-unreachable` |
| `rename_environment(env_id, name)` | `POST /environments/<id>/rename {name}`; a blank `name` clears it |
| `delete_environment(env_id)` | `DELETE /environments/<id>`, `202`; one already gone, answered `404`, is deleted |
| `read_file(env_id, path)` | `GET /environments/<id>/file?path=<path>`: a `FileContent(data, sha256)`, the raw bytes and their `KubeCoder-Content-Sha256` |
| `write_file(env_id, path, data)` | `PUT /environments/<id>/file?path=<path>`, the raw body, `204`: the file overwritten whole, or created with the folders it needs, and the SHA-256 of what was written; it sends no `expectedSha256` |
| `delete_file(env_id, path)` | `DELETE /environments/<id>/file?path=<path>`, `204`; nothing at the path, or no such environment, answered `404`, is deleted |
| `list_folder_files(env_id, path)` | `GET /environments/<id>/files?path=…&offset=…&limit=1000`, page by page and folder by folder: every file under the folder, its subfolders' included, in path order, each named through the folder as given, so a link under it is followed as a read follows it |
| `check_folder(env_id, path)` | `GET /environments/<id>/files?path=…&offset=0&limit=1`: whether a folder is at the path, its listing's first entry read and dropped; `404 not-found` where nothing is there or the environment is not, `409 not-a-directory` where the path is no folder; an environment chat's start asks it of the chat's folder before each create ([`sessions.md`](sessions.md#the-session-start)) |
| `create_headless_session(env_id, HeadlessCreateRequest)` | `POST /environments/<id>/sessions/headless`; a field left None is not sent, its box among them (below) |
| `send_message(env_id, name, message)` | `POST /environments/<id>/sessions/headless/<name>/messages`, `202`: the session is busy with the turn |
| `interrupt(env_id, name)` | `POST /environments/<id>/sessions/headless/<name>/interrupt` |
| `end_session(env_id, name)` | `DELETE /environments/<id>/sessions/<name>`; ending one already gone does nothing |
| `get_session(env_id, name)` | `GET /environments/<id>/sessions/<name>`: the status snapshot, its `status`, `turn` and `session_id`, and `title`, the worker's display title, never empty, which a chat on no project takes ([`standalone-chats.md`](standalone-chats.md#the-title)) |
| `get_session_holding(env_id, name, conversation_id)` | `get_session`, answered only while the name holds a headless session of the conversation `conversation_id`, any headless one for None; one holding another conversation or none, or an interactive session, raises `ControllerProblem` `not-found`, as a session gone does: KubeCoder gives a name its session's end or its environment's restart freed to the next create, and a send names no conversation |
| `list_sessions(env_id)` | `GET /environments/<id>/sessions` |
| `list_launch_folders(env_id)` | `GET /environments/<id>/sessions/cwds`: a `LaunchFolders(cwds, configured_cwd)`, the folders a session there may launch in, in KubeCoder's order and its display form, relative to `/work` under it, and where a session given no folder launches; the controller reads it itself in every status, with no call to the worker, `404 not-found` for an environment it does not have |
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
a new pod has another. Beside them, what the Environments popup's row shows of it
([`environments.md`](environments.md)): `status_reason`, the controller's reason in its words, the
newest error issue's detail, else a phrase while it comes up, None where it gives none; `issues`,
its one channel of errors and warnings, each an `EnvironmentIssue(severity, title, detail, time)`,
in the order KubeCoder recorded them, a stop or a kill dropping the errors; `ref`, the branch its
manifest names, None in `recovery` mode; `profile`, required, the profile it is composed on;
`setup`, a `SetupStatus(overall, steps)`, each step `command`, `status` and `output_tail`, None while
the controller holds none; `ports`, each an `ApplicationPort(name, port, url)`, and `services`,
each `ServicePorts(name, exposed_ports)`, both empty in `recovery` mode. A severity and a setup's
statuses are text, as `mode` is. `repos`, required on the wire too, is every repository the
environment declares, at least one, each a `DeclaredRepo(url, dir, shared)`: its own first, at `/work/<Name>`, then the extras its `.kubecoder/config.yaml` lists, in
their order, each `url` as the file writes it and `dir` the checkout's absolute folder in the pod,
`shared` the project's one clone, mounted into each of its environments. One whose manifest cannot
be read, in `recovery` mode among them, lists its own alone; KubeCoder reads the manifest on disk at
each read, so after an edit it may list what the pod has not cloned yet.

`editor`, required on the wire as `capabilities.editor`, is VS Code's web server in the environment,
an `EnvironmentEditor(state, address, base_path, opens)`: its `state`, text, `none` while the
controller holds no status of the pod's worker, `starting`, `running` or `failed`; its `base_path`,
`/code/<env id>`, in every status; and, while it is `running` alone, its `address`, that of
KubeCoder's gate in front of it, reachable in the cluster alone, and `opens`, the absolute path it
opens, a folder or a `.code-workspace` file. The fleet consumer holds it in memory with the rest, and
no row keeps it. The gate's token is on no read: it has a route of its own, which this client never
calls. The editors' proxy reads the address and the token itself, under the same credential
([`codeproxy.md`](codeproxy.md#a-requests-way)).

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
socket), `409 not-a-directory` (a file given to `list_folder_files` or `check_folder`) and `413 file-too-large` (past
`FILE_SIZE_CAP`, 16 MiB each way), and the repository search's `502 github-unreachable`, GitHub not
answering, which turns no outage on. Its `cause` reads `the controller answered <status> <type>:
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
  not know, and `answer`, the usage endpoint's whole answer, None where the frame has none, which
  neither the model's `repr` nor an error of its parse shows), which the controller sends first on
  every connect and then after every poll ([`usage.md`](usage.md)). Each `Reported…` model is its
  strict twin's base, the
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
as this process last met it: the process's own state, never a row, off in a fresh process. It turns
**on** at a call the client raises `ControllerUnreachable` for, any call, and while the fleet stream
is down, its open failing or its drop (below). It turns **off** at the fleet stream's reconnect, and
at the probe's answer while the fleet stream is up. A 5xx that carries the controller's own
problem+json, `502 worker-unreachable` among them, is the controller answering about one environment
or one call, and turns nothing on (D035): a relay meeting one runs again with backoff, and a start
meeting one fails ([`sessions.md`](sessions.md)). The controller's own `/readyz` `503` is JSON, not
problem+json, so the probe reads it as unreachable.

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
bar's (`GET /api/projects/ui/conditions`, [`ui.md`](ui.md)). A turn during the loop's run has it run once more,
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
([`usage.md`](usage.md)). It keeps the Environment rows Pilot has current, and creates none. A
report sets `name` (the environment id while the controller has none), `repo` (the environment's own
repository, never one of the extras it declares), `last_state` (the controller's `status`),
`last_seen_at` (when Pilot applied it) and `exempt`. A `gone` frame sets `last_state` `gone` alone,
as does a connect's list for a row it neither describes nor names as unprojectable. In memory it
keeps each environment's latest state and session set, `environment(env_id)` and `sessions(env_id)`,
each None while the stream is down and for an environment it has not reported; a value Pilot does
not know in a closed set the stream parses, an environment's status, a session's state or mode, a
usage window's code, is logged and never fails the stream, its connect or the outage: such an
environment's row takes the controller's word as its `last_state` and is not marked gone, so no
start takes it (below), and `environment(env_id)` gives none for it (`Environment <id> is in a
status Pilot does not know: <status>`); such a session stays in its set as reported, the watchdog
reading only its name and `working` (`Session <name> of environment <id> is in a state or a mode
Pilot does not know: <state>, <mode>`); such a window is left out of the reading
([`usage.md`](usage.md)); the relays' watchdog reads them ([`sessions.md`](sessions.md)). It writes
no Session, and nothing of the claim (below). A listener, `subscribe(listener)`, hears each list,
its environments in a status Pilot knows, and each environment's frame, the environment or None
where it left or is in a status Pilot does not know, once applied, in the loop's thread: the fleet
view the browser reads is one ([`environments.md`](environments.md)), and `EnvironmentStops`, which
hands a Session between its turns whose environment stopped or went to its use, another
([`sessions.md`](sessions.md#an-environment-restarted-or-stopped-under-the-turn)).

The gauge `pilot_fleet_stream_connected` is 1 while the stream is open, and each connect logs
`Fleet stream connected; <n> environments listed`.

## Environments on demand

Pilot's environments are worked by five modules in `backend/app/services/`: the core,
`EnvironmentService` (`environment_service.py`), which every use shares, the managed create, the
claim, the start, the settle, the reset and the restart, and the claim's deadline; the pool,
`EnvironmentPool` (`environment_pool.py`), and the store, `EnvironmentStore`
(`environment_store.py`), each a use of Pilot's own ([below](#pilots-own-environments));
`environment_free.py`, which of the pool's are free, the order a start takes them in, and which
environment a start that waits will take ([below](#kept-up-for-a-held-start)); and the room made at
the node's cap, `EnvironmentRoom` (`environment_room.py`, [below](#room-made-at-the-nodes-cap)).
The upkeep sweep stops them ([below](#the-upkeep-sweep)). The start for a person
([below](#the-start-for-a-person)) is the core's too, for a use of its own.

**A use of the core.** The core's create, start, reset and settle decide nothing of their own: each
takes the use its caller brings, a `StartUse`, which records a bring-up the call scheduled
(`scheduled(env_id)`, on a start's or a reset's `202` alone, before the wait), records the
environment the wait found whatever its status (`settled(env_id, environment)`, before any failure
is raised), keeps environments from the room made at the node's cap (`keeps(db, environment,
read_at)`, beyond what every room passes over), names the Session a create makes an environment for,
its take having found none (`creating_for`, none for any other bring-up), and words the failure:
`refused` and `reset_refused` at the node's cap once room has been tried, `stop_failed` for a
reset's stop that came to rest otherwise, and `failed` for a bring-up that came to rest `error`,
`stopped` or `deleting`, each returning the exception the core raises. A wait that ran out
(`ExternalServiceException`), any other refusal (`ControllerProblem`), a create's refusal and
`ControllerUnreachable` are the controller's failure whatever the use. `ClaimedStart` is the use of
Pilot's own work, a work item's start, the pool's create and the store's update, each constructing
its own: its `scheduled` takes the claim (`take_claim`), its `settled` checks it against the pod the
wait found (`check_claim`), its room keeps nothing beyond every room's, and its failure is
`EnvironmentStartFailed`, in the words below. The restart takes no use: it is the store's update's
alone, and checks the claim itself.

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
- `create(repo, name, use) -> ControllerEnvironment` creates an environment of Pilot's own from `repo`,
  `owner/Name`, named `name` exactly or with no name, a managed one of Pilot's client, without
  `wait`: its answer, `provisioning`, carries its env id before its bring-up ends in a running pod.
  A `409 name-conflict`, the fleet holding the name, is raised as it came; the pool's create
  labels a name the fleet holds (below). `record_created(db, created, repo, use)` writes its row,
  Pilot's own of that use, its claim taken from the create's `202`, its pod unknown until its
  bring-up settles (`Created environment <id> from <repo>, <use>`). A create whose answer was lost
  before its row costs an environment no rule deletes, listed under Pilot's client at the
  controller.
- `start(env_id, use) -> ControllerEnvironment` brings the environment up and waits until it
  settles; what follows is `ClaimedStart`'s. The `start` goes without `wait`, since only then does
  its answer say whether this call scheduled the bring-up: on `202` it commits `server_started_at`,
  `started_pod_at` none until it settles (`Started environment <id>`); on `200` it sets nothing
  (`Environment <id> was running already`). Then `settle(env_id, use)`, the single `GET` with `wait=settled`, held up to an hour, whose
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
  which the claim's stop never stops, so the store is started on demand.
- `reset(env_id, use)` brings an environment up in a tree made anew: one of the pool's for a start on a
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
  one already set, when the environment is the claim's stop's (`claim_stoppable`):
  `server_started_at` set, neither the store nor the one a create replaced, and no Session `running`
  or `starting` there. KubeCoder's exemption from the node's cap is not read: Pilot stops what it
  started whatever that flag says. It reads the Sessions under the Environment row's lock, so of two
  Sessions whose turns end at once, the later call arms it. It runs after a bring-up's wait has
  answered, whatever the environment settled to, and after a turn's end commits
  ([`sessions.md`](sessions.md)).
- `arm_unarmed(db, env_id)` arms it the same way where it has no deadline, and leaves one it has
  standing: when a session start fails, when a Session there is stopped, and when a pause or a usage
  halt comes to hold a start there ([below](#kept-up-for-a-held-start)).
- `clear_shutdown_timer(db, env_id)` clears it, under the same lock, in the transaction that makes
  a Session there `running` or `starting`.

Only the core writes the claim.

## The start for a person

`PersonStart` (`backend/app/services/environment_person_start.py`), the container's
`environment_person_start`, starts any environment of the fleet for a person, the operator's and the
managed ones alike: a new chat's pick of a folder on the environment picker and the Environments
popup's Start and Retry ([`environments.md`](environments.md), [`chat-screen.md`](chat-screen.md#a-new-chat)),
and the start of a chat in an environment's run, which joins a start under way, the one a folder's
pick began among them, a failure the controller did not answer holding the run at the gate as the
outage rather than failing it ([`standalone-chats.md`](standalone-chats.md#chats-use)). It is the
core's start for a use of its own, `ForPerson`,
and it takes no claim: it sets none of `server_started_at`, `started_pod_at` and `stop_due_at`, so
the claim's stop never stops what it started, and it takes no slot of the gate's
([`sessions.md`](sessions.md)).

- **One start per environment** is under way in the process at a time, the process's memory: an
  ask meanwhile joins it, and every asker learns the same end. The start runs on a daemon thread of
  its own, `person-start-<env id>`, never the asker's, so it carries on once the screen that asked
  has gone; it is no job of the supervisor's ([`jobs.md`](jobs.md)). Its entry leaves the memory
  before its askers learn the end, so an ask after that starts the environment anew, and a start a
  restart cut short is under way nowhere. An environment `provisioning` or `starting` as the start
  first reads it, from anyone's start, is waited on (`settle`) and never started again, since
  KubeCoder's start of one coming up supersedes its bring-up (`Environment <id> is coming up
  already: its start for a person waits on it`).
- **Each ask counts as use**, a join's included: it stamps the Environment row's
  `started_for_person_at` with its moment ([`record.md`](record.md)), whether the environment was
  stopped or found running, in a session of its own committed before the start goes on, the row made
  on Pilot's first touch (`ensure_environment`). The idle stop and the room made at the node's cap
  count it (below). While the outage holds, an ask that would start anew fails at once, before any
  stamp; a start under way is joined even then.
- **KubeCoder accepts the start** at the core's `202`, or as the first read finds the environment
  coming up; one found running, a `200`, ends at once with the environment running. The end is the
  settled wait's: an environment that comes up is waited on until its setup has finished.
- **Its room** at the node's cap is every room's, and also passes over an environment a person is
  in now (`in_use_now`) and one a Session of Pilot's holds, `running`, `starting` or `held` there
  (`holding_there`), in both of the room's branches.
- **A failure** (`PersonStartFailed`: `reason`, `status`, where the environment came to rest, and
  `problem`, the controller's refusal) is worded as the controller's: one that settles in error, the
  title of its newest error issue, the last of the list's errors; a refusal, at the node's cap once
  room has been tried or any other, its title; a `404`, a start's `409 conflict` (KubeCoder's for an
  environment `deleting`) or one come to rest `deleting`, "It was deleted"; the controller not
  answering, "the controller does not answer"; and "Failed" where the controller gives none: a wait
  that ran out, one come to rest `stopped`, any other failure. It is logged (`The start of
  environment <id> for a person failed: <reason>`), waits on nobody, and leaves the environment's
  error KubeCoder's.

`start(env_id)` returns the `StartUnderWay`, whose `accepted(timeout)` waits for KubeCoder's
acceptance and `ended(timeout)` for the end, the environment `running`, each raising the failure; a
start that failed at the ask, while the outage holds or for an environment the controller does not
have, has ended already. `ask(env_id)`, the route's ([`environments.md`](environments.md#the-routes)),
waits for the acceptance up to `ACCEPTANCE_WAIT_SECONDS`, 10 s, and answers the start as it stands,
`running`, `failed`, `accepted` or `waiting`. Every start's end is told to every person's
connections as `environment_start_ended`, before its askers learn it, since the popup's Start
waits on it longer than a request is held; a folder's pick waits on nothing of it.

## The upkeep sweep

`EnvironmentUpkeep` (`backend/app/services/environment_upkeep.py`), the container's
`environment_upkeep`, is one timer, `environment-upkeep`, over the environments Pilot may stop, a
rule per kind:

| Kind | Rule |
|---|---|
| the store | never stopped; restarted when its images drift, `store-refresh`, every hour ([`store-update.md`](store-update.md#the-stores-refresh)) |
| under Pilot's claim: the pool's, and one a placement by name started ([`sessions.md`](sessions.md)), exempt or not | the claim's stop, `claim-stop`, every round |
| any other managed by another client, or exempt | never touched |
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

**The claim's stop**, `ClaimStop` (`environment_claim_stop.py`), goes over the overdue rows in order
of their deadlines. One a held start will take ([below](#kept-up-for-a-held-start)) is left, still
overdue, for the first round nothing waits for it, read before any lock, since a start's take passes
over a locked row. Any other is taken `FOR UPDATE SKIP LOCKED`, so a row another transaction
holds is skipped, and checked again: still overdue, the claim's stop's (`claim_stoppable`), and
awaited by no held start. On an environment Pilot did not create, a claim with no pod yet is kept
while a Session `held` there waits to go on, whatever holds it, since nothing tells whose bring-up
runs there, and otherwise ends with no stop and no call (`Environment <id> has no pod of Pilot's
start: its claim, due <iso>, ends with no stop`). Of any other it reads the environment afresh, with
no wait: a `404` clears the deadline (`Environment <id> is gone: its shutdown, due <iso>, is
cleared`); on one Pilot did not create, a pod gone, another's or with no `startedAt` is left running
(`Environment <id> no longer runs the pod Pilot's start brought up: its claim, due <iso>, ends with
no stop`); one someone is in now is left overdue, its claim kept, for a later round (`in_use_now`:
its last use reads within 60 s of the read, a window, an SSH session or a Claude turn there making
it the read's own instant, the margin taking in the second's truncation and the two clocks' skew);
any other is stopped, one of Pilot's own whatever pod runs there (`Stopped environment <id>, due
<iso>`; a `404` on the stop, `Environment <id> is gone: …`). Each of these but the wait ends the
claim, one commit per row. A refused stop, or a read that fails but for a `404`, raises, and the
rows after it wait for the next round. Then it arms every environment Pilot started that has no
deadline and where no Session is `running` or `starting`, as `arm_shutdown_timer` arms one, so an
arm a restart lost is made within a round (`Armed the shutdown of environment <id>, due <iso>`). The
rule reads the Sessions as committed.

**The idle stop**, `IdleStop` (`environment_idle_stop.py`), is registered only while
`ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` is set; unset, the backend's start logs `The idle stop is off:
ENVIRONMENT_IDLE_STOP_AFTER_SECONDS is unset`. Every 5 minutes it reads the fleet's list, whose last
use is as of the read. An environment's **last use** is the later of KubeCoder's last use and
Pilot's latest start of it for a person ([above](#the-start-for-a-person)), of the two that are
known (`last_use`), none with neither. Of each environment `running` there, not exempt, neither the
store nor the one a create replaced, whose last use is known and at least the threshold old, and
whose pod's start, where the list gives one, is the threshold old too, it stops the one in its
reach: Pilot does not hold it (`pilot_holds`: no claim of Pilot's there, and no Session `running`,
`starting` or `held` there, read under its row's lock where Pilot has a row, a row another
transaction holds counting as held), and no other client manages it, its `managedBy` null or its row
one of Pilot's own. One of Pilot's own that another client starts again once the claim's stop has
stopped it takes no claim, so the shutdown timer is never armed on it: it is in the idle stop's
reach, and stopped once it has stood unused for the threshold (D322). It leaves an exempt one
running, Pilot's own among them: the flag goes unread only on an environment Pilot started itself
(D363). KubeCoder records no use at a start, so the pod's start counts with its last use (D323): an
environment last used days ago that someone starts outside Pilot, from KubeCoder's UI, `kc`, the
fleet tools or a KubeCoder timer's run, stands the threshold from its start before the idle stop
reaches it, where it would otherwise be stopped at the next round, before anyone is in it. A new pod
delays the stop the same way; a container's restart in the same pod moves nothing. The room made at
the node's cap orders by the same last use, the pod's start left out. The start for a person is read
once for the round, and again just before the stop, from the row `pilot_holds` has locked, or afresh
where Pilot had no row, so that only a committed start made meanwhile keeps the environment. Just
before the stop it reads the environment's sessions: one `working` leaves it running (`Environment
<id> idle since <iso> is left running: <names> working`), and so does a read the controller refuses.
Each stop is logged (`Stopped idle environment <id>, last used <iso>`; a `404`, `Environment <id> is
gone before its idle stop`), counted in `pilot_environment_idle_stops_total`, and recorded nowhere.
A refused stop but a `404`, or a controller that does not answer, ends the round, and the next reads
the list afresh. An environment Pilot has no row of holds no Session of Pilot's, and is stopped with
no lock.

## Pilot's own environments

An environment is Pilot's own while its row has a use, `use_code`, `pool` or `store`, which the
server's create sets with `server_created_at` and `repo`, the repository it was made from, and
which never changes ([`record.md`](record.md)). Every other report of the controller's, the fleet
stream's or a first touch's, writes the environment's `repo` as it gives it, Pilot's own's
included, so an environment Pilot did not create holds its repository too, from its first report
on, and keeps it once gone. Pilot knows its own from its rows; the create also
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

**Free.** One of the pool's is free while it is neither `deleting` nor `gone`, no Session there is
`running`, `starting` or `held`, nor an open work item's `stopped` or `failed`, nor `idle` an open
work item owed its nudge, whose run goes on there ([`usage.md`](usage.md)), and no document a work
item's run registered there is still open: the run's conversation goes on there once each is closed
([`round-trip.md`](round-trip.md)), and the last close's continuation names the environment from its
placement on, so it is never free between the two. A work item that shows Resume keeps its
environment for as long as it does, with no expiry: nothing takes, resets or deletes it, its
project's Archive included, since Bring back offers the Resume again (D042). A done work item's
Session holds it no more, whatever its state: one closed for good ([`work.md`](work.md)), and one
Finish closed, so that a finished project's stopped work items free theirs. The claim's stop still
stops it, but for one a held start will take ([below](#kept-up-for-a-held-start)), and it holds no
slot of the gate's ([`sessions.md`](sessions.md)). Freedom is derived wherever it is read
(`environment_free.py`), the Environments popup's warnings reading the same rule
([`environments.md`](environments.md)); no column holds it.

- `take(db, repo)`, in the start's transaction, which commits before any controller call: of the
  free environments of the repository that are `stopped`, `stopping`, or `running` under Pilot's
  claim, the first in the take's order (`take_order`), one that runs before any other, so that the
  start reuses its place on the node, then the most recently freed; its row locked `FOR UPDATE SKIP
  LOCKED` and its freedom read again once locked, so of two starts the later sees the earlier's
  Session there; its claim and its `delete_due_at` cleared, so that its rows say its bring-up is
  still to make. One in `error`, `provisioning` or `starting`, or running outside Pilot's claim, is
  passed over; with none left, the start creates one. `retake(db, env_id)` takes back the same way
  the environment a start on a new conversation has already, its reset to make: a fresh-start
  Resume's, that of a start a pause or a usage halt held, and that of one whose headless session is
  gone. It leaves one `deleting` or `gone`, which the start lets go.
- `create(repo, slug, session_id)` creates one for that Session's start through the core's create,
  named `slug`, or on a `409 name-conflict` the first of `slug-2`, `slug-3`, … the fleet does not
  hold, each refused create making its own room at the node's cap (below); `record_created(db,
  created, repo)` writes its row, of use `pool` (`Created environment <id> from <repo>, pool`).
  `stop_untaken(env_id)` stops one created for a start that moved on, its claim ended, while it is
  still free under its row's lock (`Stopped environment <id>, which no Session took`). One a waiting
  work item will take once it runs is left up, its claim standing for the shutdown timer
  (`Environment <id> is left up for a waiting start`).
- `name(env_id, slug)` renames a taken one after the taking project as the create names one, after
  the take's commit, and sets the row's name from the answer. The name is the operator's reading
  aid: nothing of Pilot's reads it, and the env chip shows the row as it stands, so that a finished
  item's chip names the project now using that environment, or its id while it is free.
- `reclaim(db, env_id)` claims one of the pool's that has no claim, for a start that stops, fails or
  comes to be held by a pause or a usage halt before its reset, so that the claim's stop stops it.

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
by the store's update where the record names none, its row recorded of use `store` from the create's
`202` ([`store-update.md`](store-update.md#the-switch)). The store it replaced, the one the setting
names, is then never started, reset or stopped by the server again: `is_a_store` names both, no work
item is placed by name in either ("it is the store's environment, where no work item runs"), the
claim's stop neither arms nor stops either whatever its claim, and neither the idle stop nor the
room made at the node's cap stops either. What keeps them off is that it is the store, never
KubeCoder's exemption. The pool's rules key on the use `pool`, so the store is never taken, renamed,
freed or deleted.

## Kept up for a held start

An environment a start of Pilot's that waits will take is stopped neither by the claim's stop nor to
make room at the node's cap, so that the start reuses its place on the node (`awaited`,
`environment_free.py`). It is:

- the one a Session `held` is in, whatever its use;
- for each work item placed by repository with no environment yet, one free environment of that
  repository: the first in the take's order ([above](#the-pool)), as many as there are such work
  items, whatever their projects. The work item is `held`, or `starting` from the gate's release to
  its take. An environment `provisioning` or `starting` under Pilot's claim counts as the running one
  it becomes.

**What holds the start decides**, read as the kind of its Session's open Hold
([`sessions.md`](sessions.md#the-holds)). A start that its project's pause or a usage halt holds keeps
nothing up (`KEEPS_NOTHING_UP`, `holds.py`): either can last for days, and a full node needs the place
for work that can run (D362). Under any other reason, a slot, the outage, a store's update, the
project's queue or the other run on its conversation, the environment stays up.

- **A pause or a halt comes to hold it**: its environment goes under the shutdown timer, armed where
  it has no deadline, one whose reset was still to make claimed first.
- **It no longer does**, the start going on or waiting for another reason: a start on a new
  conversation with no headless session yet takes its environment back, its claim cleared, so that the
  reset is made again, whether it was made before or not; one `deleting` or `gone` it lets go. A
  start that continues a conversation, one placed by name and one in the store keep theirs as it
  stands, started again where it was stopped.

The environment's deadline stands while a start waits, and can pass meanwhile: the stop is then due
at the first round nothing waits for it, as once the held start is stopped or withdrawn. A start
that is creating an environment, its take having found none, has no free one kept for it, from its
own create's room or another's: the room knows it for the length of the create, in the process's
memory, so another process's room keeps one for it.

The idle stop, and the room a person's start makes, pass over an environment with a Session `held`
there whatever holds it, a pause or a halt included.

## Room made at the node's cap

`EnvironmentRoom.admitted(bring_up, use)` (`backend/app/services/environment_room.py`, the
container's `environment_room`) wraps the core's controller call in its create, its start and its
reset, so that every caller has it: a work item's start, the pool's create, the store's create at its
update, and the start for a person. On KubeCoder's
`409 admission-blocked` it stops one environment, waits until that one reads `stopped`, its pod gone
and its slot with it (a settled `GET` where the stop answered `stopping`), and makes the call once
more. Nothing to stop (`Nothing to stop to make room at the node's cap`), a stop that came to rest
otherwise (a warning, `… the refused bring-up is not made again`), or a second refusal leaves the
refusal as it came, which a start or a reset raises in its use's words: `EnvironmentStartFailed`
for Pilot's own, a work item's failed start ([`sessions.md`](sessions.md)), and the refusal's title
for a person's ([above](#the-start-for-a-person)); a create raises the raw `ControllerProblem`, the
store's update's error. The hook sits at the controller call, so a retry redoes neither a start's claim nor a reset's
stop. The restart asks for none: the store it restarts is exempt.

The one stopped is, first, one of the pool's idle under the claim: of use `pool` with a deadline,
the one due soonest, its row locked `FOR UPDATE SKIP LOCKED`, the claim's stop's
(`claim_stoppable`), one no held start will take ([above](#kept-up-for-a-held-start)), not exempt,
since the stop of an exempt one frees no place, read afresh `running` and nobody in it now; its
claim ends with the stop. Else it is one of the operator's that KubeCoder's timer pick would find
available, read off the fleet's list: managed by no client, `running`, its `mode` `normal`, no setup
running, not exempt, neither the store nor the one a create replaced, then no timer's run on it
(`timer_run_environments`), and not held by Pilot (`pilot_holds`); the one used longest ago first,
by its last use as the idle stop counts it, the later of KubeCoder's last use and Pilot's latest
start of it for a person, one with neither known before any, then by id. A window or an SSH session
there makes KubeCoder's last use read now, which puts it last. In either branch the bring-up's use
passes over those it keeps (`StartUse.keeps`), as the pool's fresh read or the fleet's list gives
them: Pilot's own work keeps none beyond these, and a start for a person keeps one a person is in
now and one a Session of Pilot's holds. Where KubeCoder's own pick differs, by its order by name and
by reading the exemption only of a stopped one, these conditions and this order govern. Of either,
its sessions are read just before its stop: one `working` passes it over (`Environment <id> is
passed over: <names> working`), as does a read or a stop the controller refuses; a refused list or
timers read ends the pick with nothing stopped. A call the controller does not answer raises
`ControllerUnreachable`, which holds a work item's start.

The picks take turns across processes, an advisory lock (`advisory_turn`, key `649`, `0`) held for a
pick and its stop alone, so that bring-ups refused at once each stop a different one; the wait for
`stopped` is outside it. Each stop is logged (`Stopped environment <id> to make room at the node's
cap, last used <iso>`, its last use as counted above, `never` for none), and recorded nowhere.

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

`GET /api/projects/repositories` (`backend/app/api/repositories.py`), with `q` for the text, answers
it to any caller the API's sign-in gate admits ([`sign-in.md`](sign-in.md)), the projects surface's
service user among them: it is what `find_repositories` reads, [this
app's](mcp.md#the-projects-surface) and [the fleet's MCP server's](../../mcp/docs/server.md), and no
screen reads it. With no controller configured it is refused `409`, "Cannot read the index of the
fleet's repositories because no controller is configured"; a controller that does not answer is the
client's `ControllerUnreachable`, a `502` that turns the outage on ([above](#the-outage)), and its
other failures are `502`s too: nothing old is answered. The suites' app sets no `CONTROLLER_URL`, so
a test that reads the index overrides the container's `repository_index_service` with one built
`controller_configured=True` on the fake's client (`backend/tests/api/test_repositories.py`'s
`configured`, and that of the app with the sign-in on in
`backend/tests/pilot_mcp/tools/test_tools_projects_start.py`).

## Settings

| Setting | Default | |
|---|---|---|
| `CONTROLLER_URL` | empty | the controller's base URL; empty runs the app with no controller, and a backend with `FLASK_ENV=production`, as both deployed stages run, refuses to start so |
| `CONTROLLER_TOKEN` | empty | Pilot's named client credential, a secret; with `FLASK_ENV=production` the backend refuses to start without it |
| `CONTROLLER_CA_FILE` | empty | a PEM file of the CAs that verify the controller's certificate; empty leaves it to requests' own trust, and a path that is no file fails the app's start |
| `ENVIRONMENT_STOP_AFTER_SECONDS` | 1800 | how long an environment Pilot started stands with no Session running or starting there before the claim's stop stops it, unless a held start will take it; above 0 |
| `ENVIRONMENT_DELETE_AFTER_SECONDS` | 604800 | how long an environment of the pool stands free before the delete timer deletes it, 7 days; above 0 |
| `ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` | unset | how long a running environment Pilot does not hold stands unused, by its last use, KubeCoder's or Pilot's start of it for a person, and its pod's start, before the idle stop stops it; above 0; unset, the idle stop is off |

Each deployed stage's are in [`deployment.md`](../../../docs/deployment.md). The dev stack runs with no controller
unless `backend/.env` sets one, as the fleet's live check does against KubeCoder's dev stage
([`live-checks.md`](live-checks.md#the-fleets-live-check)).

## The fake

`FakeController` (`backend/app/services/fake_controller.py`, over its layers in the
`fake_controller_*.py` modules beside it, the records a test gives and reads in
`fake_controller_records.py`) is a WSGI app that the real client
reaches by URL. It holds environments and headless sessions with the controller's state machines,
answers with its status codes and problem+json, and serves the response stream and the fleet stream
in its SSE framing: `raw` frames with the offset as their `id:`, and the worker's `result` and
`incomplete`. It serves the file routes, a read, a write, a delete and a folder's listing, over each
environment's `files`. It serves the subscription's usage reading as a test last set it, the usage
endpoint's answer with it, on `GET /usage` and as the fleet stream's `usage` frame: the first frame
of every connect, latest-wins, and one at each poll a test has it make, whatever that changed; a
fresh fake's is `no-reading-yet`. An environment's pod has a `startedAt` from its move out of
`stopped` until it
stops, in whole seconds and later than every pod's before it. It serves the create, the reset,
the restart, the kill, the rename and the delete with the controller's refusals in its order, and the list
filtered by `managedBy`, `repo` and `status`. It serves an environment's reason, its issues, its
setup's steps and its ports as a test sets them, each start, reset or restart clearing its issues
as it begins and a stop or a kill dropping its errors, as KubeCoder does; its reason is the newest
error issue's detail, else the phrase a test gave while it is `provisioning` or `starting`. It
answers the folders a session may launch in, which it reads itself in every status, as the
controller does, with no worker behind it, `404 not-found` for an environment it does not have or
whose record it cannot read, and the repositories: the recent ones, a create putting its own first,
ten at most, and those its search matches, where each word of the query begins the owner or the
name, with no typo allowed; it serves the search alone, never the owners' whole list. Each environment's `repos` lists its own repository
first, `<CLONE_HOST>/<owner>/<Name>.git` (`CLONE_HOST`, `https://clone.example`) at
`/work/<Name>`, then the extras a test gave it, each with a null `ref`, none while its mode is
`recovery`. It serves each environment's `editor` as a test sets it, `none` until then, and its token
on `GET …/editor/token`, `409 conflict` for an environment that does not run and `409
capability-unavailable` for one whose editor holds none. An environment that leaves `running` has its
editor read `none` until a test sets it again; the token stays through a stop, a start and a restart,
and a reset mints another. Its restart, of a `running` environment alone (`409
conflict` otherwise), brings up a new pod with a later `startedAt`, its sessions gone and its drift
cleared, held with `wait` and answered with `KubeCoder-Wait`; `GET …/image-drift` answers the drift
a test set, empty with no pod; `GET /timers` lists the timers' runs a test set. Its node's cap is a
count: an environment not exempt holds a slot while it is `provisioning`, `starting` or `running`
or has a pod; at the cap a start, a reset or a restart that would take one more slot, its own left
out, is `409 admission-blocked`, an exempt environment's never, and so is every create, counted
before any exemption is read; a stop frees its slot as it answers, reading `stopped` at once. An environment a create makes has an id minted from its
repository, lowercased, each run of other characters than letters and digits a `-`, then `-` and 6
hex digits, and `managedBy` `pilot`, the client its one credential authenticates as, where the
create sends `managed`, none where it does not. A headless session takes the lowest free name, as
KubeCoder's do, from `claude-1` where KubeCoder's first is `claude`: a session's end, its
environment's restart and the loss of its pod free its name for the next create, so that a name
can come back holding another conversation. A session's conversation is the one its create
resumed, else the first one a line it plays names. Its `title` is the worker's, in Claude Code's
order: one a test set (`title_session`), standing for a title set or generated, else the last
prompt it was sent as Claude Code records it, whole, and one that opens with a slash command as the
command, a space and the rest, its lines joined and cut at 200 UTF-16 units with "…", else its
name. Where it is simpler than the controller: a
session keeps the first conversation it is bound to, where the worker takes the last one a turn's
stream reports; a title reads the prompts the session itself was sent, never its conversation's
before a resume, and no summary or first prompt; an environment that is not `running` holds no headless session, `wait=settled` is `wait=ready`, the create and the reset answer at once and
take no `wait`, a stop ends as it is answered, a kill is its stop, and a delete's teardown ends as
it is answered, `deleting` then `gone`. Its profile is `default`, and an environment's `ref` is null
in `recovery` mode. An environment's `/work` holds files alone, with no link, a folder being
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
- **For Playwright**, it is mounted at `/api/projects/testing/controller/<path>`
  (`backend/app/api/testing_controller.py`), which answers `400` `ROUTE_NOT_AVAILABLE` unless the
  server runs with `FLASK_ENV=testing` on a `STAGE` other than `prd`: a backend whose
  `CONTROLLER_URL` is its own `/api/projects/testing/controller` drives the fake with no process added.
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
once, with an `issue` recorded there as a bring-up that fails records its error; None holds it
`starting`), `settle_creates` (what a create brings its environment to at once,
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
`no_limit` (the node with no environment limit configured: every start, reset, restart and create,
an exempt environment's included, is `409 admission-blocked`, its detail saying how to configure
the limit; `on=False` configures it), `not_whitelisted` (a create of a repository of that owner is
`403 namespace-not-whitelisted`), `set_reason` (the phrase of its bring-up, "Starting pod", its
reason while it comes up with no error issue), `add_issue` (an issue recorded after its others),
`setup_steps` (its setup's steps as its worker last reported them, served while it runs until a new
pod), `set_ports` (its repository's ports and its services' exposed ports), `set_folders` (the
folders its launch-folder read answers, in KubeCoder's display form, and the configured one, its own
repository's folder where none is given), `set_editor` (the environment's editor, `409 conflict` for
one with no pod: its `state`, `running` by default, one Pilot may not know among them; while it runs
its `address`, by default one where nothing answers, and what it `opens`, by default its own
repository's folder; and the `token` its gate checks, kept where none is given, and minted for a
`running` one that holds none; a `state` frame announces it), `repositories` (the repositories of the owners it takes,
which its search matches over in this order), `recent_repositories`, `github_unreachable` (its
search `502 github-unreachable`), `hold_search` (the search for a query, as given, answers only once
`on=False` releases it), `hold_folders` (the environment's launch-folder read answers only once
`on=False` releases it),
`no_sandbox_profile` (with `env_id`, `on`: that environment's boxed creates are `409
capability-unavailable` until `on=False`),
`unprojectable`, `serve_status` (the environment reported in a `status` Pilot may not know, in
its list, its reads and its `state` frames, one of which announces it; None its own again),
`serve_session` (the session's view reported in a `state` and a `mode` Pilot may not know, in its
list and its `sessions` frames, one of which announces it), `session_env` (the variables the session's create gave its process, by name, a
work item's `PILOT_MCP_URL` and `PILOT_TOKEN` among them, so that a check calls Pilot's MCP server as
the session does), `session_prompts` (the messages the session was sent, in order), `busy`, `title_session` (the session's title as Claude Code set or generated
it, None clearing it, told in a `sessions` frame), `play` (the lines `claude` prints, answered with their offsets), `finish`
(the turn's outcome: `success`, `error`, `interrupted`, `spawn-failure` or `ended`), `write_log`,
`publish_state`, `publish_sessions`, `drop_streams`, `usage` (the poll answered, taken at
`taken_at`, by default now, or a second past the last answer where that is no later, with `answer`,
the endpoint's whole, or none: each window given a share, `five_hour` and `seven_day`, a window
given
none left out, and after them each of `other_windows`, a code Pilot may not know with its share,
resetting at `five_hour_resets_at` or `seven_day_resets_at`, else where the last answer had it,
else its length past `taken_at`, a week for another code), `usage_stale` (the poll's latest call
unanswered, for a `reason`, `token-expired` by default, any but `no-reading-yet`, one Pilot does
not know among them: the last figures and the last answer again, stale), `usage_unreadable` (the
poll got an `answer` whose windows the controller cannot read: that answer beside the last figures,
stale with `endpoint-error`),
`controller_restarted` (every stream ends, and the reading is `no-reading-yet` until a verb sets
another; a window's reset is kept), `put_file` (a process in the environment
writes the file, whatever its status; over HTTP its `content` is text), `remove_file`, `file_text`
(the file's text, None when there is none: over HTTP a `204`), `unreadable` (the environment's read
and its file routes `503 environment-unreadable`, its launch-folder read `404 not-found`) and `reset`, which forgets everything, an
outage, the node's cap and a limit left unconfigured, the refused owners, the exempt repositories,
the repositories and the recent ones, every search and folder read held, the timers, how creates settle and the
usage reading included; it is not the controller's reset route. `environment()` (its `resets` counting the resets that cleared its
folder, its `files` the bytes by path), `session()`, `sessions()` and `calls` read its state.

The turns a test plays are invented, in `backend/tests/fixtures/raw/turn_text.jsonl`,
`turn_tool.jsonl` and `turn_subagent.jsonl`, `turn_wall.jsonl`, a turn at the quota wall, and
`turn_resumed.jsonl`, a turn that carries `turn_text.jsonl`'s conversation on, and
`turn_background.jsonl`, a turn the worker holds open: the model's turn that leaves a command in
the background, its answer to the worker's nudge and the turn the command's notification starts,
read by `raw_turn(name)`, in the Playwright suite by `rawTurn(name)`
(`frontend/tests/support/controller.ts`) and, `turn_background.jsonl` alone, in the frontend's unit
suite (`frontend/src/lib/chat/view.test.ts`): bare `claude` lines in the shapes of its stream-json,
which the fake frames as the controller does, each `result` line with its `modelUsage` and each
`rate_limit_event` with its `unifiedWindows` ([`usage.md`](usage.md)). No line of them is a real
session's.
