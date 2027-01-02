# Work items

A work item is a Session Pilot started, standing on its project's timeline: its Item, its Work and
its Session share one id ([`record.md`](record.md)). This page is the work item as the API gives it
and as the screens show it: its status, its live event, its line and its actions on the timeline,
and its session log; its progress, the time it still takes, its debrief and the debrief's notice are [`progress-and-debrief.md`](progress-and-debrief.md)'s. What the server does to start it through the gate, stop it and resume it is
[`sessions.md`](sessions.md)'s, and the timeline it stands on [`timeline.md`](timeline.md)'s.

The brain places one with `add_item`, started on add by its repository or in an environment it
names ([`mcp.md`](mcp.md), [`sessions.md`](sessions.md)), and the record's testing route
`POST /api/projects/testing/projects/<id>/work` places one so, on every stage but
`prd` ([`projects.md`](projects.md)). The app places one itself as a run's continuation:
the close that leaves none of the documents a work item's run registered open places the work item
that continues its conversation, titled as the run, on its plan task while the plan still has it,
after the answered items, and the end of a pre-ruling pass that asked the writer places the
clarification run that puts its questions to the run's writer, on that run's conversation
([`round-trip.md`](round-trip.md)). Create project, a worker's turn end, a person's close in the
app of an item of Pilot's own and a wait's firings place the jobs of Pilot's own
([below](#pilots-own-work)).

## Its status

Every timeline item carries `work`, null for every kind but `work` (`WorkSchema`,
`backend/app/schemas/timeline_work.py`). One reader builds it, `work_status(db, ids, *, unreachable)` in
`backend/app/services/timeline_status.py`, for the timeline, for Stop's and Resume's answers, for
the live event, and for [how a work item stands](external-api.md#a-work-item-as-it-stands-now) as the
external API tells the other apps and the tools:

- `state`: its Session's, `held`, `starting`, `running`, `idle`, `stopped`, `failed` or `ended`;
- `current_line`: `{state, since, step, agent, task, text}`, the Session's current line
  ([`sessions.md`](sessions.md)) with every key present, null where it leaves one out, `step`
  `{tool, input}`, `agent` `{type, description}` and `task`, the background task a `background`
  line waits on, `{type, description}`; null while no turn is in flight;
- `environment`: `{id, name}`, the env chip, on the item and its session log's head, as the Environment's row stands: null
  until its start has one; a done item's names the project that took the environment after it, or
  its id while it is free ([`controller.md`](controller.md));
- `started_at`: the Session's, when the controller confirmed its session or a Resume's turn was
  sent, so that a held or a starting time does not count; null before;
- `error`: only while `failed`, the latest Turn's error, else the Session's: a turn's failure is its
  Turn's, a start's the Session's;
- `autopilot`: the switch's setting its start was briefed under;
- `held_reason`: why the gate holds it as the gate reads now, a worker's run's `week_halt` or
  `five_hour_halt` ([`usage.md`](usage.md)), `paused`, a job's `store_update`
  ([`store-update.md`](store-update.md)), `controller_unreachable`, `slot`, a job's `queue`, or a
  worker's run's `conversation`, another run on the conversation it resumes; while it is `idle` with
  its nudge owed, what holds that nudge, a usage halt, `paused` or a job's `store_update`; null in any other
  state, while the gate has opened for it and its release is under way, and while nothing holds its
  nudge;
- `limit_wait`: what the nudge of a run that a usage limit cut off, no usage halt covering the limit,
  waits for by the clock (D397, [`usage.md`](usage.md#the-nudge)): `{kind, at}`, `kind` `reset`, `at`
  the reset the run named, or `kind` `retry`, `at` its next try; null while a halt or the pause holds
  the nudge, which `held_reason` says, once the time has come, and for any other work item;
- `held_running`: while it is held for a slot, the running work items of the maximum that closed
  the gate, across every project or its project's own ([`sessions.md`](sessions.md)); else null;
- `note`: Pilot's reason for closing it for good through `stop_work` or `add_item`'s `replaces`
  ([below](#closed-for-good)), which its done line carries under its title; null while it is open,
  after a person's Close and after any other close;
- `stopped_at` and `stopped_by`, who stopped it by Stop, Finish or Archive, or Pilot, through its
  `stop_work`, a usage halt's hard stop or the store's update: only while `stopped`, `stopped_by`
  null when no one did;
- `stopped_cause`: `environment_stopped`, `environment_deleting`, `environment_error` or
  `environment_gone` while it is `stopped` with no person's stop, its environment stopped under its
  turn or settled in error, read from the session's last record; for a usage halt's hard stop, its
  nudge owed, the halt that holds it now, `week_halt` or `five_hour_halt`, or `usage_limit` once
  neither does; for a job the store's update stopped, `store_update`, read from its stop, the
  update standing or lifted; null for a person's stop and for an interrupt made elsewhere;
- `pilots_own`: whether it is Pilot's own work, a job ([below](#pilots-own-work)), false for a
  worker's run;
- `setup`: whether it is the setup, the job Create project placed, or a Retry of it, the one job
  with a line of its own ([below](#pilots-own-work));
- `retried`: `{id, at}`, the job a Retry of this one placed and when, a person's or the store's
  update's at its lift; null while it is not retried, and always for a worker's run;
- `nudge_owed`: whether a nudge is owed to it, which carries it on once nothing holds it
  ([`usage.md`](usage.md)): hard-stopped, `stopped`; its turn ended on a `halted:` line, `idle` and
  not done; or at the quota wall, `failed`;
- `progress`: the steps its run published ([`progress-and-debrief.md`](progress-and-debrief.md#its-progress)), in order, each `{code, label,
  state, why}`; empty while it has published none, once it emptied the list, and always for a job;
- `estimate`: the time it still takes, its badge ([`progress-and-debrief.md`](progress-and-debrief.md#the-time-it-still-takes)), null unless
  it is running and shows one;
- `debriefed`: whether it is done and its session gave its debrief ([`progress-and-debrief.md`](progress-and-debrief.md#its-debrief)), which
  the Debrief on its done line opens; false while it is open, for a run that gave none and for a
  job. The read leaves the debrief's text unread: the line shows none of it;
- `waiting_on_documents`: whether it waits on its documents, which its done line's Close closes for
  good ([below](#closed-for-good)): a worker's run of a project not archived, done at its turn's
  end, the latest run of its conversation, while a registered document that a run of that
  conversation registered is open; false while it is open, once closed for good, and for a job.

A work item open waits on you while `stopped` or `failed`, a job only until it is retried, and neither
while its nudge is owed, which its project's badge counts ([`projects.md`](projects.md)). It is
done at the end of a turn neither interrupted nor in error ([`sessions.md`](sessions.md)), but for
the turn its environment's restart left it that came back with no text and no tool call, which
fails it (D137), and unless its turn ended on a `halted:` line, the work stopped halfway
([`usage.md`](usage.md)), cause
`turn_ended`, by no one, or by
Finish's close, and a job withdrawn before its brief by an Undo or its wait's close, cause
`withdrawn` ([below](#pilots-own-work)); a worker's item closed for good is done `cancelled`
([below](#closed-for-good)), one done at its turn's end so anew, and so is a job its Retry replaced
([below](#pilots-own-work)); each leaves the badge. A worker's run and the setup then draw as their done line
([`timeline.md`](timeline.md)); any other job shows its ended mark on the item it follows from, and
a withdrawn job nowhere ([below](#pilots-own-work)).

## Live

A write of a work item's state, its current line, its `started_at`, its `error` or its steps emits
the bus's `WorkMoved(project_id, work_id)` in its transaction, and `ProjectChanged` too when its state moved,
since that moves the project's tab and head (`work_moved`, `backend/app/services/work_status.py`);
equal events of one transaction go out once. A call of the progress tools that changed none of the
steps' codes, labels, whys, kinds, marks, states or order emits none. A Chat's Session has no work item: its state's move
raises `ProjectChanged` alone. A pause and a resume move the reason on the project's held items
and those whose nudge is owed, each a `WorkMoved`, and the release of the held starts tells every work item it still holds,
since the outage's turn or the slot's count may have moved its reason. `ProjectEventService` sends a `WorkMoved` as the
event `work_moved`, `{project_id, item_id, work}`, `work` read after the commit, and nothing for
a Session with no work item: on [the channel of its project's feed at Core](core.md#its-events-on-cores-channels), and on
[the stream for other programs](sign-in.md#the-stream-for-other-programs).

`useProjectMoves` (`frontend/src/hooks/use-project-events.ts`) hears those of the project that the page shows,
behind Chat and the dashboard too, and writes each `work` into the item in its project's timeline as read, and into
each item's `job` and `after_turn` that is the same job (`moveWork`), with no read of its own, and the session log
follows. A move heard while that timeline is being read goes over the read once it lands. Another project's moves go
unheard, so its timeline is read again as it is shown.

## On the timeline

An open work item, a worker's run or the setup (`WorkItem`,
`frontend/src/components/timeline/work.tsx`), is the following; every other job shows on the item it
follows from ([below](#pilots-own-work)):

- **Its head**, an item's head ([`timeline.md`](timeline.md)), with the env chip once its start has
  an environment, but for Pilot's own work: the environment's name in the mono face, going nowhere,
  its full name the tooltip (D168; `EnvironmentChip`, its session log's head's too, D320, and a conversation's, D312); on the timeline none at 600px and below,
  where the session log's head and a conversation's box show its server icon alone, a button whose
  tap opens the full name ([`ui.md`](ui.md)). Then, while its run is under way, `starting`, `running`, or `held`
  with nothing holding it any more, a pulse, from its start, while it says "Preparing
  <environment>" or "Creating the session": on the timeline the work item's one motion (D167).
  Beside it, 4px from it, once `running` with a `started_at`, the running time, the figure alone, kept on one
  line: "0m", "12m", "1h 5m", past six hours "7h", past two days "2d", counted again every 15 s by
  the wall clock and at once as the page comes back into view (`useNow`), so that a page that
  lived through a suspend keeps time. "Running for 1h 5m" is its tooltip and its accessible name
  (`role="timer"`). After it, while the work item shows one, the badge of the time it still takes,
  alone, 4px further from it than the head's gap, on a line of its own under the head where its row
  would cut it, the row as it was, on a phone as off one
  ([`progress-and-debrief.md`](progress-and-debrief.md#the-time-it-still-takes)). On a phone the
  kind's word, "Work", gives way first where that alone keeps the badge in the row, its icon
  staying and its word a screen reader's (`kind-tight`); where the badge takes its line even so,
  the word comes back, unless the row's buttons still wrap with it (`settle()`, `work.tsx`). The
  row is measured with the link icon and Discuss shown, so that the mouse showing them moves nothing. Then, after the link icon and Discuss, the pair
  ([`timeline.md`](timeline.md)), Session log's icon, in every state, and Stop's, its square red, while `running`, `starting` or `held`, or `idle` with its nudge owed
  (D169): icon buttons with no label, "Session log" and "Stop" their tooltips and their accessible
  names.
- **Its title.**
- **Its one line** (`workLine()`, `frontend/src/lib/utils/status-labels.ts`): a held item's reason,
  "Halted at the week's limit", "Halted at the five-hour limit", "Paused", "Waiting for Pilot's
  update", "Waiting for the controller", "Waiting for a slot · N running", "Waiting for the job before it" or "Waiting for
  the run before it"; an `idle` item whose nudge is owed, what holds the nudge in the same words,
  else, where a usage limit no halt covers cut its run off, "Waiting for the usage limit's reset ·
  11:00" or, with no reset to wait for, "Waiting for a usage limit · tries again at 14:05"
  (`nudgeCue()`), the time with its day where that is not the viewer's today, "24 Dec, 11:00", and the
  words wrapping on a narrow tile so that the time is never cut, else "Waiting for its nudge"; else
  its current line in the chat's working cue (`WorkingCue`), standing still in every state, its
  dancing dots not drawn (`animate={false}`), its icon the state's (D167): the server's own words while it starts
  ("Preparing <environment>", "Starting <environment>", "Creating the session", the trailing "…" left
  out) or its environment restarts; the call it runs alone, in the phase's place, worded as the chat
  words a running call ([`chats.md`](chats.md)), "Reading `…/Example/README.md`", a command's
  description, "Asking kubecoder-fleet start session · <environment>", or "Working" while it names none;
  "Thinking" and "Writing" alone; "Waiting for the <type> agent" and, after a " · ", the
  sub-agent's description, which at 600px and below stands on a line of its own under the cue, the
  " · " dropped, starting at the cue's icon, so that each line is cut at most once and a phase as short as
  "Thinking" never is (operator, 2026-10-31); once the model has ended its own turn on a task it
  left running in the background, "Waiting on a background command", or "Waiting on a background
  task" for a sub-agent, and after a " · " the command's description, as a sub-agent's, with no
  time, which the session log's tail carries (D213). The line is in one colour, the cue's, code in the mono
  face. A call whose input still streams in is its verb alone ("Editing"), and its target joins it
  once the call's line gives it; an empty target is not drawn. "Starting" before a start's first line, and "Waiting for
  Pilot" for a running one with none; "Stopped · <time>", with the cause of a stop made elsewhere
  ("<environment> was stopped", "… is being deleted", "… is gone", "… is in error"), or, for a
  usage halt's hard stop, "Stopped at the week's limit · <time>", "Stopped at the five-hour limit ·
  <time>", or "Stopped at the usage limit · <time>" once neither halt holds, and for a job the
  store's update stopped, "Stopped for Pilot's update · <time>"; "Failed · <error>";
  and nothing once `idle` or `ended`.
- **The row under the line**: the progress button once its run has published steps
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-progress)), then Resume while `stopped` or `failed`, and Close beside a worker's
  item's Resume, never a job's ([below](#closed-for-good)), each
  disabled while the project is archived, as its head's switch is (D012), the API refusing it until
  Bring back. The setup has no
  Stop or Resume: `stopped` or `failed`, not retried and owed no nudge, it offers Retry there,
  disabled while the project is archived. A tile with none of them has no row. Stop, Close and
  Retry ask first in the one question ([`ui.md`](ui.md#the-one-question)), under their button, the
  row standing as it is under it: Stop's act *Stop*, in the danger's colour, its tooltip "Stop the
  session: its turn ends where it is; Resume sends it on" on a running item, and "Stop the session:
  Resume sends it on" on one that starts, is held, or is idle with its nudge owed, whose turn is not
  running (`stopActWords()`, `src/lib/utils/status-labels.ts`); Close's act *Close for good*, in the
  danger's colour, "Close it for good: it takes no Resume afterwards, and what it put to you stays
  open" (`CLOSE_WORDS`); Retry's act *Retry*, in the primary with Pilot's mark, "Retry the job:
  Pilot runs a fresh one for the same trigger" (`RETRY_WORDS`). Stop's or Close's question goes
  with its button, as the item is offered it no more, whichever browser's act took it away.

Stop, Resume and Close for good (`useItemWrites`, `frontend/src/hooks/use-item-writes.ts`; their
buttons' `useAct`, `use-work-acts.ts` beside it) call [`sessions.md`](sessions.md)'s routes and write the answer into the cached timeline, only while the
item there is still in a state the act was made from (`moveWork`). A refusal is the query client's
toast in the API's words, and Resume, or the question, stays offered; the keyboard focus, which
the button pressed lost while it was disabled for its act, goes back to it, Resume or the
question's act, once it is enabled again, where the focus is then nowhere (`useFocusBack`). Once
this browser's Stop or Resume lands and swaps the two, the keyboard focus that was on the button that went goes to the
other's resting button, Resume after a Stop and Stop's icon after a Resume (`useHandoff`,
`work.tsx`); a swap another browser's act made, or one after the focus moved elsewhere meanwhile,
moves no focus. Retry (`useRetry`) calls its route the same way, and once this browser's Retry or
Close for good lands, the focus that was on it goes to the title of the line that takes the tile's
place (below).

### Closed for good

A worker's run nobody will carry on is closed for good (D313): one open and `stopped`, whoever
stopped it, or `failed`; and one waiting on its documents, done at its turn's end, the latest run
of its conversation, while a registered document that a run of that conversation registered is
open (`waiting_on_documents`, above), whatever its Session's state. A person's Close calls
`POST /api/projects/ui/sessions/<id>/close` ([`sessions.md`](sessions.md)): beside an open one's Resume (above),
and among the actions of a waiting one's done line (D314, below). Pilot closes one through
`stop_work` with a `reason`, a run it replaced or one a person dropped, and through `add_item`'s
`replaces` with a `reason`, which closes the run it names in the call that adds the one taking its
place ([`mcp.md`](mcp.md)): one stopped, failed or waiting as it stands, and one a Stop takes,
stopped first by Pilot; its reason is kept as `work.done_note` ([`record.md`](record.md)). Either
way the item is done `cancelled` at the close, by the person or Pilot, a waiting one's done at its
turn's end written anew, with no Undo, and leaves the badge; its quiet line leads with the
cancelled mark and, where Pilot closed it, carries the reason under its title (`work.note`,
[`timeline.md`](timeline.md)). Its Session stays as it stands, `stopped` or `failed`, a failed
one's error kept, or `idle` or `ended` where its turn had ended, owed its nudge no more; a Resume of
it is refused, "it is closed for good". Nothing continues its conversation: the documents its run put
to a person stay open, and their answers continue nothing. The run keeps its environment only while
one of them is open ([`leases.md`](leases.md#what-has-a-lease)). The documents that an open one
registered and that await their read are read once the close commits, or once its stopped turn has
ended, and are then the person's, and no job follows the close
([`round-trip.md`](round-trip.md)). A waiting one's had their read at its turn's end, and the close
reads none, places no job and no debrief's notice: a read still owed runs, and the job after its
turn follows its last read, the pass's end placing the notice and no clarification run. The blocks
its run holds go to the person at the close, a waiting one's once that job has ended. A job takes no
close: one its Retry replaces is closed by the Retry ([below](#pilots-own-work)).

**The done line's Close** (`LineClose`, `work.tsx`) stands among the actions of a worker's run's
done line wherever the timeline marks it `waiting_on_documents`, after Undo: an X icon, "Close" its
tooltip and its accessible name, shown under the mouse as the line's other actions are, and kept on
a phone, as Undo is. It asks first in the one question, its act *Close for good* in the danger's
colour, its tooltip "Close it for good: what it put to you stays open, and answering it no longer
carries this run on" (`LINE_CLOSE_WORDS`): such a run never shows Resume, and what its close takes
away is the continuation its documents' answers would start. Close stays shown while it asks. Once
the close lands, the read that follows draws the line under the cancelled mark, and the focus that
was on the act goes to its title. Close and its question leave
the line once the flag turns false, Pilot's close or the last document's close taking it. The row's
Close and the line's share their question, `CloseAsk` (`frontend/src/components/timeline/work.tsx`),
on `useAct` (`frontend/src/hooks/use-work-acts.ts`).

**A retried setup**, done `cancelled` at its Retry ([below](#pilots-own-work)), reads as its line
(D190) (`DoneLine`, `item.tsx`), drawn from its retry and never as a cancelled line, quiet as a done
work item's: an orange triangle in its kind's icon's place (`--warning-text`), "Retried as a new job" its
tooltip; its title, the link to its session log; Open, the link icon and Discuss under the mouse, and no Undo; and
when it was retried as its time (`retriedOf()`, `hooks/use-timeline.ts`, which reads `work.retried`
whether or not the item is done). On a phone a tap on it opens its log, as on a done work line. Its
article reads `data-state` `retried`. Its session log's tail keeps how it stopped or failed and
adds under it "Retried as a new job · <time>", the words a link that opens the retry's log in this
one's place.

## Pilot's own work

A background job of Pilot's own is a work item too (`JobService`,
`backend/app/services/job_service.py`): a brain session in the store for each trigger, ending
with its turn, fresh but for a wait's run that resumes its previous run's conversation
(below). It is placed in its caller's transaction, under the project's row held exclusively,
at its trigger's instant:

- its Session is kind `job`, in the store repo's root, on the brain's model and effort
  ([`chats.md`](chats.md)), `held`, with no Turn, its `created_at` the trigger's instant; on the
  5-minute prompt cache, but for a wait's run (below);
- its Work has the trigger that started it, the Item that set it off as its trigger item where it
  has one, or, for an offer taken, the Pilot Note whose offer it was, and no repository;
- its Item takes the timeline's next place, where only the setup draws a line of its own (below).

It starts through the gate as a chat does (`start_brain`, [`sessions.md`](sessions.md)): held while
its project is paused, but for the setup and Pilot's read of a document a worker's run registered, a
Retry of either included (D396, [`sessions.md`](sessions.md#the-session-start)), while the store's
update is unlifted, those two too ([`store-update.md`](store-update.md)), and while another job of
its project is before it, so that a project's jobs
run one at a time in the order their triggers came, the chat beside them; taking no slot; boxed to
the project's folder with `pilot-store` handed to it, and its create made again for a bounded time
while that folder is not on disk. Its brief is composed as it leaves the gate, from the record as it
then stands (below). Its item is done at its last turn's end, the follow-up's where it gets one
([`chats.md`](chats.md)), and its project's next job goes on then. Neither a person's Stop or Resume
nor the brain's `stop_work` takes it ([`sessions.md`](sessions.md)); Finish and Archive stop it as
they stop every session, and the store's update while it runs or starts. One job is placed per
trigger, never one for several; a wait's run is one trigger, however many firings it takes.

**The prompt cache.** A job of trigger `setup`, `worker_turn_ended`, `item_done` or `offer_taken` runs on Claude
Code's 5-minute prompt cache (D141): its create's `env` carries `CLAUDE_CODE_PROMPT_CACHE_TTL=5m`
after `PILOT_SESSION`, at its start and at the relay's create of it anew alike, a finished
project's job's too (`FIVE_MINUTE_JOBS`, `backend/app/services/job_use.py`). Such a job
starts fresh and ends in one turn, so an hour's cache, whose writes cost more than the 5-minute
cache's, buys it nothing. A wait's run, which may resume its previous run's conversation within
`CACHE_EXPIRATION_TTL` (below), a chat and a work item's run carry no such entry and keep Claude
Code's own, the hour on a subscription within its usage limits.

**The triggers.** Five place a job:

- **The setup**: Create project places it after the opening, titled "Setting up the project",
  trigger `setup`, and the setup runs under the pause Create writes, so the work items it places
  are held, each "Paused", until a person resumes the project ([`projects.md`](projects.md)); Pilot's
  Create of an unattended draft writes none, and they start as in a running project.
- **A worker's turn ended**, trigger `worker_turn_ended`, its trigger item the run: after every
  worker's turn that ends neither interrupted nor in error, nor on a `halted:` line, a continuation's
  and a clarification run's included, whether or not it registered documents, once the turn-end read
  has settled every
  document the run registered ([`round-trip.md`](round-trip.md)). A run that registered nothing has
  it placed in its turn end's own transaction; one that did, in the transaction of the read that
  leaves none of its documents awaiting it, a failed read settling too. It is titled `Pre-ruling
  <places>`, each registered document's place `<folder>/<seq>` in the order registered, joined "a, b
  and c", or "Deciding what is next" for a run that registered nothing. One per run, and none in a
  finished or archived project; a Stop, a failed turn or an environment stopped under the session
  places none.
- **An item of Pilot's own is done**, trigger `item_done`, its trigger item the item, titled
  "Deciding what is next": a person's close in the app of an item a session of Pilot's own added, a
  chat's or a job's, in the close's transaction ([`engine.md`](engine.md)): answered, Done, an
  action's Done, Reviewed. A close the chat records on a person's behalf places none, the chat's own
  turn carrying the ruling out (D139), and neither do a notice's Read, Pilot's own Done, Pilot's
  close of an item of its own at the save that writes its last open block's `done` (D138), Finish's
  close, a registered document's close, an item a worker's session added and the archive question,
  which no session added. The chat's close and the save's are consumed on the spot, by the chat's
  Session and by the Session the save is credited to, so that neither offers an Undo after it, as
  after a job's brief (D225, D226).
- **An offer taken**, trigger `offer_taken`, naming the Pilot Note whose offer a member took and no
  trigger item, titled `Starting the work offered on <local id>`: a member's press of the offer of
  Pilot's note on an action ([`timeline.md`](timeline.md#pilots-note-on-an-ask)), placed at the
  taking's instant in the press's transaction, which holds the project's row. Nothing withdraws it,
  a taking being never undone.
- **A wait's firings**, trigger `wait_fired`, its trigger item the wait, titled `Checking "<wait
  title>"`: placed by the batcher once the wait's oldest pending firing is the quiet window old and
  no run of the wait is in flight, taking at its brief every firing still pending
  ([`waits.md`](waits.md)).

**The briefs** (`BriefService.job`), each Markdown, its blocks a blank line apart, a line that does
not hold left out, open with the skill line and the frame, `Pilot's brief · <kind> · project
"<name>" · /work/Projects/<folder> · <UTC stamp>`, the stamp the brief's own and the name left out
where the project has none, the project's link on the line under it
([`chats.md`](chats.md#the-brief)), then the switch's line, as the chat's brief words
it, and its unattended line while the project is unattended, as the chat's brief words it too
([`chats.md`](chats.md#the-brief)); then, for a trigger that came while the project was paused, `Paused <stamp> to <stamp>: this
job's trigger happened while the project was paused; the record moved on meanwhile.`, that pause
from its start to the resume that ended it, which the setup's never carries. Ahead of it, the brief
of Pilot's read of a document, which goes on under a pause, carries the chat's line on a pause that
stands, `The project is paused since <stamp>: anything you start is held until it resumes — say so.`
The setup's carries instead, while Create's pause stands, the project paused
and its latest pause Pilot's (D083), never a person's, `Create project paused the project: every
work item you add is held until a person resumes it.` Then the trigger's payload, below, and after
it the project's state and the handbook whole, as the chat's brief carries them, a job's seqs first
([`chats.md`](chats.md#the-projects-state)). By trigger:

- **The setup**: `/plan`, kind `the setup`; `The project was created <stamp> from draft-<number>;
  its folder is now /work/Projects/<slug>.`, `The draft: project.md (the opening item <id> holds
  the words that started it; the draft's copy and what the chat attached hang on it).` and `The
  plan: plan.json, empty.`; its seqs line names the job alone.
- **A worker's turn ended**: `/pre-rule`, kind `a worker's turn ended`, where the run left the pass
  something: a document it registered, one whose read failed included, a debrief its session gave,
  or a block it researched; else `/plan`, under the same kind line and with the same lines, its
  What is next taking them with no pass before it (D244). The work item's line, `The
  work item: "<title>" (<id>)`, its plan task, repository, environment by its id and controller
  session by its name, each that it has, `; its turn ended <stamp>` and ` — the item's last line:
  "<line>"`, the last non-blank line of the text its turn ended with, where there is one and the run
  registered a document; then
  `Registered this run, in the order registered:` and a line per document, `- <path> (<item id>) —
  published` or `— read failed: <reason>`, or `Registered nothing this run.`, which, where the turn
  ended with text, goes on ` Its final message, whole:` and the text, each line quoted with `> `
  (a blank one `>`), the work item's line then leaving its last line out, so that a finding stated
  only in a silent turn's message reaches the pass whole (P-291); then `Attached on the
  work item: 1 file (timeline.json lists it).` or `<N> files (timeline.json lists them).` where some
  are; then, where its session gave its debrief, the stage's full debrief, which the pass reads, an
  exception the operator ruled to what the brain is given (D219), each heading a line of its own:
  `The stage session's debrief, as given:` and its words, the whitespace they end in left off;
  `The debrief's entries, each whole and as given, in the order given, under its section, round,
  role and time:` and per entry `- <section> · round <n> · <role> · <time>`, ending ` · passed` or
  ` · failed` where it has a result, and under it, set in two spaces, `Why this round was needed:
  <why>` where it opens a round and its words, all left out where the debrief has no entry; `The
  loop's figures, as given:` and the figures, where it gave them; `The work items the debrief's
  notice carries, each with the time its stage took, its turns summed:` and `- "<title>" (<id>) —
  <time>` per work item the notice carries, or takes when it is placed, in timeline order
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)), a time reading as the full debrief's, `<1m`, `17m`, `1h 40m`;
  and `The project's journal, journal.md, whole:` and its text, or `The project's journal:
  journal.md, empty.`, this the one brief that carries the journal; then,
  where the work item or another on its conversation was given claimed actions, its
  standing naming theirs, so that a continuation's names those of the run it continues and a retry,
  on a conversation of its own, takes them from it (D100), `The claimed actions given to this work
  item, as they stand:` and a line per action in timeline order, `- <path> (<item id>) <local id>
  open, claimed`, `… open, claimed, handed back to the operator: leave it to them` once the run no
  longer holds it ([`round-trip.md`](round-trip.md)), `… open, its claim gone`, or its close as the
  record holds it, a person's Done meanwhile included; then, where the run was given blocks to
  research, its standing naming theirs as a claim's is, `The blocks this work item researched, as
  they stand:` and a line per block in timeline order, `- <path> (<item id>) <local id> open`, `…
  open, handed back to the operator: leave it to them`, `… open, claimed` where it was claimed
  since, or its answer as the record holds it, `Q1 "Two hosts" (by ada)`.
- **The writer answered**, the job after a clarification run's turn, trigger `worker_turn_ended`,
  its trigger item the run ([`round-trip.md`](round-trip.md)): `/pre-rule`, kind `the writer
  answered`; `The clarification run: "<title>" (<id>), of the work item "<title>" (<id>)[, task
  <id>]; its turn ended <stamp>.`, the work item whose conversation it resumed; then per document
  the pass asked about, in timeline order, `Asked <stamp> on <path> (<item id>):`, a line per
  question, `- <local id>: <question>`, the block named `<local id> "<heading>"` where it has a
  section of its own, and the writer's answer as the document records it: `The writer's answer, as
  recorded on the document:` and `- <local id>: <part>` per block, its further lines indented two
  spaces; or `The writer's answer, as recorded on the document, whole — the reply did not keep the
  asked headings:` and the reply quoted, `> ` a line; or `The writer's answer: none — the run's turn
  ended with no text.`. Then the files attached on the run and what it registered, as a worker's
  turn's brief has them, and `This pass asks nothing: what is still unclear is the operator's, the
  clarification beside the ask.`, after `Registered this run: nothing.` where it registered nothing;
  then the full debrief the clarification run's own session gave, with the journal, as a worker's
  turn's brief has them.
  The pass it briefs asks the writer nothing ([`mcp.md`](mcp.md)).
- **An item of Pilot's own is done**: `/plan`, kind `an item of yours is done`; `The item: <path>
  (<item id>), <kind> "<title>"[, task <id>] — <close>.`, the close as the record holds it: a
  one-ask item's block answered or done, by whom and when, its channel and its note as given (a
  confirmation `answered Yes|No by <handle> at <stamp>`, an action `<id> done by …`, an answer an
  option's label, `Agree`, `deferred to <to>`, a question's words quoted, other words quoted with
  `(Other)`); a document's `Done by <handle> at <stamp>; its blocks:` and a line per block; a
  review's `Reviewed by <handle> at <stamp>`. Its return list names the open notes of the item's
  plan task and the plan's own.
- **An offer taken**: `/plan`, kind `an offer of yours was taken`; `The offer, on action <local id>
  of <path> (<item id>), <kind> "<title>"[, task <id>]:`, the action's own section quoted, `> ` a
  line, then `Your note: "<text>"`, `Your suggested answer: "…"` and `Your suggested note: "…"` where
  the note holds them, `Your offer: "…"` and `Taken by <handle> at <stamp>.`; its return list as
  after an item's close, its seqs naming the item the note is on. The plan skill starts the offered
  work as any work item and writes nothing on the block (PilotProjects).
- **A wait's firings**: `/plan`, kind `a wait fired`; the wait's line, what it waits on, since when
  and its task, then `Firings pending, oldest first:` and a line per firing it took
  (their words in [`waits.md`](waits.md)); its return list names the open notes of the wait's task
  and the plan's own.

The brief is the job's first Turn, written as it moves to `starting` ([`sessions.md`](sessions.md)):
at its placement, at its trigger's instant, when the gate lets it through then; else by the release
that moves it. The `item_done` job's brief consumes its item, which takes Undo from it
([`engine.md`](engine.md)).

**An Undo before the brief.** An Undo of the item while its `item_done` job is still held before its
brief, behind the project's other jobs or held by the pause, withdraws the job (D079): its Session
`stopped` by no one, with no Turn, and its work item done, cause `withdrawn`, by no one, offering no
Undo; the next close of the item places a new job. With the project idle the job is briefed in the
close's own transaction, so the item's Undo shows only while the job waits.

**A wait's run.** A wait's close by the brain's `mark` withdraws its run held before its brief, as
an Undo withdraws a job, its firings left untaken. A run within `CACHE_EXPIRATION_TTL` of its
wait's previous run's turn's end, that run's turn ended neither failed nor stopped, resumes its
conversation: its first Turn is the follow-up alone, `Another firing of "<title>" since your last
run:` and the firing lines, under the switch that run's brief stated, which the conversation keeps.
Past it, after a run that failed or was stopped, and for a Retry, the run is fresh, with the full
brief. A resume the controller refuses fails the run at its create ([`waits.md`](waits.md)).

**Retry.** A job `failed` or `stopped`, whoever stopped it, its work item open, offers Retry (D078,
`POST /api/projects/ui/sessions/<id>/retry`, [`sessions.md`](sessions.md)): a fresh job for the same trigger,
trigger item or Pilot Note, and title, at the project's next place, behind every job already waiting, briefed as it
starts from the record as it then stands. Its brief reads its trigger's instant from the first job
of its chain, so a retried setup still says when the project was created, and an `item_done`
retry's brief consumes the item only if the job it retries did not. What the failed job wrote is
in the store and the record, and the new job's brief does not say so: a retried setup's reads as
Create's, `The plan: plan.json, empty.` included. The one retried is marked retried by the new
job and closed in the same act, before the new one's brief is composed, so that the brief lists it
open no more: done `cancelled` at the retry's instant, by whoever retried it, with no Undo and no
note. It keeps its state, `failed` or `stopped`, and its session log, offers Retry no more, and
leaves the badge and every count of what is open; a retried setup reads as its line
([above](#on-the-timeline)). A person has to press it, the route refusing one with no handle, but at
the store's update's lift, which retries each job the update stopped once, by Pilot
([`store-update.md`](store-update.md)). A job
withdrawn by an Undo, done, never ran, and takes no Retry; nor does a job whose turn died at the
quota wall while its nudge is owed, which is not at its end until the run its nudge continues ends
(D099, [`usage.md`](usage.md)); nor a wait's run whose wait is done or has another run in flight. A
wait's run retried is briefed fresh with the firings the runs it retries took, and with any still
pending.

**On the timeline**, a job's `pilots_own` is true, and no job draws a line of its own but the setup
and its Retries, `setup` true (`isLine`, `frontend/src/hooks/use-timeline.ts`): every other job
keeps its entry in `items`, where its session log finds it, and shows on the item it follows from,
as that item's `job` ([`timeline.md`](timeline.md)). A pass shows on each document it pre-rules,
the pass after the writer's reply included; any other job on its trigger item: the worker's run
whose turn ended, the item of Pilot's whose close placed it, the wait that fired; and an offer's on
the item its note stands on. Where several
stand on one item, the latest placed shows, a Retry over the job it retries; where the latest was
withdrawn, the one before it, so that a withdrawn job shows nowhere. A worker's run carries besides,
as `after_turn`, the job after its turn, its latest Retry where it was retried, wherever that job
shows (`jobs_on`, `backend/app/services/working_on.py`).

The job draws in one of three forms (`frontend/src/components/timeline/job.tsx`, `jobForm()` in
`status-labels.ts`), each opening its session log, whose tail says what they have no room for: why
it is held, the stop's cause, the error.

- **Under way**, while it is held, starts or runs, or its turn ended owing its nudge: a ghost
  button, the pulsing dot, Pilot's avatar and the job's title (`JobButton`).
- **Failed or stopped**: the same button with no dot, in the destructive colour, "<title> · Failed"
  or "<title> · Stopped", and Retry beside it while the job offers it (`offersRetry`), disabled
  while the project is archived. Retry asks first in the one question
  ([`ui.md`](ui.md#the-one-question)), its act *Retry* in the primary with Pilot's mark under the
  mouse, "Retry the job: Pilot runs a fresh one for the same trigger" its tooltip
  (`<testId>-ask`, `timeline.job.retry-ask` on the timeline and `overlay.job.retry-ask` in a
  document's head). Its act pressed from the keyboard puts the focus on the job's button once it
  lands, the one the retry's job then draws in.
- **Ended**: Pilot's mark without the avatar's circle, an icon button (`JobMark`).

A done line draws the ended mark first among its actions, shown with them, and the other forms at
its end before the time, shown always; on a phone it draws no mark, and the other forms take a row
under its title. An open card's head draws the job after its time; an opened document's head and a
worker's run's session log's draw it among their buttons ([`documents.md`](documents.md), below); a
phone's menu of a wait's line offers it as a row before *Copy link* and Discuss. The line of an item Pilot is
working on draws none: its one button is the pass's ([`timeline.md`](timeline.md)).

A job has neither the env chip, the store's once its start takes it, nor Stop or Resume. A pass's
job, and the job after the writer's reply, stops through Stop and take over on a document it goes
over, by the person, and the lift never retries it ([`round-trip.md`](round-trip.md)). Its session
log's head names no environment. A failed or stopped job offers Retry, and its project's badge counts
it, until it is retried.

## The session log

At `/projects/<project>/sessions/<session>`, under the project's address
([`projects-screen.md`](projects-screen.md)), the item's id, the project's route opens the session
log (`SessionLogOverlay`, `frontend/src/components/overlay/session-log-overlay.tsx`, on
[`documents.md`](documents.md)'s `Overlay`). An open item's Session log, a done work line's Open and
its title, and a job's button or mark go there, on a phone a tap on the done line
([`timeline.md`](timeline.md)). An address that names no work item of the project reads "The session
log did not load".

**Off a phone it is a popover** (`sheet pop`, a dialog) over the tab showing, the timeline or a
document's (D147), in one place and of one size whichever item it opens from: 90% of the column's
text width, centred on it, between the stage's top and bottom, at most 560px high. It does not
scroll with what lies under it, which keeps its scroll and is not `inert`. Its cross,
Esc and a press outside it close it, and so does a click on a link to its own address, so that the
button that opened it closes it; a press anywhere else outside it closes it and then does what it
does, so that a line's title or a job's button opening another log shows that log in its place. At
the log's address the tab under it is the one the project's tab line showed last, which the close
goes to, replacing the entry, the focus going back to what opened it without scrolling. **On a
phone** it is a view pushed over the tabs, or over the view it opened from.

- **Its head**: "Session log", the session's id its tooltip (`Session <id>`), over the item's title
  and, but for Pilot's own work, a dot and its environment in the item's env chip once its start
  has one, going nowhere, on a phone its icon alone with its popover ([above](#on-the-timeline);
  D147, D320). A
  worker's run's head carries the job after its turn, its `after_turn`, in whichever form it stands
  ([above](#pilots-own-work)), and that job's log then takes its place, on a phone pushed over it.
  The popover has no Discuss; the view on a phone has, with the link icon left of it, the pair,
  quoting the work item into the chat ([`chats.md`](chats.md)), so that a finished work item is
  discussed from there (D127), and before them the Debrief, where the item has one
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debrief)).
- **What each turn was sent**: before a turn's reply stands what the server sent it, as Pilot's
  message, "Pilot" and its time under it (`SentMessage`, `.log-sent`), cut after 8 lines with Show
more over the end of the last and, once opened, Show less after its last word, the one pressed
handing the focus to the other (`Clamp`, `components/shared/clamp.tsx`): a work
  item's brief, a continuation's message, a Resume's `continue`, every turn with no author, in a work
  item's log and a job's alike (D150). A turn sent and not yet answered shows its message alone, and
  so does one the gate holds before it is sent, a Resume's, a continuation's or a nudge's.
- **Its body**: the session's records rendered as the chat renders a reply, one reply per turn
  (`ReplyBody`), each under what it was sent, bare in the log's column, 6px in from either side (D002): the text as Markdown, the
  runs of tool calls with their summaries, a sub-agent's card with its own steps, the phantom of the
  text block under way, a failed turn's error, each effect of the session's calls, and the server's
  word on a document the session registered, as a notice: "Could not read <path> because <reason>"
  for a read that failed at its run's end, "Could not write <path> back because <reason>" for a
  write-back the controller refused ([`round-trip.md`](round-trip.md)). A call that changed the
  record is its effect line in its own place, never inside a run of calls, a check before `<verb> ·
  <label>`, "Registered · inbox/3" or "Attached · <title>" ([`mcp.md`](mcp.md)) (`EffectLine`,
  `components/chat/tool-call.tsx`); its click goes to its block's address, else its item's
  ([`timeline.md`](timeline.md)), a draft's ask to the ask in the Draft tab, as a quote's chip does
  ([`ui.md`](ui.md)). An earlier turn ends on its time, with " · Stopped" after an interrupted one
  or one stopped before it was sent, and " · Failed" after a failed one.
- **Its tail**: while the item is held, starts or runs, the working cue: the held reason, what the
  turn in flight is doing, or "Starting" and "Waiting for Pilot" before its first record. A turn
  whose model has ended its own turn on a task it left running in the background reads "Waiting on
  a background command · <description> · <time>", the time how long the turn has waited since,
  "3 min 20 s" (`activityOf`, `lib/chat/activity.ts`); the worker's nudge and the model's answer to
  it leave it as it is, and the command's call reads as running until the task's notification
  (`isRunning`, `lib/chat/view.ts`). Its dancing
  dots run while a turn runs or comes up, and stand still, its icon and words kept, while the gate
  holds the start and while a nudge is owed. Otherwise
  how it ended (`sessionLogTail()`): "Stopped by you · <time>", "Stopped by <name> · <time>",
  "Stopped by Pilot at the usage limit · <time>" after a usage halt's hard stop, "Stopped by Pilot
  for its update · <time>" after the store's update's stop, the cause of a stop
  made elsewhere, "Stopped", "The turn ended · <time>", or "Failed", the error over
  it where the last turn shows none. A run whose turn ended on a `halted:` line, its nudge owed,
  shows under "The turn ended · <time>" what its line shows: what holds the nudge, the usage limit's
  reset or the next try with its time, or "Waiting for its nudge" (`nudgeCue()`).
- **It follows the item's `work`** as the timeline holds it, live, so that a Resume carries the log
  on, and it sticks to its end while it grows and while its view gets shorter: only the reader's
  own scrolling up, by the wheel, a key or a drag, lets go, and scrolling back down to the end
  picks it up again (`useStickyBottom`, as the chat's, [`chats.md`](chats.md)).

The records come through `useChatStream` (`hooks/use-chat-stream.ts`, over
`frontend/src/lib/chat/session-view.ts`): it reads the records by page from the first and follows [the session's
channel](sessions.md#the-stream), a record it got both ways once. A read that fails drops the view, which opens again
after its last record. The stream's `end` ends nothing here: the tail follows `work`. What
each turn was sent is read apart, from `GET /api/projects/ui/sessions/<id>/turns` (`useSessionTurns`,
`hooks/use-session-turns.ts`), since no record carries a server's turn's message, and read again once
a record names a turn the last read did not hold, at each move of the work item's state, whose event
follows the commit that stores a held Turn, and at every open of the log; the log merges the two by
the turn's number.

**The view.** A record outside any Turn, the start's lines, a failed start and a gone session, falls
in the Turn in flight, else in the next one. A Turn ends at its `result`, at a failed send or start,
at its environment stopped under it, or, where it ended with no record, where a later Turn's records
begin. A `read-failed` or `write-back-refused` record is written after the run's last Turn ended,
and stands at that Turn's end; a call or a sub-agent still running then was stopped with it, and
draws with no spinner. A Stop of a held or a starting item ends its Turn with a `server` record
`{"type": "stopped-unsent"}`, its last ([`sessions.md`](sessions.md)), and the Turn ends
" · Stopped", as an interrupted one does. An
`isError` result shows its text as the failure, or "The turn failed." where it has none. An effect
stands on the call whose tool-use id it names, whether its record was written before or after the
call's `assistant` line: one whose call's line has not come yet waits for it, so a streamed log
shows it on its own first and then on its call, and one whose call no record shows, with no
tool-use id, is a step of its own in its record's place (`buildChatView`,
`frontend/src/lib/chat/view.ts`).

**A step line** (`summarizeTool`, `frontend/src/lib/chat/tools.ts`, drawn by `StepWords`) is in one
colour, its step line's in the chat and the session log and the cue's in a work item's line, a
failed one red throughout; what it names as code, a command without a description, a path, a glob
or an environment's name, is set in the mono face, and a search's pattern keeps its quotes. A
call's line opens on its verb, so that a running one reads as a status alone: "Reading
`…/chat/tools.ts`", "Asking kubecoder-fleet start session · <environment>", "Using Skill",
"Starting the Explore agent", and once done "Read …", "Asked …", "Used …". A call on an MCP server
reads "Asking <server> <tool's words>", the server named as configured and none renamed (D204); Pilot's
own server, `pilot`, keeps verbs of its own ("Adding an item", "Recording an answer"), a worker's
`set_progress` reading "Publishing its steps" and `set_progress_step` "Moving a step", and a tool of
it with no verb of its own "Using <tool>". A command's description, the
model's own sentence, stands alone, without a verb, and so does an agent's, its type after it,
"Find the chat's cue · Explore agent", its card's head in the chat and the session log too. A run
of calls is one line in its usual colour, "Ran 3 commands, used a tool, used gitblit 4 times · 8
steps", an MCP server's calls counted under its own name, "used youtrack once", Pilot's as "changed
the record N times" and a worker's progress calls as "updated its steps N times"; its failures "· N
failed" after its steps, the one red in it. Under the mouse a run's line stands in a rounded box,
its border clear away from the mouse so that nothing moves under it, 6px out of the reply's column
on either side; opened, the box stays, round the line and its calls, a divider under the line. Each
text a run's line shows, its words and its count
of steps, stands at least 200 ms: once the text differs from the one shown, the line waits 200 ms
and shows the text as it then is, the wait never starting over, so that a call that came and went
within it never shows (`useHeld`, `hooks/use-held.ts`); its failures change at once. A running
call's spinner shows once that call has run a second (D203), counted in the page from when it first shows
the call running, on the call's own line, its run's line and an agent's card alike: a quick call
shows its icon throughout, the next call waits a second of its own, and the spinner goes at once.
A line stands 24px high, code in its words or not, its code's mono span set within the line's
height; its icon, as the working cue's, stands on the middle of its words' capitals.

**The chat's view code** is the chat mockup's, shared by the session log and the Chat tab
([`chats.md`](chats.md)): `frontend/src/lib/chat/` (the records on the API's record types,
`claude`'s lines, the stream's state, the view, the tool summaries, the activity, quotes, times and
the transport), `frontend/src/components/chat/` (a reply's body and cue, the phantom, the steps, a
tool call, a step line, the delta fade, a quote chip and the working cue, beside the Chat tab's own
pieces), and the hooks `use-chat-stream`, `use-now`, `use-sticky-bottom`, `use-own-growth`, `use-held` and
`use-open-quote`. Its
Markdown is the app's one renderer ([`ui.md`](ui.md)).

## Testing it

The status, its event and the routes are pinned in `backend/tests/services/test_work_status.py`,
`timeline/`, `test_project_event_service.py`, the work item's and the job's uses'
`test_work_item_use.py` and `test_job_use.py`, and
`backend/tests/api/sessions/` and `testing_record/`. The browser suites are
`frontend/tests/work/`: `harness.spec.ts`, the fake controller after its streams were dropped,
`timeline.spec.ts`, `stop-resume.spec.ts`, `close.spec.ts`, Close for good, the person's and Pilot's,
`pause.spec.ts`, Pilot's read of a document under its project's pause,
`progress.spec.ts`, the progress button and its open popover as the list moves,
`full-debrief.spec.ts`, the full debrief, `session-log/`, `switch-warning.spec.ts`,
`usage-halts.spec.ts`, `hard-stop.spec.ts` and `nudge.spec.ts`, the usage limits
([`usage.md`](usage.md)), and `registered.spec.ts`, the round trip of a registered document
([`round-trip.md`](round-trip.md)), with `clarification.spec.ts`, the clarification run and its
reply, `claimed.spec.ts`, a claimed action, and `estimate.spec.ts`, the badge of the time it still
takes, as it comes, moves and goes with the run on the work item and in the head, and its read each
minute. What is drawn of a work item's data is the unit suite's: how its line and its log's tail
read in each state (`frontend/src/lib/utils/status-labels.test.ts`), the open item, by the files of
`src/components/timeline/` whose names begin with `work`, its head, its line, Stop, Resume and
Close, the progress button and the badge's place among them, the Close on a done line
(`item-line-close.browser.test.tsx` there), the popover of its steps, a step's why among them
(`src/components/shared/steps-button.browser.test.tsx`), the estimate's figures and its alert
(`eta-badge.browser.test.tsx` beside it), its badge on a phone
(`src/components/projects/phone-head-estimate.touch.test.tsx`), the switch's warning triangle
(`autopilot-warning.browser.test.tsx` and `autopilot-warning.touch.test.tsx` beside it), its session
log and its debrief, by the files of `src/components/overlay/` whose names begin with `session-log`
and `debrief-sheet`, and, beside the chat's view code, what the records make of a turn
(`src/lib/chat/`) and its reply as drawn (`src/components/chat/`). The estimate's rules and
its figures are pinned in `backend/tests/services/step_estimate/`, a step's timing in
`pilot_work_service/`, the status's `estimate` in `timeline/test_timeline_status.py` and the
minute's read in `project/test_project_service_head.py` and `backend/tests/api/projects/`, on
`backend/tests/support/estimates.py`'s `ESTIMATES`, `timed` and `listed`. A spec that needs an
estimate publishes a kind's steps pending, then running, then done: a step first published running
on a work item's first list leaves a timing whose listing is unknown, which counts in nothing.
Pilot's jobs are pinned in
`backend/tests/services/job/` (their placement, the queue, the triggers, the
withdrawal and Retry; `test_job_use_pause.py` what goes on under a pause), `test_start_gate.py`,
`brief/` and
`backend/tests/models/work/test_work.py` (`retried_by`), and where each shows in `TestJobsOn`
(`backend/tests/services/working_on/test_working_on_cancel.py`); the setup as a work item of Pilot's,
its Retry's question and its line once retried, in `work-setup.browser.test.tsx` and
`work-retry.browser.test.tsx` (`frontend/src/components/timeline/`), and the setup its Retry places and
the pause at Create, in `frontend/tests/projects/create-project.spec.ts`; a job as it comes
onto the line of the item it follows from, and in an opened document's head and a run's log's, on
a phone too, its Retry there, in `frontend/tests/timeline/jobs.spec.ts`; a job's forms on a done line, in an open item's head, on a phone's
row and in a wait's menu, and its Retry there, in `item-job.browser.test.tsx`, `job-retry.browser.test.tsx`,
`item-head.browser.test.tsx` and `item.browser.test.tsx`
(`frontend/src/components/timeline/`), one held behind another in `job.browser.test.tsx` there, and a
wait's run coming into its open card's head in `frontend/tests/timeline/waits.spec.ts`; and a job
the pause holds, on its line until the Undo that withdraws it and nowhere after, in
`frontend/tests/timeline/undo.spec.ts`. The session log's popover, over the timeline and over a tab,
is pinned in `session-log/`, and its place and size in
`frontend/src/components/overlay/session-log-place.browser.test.tsx`; what the log shows a turn was
sent in `session-log-sent.browser.test.tsx` beside it, and as the turn is held and sent in
`session-log/turns.spec.ts`. The debrief's read and its sections are pinned in
`TestDebrief` (`timeline/test_timeline_service_debrief.py`) and `TestGetItemDebrief`
(`backend/tests/api/items/test_items_answers.py`), its brief in `brief/`; the Debrief on the line in
`frontend/src/components/timeline/item-line-debrief.browser.test.tsx`, as it comes at the turn's end
in `session-log/scroll-and-popover.spec.ts` and on a phone in
`frontend/tests/timeline/phone-items.spec.ts`, and that it never moves as the actions show in
`frontend/src/components/timeline/item.browser.test.tsx`; the debrief in the log's popover in
`session-log/scroll-and-popover.spec.ts`. The debrief's notice, its placing and what it carries, its
Read and Undo, is pinned in
`TestRecordServiceDebriefNotice` and `TestRecordServiceDebriefNoticeRead`
(`backend/tests/engine/record/`), Pilot's lines in `TestRecordServiceWriteNotable` there, the
work items it carries and their stages' times in `TestOfNotice` and `TestStageTimes`
(`backend/tests/engine/test_debriefs.py`), its read in `TestDebriefNotice` (`timeline/test_timeline_service_debrief.py`),
and each end of the pass that places it in `TestDebriefNoticeAtThePassEnd`,
`TestDebriefNoticeAtAStopMadeElsewhere` and `TestDebriefNoticeAfterARestart`
(`relay/test_relay_service_pass_end.py`), `TestPassEndsOffItsTurnsEnd`, `TestQuotaWallsPass` and the take-over's
test (`session_start/`), `test_clarification_service.py` and
`store_updater/`; the pass's brief, the full debrief and the journal, in
`brief/`. That it comes in live as the pass ends, its links, its Read and Undo, and its phone
views are in `frontend/tests/timeline/debrief-notice.spec.ts`, whose specs run the pass after each
work item to its end in the store (`chats.passing`), or hold it open (`chats.pass(project)`), since
the notice waits on it; its box, the stages' times, Pilot's lines and Details in
`frontend/src/components/timeline/debrief-notice.browser.test.tsx`, its line once read in
`debrief-notice-item.browser.test.tsx`, its fold and Discuss in
`item-head.browser.test.tsx` beside it, and that the badge and the project's status leave it out in
`timeline/test_timeline_status_badges.py`. A spec that reads the badge or the project's status runs
Pilot's job after each worker's turn in the store too, since that job left alone fails to start and
waits on a person.

Each Playwright backend's controller is the fake it serves itself
([`controller.md`](controller.md)), which the `controller` fixture
(`frontend/tests/support/controller.ts`) drives. Its environments are those Pilot's starts create in
it, each read from its work item (`projects.environment`, below); by the environment's id,
`play(env, session, lines)` (answering the lines' offsets), `finish(env, session, outcome?,
result?)`, `restart`, `setStatus`, `settleStarts`, `removeEnvironment` and `unreachable`; then
`settleCreates(status)`, what a create brings its environment to, null holding it `provisioning`;
`outage(on)`, returning once the backend reads the controller as asked; and `dropStreams()`, once the
fleet stream has reconnected; `addEnvironment(env, repo, {exempt?, name?, status?, managedBy?})` puts an
environment in the fake, running by default, as `recordStore()` puts the store
([`chats.md`](chats.md)), and the Environments popup's specs drive more of it
([`environments.md`](environments.md#tests)), and `sessions(env)` and `sessionViews(env)`
read its headless sessions; and the files of an environment as a process in it writes them,
`putFile(env, path, content)`, `removeFile(env, path)` and `fileText(env, path)`, null where there
is none. The fake's verbs that act on every environment hold across a worker's specs, so the
fixture's teardown (`restore()`) undoes an outage, held creates, and a held search or folder read
that a spec left.
A headless session in an environment takes the lowest free name of `claude-1`, `claude-2`, …, as
KubeCoder's do, so a session created anew, by a Resume or after a restart, can get the old one's
name back. `rawTurn(name)` reads the backend
suite's invented turns. The worker's `conditions` fixture reads what the gold bar reads, and waits
at the worker's start for the backend's first outage, its fleet stream's refused first open, to end.
The fleet stream reconnects on the supervisor's backoff, up to 30 s, so a spec whose outage must end
sets a timeout of its own.

Every project a person's Create opens is paused, so a spec that creates one and starts work in it resumes it
first (`projects.transition(id, 'resumed')`). `projects.startWork(project, {title, brief, cwd,
step?, claims?, researches?})` places a work item by `projects.repo`, a repository of the spec's own
(`example/Example-<unique>`), so that its start takes no environment an earlier spec of the worker
left free, and answers its id; `projects.environment(project, item)` waits for the environment its
start took or created and answers its `{id, name}`, the name the project's slug (`slugOf(project)`,
the testing route's), `-2` for a second at once; `projects.work(project, item)` reads its `work`,
`projects.records(session, after?)` its records, and `projects.stop(id)` and `projects.resume(id)`
call the routes as the signed-in person; `projects.setProgress(work, steps)` replaces its list of
steps as its session's `set_progress` does while its turn runs, and `projects.debrief(work, words,
entries?, {subject?, completes?})` gives its debrief as its session's `register_debrief` does, one
invented entry where none are given (`DebriefEntry` their type), with no subject and completing
where left out, and `projects.writeNotable(work, text)` writes Pilot's lines on it as the pass's
`write_notable` does, with no pass; `projects.register(work, path, toolUseId?)` makes its worker's
call, its effect while its turn is in flight, `projects.askWriter(document, [{block, question}])` the pass's
question, and `projects.clarify(document, reply?)` its clarification run, ended with the reply, or
with none started in the writer's environment, where `controller.finish(env, <its session>,
'success', reply)` ends it ([`projects.md`](projects.md)). The `sessionLog` fixture's `tools`,
`runs` and `agents` read a reply's steps and `effects` the effects standing on their own. The `timeline` page
object's `item(id).work` reads the open item (`environment`, `running`, `line`, whose `data-state`
is the Session's state, `cue`, `sessionLog`, `stop`, `row`, `progress`, `steps`, its popover's,
`items` and their `whys`, `resume`, `retry` and `retryAsk`, `stopAsk`, `close` and `closeAsk`, each
question read through `askOf`), `lineClose` a done line's Close, and `item(id).debrief` a done
line's Debrief; of an open debrief's notice, `item(id).stages` the lines of the work items it
carries and `item(id).stage(workId)` one of them (`title`, `time`), `item(id).notable` Pilot's
lines, `item(id).debriefDetails` its Details, and, under it, `item(id).carried(workId)` a work
item's part (`title`, `ended`, `text`, `full`, `sessionLog`); its `item(id).job` Pilot's job on the
item (`root`, with `data-form` its form, `pulse`, `retry`), and the `sessionLog` fixture the log
(`sessionLogAddress()`, `overlay`, the popover or the view), its head (`head`, `sub`, `close`, the
job after a run's turn `job`, a phone's `debrief` and `discuss`) and what each turn was sent
(`sent`, `sentTexts`). The `debrief` fixture (`DebriefPage`,
`tests/support/page-objects/debrief-page.ts`) reads the debrief at `debriefAddress()` and the full
debrief at `fullDebriefAddress()`: the head, the words, `full` and the table's rows. A job's own
entry draws nothing: `timeline.item(jobId).root` has none. A spec placing an
item in a project while a work item's start there still writes waits for that item to run first. The
backends run with `WORK_PARALLELISM_MAX` 10000 and `PROJECT_PARALLELISM_MAX` 3
(`loadAppBackendEnv()`, [`controller.md`](controller.md), which also gives them their store,
[`chats.md`](chats.md)): a worker's specs share a backend and leave work items running, each in
projects of its own, so the slot across every project never closes, and a project's fourth running
or starting work item is held for a slot.
