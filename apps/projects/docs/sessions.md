# Sessions

A Session is a run of a Claude Code conversation that Pilot drives, headless, in one environment of
the KubeCoder fleet, through the controller ([`controller.md`](controller.md)). Each message sent to
it is a Turn. Everything the session does is a list of Session Records that the server appends to as
the controller's raw response stream comes in, numbered from 1; a browser reads the list by REST
from any record number and follows it live on its SSE connection. This page is the sessions as
built: a Session's use, the start through the gate, what a create is handed, the send and a Turn's cause, the relay, Stop, Resume, a work item's close for good and a
job's Retry, the holds, an environment restarted or stopped under a turn, the current line, the records and
their stream, and the recovery after a restart. A work item is a Session on the timeline, and what
its line and its session log show is [`work.md`](work.md)'s, Pilot's own jobs among them; a
project's chat is a Session of the brain's in the store, and what a message to it does is
[`chats.md`](chats.md)'s; a chat on no project, a chat in an environment or a chat with Pilot, runs
as Sessions of its own use, which [`standalone-chats.md`](standalone-chats.md) describes. The tables are in [`record.md`](record.md), and the threads the loops run
on in [`jobs.md`](jobs.md).

| Service | Does |
|---|---|
| `SessionStartService` (`session_start_service.py`, over its layers in `session_start_held.py`, `session_start_loop.py`, `session_start_stops.py` and `session_start_resume.py`) | a work item placed by repository or by name, a run's continuation or a clarification run, its Session written `held` or `starting` through the gate and brought up by its start loop in an environment of Pilot's own, or in the one it was placed in by name; a brain session's start, a chat's, a conversation's or a job's, brought up in the store, a job briefed as it leaves the gate; Stop and Resume, and a document's Stop and take over ([`round-trip.md`](round-trip.md)); the usage halts' hard stop and the nudges ([`usage.md`](usage.md)) |
| `start_gate.py` | `held_reason`, the gate every start passes, and `WorkSlots`, its slot; `pause_lets_through` and `let_through`, the jobs the pause lets through, and `carried`, the conversation another run holds |
| `holds.py` | `turn_hold`, the one writer of a Session's Holds, `at_rest`, why a Session owed its nudge is kept from it, and `KEEPS_NOTHING_UP`, the kinds of Hold under which a start keeps no environment up |
| `session_use.py` | `SessionUse`, a Session's use, and `SessionUses`, the lookup that finds it by its Session Kind (below) |
| `project_chat_use.py`, `conversation_use.py`, `job_use.py`, `work_item_use.py` | the project's four uses, a module each: `ProjectChatUse`, `ConversationUse`, `JobUse` and `WorkItemUse` |
| `standalone_chat_use.py` | `StandaloneChatUse`, the use of a chat on no project, Session Kind `standalone` ([`standalone-chats.md`](standalone-chats.md)) |
| `EnvironmentStops` (`environment_stops.py`) | an environment stopped or gone under a Session between its turns, handed to its use (below) |
| `project_uses.py`, `project_turn_ends.py` | what the project's uses share: the box, the project's row and what the browsers are told; and at a turn's end, what was being written let go and the follow-up turn |
| `session_scope.py` | `scoped_create`, what each create of a Session is handed |
| `RelayService` (`relay_service.py`, over the sends' layer in `relay_send.py`) | the send of a Turn, the relay of each turn into the records, and the interrupt of a turn stopped under it |
| `SessionRecordService` (`session_record_service.py`) | the records' one writer and the one read function |
| `SessionStreamService` (`session_stream_service.py`, with `session_writes.py`) | the hub: a Session's live frames, on the browsers' connections and on its channel at Core |
| `RelayWatchdog` (`relay_watchdog.py`) | the relays' restart when the fleet stream shows a turn stuck or its environment stopped |
| `current_line.py` | what a turn in flight is doing, rebuilt from its records |

All are in `backend/app/services/`. The brain's `add_item` places a work item ([`mcp.md`](mcp.md)),
and so does the record's testing route (below); the close that leaves none of a run's registered
documents open places the run's continuation, and a pre-ruling pass's end its clarification run
([`round-trip.md`](round-trip.md)); Create project
places the setup, a job of Pilot's own, a worker's turn end and a person's close in the app of an
item of Pilot's own place the jobs after them, and the waits' batcher a wait's run ([`work.md`](work.md),
[`waits.md`](waits.md)). A person's Resume carries a stopped
or failed worker's run on, a person's Retry places a fresh job for a failed or stopped one, a nudge
carries on a run the usage limits or the pause stopped halfway ([`usage.md`](usage.md)), and Stop, the
brain's `stop_work`, a usage halt's hard stop, Finish and Archive stop a worker's run. The store's
update stops the store's running jobs, chats and conversations, closes the runs of the chats on no
project there, and retries the jobs it stopped at its lift ([`store-update.md`](store-update.md)).

## A Session's use

Every Session has a use, found from its row by its Session Kind (`SessionUses.of`, the container's
`session_uses`). The steps every Session shares ask the use what is its own, never the Session's
project or its kind: the gate, the start loop, the create's scope, the send, the relay's turn end,
Stop, the records and their stream, the close timer and the store's update's acts. A use with a
project reads it in its own module. The project's four uses are the project's chat, a draft's
definition chat with it (`ProjectChatUse`), a conversation (`ConversationUse`), a job (`JobUse`) and
a work item (`WorkItemUse`); what they share is `project_uses.py`'s, and what they share at a turn's
end `project_turn_ends.py`'s, a Session of theirs always working a project (`project_id_of`). A use
of another kind is a module of its own added to the lookup, with no change to a shared step: a chat
on no project's, `StandaloneChatUse`, whose Sessions, of Session Kind `standalone`, work none
([`standalone-chats.md`](standalone-chats.md#chats-use)). What a use answers is code, not columns,
but for its surface, which stays a column of its Session Kind, read through the use, none for
`standalone`. Each answer is asked of the Session it is for, so that one use may answer two of its
Sessions differently, as Chat's does a chat in an environment's run and a chat with Pilot's.

| A use answers | What | The project's uses |
|---|---|---|
| `gate` | the gate's reasons that can hold its start; the gate keeps their order (below) | a chat's and a conversation's the store's update and the outage; a job's the pause, the store's update, the outage and the queue; a work item's the usage halts, the pause, the outage, the slot and the conversation |
| `paused`, `let_through`, `filled` | the facts of its own the gate reads: whether its project is paused, whether the pause lets its start through all the same, and the running work items that leave it no slot | a job's and a work item's paused with their project; a job let through where it is one the pause does not hold (below); a work item's slot counted for its project |
| `in_store`, `pool`, `for_person`, `checks_folder` | where its start goes: the store, or the pool's environment made from a repository; neither for one placed by name, whose environment its start brings up under Pilot's claim, or by Pilot's start for a person with no claim where `for_person` says so ([`controller.md`](controller.md#the-start-for-a-person)); and whether its start lists its cwd before each create (below) | the chat, the conversation and the job the store; a work item its Work's repository, its environment named after its project's slug, or one placed by name under the claim; none checks its cwd |
| `takes_store` | the condition by which the store's acts find a Session of it that holds no Environment yet and whose start takes the store ([`store-update.md`](store-update.md#the-sequence)) | the chat's, the conversation's and the job's every Session of their kind; a work item's none |
| `brief`, `lock_release` | the first Turn its release writes for a Session placed with none, and the rows the release locks before its Session's | a job's brief, its project's row shared |
| `sides`, `start_reason`, `start_failed` | the Blocks a move of it may hand to a person; what its failed start's record says, of the start's own sentence and the controller's words alone; and what its failed start writes, in the failure's transaction, given that and the controller's refusal that failed it where one did, and what follows it once that commits | a job's and a work item's their project's Blocks; the start's sentence; a job's run ended |
| `scope` | its create's box and the surface Pilot's server hands it | the brain's three boxed to the project's folder, `pilot-store`; a work item unboxed, `pilot-work` (below) |
| `lock`, `lock_turn_end` | the rows a send, a resume, a stop, a failed start and a tool call take before its Session's, and those its turn's end takes | the project's row (below) |
| `moved`, `run_moved`, `recorded`, `send_failed` | what the browsers are told when what it shows moves, when its run's row does, when a record of it is written, and when a send to it fails | a job's and a work item's work status and timeline; a chat's and a conversation's project and `chat.md` ([`chats.md`](chats.md)) |
| `admit_reader` | who reads its records, its Turns and its stream | whoever the API's `editor` gate admits |
| `timed_close`, `closed`, `close` | which of its Sessions the close timer closes, the cause one closed with, and what its close writes | the project's chat's and a conversation's ([`chats.md`](chats.md#the-close)) |
| `store_stopped`, `follow_store`, `switched` | what the store's update owes its Sessions in the store as it writes `stopped_at`; what of its own follows the store's switch to a new store, before its Sessions there move; and what the browsers are told of those it moved, together ([`store-update.md`](store-update.md)) | nothing at the stop; a chat's and a conversation's project told it changed, a job's timeline and project once per project |
| `stop_reaches`, `environment_stopped` | what its environment stopped or gone under a Session owes: at the end of the turn in flight the stop ended, and, for the Sessions `stop_reaches` takes, at the fleet stream's report of the stop with no turn in flight (below) | nothing |
| `let_go`, `ended`, `next_turn` | at its turn's end: what it was writing let go, what the end does to it, and the server's next Turn | all four the engine's turn end; a work item's and a job's run done, failed or owed its nudge; the follow-up turn, a draft's Create (below) |
| `stopped`, `stopped_turn_ended`, `carry_on` | what a stop made elsewhere owes, what follows the end of a stopped turn, and the message that carries it on after its controller session was created anew | a pass's debrief's notice; a closed run's read; a work item's restart's turn |

## The session start

`start_work(db, project_id, repo, *, title, brief, message, cwd, plan_task_id=None, agent=None,
model=None, reasoning_effort=None) -> Work` places a work item by repository, `owner/Name`, and writes its
Session's start, in the caller's transaction:

- its Item and its Work, through the engine's `place_work` ([`engine.md`](engine.md)): the Item,
  kind `work`, at the project's next `seq`, titled `title`, on the plan's task `plan_task_id` when
  given, created by its own Session; the Work, its `repo` the repository, its `autopilot` the
  project's switch as it stands and its `brief` the brain's `brief` as given
  ([`projection.md`](projection.md)). The Item, the Work and the Session share one id;
- the Session, kind `work`, with its `cwd`, `agent`, `model` and `reasoning_effort`, none of them
  defaulted by the server, no Environment until its start provides one, and `token_hash` the sha256
  of a token no one holds, until its create mints the one its controller session carries (below);
- Turn 1, `message`, the brief with the server's lines after it (`BriefService.work_item`,
  [`mcp.md`](mcp.md)), with no author, its cause `brief`.

The repository and `cwd` are taken as the placement gives them: the server maps and checks
neither. No controller call is made. It refuses with `InvalidOperationException` when no controller
is configured and in a finished or an archived project ("its project is finished", "… archived"),
and with `RecordNotFoundException` for no such Project or a task not in the plan. The project's row
is read under the lock its Item's birth takes, `next_seq`'s `FOR UPDATE`, so a start and a Finish
or an Archive never interleave, and two starts of one project go one after the other.

`start_work_in(db, project_id, environment_id, *, title, brief, message, cwd, …) -> Work` places a work item
in the environment `environment_id` by name, as `start_work` places one by repository but for its
placement: its Work keeps no `repo`, and its Session is in that environment from its birth, held or
not, counted for the slot as any. It makes no controller call either, and refuses the store's
environment too, and the one a store's create replaced ("it is the store's environment, where no
work item runs", [`controller.md`](controller.md#the-store)). The environment's row
is the caller's to make first, `named_environment(db, environment_id)`, which asks the controller
before the placing takes a lock, makes the row from its report where Pilot has none and leaves one
that exists as it is; an environment the controller does not have is `RecordNotFoundException`,
"Environment <id> was not found", whether Pilot has its row or not, a conversation's caller's
among them ([`conversations.md`](conversations.md)). A work item is placed by name exactly when its
Work has no `repo`. Its start, and its Resume on no conversation, take, make, rename and reset no
environment: they start the one named where it is stopped, under Pilot's claim, so that the
claim's stop stops it again once nothing runs there, and leave one already running under none
([`controller.md`](controller.md)); its phase reads "Starting <environment name>…", never
"Preparing". Two placed in one environment are both placed there, beside whatever else runs there. No
start by repository takes an environment while a placement by name in it is uncommitted or its
work under way, the placed Session's row holding the Environment's, nor does the delete timer
delete it.

Then the gate decides its state. **The gate** (`held_reason(gate=, halted=, paused=, let_through=,
updating=, unreachable=, filled=, queued=, conversing=)`) reads only the reasons its use's `gate`
names, so by the project's four uses it holds a work item's start while a usage
halt holds, the week's or the five-hour's (`UsageHalts.halted`, [`usage.md`](usage.md)); a start
while its project is paused
([`projects.md`](projects.md)), a Chat's and a Conversation's never for the pause, nor a job's that
the pause lets through (below); a job's, a Chat's and a Conversation's, one the pause lets through
among them, never a work item's, while the store's update is unlifted (`unlifted`,
[`store-update.md`](store-update.md)); while the controller is unreachable
([`controller.md`](controller.md)); a work item's alone, while no slot is free; a job's alone, while
another job of its project is before it (below); and a work item's alone, while another Session runs
or starts on the conversation it resumes (below). Where more than one holds, a usage halt is read
first, then the pause, then the store's update, then the outage, then the slot, then the queue,
then the conversation. A chat on no project's run is held while the controller is unreachable and,
for a run in the store, while the store's update is unlifted, never for anything else
([`standalone-chats.md`](standalone-chats.md#chats-use)). A start the gate holds
is `held`: its Turn 1 unsent, a job's not yet written (below), no `server` record, no current line,
and no loop run for it. One it lets through is `starting`, takes its slot, and has its loop run once
the transaction commits. A `starting` Session that has an Environment already, a Resume's, has the
environment's shutdown timer cleared in the same transaction, and gets the `server` record `{"type":
"starting", "text": "Starting <environment name>…"}`, in no Turn, and the current line from it,
unless it has its controller session or its rename is still to make (the start loop, below). The
record reads "Preparing <environment name>…" for an environment of Pilot's own on a new
conversation, created or reset, never for one a work item was placed in by name.

**What the pause lets through** (`pause_lets_through`). Two jobs of Pilot's own go on while their
project is paused, a Retry of each included: the setup, which runs under the pause a person's Create
writes; and Pilot's read of a document, the job after a worker's turn whose run registered one, a
clarification run's among them, so that a document finished during a pause comes to its person then
(D396). The work such a job starts is held, and so is every other job, the one after a run that
registered nothing among them. The gate, a held line, the Holds, the nudge and the queue ask this
one rule.

**The slot.** `WorkSlots` (`start_gate.py`, the container's `work_slots`) counts the Sessions of
kind `work` that are `running` or `starting`; a Chat's, a Conversation's, a job's and a chat run's
on no project count for none. No slot is free
while those across every project number `WORK_PARALLELISM_MAX` (3 by default), or those of the
work item's project `PROJECT_PARALLELISM_MAX` (unset by default, which is the cross-project
maximum), the cross-project count read first; both are settings of the deployment, above 0. A
start counts under the slot's lock (`WorkSlots.lock`), one transaction-level advisory lock for the
whole app, so of two starts that would take the last slot the second counts once the first has
committed. A held work item reads `held_reason` `slot`, and `held_running` the running
work items of the maximum that closed the gate ([`work.md`](work.md)). A work item's start takes a
slot and its end gives it back: its turn's `result`, its Stop, its failed start, a stop made
elsewhere. Each asks for the release once its transaction commits.

**The queue.** A project's jobs go one at a time, in the order their triggers came, the chat beside
them (`queued`, `start_gate.py`): a held job stays held, `held_reason` `queue`, while another job of
its project is `starting` or `running`, or `held` at an earlier place on the timeline, its work
item's `seq`. A Chat never counts, nor a job stopped, failed or done, so a failed job holds up none
after it, nor, while the project is paused, a job the pause holds, which is before none until the
resume. The queue has no lock of its own: a job takes its `seq` under its project's row as it is
placed, after every job already held there, and an earlier job blocks a later one whether held or
starting, so only the earliest held, starting or running job of a project ever goes on, while it is
paused the earliest the pause lets through, whatever reads run at once. A job's nudge puts it back
in the queue, so it holds the row exclusively too, and a start beside it, as a resume asks for both,
starts no second job. A job's end, its Session leaving `starting` or `running`, asks for the release
once its transaction commits (`WorkSlots.left`); its follow-up turn keeps it `running`, and so keeps
its place ([`chats.md`](chats.md)).

**The conversation.** A work item that resumes a conversation, a run's continuation or a
clarification run, is held, `held_reason` `conversation`, its line "Waiting for the run before it",
while another Session `running` or `starting` carries that conversation in the same Environment
(`carried`), so that two runs of one conversation never both go on: a continuation waits for the
clarification run's turn to end, and a clarification run for the continuation's. The Environment is
part of the match, the conversation's own ([`round-trip.md`](round-trip.md)). It is read under the
slot's lock, and the Session is written `held` before the gate reads it, so the two never both
start; a Resume reads it for its own Session as a start does. A fresh start has no conversation and
is never held so.

**A job's brief** is written as the job moves to `starting`, not at its placement: its first Turn,
composed from the record as it then stands (`BriefService.job`, [`work.md`](work.md)), and its
Work's `autopilot` set from the project's switch then. A job the gate lets through at its placement
is briefed in that transaction at its trigger's instant, its Session's `created_at`; one held is
briefed by the release that moves it, at that instant.

**The lock order.** A start, a Resume and the release take their locks in one order: the Project's
row, the Session's, the slot's lock, then an Environment's. The Project's row is what the project's
uses take before the Session's (`SessionUse.lock`, through `SessionRecordService.lock_ahead`); a use
that takes no row ahead starts at its Session's. A start that places a work item holds
its Project's row `FOR UPDATE`, as `next_seq` takes it, so its Item's birth asks for no lock
stronger than one it holds; a Resume shares the row. A close that places a continuation holds the
Project's row `FOR UPDATE`, then the Document's, the slot's and an Environment's; a Resume of a
continuation locks the documents it carries after its Session's, before the slot. A job's release
holds its Project's row `FOR SHARE` before its Session's: its brief writes the Session's row a second
time, whose foreign key's check then takes the Project's row, which an Item's birth holds
exclusively. Every turn end, a stopped turn's included, takes its Project's row before its
Session's (`SessionUse.lock_turn_end`, the project's uses' `lock_project`): a worker's `FOR UPDATE`, as it may place the job
after its turn (below), and so does a pass's, the job after a worker's turn, as it may place its
clarification run, and an unattended draft's definition chat's, as its end may run Create project,
which takes the row for update ([`chats.md`](chats.md#create-at-an-unattended-drafts-turn-end));
any other's shared, `FOR KEY SHARE`. PostgreSQL checks a row's foreign keys
again on an `UPDATE` of a row its transaction already wrote, so a transaction that writes its
Session twice takes the Project's row `FOR KEY SHARE` late, which against a close holding that
row and waiting on the Session deadlocks; taken first, it waits instead. A send's accept and a
failed start take the row shared as well, and so do the usage halt's hard stop, whose stop and
owed nudge write the Session twice, and the relay's resume of a gone controller session, whose
re-create and Turn do. The resume holds the row across the controller's create, as a chat's send
holds it (below), so that a take-over, Pilot's stop or Finish, or a worker's turn end holding it
exclusively finishes first, and the resume then finds the Session moved on and creates nothing. The start loop's send (`send_turn`) holds the Session's
send lock, an advisory lock of two keys, `(226, <a key drawn from the Session's id>)` (`hold_send`,
`backend/app/services/pilot_server.py`), from before the controller's call to its commit, before
any row, and takes the Project's row only once the call has returned, so the start loop makes no
controller call while a Project row is locked; a tool call its turn makes before that commit
waits on the send lock ([`mcp.md`](mcp.md)). A chat's send takes its Project's row shared before
its Session's and holds it across the controller's call ([`chats.md`](chats.md)).

**The start loop.** Once a `starting` Session's transaction commits, the loop `start:<session id>`
runs the start from the rows. Where they name a controller session already, a Resume's, or one the
start created before it was held at its first send, the loop asks the controller about it first. One
that is gone, its name holding another conversation, or whose environment is not running is given up,
with a `session-gone` record, and so is one that ended, but for one that has had a first start's
Turn, which the send finds there. The start then goes on from its environment, one of the pool's
reset again where the start is on a new conversation.

A start with no controller session brings its environment up first:

- **None yet**: under the Session's lock, it takes a free environment of Pilot's own made from the
  Work's repository ([`controller.md`](controller.md)), the Session's Environment written in the
  take's transaction, which commits before any controller call (`Session <id> took environment
  <env id>`). A taken one is renamed after the project: its slug, or `<slug>-2`, `<slug>-3`, …
  while the fleet holds that name already, KubeCoder's names being unique across it. Then
  `{"type": "starting", "text": "Preparing <name>…"}` is written, and the environment reset. With
  none free to take, it creates one from the repository, named the same way, and commits its row,
  Pilot's own, with the Session's Environment and the "Preparing <name>…" record before its
  bring-up is waited on; a created one is not reset. One created for a Session that moved on
  meanwhile, stopped or given an environment by another process, is stopped at once and left free,
  or left up where a waiting work item will take it.
- **One whose reset is still to make**, a fresh-start Resume's (below), or that of a start on a new
  conversation that a pause or a usage halt held: renamed, "Preparing <name>…" and reset, as a taken
  one is.
- **One with a bring-up of Pilot's still to settle**, a create's, a reset's or a start's: that
  settle is awaited, never a second scheduled.
- **Any other**: started ([`controller.md`](controller.md)).

A brain session's environment is the store as it stands at its start, the one the record names,
else the one `STORE_ENVIRONMENT_ID` names ([`controller.md`](controller.md#the-store)), never one of
the pool's: its loop writes it under the Session's lock with "Starting <name>…", the store's row made
from the controller's report where Pilot has none yet, then starts the store and awaits its settle
([`chats.md`](chats.md)). A start that finds no store fails ("Pilot has no store environment").

A continuation's start first writes back what the documents it carries still owe, before its
environment is brought up ([`round-trip.md`](round-trip.md)). Then it writes `{"type": "starting",
"text": "Creating the session…"}`, creates the headless session as its scope gives it (below),
Pilot's MCP server handed to it with a token minted for this create ([`mcp.md`](mcp.md)), records
its name as `controller_session` with
`started_at` and the token's sha256 as `token_hash` in one transaction, and sends its latest Turn
(`send_turn`, below), whose `202` starts the relay. A run told to stop after the environment's
bring-up or after the create returns and leaves the Session `starting`, for the next process's
reconcile. One that finds its Session no longer `starting` to send the Turn it began with, stopped
meanwhile, or stopped and resumed, goes no further and sends nothing: a Resume's start is its own
run's.

**The scope.** What a create is handed is derived in one place from the Session's columns and its
use's scope (`SessionUse.scope`, a box and a surface), for every create of it alike, the start
loop's and the relay's of a gone controller session (D067): `scoped_create(db, session, use)`. No
column holds it. Its request carries the Session's `cwd`, `agent`, `model`, `reasoning_effort` and
`conversation_id` as `resume`, and its surface is its kind's ([`record.md`](record.md)), read
through its use: `pilot-work` for a work item, unboxed. A brain session, a
chat's, a conversation's or a job's, its kind's surface `pilot-store`, is boxed to its project
(`project_scope`, `project_uses.py`): `sandboxReadOnlyCwd`, its cwd
the store repo's root, read-only; `sandboxWritableDirs` its project's folder,
`/work/Projects/<folder>`, the one folder under `/work` it writes; and in its `env`
`PILOT_PROJECT=<that folder>`, which the brain's `pilot.py` reads, and `PILOT_SESSION=<its Session's
id>`, which the store's hooks send `pilot-sync` as the write lock's holder ([`sync.md`](sync.md)),
then, for a job of trigger `setup`, `worker_turn_ended`, `item_done` or `offer_taken`,
`CLAUDE_CODE_PROMPT_CACHE_TTL=5m`, the job's use's own ([`work.md`](work.md)).
While its Project is finished it is boxed with no folder writable and no surface, so it is handed no
server, its `PILOT_PROJECT` and `PILOT_SESSION` kept
([`chats.md`](chats.md)). The Project's state is read afresh at each create; a chat and a
conversation close whenever the state they were opened under moves, so no create of an open one
crosses states. The controller
builds the box at every turn's spawn: a folder of it gone since the create fails the turn, which
never runs unboxed ([`controller.md`](controller.md)).

**Held, then released.** A held Session goes on when the gate opens for it: at the outage's end, at
a `resumed` transition's commit, at a usage halt's turn and at an overrule made
([`usage.md`](usage.md)), at the store's update's lift ([`store-update.md`](store-update.md)), at a
work item's start or end, which moves the slot's count, at a job's
end, which moves its project's queue, and at STARTUP. The loop `start:held` (`release_held()`)
takes each held Session in `created_at` order and, under its lock, while it is still `held` and the
gate, read afresh, is open for it, a work item's slot counted under the slot's lock, moves it to
`starting` as above and runs its loop. A work item it still holds has its line told again
([`work.md`](work.md)), since the outage's turn or the slot's count may have moved its reason. A
held write's commit asks for the release too, while the outage is off, since the gate may have
opened between the write's read and its commit. The log says `Session <id> is held at its start:
<reason>` and `Session <id> goes on from held`. The environment a held start will take, its own or a
free one of its repository, is kept up for it meanwhile, but under a pause or a usage halt, when it
goes under the shutdown timer ([`controller.md`](controller.md#kept-up-for-a-held-start)).

**A start that meets the outage.** A start one of whose calls the controller does not answer
(`ControllerUnreachable`, [`controller.md`](controller.md)), any call of its environment's
bring-up, the headless session's create and the send among them, goes back to `held` with its rows
as they stand, its last current line kept, and is released from them once the gate opens. The log
says `Session <id> is held: <error>`.

**A start that fails.** Every other `ExternalServiceException` of the start fails the Session: a
refusal of the environment's create (`409 admission-blocked` at the node's cap once the room made
there has not sufficed, [`controller.md`](controller.md#room-made-at-the-nodes-cap), `403
namespace-not-whitelisted`, `422 validation-error`), of its rename, its stop, its reset or its
start, of the headless session's create (a boxed one's `422 validation-error` for a folder not on
disk, which a create with a folder to write first meets again for 60 s, [`chats.md`](chats.md), or
`409 capability-unavailable`), the environment settling other than `stopped` after its stop or other
than `running` after its bring-up, a wait running out, a `5xx` the controller answers with its own
problem+json, and a cwd its use lists before the create that is no folder (below). In one
transaction: the `server` record `{"type": "start-failed", "reason": <reason>}` in no Turn, its
reason the use's (`start_reason`): the start's own sentence, `error`, but for a chat on no
project's, the controller's words alone, the environment start's reason or a refusal's title, empty
where the controller gave none ([`standalone-chats.md`](standalone-chats.md#the-close)); the Turn it
sends ended, the Session `failed` with `error`, its current line cleared, its slot given back, and
its environment, when it has one, handed to the shutdown timer: armed where it has no deadline, so
that the claim's stop stops an environment Pilot started for it, one whose reset was still to make
claimed first, so that it is stopped too. The log says `Session <id> failed to start: <error>`. A
Turn whose send fails fails the Session the same way, with its Turn's `send-failed` record (below)
instead of a `start-failed` one. Nothing is retried but by a Resume. A job's failed start, its first
turn's or a continuation's, ends its run once that commits, on the loop `start:start-failed:<session
id>`: a pre-ruling pass's end, which places the debrief's notice of the run it followed and puts the
questions it asked to the writer
([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice),
[`round-trip.md`](round-trip.md)). A chat on no project's failed start closes its run in the
failure's own transaction, and one that found its chat's folder missing binds its chat back to the
environment it ran in before ([`standalone-chats.md`](standalone-chats.md#a-chats-environment)).

**The cwd's check.** A Session whose use says so (`checks_folder`), a chat in an environment's run,
has its cwd listed off its environment's share (`ControllerClient.check_folder`,
[`controller.md`](controller.md)) before each create of its controller session, a Resume's new one
included (`_check_folder`, `session_start_loop.py`): KubeCoder checks the cwd of a boxed create
alone, and an unboxed one with a cwd missing fails its first turn at the spawn instead. The listing
reads a stopped environment's share too. Refused `404 not-found` or `409 not-a-directory`, it fails
the start as `MissingFolder` (`session_use.py`), in the listing's title; a cwd outside `/work`,
`403 path-outside-work`, goes unchecked; a call the controller does not answer holds the start as
the outage, and any other refusal fails it.

**A run's continuation.** `continue_run(db, project, run_id, released, message)` places the work
item that continues the conversation of the work item `run_id`, in the caller's transaction, the
close's, which holds the project's row: its Item titled as the run, at the project's next `seq`,
its trigger the Item `released` whose close released it; its Work with the run's repository; its
Session in the run's environment from its placement on, with the run's conversation, `cwd`,
`agent`, `model` and effort; its Turn 1 `message`, with no author, ending in a line naming each
block of the run's claims and researches the run handed back to the person, which it leaves to them
([`round-trip.md`](round-trip.md)). It passes the gate as
`start_work`'s does, and refuses as it does in a finished or an archived project, which refuses
the close. Its environment is never reset: the
conversation goes on in the tree as the run left it ([`round-trip.md`](round-trip.md)).

**A clarification run.** `clarify(db, project, pass_id, run_id, title, message)` places the work
item that puts the questions the job `pass_id` asked to the writer of the work item `run_id`,
resuming its conversation as `continue_run` does, in the caller's transaction, the pass's turn
end's, which holds the project's row: titled `title`, with no trigger Item, its `clarification_runs`
row naming the pass ([`record.md`](record.md)). It refuses as `continue_run` does in a finished or
an archived project.

**The testing route.** The record's `POST /api/projects/testing/projects/<id>/work`, open on every stage but
`prd`, places a work item through `start_work`, or by name through `start_work_in`
([`projects.md`](projects.md)), and the fleet's live check drives it
([`live-checks.md`](live-checks.md#the-fleets-live-check)).

## The send

`RelayService.send(db, session_id, message, cause, *, words=None) -> Turn` sends the Session a new
Turn, `message`, sent for `cause` (below), in the caller's transaction; a person's message, its
cause `person`, carries `words`, its author and their words verbatim, which `message` ends with
([`chats.md`](chats.md)). The controller's send goes
first, and on its `202`, under the Session row's lock:

- the Turn, numbered after the Session's last, with its author and `words` when it has them, and
  its `send` record then;
- the Session `running`, its current line kept when it has one, as the session start's, and else
  `thinking` from the send, and its `turns`, `turn_started_at` and `turn_ended_at` refreshed as the
  latest Turn's;
- the environment's shutdown timer cleared;
- the Session's relay started once the transaction commits.

The send first reads the controller session (`ControllerClient.get_session_holding`,
[`controller.md`](controller.md)): KubeCoder gives a name its session's end or its environment's
restart freed to the next create, and a send names no conversation, so a name that holds another
conversation than the Session's, or none where the Session has one, is the controller session
gone, and a message sent to it would reach whichever conversation holds the name then. A send the
controller fails before its `202`, that read included, writes the Turn ended, with `error` the
failure's text, its `send` record when it has an author, and a `server` record `{"type":
"send-failed", "reason": <error>}` in the Turn; the Session's state stays as it was. Two answers
are not failures. A controller session that is gone (`404`, or its name holding another
conversation) is created again first, under the Session's lock (below),
and the Turn written in flight as on a `202`, unsent: the relay sends it to the new session once the
caller's transaction commits, which commits that session's token's hash with it, so that its first
tool call is admitted; where another process created it again first, the message goes to that one.
And `409 session-busy`, a turn in flight at the controller, raises
`InvalidOperationException` "a turn is in flight" and writes nothing (D034). While the record has a
Turn in flight, that refusal also starts the Session's relay if this process runs none; with none in
flight it starts no relay, and a lost turn's lines land under the next Turn, as a drop's do. A
Session with no controller session raises `InvalidOperationException`.

`send_turn(db, turn_id) -> Turn` sends a Turn written before its send, as the brief and a
Resume's are, and moves its `started_at` to the send. It first asks the controller whether it has
the turn already (the check below), and leaves alone a Turn whose send another process's commit
made `running`. A controller that does not answer raises `ControllerUnreachable` and writes
nothing. A Turn a Stop ended while its send went out is put back in flight, since the controller
has it: its relay records it, and its turn is interrupted.

### A Turn's cause

Every Turn records why Pilot sent it, its `cause_code`, given by its writer and never changed. The
cause says why the Turn went out, not what it carries: a Resume or a nudge that sends the latest
Turn's message again, a failed start's brief among them, is `resume` or `nudge`. The database
refuses `person` on a Turn with no author and any other cause on one with an author
(`ck_turns_cause`).

| Cause | The Turn |
|---|---|
| `brief` | a work item's Turn 1 from `start_work`, and a job's brief, a wait's run's excepted ([`work.md`](work.md)) |
| `wait_run` | a wait's run's first Turn, a follow-up on the run before it or its whole brief ([`waits.md`](waits.md)) |
| `continuation` | a run's continuation's Turn 1 (`continue_run`, above) |
| `clarification` | a clarification run's Turn 1, the pass's questions to the writer (`clarify`, above; D230) |
| `resume` | a person's Resume of a stopped or failed work item (below) |
| `nudge` | the nudge owed ([`usage.md`](usage.md)) |
| `follow_up` | the server's follow-up turn for a save still held at a brain session's turn end ([`chats.md`](chats.md)) |
| `carry_on` | the Turn the relay sends once it has created a gone controller session again (below) |
| `create_refusal` | the server's Turn carrying Create project's refusal to an unattended draft's definition chat, at whose turn's end it ran (D305, [`chats.md`](chats.md#create-at-an-unattended-drafts-turn-end)) |
| `person` | a Turn with an author: a chat's message, its first included ([`chats.md`](chats.md)) |

The Turns written before the column took a cause read from their rows (revision `0035`): an
author's `person`; a Turn 1 `clarification` for a clarification run, `wait_run` for a wait's run,
`continuation` for a work item with a trigger item, else `brief`; a later one by its text, the
re-create's opening line `carry_on`, the follow-up's last line `follow_up` and the nudges' last
sentence `nudge`; and any other, `continue` among them, `resume` on a work item and `carry_on`
elsewhere, so that a work item's re-create that sent `continue` reads `resume`.

## The relay

The loop `relay:<session id>` relays the Session's turn in flight. Its run reads the Session
`running`, or `stopped` under its turn, and its latest Turn with no `ended_at`, and returns at once
when there is none. It opens the response stream at the raw offset of the Session's last `claude`
or `result` record when that record is of the Session's current controller session and no
`server` record of type `session-gone` or `starting` follows it, either of which says the
controller session was created anew, under whatever name; and at 0 otherwise. It takes each frame
in order:

- **A `stream_event` line is never a record.** A main-thread `content_block_start`, or a
  `content_block_delta` whose delta is a `text_delta`, is forwarded to the Session's hub as a
  `partial`, and moves a running Session's current line's state when it changes it; every other, a
  sub-agent's among them, is dropped.
- **Every other line is a `claude` record**, a blank or non-JSON one included, in a transaction of
  its own that rebuilds a running Session's current line. A line that is not a JSON object is
  stored as its text, and so is one that jsonb refuses: a string holding a `\u0000`, or a lone
  surrogate such as a truncated emoji's `\ud83d`, the line kept whole rather than scrubbed. A line
  at or below the last recorded offset of the same controller session, not created anew since, is
  one the record has, and is skipped. While the Session's `conversation_id` is null, a recorded line's `session_id` sets it,
  and under the conversation's turn the Launches Pilot holds of that conversation's transcript are
  placed under the Session ([`collection.md`](collection.md#a-launch-of-pilots)).
  A `result` line of `claude`'s own writes its Turn's tokens and cost in the same transaction
  ([`usage.md`](usage.md)).
- **The `result` frame ends the Turn**, and nothing else does (D004). In one transaction: the
  `result` record, its payload the frame's data and its offset the stream's last raw frame's; the
  Turn ended, with `error` the result's text (or "The turn ended in an error") when the frame says
  `isError`; with no later Turn in flight, the Session's state (below), no current line and its
  turn caches refreshed; the engine's `turn_ended(session)` ([`engine.md`](engine.md)), and a brain
  session's follow-up turn on the saves it returns still held, else an unattended draft's definition
  chat's Create project and its refusal turn, each its use's (`let_go`, `ended`, `next_turn`); and a closed chat's close record,
  where the close came while the turn was in flight ([`chats.md`](chats.md)). Once it
  commits, the environment's shutdown timer is armed if nothing else runs there, and, when the
  turn made a work item done, the documents its run registered are read
  ([`round-trip.md`](round-trip.md)). A worker's run done with no document registered has the job
  after its turn placed in the turn end's own transaction; one that registered documents gets it
  once the read has settled every one ([`work.md`](work.md)). A `result` whose
  Turn has already ended, through another process's relay, writes nothing.

The Session's state at its turn's end: `stopped` when the turn was interrupted, by no one
(`stopped_at` the end, `stopped_by_user_id` none), even when the frame also says `isError`, a
pre-ruling pass's interrupted so, by no stop of Pilot's or a person's, which write the Session
`stopped` first, placing the debrief's notice of the run it followed, since nothing retries it
([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)); a work
item's Session `failed` when its turn ended in error, the error its Turn's (D036), its nudge owed
from the turn's end when its stream shows the quota wall (D098), and a pass then asking the writer
nothing yet (D099); a work item's Session `failed` too when the turn its environment's restart left
it (below) ends neither interrupted nor in error with a blank result and no `assistant` record of
the turn holding non-blank text or a `tool_use`, its Turn's `error` "The turn after the
environment's restart ended with no text and no tool call": its work item stays open to a
Resume, its documents unread and no job placed, so that a run that lost its hand-back is never
taken as done (D137); a person's Resume ends as any turn ends; else `idle`, and a work item done, as the engine's `work_done` makes it: cause `turn_ended`, by
no one, at the turn's end, which a Finish that closed it first leaves as Finish closed it. A
worker's run whose turn ends so on a `halted:` line, its last message saying that the work stopped
halfway, is not done: it stays open, `idle`, its nudge owed, and nothing of a done run's end follows
until the run's first normal turn end without the line, whatever halt or pause holds at either (D379,
D380, [`usage.md`](usage.md)). A Session with no work item
whose turn ended in error is `idle`, the error its Turn's. A job's work item is done at its last
turn's end: a turn that gets the follow-up turn (below) leaves it open, and the follow-up's end
makes it done. A Session stopped under the turn keeps its stop, and its work item is not done. A
work item's turn that ends gives its slot back. A brain session left `idle` with a save of its own
still held stays `running` with the server's follow-up turn, written in flight in that transaction,
which the relay sends once it commits; one follow-up per turn (D065, [`chats.md`](chats.md)). An
unattended draft's definition chat left `idle` with no follow-up gets the server's Create project in
that transaction, and on its refusal the server's refusal turn, written in flight as the follow-up
is ([`chats.md`](chats.md#create-at-an-unattended-drafts-turn-end)).

A send the controller accepted once the previous turn's `result` was out can commit before that
turn's end does. That turn's end then keeps the Session `running`, its current line the next Turn's
(`thinking` from its start), and the relay runs once more for the next Turn. An earlier Turn still
open at a turn's end lost its `result` to a later send, since the controller holds a turn's result
only until the next send: it ends with that turn, with no `result` record, and its lines after the
cut are recorded under the later Turn.

A stream that drops, or is silent for 60 s, raises, and the supervisor runs the relay again with
backoff, reopening at the last committed offset.

**Resuming a controller session that is gone.** A `404` on the stream or the send is the
controller session gone, as a pod restart leaves it, and so is its name holding another
conversation (above). Under the Session's lock, and only while the Session still has that
controller session, its name and the token its create minted: a headless session is created in
the same environment as its scope gives it (above), `resume` its `conversation_id` and a token
minted for it, whose hash is the Session's from then; then the `server` record `{"type":
"session-gone", "reason": <error>}` in no Turn, every Turn in flight ended with no `result`, and
`controller_session` the new name, which may be the old one. The log says `Session <id> lost
controller session <name>; resumed as <name> in environment <id>`. A Session with a conversation
and no controller session, one the store's switch moved to the new store, is resumed so at its
next send, its record's reason "its store was replaced, and it moved to the new store"
([`store-update.md`](store-update.md#the-switch)). A send that met the `404` has
its own Turn sent instead (above). In the relay, the turn is carried on with a Turn of the
server's own, with no author, which its next round sends (`RelayService._carrying_on`), its lines
read from offset 0 of the new controller session:

- while the Session has no conversation, or no Turn of it has gone out, as a continuation's from
  its placement, the ended Turn's message again, which the new session would not otherwise know
  (D037), as Resume picks it (below);
- a work item's, its use's `carry_on`, the restart's turn (`BriefService.restarted`, D136): one line, "Your environment
  restarted under your last turn, and this conversation goes on in a new session.", then "The
  documents you registered: " and each document its run registered, the work items on its
  conversation, in the order registered, as `<path> (<id>) — ` and where it stands, `registered,
  not read yet`, `open, its read failed`, `published, open`, `closed` or `closed and written back
  in place`, or "You registered no documents."; then "Your brief again, whole:", a blank line and
  the brief: the run's first work item's Turn 1, a continuation's run included, or a
  clarification run's own Turn 1, the questions it was placed with;
- a job's and a chat's, `continue`.

A create that fails writes nothing of the resume: the relay is run again with backoff, and a send
writes its Turn as failed. In the relay, a create answered `404` is the environment gone, a stop
made elsewhere (below).

## An environment restarted or stopped under the turn

A `409 conflict` on the stream or the send is the environment not running. The relay reads it at
once, then waits for it to settle, `GET ?wait=settled` 10 s at a time, and acts on what it reads:

- `running`: it carries on, the controller session resumed if the restart swept it (above).
- `provisioning` or `starting`, as a restart reads: a running Session's current line goes
  `starting` with the `text` "<environment name> is restarting…", and a `server` record `{"type":
  "restarting", "text": …}` in the Turn in flight is written, once. The resume's Turn moves the
  line on to `thinking`, and a session that survived moves it at its next line.
- `stopping`: it waits on.
- `stopped`, `deleting` or `error`, or a `404` on the read, is a stop made elsewhere, which no
  restart reads as (F71; `error`, D043). Under the Session's lock: a `server` record `{"type":
  "environment-stopped", "cause", "reason"}`, its `cause` `environment_stopped`,
  `environment_deleting`, `environment_error` or `environment_gone` and its `reason` "environment
  <id> is stopped", "… is deleting", "… is in error" or the `404`'s, is the Turn's last; every Turn
  in flight ends with no `result`; a `running` Session is `stopped` as a Stop stops it, by no one,
  with no current line, and one stopped already keeps its stop. The documents it was writing are
  let go, as at a turn's end, the environment's shutdown timer is armed, and a work item's slot is
  given back. The log says `Session <id> stopped under its turn: <reason>`. A pre-ruling pass
  stopped so, which nothing retries, has the debrief's notice of the run it followed placed once
  that commits, on the loop `start:pass-stopped:<session id>`, one stopped already keeping what
  its stop owes ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)).

A stop made elsewhere also tells the Session's use, at that turn's end, what its environment
stopped under it owes (`SessionUse.environment_stopped`), whatever the Session's state, after the
turns end and before the close's record a closed chat owes, which a chat on no project's run then writes as it closes
([`standalone-chats.md`](standalone-chats.md#a-chats-environment)).

A Session between its turns, which no relay reads, is reached by `EnvironmentStops`, a listener of
the fleet consumer ([`controller.md`](controller.md)), which tells it of every list and every
environment's frame once the environment's row is written. For an environment a frame reports
`stopping`, `stopped` or `deleting`, or gone, the loop `environment-stopped:<env id>` hands each
Session there that its use's `stop_reaches` takes and that has no Turn in flight to
`environment_stopped`, with no Turn, each in a transaction of its own under the rows its use locks
before its Session's and its Session's, where both are read again; a list runs the loop
`environment-stopped` over every environment the record reads so, the stops made while the stream
was down among them. A restart reads `provisioning` or `starting` and reaches nothing.

Resume starts the environment again (below), which is also KubeCoder's way out of `error`. No
column holds the cause: the record that ended the turn is the fact, which the work item's line
reads ([`work.md`](work.md)).

## Stop, Resume, Close and Retry

Each is a work item's, by its id, which is its Session's, behind the API's `editor` gate, and
answers `200` with the item's work status as the timeline reads it ([`work.md`](work.md)), or `404`
for an unknown Session.

**`POST /api/projects/ui/sessions/<id>/stop`**, no body (`SessionStartService.stop`), stops it where it is, as
the signed-in person: the Session `stopped`, `stopped_at` now, `stopped_by_user_id` the person, no
current line, its environment, when it has one, handed to the shutdown timer as a failed start's is
(above), and a work item's slot given back. A usage halt's hard stop stops a running work item
the same way, by Pilot, its nudge owed ([`usage.md`](usage.md)), and the store's update every Session in the store
`running` or `starting`, a job's, a Chat's, a Conversation's or a chat run's on no project, by
Pilot, with no nudge owed and a Chat or a Conversation left open, a chat run closed at the update's
`stopped_at` ([`store-update.md`](store-update.md)). It calls no controller in the
transaction. A running Session's Turn stays in flight: once the stop
commits, the loop `interrupt:<id>` asks the controller's interrupt, and the relay records the turn
to the `result` the interrupt brings, its lines arriving, its line and state unmoved, its work item
not done. A controller that does not answer the interrupt lets the turn run out; a controller
session or an environment that is gone, a name holding another conversation among them, has no
turn to interrupt, and the relay ends that Turn with
no `result` (a `session-gone` record where its controller session is gone), as it does a turn the
controller never got. A held or starting Session's Turn ends at the stop, unsent, a `server` record
`{"type": "stopped-unsent"}` its last, from which the chat and the session log draw " · Stopped",
and its start sends nothing more, unless its send was already going out: that Turn is put back in
flight and interrupted (`send_turn`, above). A running turn's stop writes none: its relay records
the interrupt's `result`. An `idle` work item whose nudge is owed, its turn ended on a `halted:`
line, is stopped where it rests (`_stop_at_rest`, as Stop and take over stops one), by the
person, its turn as it ended and its nudge owed no more, not done (D169); it held no slot,
and its environment went to the shutdown timer at its turn's end. It is a `409` for a Session that is no work item's, for a job's,
Pilot's own work ("it is Pilot's own work"), which a person stops only through a document's Stop and
take over ([`round-trip.md`](round-trip.md)), for one neither running, starting, held nor idle with its nudge owed ("its
turn has ended", "it is stopped already", "it has failed", "its session has ended"), and for a caller
with no handle.

**`POST /api/projects/ui/sessions/<id>/resume`**, no body (`SessionStartService.resume`), carries a stopped or
failed work item on: a Turn of the server's own, `continue`, or the latest Turn's message while the
Session has no conversation (D037), so that a failed start's Resume carries its brief, or while no
Turn of it has gone out, so that a continuation's carries its message. Its Session's `error` and
current line are cleared, a write-back the controller refused of a document it carries is owed
again ([`round-trip.md`](round-trip.md)), and it passes the gate as a start does, `held` or `starting`,
under a share lock on the project's row, its slot counted before its environment's row is locked.
A nudge owed to it is owed no more: the Resume stands in for it, one continuation, never two. A
nudge carries a run on the same way, its Turn the nudge's words ([`usage.md`](usage.md)).
A stopped or failed work item keeps its environment meanwhile, while it is open: no other start
takes it, and nothing resets or deletes it (D042, [`controller.md`](controller.md)).

- **With a conversation to continue**, its start loop sends the Turn to the controller session it
  has; one that is gone, ended, its name holding another conversation, or whose environment is not
  running (`404`, `409 conflict`) is given up first (the start loop, above), and the start goes on
  from the environment's start, one in `error` among them, and a create resuming the conversation.
  Its environment is never reset, so the conversation carries on in the tree as the session left it.
- **With none**, a start that failed before its first line or a held start stopped before it took
  an environment, it is a fresh start: in a headless session of its own, its controller session
  cleared, in its environment taken back, its claim cleared in the Resume's transaction, so that its
  start renames, stops and resets it as it does a taken one. One gone or deleting is let go, and
  the start takes a free one or creates one. A work item placed by name keeps its environment as
  it stands, never let go, and its start starts it where it is stopped (above).

Once the Resume's Turn is sent, its `started_at` is the Session's `started_at`. The item stays one
item. It is a `409` with no controller configured, for a Session that is no work item's, for a job's
("it is Pilot's own work"), for one whose item is done, "it is closed for good" for one closed so
(below) and "it is done" otherwise, read before its state, for one neither stopped nor failed ("its
start waits at the gate", "it is starting", "it is running", "its turn has ended", "its session has
ended"), for one whose stopped turn is
still ending, until the interrupt's `result` is recorded, and in a finished or an archived project.

**`POST /api/projects/ui/sessions/<id>/close`**, no body (`SessionStartService.close`), closes a worker's item
for good, as the signed-in person ([`work.md`](work.md#closed-for-good)): one open and `stopped`,
whoever stopped it, or `failed`, and one waiting on its documents, done at its turn's end, the latest
run of its conversation, while a registered document of that conversation is open, whatever its
Session's state. Its item is done `cancelled` by them at the close, with no Undo and no note, a
waiting one's done written anew (`RecordService.close_work`, [`engine.md`](engine.md)). The Session
stays as it stands, `stopped` or `failed`, its stop or its error as it was written, or `idle` or
`ended`, owed its nudge no more, its Hold ended, and holds its environment no more
([`controller.md`](controller.md)); it takes no Resume again. Nothing continues its conversation.
The documents an open one registered are read once the close commits, or once its stopped turn has
ended ([`round-trip.md`](round-trip.md)); a waiting one's were read at its turn's end, and the close
reads none and places no job. A block its run holds goes to the person at the close, but through the
job after its turn while that is to come or in flight. The project's row is locked exclusively, as
an item's close locks it, so that the close never interleaves with a Resume, an Archive or the close
of a document of its run. It answers `200` the work item's status. It is a `409` for a caller with no
handle, for a Session that is no work item's, for a job's ("it is Pilot's own work"), in an archived
project, for one whose item is done and waits on no documents ("it is closed for good", "it is
done", "its conversation has gone on", "no document of its conversation is open"), and for one open
and neither stopped nor failed: "its start waits at the gate, and its Stop comes first", "it is
starting, and its Stop comes first", "it is running, and its Stop comes first", "its turn has
ended" and "its session has ended". The brain's `stop_work` with a `reason`, and `add_item`'s
`replaces`, make the same close, by Pilot, first stopping, by Pilot, one that runs, starts or is
held, or is idle with its nudge owed ([`mcp.md`](mcp.md)).

**`POST /api/projects/ui/sessions/<id>/retry`**, no body (`JobService.retry`), is a job's in Resume's place: for
a job of Pilot's own that `failed` or is `stopped`, whoever stopped it, its work item open and not
retried, it places a fresh job for the same trigger, trigger item and title, in a fresh
conversation, at the project's next place, behind every job of the project already waiting, its
Session's `created_at` the press; and marks the one retried `retried_by` the new one and closes it,
done `cancelled` at that instant by the signed-in person, with no Undo and no note, before the new
one is briefed, under the project's row and then the job's Session. The new job passes the gate and
is briefed as any job ([`work.md`](work.md)). The one retried keeps its state, `failed` or
`stopped`. It answers `200` the retried job's work status, which names the new job, `401` and `403`
as the API's gate does, and `404` for an unknown Session. It is a `409` for a caller with no
handle, with no controller configured or no store, for a Session that is no work item's, a worker's run ("it is a worker's run,
which Resume carries on"), a job done ("it is done") or withdrawn by an Undo ("an Undo withdrew it
before its brief went out"), one retried already ("it was retried already"), one neither failed nor
stopped (as Resume's refusals word it), one whose nudge is owed at the quota wall ("it waits for its
nudge at the quota wall", D099), one whose stopped turn is still ending, a job after an item's
close whose item is open again ("the item it follows is open again"), a wait's run whose wait is
done ("the wait it follows is done") or has another run in flight ("another run of the wait it
follows is in flight"), and in a finished or an archived project. The server retries a job on its own only at the store's update's lift: each job
the update stopped, once, through this Retry and its refusals ([`store-update.md`](store-update.md)).

**Finish, Archive and Reopen** stop every Session of the project running, starting or held, a
Chat's and a Conversation's among them, as Stop stops one, by the person, at the transition's instant, before Finish's
close of the open items and before each one's close of the chat and the conversations (`stop_project`,
[`projects.md`](projects.md)); in a finished project, Reopen's stop meets its read-only chat and conversations
alone (D068). The project's open chat's Session and every open conversation's are locked first, whatever
their state, since a message's send moves one under that lock alone ([`chats.md`](chats.md),
[`conversations.md`](conversations.md)). The chat's own Stop,
`POST /api/projects/ui/projects/<id>/chat/stop`, stops its Session as Stop stops a work item's, by any person
(`stop_chat`, [`chats.md`](chats.md)). The brain's `stop_work` stops a work item as Stop does, by
Pilot, or with a `reason` closes it for good (above), and is refused a job's as Stop is
([`mcp.md`](mcp.md)). Finish and Archive stop a job as they
stop every Session; a job held before its brief has no Turn to end.

## The holds

A Hold (`holds`, [`record.md`](record.md)) is a period in which Pilot kept one Session from running
for one reason outside it, of that reason's Hold Kind: the gate's reasons, one to one, `week_halt`,
`five_hour_halt`, `pause`, `store_update`, `outage`, `slot`, `queue` and `conversation`, a job
waiting behind its project's job before it and a work item waiting for the other run on its
conversation among them (D230). A pause that holds three Sessions is three Holds. The gate and the
nudges decide from what they read themselves, never from a Hold, and a held line reads the gate's
reason at display. A held start's open Hold decides one thing, whether its environment is kept up for
it: under `week_halt`, `five_hour_halt` and `pause` it is not, and under any other kind it is
([`controller.md`](controller.md#kept-up-for-a-held-start)).

`turn_hold(db, session, held, at)` (`holds.py`) is its one writer, under the Session's lock, in the
transaction that moves the Session, reads the gate for it or reads what keeps it at rest: it keeps
an open Hold of the reason's kind, ends one of another kind and starts the next at the same
instant, starts one where none is open, and with no reason ends the open one; and it returns the kind
that stood before, by which a start's environment is handed to the shutdown timer or taken back. A
Session has one Hold open at a time, whatever writes at once (`uq_holds_open_session_id`), and a Hold
never ends before it started: an instant read before the lock, or by another process's clock, is
moved up to its start.

- **A held start.** A start the gate holds, `start_work`'s, a brain session's, a run's
  continuation's and a clarification run's, a Resume's and a nudge's, opens a Hold of the gate's
  reason, and so does a start that meets the outage, of the reason the gate reads as it goes back
  to `held`, the outage's where it reads none by then. The release turns it at every read of the
  gate for a held Session, so that a held Session with no Hold gets one there, and ends it as it
  moves the Session to `starting`; a Stop of a held Session and a job's withdrawal before its brief
  end it too. The outage is a process's own ([`controller.md`](controller.md)), so an `outage` Hold
  is that of the process that read the gate.
- **A Session at rest.** A Session owed its nudge ([`usage.md`](usage.md)) is held while something
  keeps the nudge from going (`at_rest`): the first, in the gate's order and by its rules, of a
  usage halt, a work item's alone, its project's pause, but for a job the pause lets through, and a
  store's update unlifted, a job's alone. The quota wall alone holds nothing: a Session at the wall
  that waits for quota alone has no Hold, nor has a halted run that waits by the clock or for the halt
  file's delete alone ([`usage.md`](usage.md#the-nudge)), nor one whose nudge goes out no more, its
  item done or its project finished or archived. Its Hold opens where its nudge comes to be owed, at a turn's end on a
  `halted:` line or at the wall, and at the hard stop. The nudge's and a Resume's carry-on end it
  before the gate's Hold opens, so that a Resume under the halt that stopped the run leaves two
  Holds of one kind, the second starting where the first ends. A Stop, a Close, a Stop and take
  over and the quota wall's settle end it in their own transaction, and Finish's and Archive's
  stops at the transition's instant.

The release (`release`) turns the Holds after it has read the gate for the held Sessions: each
Session not `held` that is owed its nudge or has a Hold open, under its lock, one at a time, has
its Hold turned to what keeps it at rest then, so that one left open on a Session owed no nudge,
which a process of an earlier build moved on, is ended there. Besides the moments the gate opens
(above), a pause asks for the release, a project brought back, the timer `store-update`'s tick
that finds the unlifted update moved ([`store-update.md`](store-update.md)) and the outage's turn
on, so a Hold that a pause or a store's update turns starts as the release reads the gate, a moment
after the pause and up to a tick after the update is made.

## The current line

`current_line` on the Session says what its turn in flight is doing, and is null while none is. Its
keys:

- `state`: `starting` (the session start, or its environment restarting under the turn),
  `thinking`, `writing` (a main-thread text block under way), `working` (a tool call without its
  result yet), `waiting` (a sub-agent running) or `background` (the model's own turn ended with a
  task it left in the background still running);
- `since`: when that state began, or the latest step did;
- `step`: the latest tool call's `tool` and `input`, absent before the first, its `input` null
  while the call's input streams in;
- `agent`: the sub-agent's `type` and `description`, while `waiting`;
- `task`: the `type` and `description` of the background task started last of those still
  running, while `background`, the type `claude`'s `task_type`, `local_bash` a command and
  `local_agent` a sub-agent;
- `tasks`: the main thread's tasks that run, each its `id`, `type`, `description` and whether it is
  `backgrounded`, absent while none runs; the API leaves it out;
- `text`: the latest `starting` or `restarting` record's words, while `starting`.

The session start sets it from each `starting` record it writes, in that record's transaction. From
a recorded line: a `system` `init` or a main-thread `user` line is `thinking`; a main-thread
`assistant` line is `working` with the step of its last tool call, `waiting` with its `agent` when
that call is `Task` or `Agent`, and `thinking` with no tool call. From a forwarded partial: a text
block's start or a text delta is `writing`, a thinking block's start `thinking`, a tool block's
start `working` with that call as the step, its tool named and its `input` null, which the call's
`assistant` line fills in, keeping the step's `since`. A partial that leaves the line as it is
writes nothing. A sub-agent's line, and any other, keeps the state, a `starting` one becoming
`thinking`. A task is `claude`'s own: a `system` `task_started` line starts one, in the background
where its `is_backgrounded` is true or a later `task_updated` line's patch makes it so, as for a
command moved there at its timeout, and its `task_notification` ends it. `claude`'s `result` line,
the model's own turn ended, is `background` while a backgrounded task runs, the worker holding the
Turn open for it; from there only a tool call's line or its block's start, or the notification of
the last such task, moves the state, the worker's nudge and the model's answer to it leaving it
(`current_line.py`). A partial's move takes the Session's lock and writes nothing once the Turn has ended.
The relay moves only a `running` Session's line: one stopped under its turn has none.

## The records

A record is one of four kinds:

| Kind | What it is | Its Turn |
|---|---|---|
| `claude` | a line of the raw response stream, as `claude` printed it, with its controller session and the raw offset after it | the turn it came in |
| `result` | the worker's `result` frame, `{turn, result, isError, interrupted}` as sent, with its controller session and offset | the turn it ended |
| `send` | a person's message, in its place among the lines; its words are the Turn's `words`, and its author the Turn's | the Turn it sent |
| `server` | the server's own line, a JSON object whose `type` says which: `starting`, `start-failed`, `send-failed`, `session-gone`, `restarting`, `environment-stopped`, `stopped-unsent`; `effect`, a tool call's ([`mcp.md`](mcp.md)); on a chat's, a conversation's or a chat run's Session, `closed`, its last ([`chats.md`](chats.md), [`standalone-chats.md`](standalone-chats.md#the-close)); on the Session that registered a document, `read-failed` and `write-back-refused` ([`round-trip.md`](round-trip.md)) | a `send-failed`, `restarting`, `environment-stopped`, `stopped-unsent` or `effect` its Turn's; the others none |

**The writer.** `SessionRecordService.append(session_id, kind, *, payload, turn_id, turn, raw_offset,
controller_session)` is the only one: in the caller's transaction it locks the Session row, reads
the last record, writes the next `seq`, and hands the record to the Session's hub, which sends it once
the transaction has committed. The lock is held until the transaction ends, so a caller commits one
record per transaction. `turn` is the number of the Turn `turn_id`, given where the caller has it:
without it the hub reads the record back. A transaction that ends a Session's stream (`ended` or
`failed`) writes a record in it, or nobody who follows the stream gets its `end`.

**The one read.** `read_records(db, session_id, *, after=0, before=None, turn_id=None, ids=None,
kind=None, payload_type=None, limit, newest_first=False)`, `turn_id` a Turn's records alone, `ids`
the records of those ids, and `payload_type` the payload's `type` to filter on, is the only query of
`session_records` in the server. `TestTheOneRead`
(`backend/tests/services/test_session_record_service.py`) holds the code to it and to the one
writer: it fails on code in `app/` outside the read function that names `SessionRecord`, other than
in an annotation, or the table in a string, and on a `SessionRecord(...)` made outside `append`.
`last_record` and `stream_position` (the controller session and offset to resume at) read through
it.

## The stream

A browser follows a Session on the one SSE connection it holds, `/api/projects/ui/sse/stream?request_id=<id>`
([`sign-in.md`](sign-in.md)), and reads its history by REST. A view subscribes first, then reads the
records by page: what it subscribed after comes live, what came before it reads, and a record it
gets both ways is the same `seq`. The routes are behind the API's `editor` gate and the Session's
use's reader check (`SessionRecordService.require_reader`, `SessionUse.admit_reader`), which the
project's uses pass for whoever the gate admits, and each answers `404` for an unknown Session.

- `GET /api/projects/ui/sessions/<id>/records?after=<seq>&limit=<n>` answers `{records, ended}`: the records
  after `after` (0 by default), at most `limit` (200 by default, 1 to 1,000), in order. `ended` is
  true when the page holds the last record and the Session is `ended` or `failed`.
- `GET /api/projects/ui/sessions/<id>/turns` answers `{turns}`, the Session's Turns in order, each `{turn, at,
  author, message}`: its number from 1, when it was sent (its `started_at`), its author's handle,
  null for the server's own, and what was sent, the server's own message, such as a work item's
  brief or its continuation, or a person's words as the agent read them. No record carries what a
  Turn of the server's own was sent; the session log reads it here ([`work.md`](work.md)).
- `POST /api/projects/ui/sessions/<id>/stream` `{request_id, view}` opens a view of the Session's live frames on
  the caller's connection: `204`; `409` `NOT_CONNECTED` when this process holds no connection under
  `request_id`, the browser's stream just dropped and its next not open yet, to retry; `403` for
  another user's connection.
- `DELETE /api/projects/ui/sessions/<id>/stream`, the same body, closes the view, `204`, and the connection
  leaves the Session's channel once it holds no view of it; `403` for another user's connection, and
  a request id with no connection answers `204`.

A record has one shape on the pages and in the live frames: `seq`, `at`, `turn` (its Turn's
number, null outside one) and `kind`; then a `claude` record's `payload` (the line's JSON, or its
text) and `raw_offset`, a `result` or `server` record's `payload`, a `send` record's `author` (a
handle) and `message`, the Turn's `words`.

The live frames travel as the SSE event `session`, `{session, frame, data}`, to the views, on the
stream's channel `session:<id>`, and on `projects/session-<id>` at
[Core](core.md#its-events-on-cores-channels), there whether anybody looks at the Session or not:

- `record`: a record, in the shape above;
- `partial`: a forwarded `stream_event` line, as `claude` printed it, or a text delta holding the
  text of several, joined (below);
- `end`, with no `data`: after the last record, when the Session is `ended` or `failed`. A view has it
  once. At Core it comes at each end, after a Resume too, and behind a record that is written later;
- `too_large`, `{"seq": <its number>}`, at Core alone, in the place of a record whose event is over the
  1 MiB that Core takes: a page reads that record by REST. The views have it whole.

**The hub.** Only the process that holds a connection delivers to it. With a Core, a Session has a hub
from its first frame on this process to its `end`, and a new one where a Resume brings it up again;
without one, while a connection has a view of it. The hub sends what comes from a queue, in order:

- **A record comes from its writer** (`session_writes.py`), with no read of it. Just before its
  transaction commits it takes its place in the queue, and what comes behind it there, a text too,
  waits until the commit is over. One that did not go through gives its place up.
- **The cursor** is the last record sent. A new hub begins right before the first record that this
  process writes, or, where a view comes first, at the Session's last one: what is before, a page reads.
- **A record is read back** through the one read only where its writer did not have it whole, a `send`'s
  words and author among it, or where one before it is missing here, as one that another process wrote.
  So no text costs a read, and a relayed line none but its own write's.

A connection that goes, or is replaced, drops its views.

**The text's window.** A Session's text goes out as one `partial` frame per 200 ms at most (D191,
`PARTIAL_WINDOW_SECONDS`), the chat's and the session log's alike. A text delta that comes 200 ms
or more after the Session's last text frame goes out at once, as above, and opens a window; one
that comes inside the window is held in the hub, and each delta after it joins its `text` to it. The
window's end pushes the held line as one frame, the shape of the first delta held, and opens the next
window. What is held goes out sooner before any record, before a block's start, which goes out at once
as it is, and before `end`. A timer whose text went out already, or whose hub is gone, pushes nothing.
`pilot_partials_forwarded_total` counts the lines the relay forwards, not the frames pushed.

## Recovery

At STARTUP the job `relay`'s reconcile runs the relay of every Session `running`, or `stopped`,
with a Turn in flight (`Resuming the relay of session <id>`); the job `interrupt`'s asks the
interrupt of every Session stopped with a Turn in flight; and the job `start`'s runs the start of
every Session still `starting` (`Resuming the start of session <id>`), then the release of the held
ones, the outage being off in a fresh process, and the nudges owed ([`usage.md`](usage.md)); the
job `halt-file`'s settles every environment whose halt file may be there or is owed; the jobs `read` and `write-back` run what the
registered documents owe ([`round-trip.md`](round-trip.md)); and the job `store-update`'s takes up
an update left unlifted ([`store-update.md`](store-update.md)). Each run resumes from the rows:

- **Sent or not.** Before it opens the stream, a relay's run reads the controller session's status
  snapshot, a name holding another conversation read as the session gone. The controller has the
  turn when the session is `busy` or `interrupting`, or its `turn` is past the one in the Session's
  last `result` record of that controller session, not created anew since; otherwise the
  Turn, one written before its send, is sent now, unless the Session was stopped under it, when the
  Turn ends with no `result`. A `409 session-busy` on that send that a second snapshot shows sent is
  another process's send.
- **The start** with no controller session goes on from its environment as its rows have it and
  creates the session again; one with a controller session sends its Turn, the brief or a Resume's,
  unless the controller has it. The rows tell where the environment's bring-up stands: the take and
  a fresh Resume clear the environment's claim in their own transaction, and a create's or a
  reset's `202` sets it, so no claim on Pilot's own is the rename, the stop and the reset still to
  make, and a claim with no pod yet a bring-up whose settle is still to await. A reset whose `202`
  was lost reads as not made and is made again. A start released from `held` after its `202` keeps
  the environment's claim ([`controller.md`](controller.md)). Each write the start makes is conditional on the Session
  still being `starting`, under its lock, so a second process running the same start changes
  nothing the first wrote; a headless session the second created is left to the controller.

**The watchdog.** The timer `relay-watchdog` reads the fleet consumer's latest state
([`controller.md`](controller.md)) for every Session with a controller session that is `running`,
or stopped with a Turn in flight, and restarts its relay when the fleet stream says its turn is no
longer running: its controller session not `working`, or the environment `running` with no such
session, on two ticks in a row; or, at once, the environment's pod restart count moved since the
last tick, or the environment reported `stopping`, `stopped` or `deleting`. A restart closes the
relay's stream (`Supervisor.interrupt_loop`), on this process's open relays only, and the run
reopens it, which delivers the buffered `result` of a turn that ended, carries on with one that did
not, meets the session gone and resumes it, or meets the environment stopped and stops the Session.
The log says `Restarted the relay of session <id>: <cause>`. The watchdog ends no Turn and writes
no Session: the fleet stream carries no turn event, so the `result` frame is the end of a turn and
the fleet stream only its watchdog (D004).

## Metrics

- `pilot_records_written_total{kind}`: the records written, by kind.
- `pilot_relays_running`, a gauge: the turns this process is relaying now.
- `pilot_partials_forwarded_total`: the partials forwarded to the hubs.
- `pilot_stream_views`, a gauge: the open views on this process's connections.

## Testing it

The tests are in `backend/tests/services/` (`session_start/`, `test_start_gate.py`,
`relay/`, `test_relay_watchdog.py`, `test_current_line.py`,
`test_session_record_service.py`, `session_stream_service/`, and the uses' own,
`test_session_use.py`, `test_project_uses.py` and a module per use, and `test_environment_stops.py`) and `backend/tests/api/`
(`sessions/`, `testing_record/`), on the fake controller
([`controller.md`](controller.md)): a test plays a turn's lines with `play` and ends it with
`finish`, and calls the relay's run on its own session once the fake holds the turn. The tests that
run a loop from STARTUP, a start through its turn to the claim's stop included, build their
services on `committed_app` with the `supervise` fixture ([`jobs.md`](jobs.md)). The races of the
lock order, a Resume against a start, two starts in one project and two starts in two projects
against the last slot, run on `committed_app` too (`TestLockOrder`), with the threads and lock waits
of `backend/tests/support/locks.py`. The relay's resume and the hard stop are pinned against a
transaction holding the project's row for update while it stops the Session or ends its turn
(`TestRelayLoop`'s `test_a_resume_takes_the_projects_row_before_the_sessions_and_its_create`,
`TestHardStopLoop`'s `test_it_takes_the_projects_row_before_the_sessions`). The autouse
`controller_outage` fixture gives each test an outage of its own, off. A use of no project's is
proved on `ProbeUse` (`backend/tests/support/uses.py`), of Session Kind `standalone`, its Sessions on
no project, its gate the outage alone, its start the store's and its scope no box and no surface,
which the `probe_use` fixture plugs into the container's lookup in place of Chat's use, and a
`committed_app` test through `plug_in`; the start's, the relay's, the records',
the close's, the scope's and Pilot's server's tests run it, and the sessions' routes' tests have it
admit their reader. The stream's tests open test
connections on the connection manager and read the frames queued on them; what Core gets is
`test_session_channel.py`'s, read by a page on a real one, with what a turn costs the database.

A Turn's cause is pinned at each writer's tests, and the cause of the Turns before the column in
`backend/tests/migrations/test_0035_a_turns_cause.py`. The Holds are pinned in
`test_holds.py` (`turn_hold`, the kinds), in `session_start/` (`TestHoldOpens`,
`TestHoldOfAStartSentBack`, `TestHoldTurns`, `TestHoldEnds`, `TestRestHoldOpens`,
`TestRestHoldTurns`, `TestRestHoldEnds`, and `TestHoldsAtOnce`, two releases of one held Session
and a Stop beside a release on `committed_app`), in `job/` (a job held by the
queue), and in `backend/tests/models/session/test_session.py` (`TestHold`, the table's checks).
