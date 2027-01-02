# Usage limits

Pilot watches the subscription's usage app-wide, as KubeCoder's controller reads it, keeps every
poll's reading, shows the week's share in the app, and holds **work items alone** at its limits: a
project's chat and Pilot's own jobs, the brain's work in the store, and Chat's chats on no project
([`standalone-chats.md`](standalone-chats.md)) run under any limit, small in volume and mostly a
person's own doing. This page is the limits as built: the reading, the week's and the five-hour
halts and their settings, the week's overrule, at its halt and ahead of it, the week's usage as the
app reads it, what a halt does to running work, a run halted or paused at its turn's end, the nudge,
the quota wall, the quota weeks, and each turn's tokens. The halts show on the gold bar
([`core.md`](core.md#the-conditions)) and the week's usage on the usage ring
([`pilot-agents-ui.md`](../../agents/docs/pilot-agents-ui.md)), a held or stopped work item's line says why, a
job's session log ([`work.md`](work.md)), the tables are in [`record.md`](record.md), and the loops
and timers run as [`jobs.md`](jobs.md) says.

| Service | Does |
|---|---|
| `UsageService` (`usage_service.py`) | the readings off the fleet stream, recorded |
| `UsageHalts` (`usage_halts.py`) | the halts and the week's overrules, decided from the latest reading |
| `UsageWatcher` (`usage_halts.py`) | decides them again at each reading, overrule and tick, and moves what a turn moves |
| `QuotaOverruleService` (`quota_overrule_service.py`) | a person's overrule, made at the halt or ahead of it, and taken back |
| `WeekUsageService` (`week_usage_service.py`) | the week's usage as the usage ring shows it, read and told |
| `usage_answer.py` | the plan's limits and the week by product, off the usage endpoint's answer |
| `HaltFileService` (`halt_file_service.py`) | the halt file |
| `halted_line.py` | the `halted:` line a run that stopped halfway ends its turn on |
| `nudge_clock.py` | the clock a halted run's nudge waits by, where no halt covers the limit |
| `quota_wall.py` | the quota wall: how it is told, and when there is quota again |
| `QuotaWeekService` (`quota_week_service.py`) | the quota weeks, brought to each reading's reset |
| `token_counts.py` | each turn's tokens and cost |

All are in `backend/app/services/`. The hard stop and the nudge are `SessionStartService`'s
([`sessions.md`](sessions.md)).

## The reading

The controller polls the subscription's usage and serves the reading as the fleet stream's `usage`
frame (`UsageFrame`, [`controller.md`](controller.md)): `{takenAt, stale, staleReason, windows:
[{window, share, resetsAt}], answer}`, a window `five_hour` or `seven_day`, its `share` a fraction
of its quota that may pass 1, a window the endpoint left out missing, and `answer` the usage
endpoint's whole answer, a JSON object. `takenAt` dates the windows and never the answer. A `stale`
reading's latest poll got no answer the controller could read: its windows and its `takenAt` are the
last such answer's, and its `answer` the last that came, which may be a newer one the controller
could not read the windows from. Until the controller has read an answer since its start, `takenAt`
is null and there is no window; `answer` is null until any came, and Pilot reads a frame without the
field so too. `staleReason` is read as text, whatever the controller names. A
window of a code Pilot does not know is logged, `Usage window <code> is one Pilot does not know:
left out`, and left out, so that a frame the controller extends still parses. The stream sends the
reading first on every connect, then after every poll, whatever it changed; Pilot does not call the
controller's `GET /usage`. Each stage reads the
controller it runs on, `CONTROLLER_URL` ([`deployment.md`](../../../docs/deployment.md)).

**What is kept.** The fleet consumer hands every `usage` frame to `UsageService.receive`, and every
poll's reading is kept for an analysis later, none of them pruned: a `usage_readings` row with the
answer whole, and a `window_shares` row per window Pilot knows. A reading is recorded when it
carries figures, an answer or both, when its `takenAt`, if it has one, is not older than the last
one recorded, and when its `takenAt`, its `stale` or its answer differs from the latest recorded's.
So a poll that moved `takenAt` alone is a row, and so is a new answer beside old figures; a reading
that comes again, a reconnect's first frame or a failing poll's, is none. The comparison and the
insert run under `LOCK TABLE usage_readings IN EXCLUSIVE MODE`, which stamps `received_at` too, so
two processes that receive one reading ([`jobs.md`](jobs.md#shutdown-and-two-processes)) record it
once. A character `jsonb` refuses, a NUL or an unpaired surrogate, is stored as U+FFFD, in a key as
in a string (`backend/app/utils/jsonb.py`).

**A reading without figures** is kept for its answer alone (D385): the controller has read no window
since its start, or the answer gave neither. Whatever decides on the usage passes over it, as if it
had not come (`carries_figures()`), and nothing in the app says that it was kept. **The latest
reading**, on this page, is the latest by `id` that carries figures: the halts, the overrules, the
nudges and the quota weeks read it. Each reading recorded with figures is told to the watcher and to
the quota weeks once its commit is done.

**The answer** decides nothing: no halt, overrule or nudge reads it, so a model's own limit in it,
at 100% too, holds and stops nothing. The app shows two parts of it, the plan's limits and the week
by product ([below](#the-weeks-usage)). It holds what the subscription spends, so no log line, error
or metric shows any of it, and no other part of it leaves the server.

Each reading received logs one line: `Usage reading <n> recorded, taken at <time>, with an answer:
<figures>`, with `; stale (<reason>)` for a stale one, and `without an answer`, `before any figures`
and `no figures` in their places; `Usage reading taken at <time>, with an answer: unchanged since
the latest recorded`; `…: older than the latest recorded, taken at <time>, and ignored`; or `Usage
reading without figures or an answer (<reason>): the latest recorded stands`. Why a reading is stale
is the log's alone. The gauge `pilot_usage_reading_age_seconds`, per process, is 0 while the figures
it last received are fresh, the seconds since their `takenAt` while they are stale, and NaN before
the first reading with figures.

## The halts

Two halts, decided from the latest reading and never stored (`UsageHalts`):

- **The week's halt** holds while the reading's `seven_day` share is at or over `WEEK_FIRST_LIMIT`
  and no overrule lifts it (below).
- **The five-hour halt** holds while its `five_hour` share is at or over `FIVE_HOUR_LIMIT`; a limit
  of 0 holds none. It has no overrule.

A window the reading leaves out holds no halt, none holds before the first reading, and a window of
a stale reading counts as reset one minute past its `resetsAt`, the margin for clock skew: its halt
lifts then, until a reading decides again. Either halt holds a work item's start at the gate, ahead
of every other reason, the week's named while both hold (`held_reason` `week_halt` or
`five_hour_halt`, [`sessions.md`](sessions.md)); a chat's start and a job's go on.

A halt began at the receipt of the first reading of the unbroken run of readings with figures that
hold it: one that leaves its window out or puts it under the limit breaks the run, and so does a
stale one past its minute before the next one came. The week's halt held again at an overrule's end
began at that end. It is derived from the readings, so a restart keeps it.

| Setting | Default | |
|---|---|---|
| `WEEK_FIRST_LIMIT` | 0.90 | the week's share at or over which the week's halt holds; above 0, at most 1 |
| `WEEK_ALLOWANCE` | 0.05 | what an allowance adds to the week's share for its target; above 0, at most 1 |
| `WEEK_SECOND_LIMIT` | 0.98 | the allowance's highest target, and the week's share at or over which run-out is offered in its place; above 0, at most 1 |
| `FIVE_HOUR_LIMIT` | 0.75 | the five-hour share at or over which the five-hour halt holds; 0 holds none; at most 1 |
| `WEEK_HALT` | `cooperative_stop` | what the week's halt does to the work items: `no_new_work`, `cooperative_stop` or `hard_stop` |
| `FIVE_HOUR_HALT` | `cooperative_stop` | what the five-hour halt does to them, the same three values |

The backend refuses to start with a first limit over the second. The deployment's chart sets none of
them, so both stages run these defaults ([`deployment.md`](../../../docs/deployment.md)).

**The watcher** (`UsageWatcher`) decides the halts again at each reading recorded with figures, once
its commit is done; at each overrule made, at the halt or ahead of it, and each taken back, once its
request commits; and on every tick of the timer
`usage-halts`, which finds a stale window's minute passed, the halts' one clock. Each decision
first writes, in a transaction of its own, what the latest reading makes of the overrules open
(below). It then acts on what it finds:

- at a halt's turn, on or off, and at an overrule made at the halt, it asks the gate again
  (`release_held`), sweeps the halt files, sends the nudges owed and tells the conditions;
- it tells the conditions too at a reading recorded while a halt holds, since the figures have
  moved, and when an overrule takes hold, ends, is made ahead or is taken back, so that an open page
  closes the week's halt's notification where it may stand no more
  ([`notifications.md`](notifications.md#what-may-stand-on-a-device));
- at a reading recorded while a turn at the quota wall owes its nudge, it sends the nudges;
- at every decision while a hard-stop halt holds and a work item's Session is `running`, it asks for
  the hard stop;
- whether or not a halt holds, it tells the week's usage ([below](#the-weeks-usage)) when that has
  moved: at another reading, at other overrules open, and as a stale week comes to count as reset.

An effect that fails is logged and keeps no other from running. Each process decides from the same
readings, and the halts and the usage it last told of are its own, none at its start, so a halt that
holds at a start is told at the first tick, and so is the week's usage. A turn logs `The week's halt
holds: work items' starts are held` or `The five-hour halt lifted: held work items go on`, an
overrule's end `Quota overrule <id> (<kind>) ended: …`, and what becomes of one made ahead `Quota
overrule <id> (<kind>), made ahead, took hold in the week's halt's place`, `… lapsed: …` or `… ended
unused: …`.

Each halt that holds is a condition of the conditions service, `week_halt` and `five_hour_halt`, after the outage
and the store's update ([`store-update.md`](store-update.md)), the week's first, with its `since`, its `share`, the
reading's `taken_at`, whether it is `stale` and its `setting`, its window's halt setting, and the week's with the
overrule it offers (`GET /api/projects/ui/conditions`, [`core.md`](core.md#the-conditions)); the week's halt alarms
too, its notification standing until an overrule is made after it began, and the five-hour halt shows on the gold
bar alone ([`notifications.md`](notifications.md)). A halt's line gives the reading's age, "as of <time>", only
while the reading is stale (D102): a fresh one is current to within the poll, and has no age to show.

## The overrule

The week's halt offers one overrule at a time, anyone's to make: under the second limit **the
allowance**, its target the week's share plus `WEEK_ALLOWANCE`, summed in decimal so that a reading
at the target reaches it, at most the second limit; at or over the second limit **run-out**, its
target the wall, the whole quota. At the wall, a week's share of 1 or over, it offers none: nothing
runs there, and a run-out made there would be spent at the watcher's next decision, the halt back at
once (D101). The five-hour halt offers none.

**`POST /api/projects/ui/quota-overrules`** `{kind}`, `allowance` or `run_out`, behind the API's `editor` gate
(`QuotaOverruleService.make`), makes it as the signed-in person and answers `201` `{id, kind,
target, made_at}`, `target` a fraction for the allowance and null for run-out. It answers `400` for
a kind that is no overrule's, and `409` when the caller has no handle, an overrule holds already,
the week's halt does not hold, the week's share is at the wall, or it offers the other kind ("Cannot
add the week's allowance because …", "Cannot run out the week's quota because …"): the person gets
the kind they clicked or nothing. Once the make commits, the watcher lifts the week's halt: the gate
is asked again, the nudges owed are sent and the conditions told.

**`POST /api/projects/ui/quota-overrules/<kind>`**, `allowance` or `run_out`, is the same make by a press
that says nothing but its address, for the button of the week's halt [among Core's
conditions](core.md#what-stands-now). It takes no body, refuses with the same `409`, its words in `error`, and
answers `201` `{done}`: what the overrule does, in the words of the gold bar's toast, with the target
as it was made (`overrule_words()`, `backend/app/services/condition_words.py`). Another word in the
kind's place is a `404`.

An overrule holds from its `took_hold_at`, its `made_at` where it was made at the halt, until the
server writes its `ended_at`, once, at the first decision whose latest
reading spends it: its week share at or over the target, 1 for run-out; its week share lower than
the reading before it that carries the week, a reset used, credits added or the week's turn, when it
was received after the overrule was made; or, stale, its week a minute past its `resetsAt`. The
week's halt then holds again if the share is at or over the first limit, unless one made ahead takes
hold, and a new overrule takes its target from there.

**The locks.** Every press, a make or a take-back, locks `quota_overrules` in SHARE ROW EXCLUSIVE
mode, as a decision that finds one open does, so that presses and decisions go one at a time; and
`usage_readings` in SHARE mode, so that a reading's receipt and a press order as their commits. The
press then decides the latest reading first, as the watcher would (`UsageHalts.decide`), and so
meets each overrule as that reading leaves it.

### Ahead of its halt

One overrule may be made ahead of the week's next halt, a **pre-approval**, by anyone, from the
usage ring's popover ([`pilot-agents-ui.md`](../../agents/docs/pilot-agents-ui.md#the-ring)). The next
halt is at the first limit or, while an allowance holds, at that allowance's target
(`UsageHalts.ahead`). The allowance is offered where that share is under the second limit, its target
that share plus `WEEK_ALLOWANCE`, at most the second limit, whatever share the reading that reaches
the halt shows; run-out is offered at any. Nothing is offered while the week's halt holds, while the
quota is being run out, or while no reading shows the week's share as it stands: none came, the latest
leaves the week out, or its week counts as reset. The five-hour halt keeps none from being made.

- **It is made** by `POST /api/projects/ui/quota-overrules` `{kind, ahead_of}`, `ahead_of` the share the halt it
  is for would come at. It must be the next halt's, compared exactly, so that a press on a page
  whose halt has come or moved since is refused: `409`, "Cannot pre-approve the week's allowance
  because the week's next halt is at 95%, not at 90%", as is one where nothing or only the other is
  offered.
- **It waits**, with no `took_hold_at`, one at a time, also behind an allowance that holds: making
  another ends it. Whoever wants takes it back, whoever made it:
  **`POST /api/projects/ui/quota-overrules/<id>/take-back`** answers `204`, `404` for an id no overrule has, and
  `409` when the caller has no handle, it has taken hold or it waits no longer.
- **It takes hold in the halt's place** at the reading that would bring the halt, its `took_hold_at`
  that reading's `received_at`: the halt never holds, so no start is held, no halt file written, no
  work stopped, and neither the gold bar nor an alarm shows any of it. From there it is an overrule
  as any other, which nobody takes back. Where that reading's share is at or over its target
  already, it ends unused and the halt holds.
- **It lapses** before that as one that holds ends: at a week's share lower than the reading's
  before, received since it was made, and at a stale week a minute past its `resetsAt`.

A decision takes the one that holds first, then the one that waits, in one transaction, so that at
the reading that spends an allowance the one behind it takes hold. A reading is committed before the
watcher decides on it: whoever reads the halts in between finds the week's lifted by the one about
to take hold.

## The week's usage

**`GET /api/projects/ui/usage`** (`WeekUsageService`) answers the week's usage as the usage ring, its popover and
its buttons show it ([`pilot-agents-ui.md`](../../agents/docs/pilot-agents-ui.md#the-ring)), which are [in the
shell's bar](../../core/docs/shell.md#the-bar), `{share, stops_at, as_of, limits, products, ahead}`, all of the
latest reading and every share a fraction:

- `share`, the week's, unclamped: null before the first reading, where the latest leaves the week
  out, and once a stale one's week counts as reset.
- `stops_at`, the week's share the work next stops at: the first limit; the target of the allowance
  that holds; or that of the allowance made ahead, from the moment it is given. It is null once
  running the quota out is given, at the halt or ahead of it, and the first limit while the week's
  halt holds and once the week counts as reset.
- `as_of`, when the figures were taken, while the reading is stale, else null.
- `limits`, the plan's limits, each the usage endpoint lists with a share, in its order: `{kind,
  name, model, share, resets_at}`, `kind` `week`, over all models, `week_model`, one `model`'s,
  `five_hour`, or `other`, one Pilot has no words for, under the endpoint's own `name` for it.
- `products`, the week by product, `{name, share}`, in the endpoint's order.
- `ahead`, what may be made ahead of the next halt, null where nothing may: `{ahead_of, offers,
  given}`, the share that halt would come at, which a press sends back; the overrules offered for
  it, `{kind, target}`, the allowance first; and the one that waits, `{id, kind}`, or null.

**The limits and the products** are read off the endpoint's answer, its `limits` and its
`seven_day_breakdown` (`usage_answer.py`). The endpoint is undocumented and its answer grows, so
each part is read by itself: a limit without its share is left out, as is a product without its name
or its share, and a reset that is no time with an offset is null. The answer is the one that came
with the figures the ring shows (D387): that of the first reading kept with their `takenAt`, fresh
or stale (`answer_with()`), so that the ring and its popover do not show two shares of one week. An
answer the controller could not read the windows from comes with those figures again and changes
nothing here, unless Pilot missed the good answer, since its reading is then the first with them.
Where the reading came without an answer, or its answer lists no limit with a share, `limits` holds
the week's alone, with the reading's own share and reset, and `products` is empty; with no week in
the reading either, both are.

**The event `usage_changed`**, on [a channel of its own at Core](core.md#its-events-on-cores-channels), carries the
same body, read as it is sent and one at a time, so that the last sent is the last read, at each decision of the
watcher that finds it moved ([above](#the-halts)).

## What a halt does to running work

Each window's halt setting says it, the three on one mechanism:

- **`no_new_work`**: the gate holds the work items' starts, and the running ones go on.
- **`cooperative_stop`**: as `no_new_work`, and the halt file written where a work item runs, a
  request to the session's own tooling to end its turn early, which Pilot does not wait on; a run
  that stops there says so in its last message, and is carried on (below).
- **`hard_stop`**: as `no_new_work`, and every running work item stopped.

**The halt file**, `/work/.quota-limit-halt-requested`, written empty (`HaltFileService`), is
wanted in an environment where a work item's Session is `running` under a usage halt whose setting
is the cooperative stop, or under its project's pause ([`projects.md`](projects.md)), and nowhere
else: never for a job's Session, a chat's or a conversation's, so never in the store. Two projects sharing an
environment share its file, and so do a halt and a pause: it goes once nothing holds it there.
`environments.halt_requested_at` says the file may be there: set and committed before the write
goes out, cleared once the delete is answered, so that a write the controller made but whose answer
never came is deleted too. What is owed is read from the rows: an environment whose column is unset
where the file is wanted, or set where it is not. Each is settled by a loop of its own,
`halt-file:<env id>`, under the lock of the environment's copy, reading again after each write or delete
until nothing is owed; it writes the file wherever it is wanted, whatever the column says, and a
delete the controller answers `404` counts as done. A call the controller does not answer, or
refuses, its `409 conflict` while it works on the tree among the refusals, raises, and the loop
runs again after its backoff, with no end, the supervisor logging each
([`jobs.md`](jobs.md)). A write or a delete the controller keeps refusing is so retried until it
lands, with nothing on screen (D221): the stop is still asked once the controller answers again.
A pause or a resume, a halt's turn, and a work item's run's start or end, which moves the slots
(`WorkSlots`), ask, once committed, for the sweep, the loop `halt-file`, which starts the loop of
every environment owed. The timer `halt-file`, on every tick, and the job's reconcile at STARTUP
start the loop of every environment owed or whose column is set, so the file is written again
wherever it is wanted at every tick: a write lost after its mark, by a process that ended in its
loop's backoff, lands at the next tick of whichever process runs. A re-write's loop, its start and
its end, and its write are logged at DEBUG, quiet; the first write to land after a mark, every
delete and every refusal stay at INFO. The tick also finds a work item the gate let through just
before a halt or a pause.

**The hard stop.** While a halt whose setting is the hard stop holds, every decision of the watcher
that finds a work item's Session `running` asks for the loop `start:hard-stop`
(`SessionStartService.stop_halted`): each such Session, in `created_at` order and under its lock,
its project's row taken shared before it ([`sessions.md`](sessions.md)), while it still runs and
such a halt still holds, is stopped as Stop stops one
([`sessions.md`](sessions.md)), by Pilot, its `nudge_owed_at` the stop's time. So a work item the
gate let through before the halt, or running at a restart, is stopped at the next decision, the
tick at the latest. A `starting` one is left to send its turn first, and a held one stays held. Its
line names the halt that holds it now ([`work.md`](work.md)); it waits on nobody, and its nudge
carries it on.

## A run halted or paused at its turn's end

A work item's turn that ends neither interrupted nor in error makes it done
([`sessions.md`](sessions.md)), unless it ended on a `halted:` line, by which a run says that it
stopped with its work unfinished (`WorkItemUse.ended`). That line alone decides, whatever holds as
the turn ends: a usage halt, its project's pause or nothing (D379, D380). So a run that finishes
under a halt or a pause is done at once, its documents read and the job after its turn placed, and
one that stopped at the halt file goes on, also where the halt lifted before its turn ended.

**The line.** The text the server puts under every worker's brief asks for it (D395,
[`mcp.md`](mcp.md)): a turn that ends with its work unfinished, because the halt file is there or
because a usage limit cut the work off, opens its last message on `halted: <where it stopped>`, on a
line of its own, and copies the `halted:` line the workflow's loop printed, where one did, word for
word. Any line of the message that opens on the word counts, its case and the Markdown marks around
it aside; the word inside a sentence does not (`halted_lines`). A run that stops halfway and leaves
the line out counts as done, and it is for the job after its turn to see from the last message in
its brief that the work is not.

A halted run is not done: its Session is `idle`, its item open, its `nudge_owed_at` its turn's end.
Nothing of its end follows yet, neither the read of the documents it registered nor the job after
its turn, nor a clarification run's reply ([`round-trip.md`](round-trip.md)). The nudge continues the
same run, and the run is done at its first normal turn end without the line. This holds for every
work item, whichever halt setting stands; a job's turn end reads no such line.

While its nudge is owed, the item waits on nobody, and its line says what the nudge waits for: a
usage halt or the pause, in a held start's words; else, where a usage limit no halt covers cut the
run off, the limit's reset or the next try, with its time (D397, below); else "Waiting for its
nudge". Its session log says the same under "The turn ended · <time>" ([`work.md`](work.md)). It
keeps its environment, which no other start takes ([`leases.md`](leases.md#what-has-a-lease)), and holds no
slot. Resume refuses it, as it refuses any Session that is `idle`; Stop, offered on it as on a run
under way, leaves it `stopped` by the person, its nudge owed no more, not done, so that the run is
not carried on (D169; [`sessions.md`](sessions.md)), and so does the brain's `stop_work`, by Pilot
([`mcp.md`](mcp.md)). A Stop and then a Resume start it through the gate without that wait.

## The nudge

A Session's `nudge_owed_at` is set where its run is to be carried on once there is quota again, or
once its project is resumed: a work item the hard stop stopped (`stopped`), one whose turn ended on a
`halted:` line (`idle`), and a work item or a job whose turn died at the quota wall (`failed`,
below). A chat's Session is never owed one (D096): a turn that fails there shows so, and the person
sends again; nor is a conversation's, whose caller reads the reply and sends again
([`conversations.md`](conversations.md)), nor a chat on no project's run, whose turn there ends
with Claude's reason ([`standalone-chats.md`](standalone-chats.md#chats-use)).

`SessionStartService.send_nudges()` asks for the loop `start:nudges`. Its run first settles each
wall a reading decided missed (below); then it takes each Session whose nudge is owed and that
nothing holds, in the order they were owed: its item open; its project neither finished, archived
nor paused, a job's nudge going through the pause where the gate lets that job's start through
([`sessions.md`](sessions.md)); a work item's with no usage halt holding; one whose turn ended on a
`halted:` line once the halt file is gone from its environment, `halt_requested_at` unset, since the
run would stop at the file again, and once its time has come where it waits by the clock (below); a
job's while no store's update stands
([`store-update.md`](store-update.md)); and one at the wall once a reading confirmed it and there is
quota again. Each, under its project's row and then its own lock, read again there, is carried on as
a Resume carries one on (`_carry_on`): a Turn of the server's own with the nudge's words, or the
ended Turn's message while the Session has no conversation, its `error` cleared and its nudge owed
no more, through the gate, `held` or `starting`, a job held behind its project's jobs before it. A
Session whose stopped turn is still ending waits for the next run. While a halt, the pause or the
store's update keeps a nudge owed from going, its Session has a Hold of that reason; the wall, the
halt file and the clock alone hold none ([`sessions.md`](sessions.md#the-holds)).

| Owed to | Its words |
|---|---|
| a work item the hard stop stopped, in a paused project too | "Pilot stopped this session at the subscription quota's usage limit, and there is quota again. This is a nudge to allow you to complete any outstanding work, if any." |
| one whose turn ended on a `halted:` line for its project's pause: the line names no usage limit, and the project was paused as the turn ended, or at some moment of the turn while no usage halt held at any | "The project was paused, and it has been resumed. This is a nudge to allow you to complete any outstanding work, if any." |
| every other: one whose turn ended on a `halted:` line for a usage halt or a limit, one at the quota wall | "The subscription quota ran out. This is a nudge to allow you to complete any outstanding work, if any." |

What held during a turn is read as it stood then, from the project's transitions and from the usage
readings and the overrules (`UsageHalts.held_during`).

**The wait by the clock** (`clock_wait`, D381). The `halted:` line may name a usage limit that no halt
of Pilot's covers as the turn ends: one Pilot does not follow, such as one model's own, or one its
readings do not show yet. No reading says when such a limit lifts, so the clock does:

- **The line names the reset**, in the words the workflow's loop prints, `<where> — the account's
  usage limit, resets <ISO time with its offset>`: the nudge goes a minute after that time, the
  margin for clock skew, and at once where that minute has passed as the turn ends. Of several
  resets the last to come counts.
- **It names the limit and no reset that can be read**: the nudge goes an hour after the turn's end.
- **A nudge's own turn ends on the line again** with nothing new to wait for, no limit or a reset
  not after that turn's start, and neither a halt nor a pause held at any moment of it: the next one
  goes an hour after its end, so that no run is woken in a loop.

A usage halt that holds as the turn ends decides by its lift, whatever the line names. A pause does
not: the run waits for both. A halt or a pause that begins meanwhile holds the nudge beside the clock.
Such a run is nudged at the time and no sooner, also where the limit lifts earlier. The wait is read
at every ask from the Session's last message and its latest Turn, the readings, the overrules and the
project's transitions, and stored nowhere, so a restart keeps it.

The nudges are asked for at a halt's turn and at an overrule made, at the end of a turn on a
`halted:` line, at the halt file's delete, at a resume's commit
([`projects.md`](projects.md)), at the store's update's lift, at each reading recorded while a turn at the wall owes its nudge, at
STARTUP, by the start job's reconcile, and by the timer `nudges` on every tick while a nudge owed is
held by nothing or a wall decided missed still owes one. A person's Resume of a hard-stopped work
item clears its nudge owed, its own continuation standing in for it: one continuation, never two.
A person's Stop of an idle work item whose nudge is owed clears it (above). A document's Stop
and take over clears the nudge owed to every Work it takes over: one halted is
stopped by the person, and a pass at the wall stays `failed` and puts no question to the writer
([`round-trip.md`](round-trip.md)). Finish closes an item whose nudge is owed with its other open
items, and its nudge never goes;
Archive keeps it owed, and Bring back lets it go.

## The quota wall

Pilot does nothing when the quota runs out: the session's turn dies at the wall, Claude refusing
it, and ends in error. A work item's or a job's turn that ends in error is at the wall when both
signals tell it (D098, `quota_wall.py`):

- **The turn's own recorded stream shows it**: a `rate_limit_event` line whose window, the one its
  `rateLimitType` names or one of its `unifiedWindows`, has the `status` `rejected`; or a `result`
  line with `is_error` whose `api_error_status` is `429` or whose text says "limit reached" or "hit
  your limit", a window's name allowed before the limit, as in "hit your weekly limit".
- **A reading confirms it** (`verdict()`): a window's share at or over 1 in the reading at the
  turn's end, the latest received by then, or in one received after it, through the first fresh one;
  or a drop by that fresh one, which says that the quota is back (D386): a window's share lower than
  at the turn's end, or the five-hour window gone, which the endpoint leaves out while none is open.
  So a turn that died shortly before the week's reset, no reading having shown the wall, is nudged
  at the new week's first reading.

The relay marks the Session `failed`, as any work item's turn ended in error is, with its
`nudge_owed_at` its end from the moment its stream shows the wall, so the wait for the deciding
reading holds across a restart. A Session `failed` with its nudge owed is not at its end (D099): it
waits on nobody, out of the project's badge, waiting-on-you and the notifications; a job
offers no Retry, which is refused "it waits for its nudge at the quota wall"
([`work.md`](work.md)); and a pass puts no question to the writer, its clarification run placed
only when the run its nudge continues ends ([`round-trip.md`](round-trip.md)). Its nudge goes once
a reading confirmed the wall and there is quota again: no window of the latest reading at or over 1,
a stale one's counting as reset a minute past its `resetsAt`; a work item's with every usage halt
lifted as well. A turn ended at the five-hour wall is nudged so too, once a reading shows the
window reset or its stale reading is past that minute, with no setting or control that holds it for
a person to let it go on (D095). A job's nudge is its run's one continuation, and one whose start
fails puts its pass's questions to the writer once that failure commits.

The first fresh reading after the one at the turn's end, none through it confirming the wall,
decides the wall **missed** (D386), a per-model limit, which Pilot does not track, among the causes.
A stale reading never does, since its figures can be older than the turn's end. The nudges' loop
then clears its nudge owed first, and it is the failed end it is: a work item waits on the person
for a Resume, a job offers Retry, and a pass's questions go to the writer, unless its project is
finished or archived. So a session is never nudged into a wall that will not lift, turn after turn.
A wall no reading has decided keeps its nudge owed from the turn's end, and a job's Retry stays
refused, until one does (D223): while the controller's polls fail, that is until one works again.

## The quota weeks

A quota week is a seven-day window of the subscription's usage, from one reset of the seven-day
window to the next, the end exclusive, the weeks leaving no gap and none overlapping
(`quota_weeks`, [`record.md`](record.md)). The latest is the running week, its end the reset its
reading names, and its end alone ever moves. The dashboard counts a Call in the week that holds its
`completed_at` ([`dashboard.md`](dashboard.md)).

`QuotaWeekService` hears each reading `UsageService` records with figures and brings the weeks to
the reset its seven-day share names (`follow`), under `LOCK TABLE quota_weeks IN EXCLUSIVE MODE`, so
two processes that follow one reset write its week once. A reading names one reset a second or two
apart from poll to poll, so two resets under a minute apart are one, and a week keeps the end first
named. The reset closes a window that opened seven days before it:

- a reset the running week ends at, or one not after its start, changes nothing;
- a window that opened no later than the running week is the running week under another end, and
  its end moves to the reset;
- a window that opened inside the running week cut it short: the running week ends where the window
  opened, and the window is the next week;
- a window that opened after the running week's end leaves weeks no reading named: they are counted
  back from the reset, seven days each, the earliest starting at the running week's end, cut short.

So a week enters the record with the first reading with figures after the reset that opened it, and
until then the latest week is the one before it. The weeks before the first stored reading are
revision `0052`'s, by the fixed rule, Thursday 10:00 UTC, from Thursday 2 January 2025, and those
after it are the stored readings' resets followed the same way; with no reading stored, the revision
writes through the week that holds its run. So the table always holds a running week.

**A week's label** (`label`) is the ISO year and week of its Thursday, the first Thursday in UTC it
holds a moment of, and a week cut short with no Thursday in it is labelled by its start's date in
UTC. Two weeks may share a label, where a reset cut a week short on its Thursday, so a view of the
dashboard names a week by the instant it starts.

## Each turn's tokens

Every Turn of every Session, a work item's, a job's, a chat's and a conversation's alike, keeps the tokens its run
used and the cost it reports (`token_counts.py`): a `token_counts` row per Token Kind, `input`,
`cache_write`, `cache_read` and `output`, and the Turn's `cost`, in US dollars as Claude reports it,
notional on a subscription ([`record.md`](record.md)). They are read from `claude`'s own `result`
line, which the relay records as it records every line ([`sessions.md`](sessions.md)), in the
transaction that records it: its `modelUsage`, each model the run called with its counts, summed
over the models from `inputTokens`, `cacheCreationInputTokens`, `cacheReadInputTokens` and
`outputTokens`, a count it leaves out being 0, and its `total_cost_usd`. `modelUsage` counts every
call of the run, a sub-agent's included, where the line's `usage` counts the main thread's alone.

A turn's figures are its own, never the turns' before it (D140). A run that resumes a conversation
starts from the figures its last run left, so its `result` line reports the conversation's figures
so far, the conversation, `sessions.conversation_id`, spanning its Sessions. So a turn's figures
are its line's less the last `result` line of the conversation's latest earlier Turn that has
Token Counts (`reported_before`); a line with any count or its cost below that one's is a fresh
total, kept as it is, and where either line lacks a cost the cost is the line's. Revision `0027`
rewrote the rows written before it by the same rule, from the figures they held, and left the
session records as they are, so the running totals stay in the `result` lines.

One run can print several `result` lines, a backgrounded task waking it again among the causes, each
carrying the run's figures so far: each line recorded writes the turn's own counts and cost in place
of an earlier line's, so the last one's stand. A turn whose run ends by answering KubeCoder's nudge, the
worker's word to a run that left a background task running at its result, keeps the figures from
before that nudge: the worker leaves the nudge turn's lines, its `result` line included, out of the
raw file the relay reads, and the controller's result frame carries no usage, so its calls are not
counted. A line whose `modelUsage` is not a map of per-model counts,
each a non-negative integer, writes nothing, and a `total_cost_usd` that is no finite non-negative
number leaves `cost` null: the relay never fails on what `claude` printed. A turn cut short with no
`result` line keeps none. The dashboard reads them on its Turn fact, a Turn's `cost` as
`reported_cost`, the cross-check beside the cost computed from each Call's tokens, and a Turn whose
conversation was never collected stands in for its Calls with its own cost and tokens
([`dashboard.md`](dashboard.md#the-catalogue)).

## Testing it

The backend pins the reading in `backend/tests/services/test_usage_service.py`,
`backend/tests/models/test_usage.py`, `backend/tests/agents/fleet_consumer/test_fleet_consumer_usage.py` and
`backend/tests/utils/test_jsonb.py`, and revision `0076`, the answer's, in
`backend/tests/migrations/test_0076_a_usage_readings_answer.py`; the halts, the watcher and the
overrules' taking hold and ends in `usage_halts/`, `test_usage_halts_ahead.py` the one made ahead,
`test_usage_halts_week.py` where the week stands and `test_usage_halts_without_figures.py` a reading
without figures; the overrule in `test_quota_overrule_service.py`,
`backend/tests/api/test_quota_overrules.py` and `backend/tests/models/test_quota_overrule.py`, and
revision `0077`, its taking hold, in `test_0077_a_quota_overrules_taking_hold.py`; the week's usage
in `test_week_usage_service.py`, `test_usage_answer.py` and `backend/tests/api/test_usage.py`; the
halt file in `halt_file_service/`; the wall in `test_quota_wall.py`; the hard stop, the nudge,
the wall's nudge and the starts under one made ahead in `session_start/`; a halted end, the wall's
end and the tokens in `relay/test_relay_service_usage.py`, with `test_token_counts.py`, and revision
`0027` in `backend/tests/migrations/test_0027_turns_own_figures.py`; the quota weeks in
`test_quota_week_service.py` and revision `0052` in `test_0052_quota_weeks.py`; and the gate's halts in
`test_start_gate.py`. The fake controller serves the reading as a test sets it
([`controller.md`](controller.md)), `usage_answer(week, **other)`
(`backend/tests/support/usage_answers.py`) is an invented answer in the endpoint's shape, no test
holding a real one, `backend/tests/fixtures/raw/turn_wall.jsonl` is an invented
turn at the wall, and `turn_resumed.jsonl` beside it an invented turn that carries
`turn_text.jsonl`'s conversation on.

The browser suites are `frontend/tests/shell/gold-bar.spec.ts` and `quota-overrule.spec.ts`, `usage-ring.spec.ts`,
`usage-popover.spec.ts` and `usage-ahead.spec.ts` beside them, on [the shell's
page](../../../docs/suites.md#the-shell-around-todays-page), and `frontend/tests/work/usage-halts.spec.ts`,
`hard-stop.spec.ts` and `nudge.spec.ts`. The words of the gold bar's lines are in the backend's
`tests/services/test_condition_words.py`, and how the shell draws them and where the ring stands in [the shell's
unit suite](../../core/docs/shell-tests.md#the-unit-suite). Today's frontend's has how a start that a halt holds
reads (`src/lib/utils/status-labels.test.ts`), and that a job dead at the wall offers no Retry while its nudge is
owed (`src/hooks/use-work-acts.test.ts`). How the ring, its popover and the pre-approvals are drawn is in [the suite
of their library](../../agents/docs/pilot-agents-ui.md#its-suite). The `controller` fixture's
`usage({seven_day?, five_hour?}, {answer?, weekLifted?})` has the fake's poll answer with those shares, taken now, a
window given none left out, and with `answer`, by default an invented one that lists those shares (`usageAnswer()`,
`frontend/tests/support/usage-answer.ts`). It returns once the backend's halts are those the shares make at the
default limits (`conditions.halts(codes)`), the week's none with `weekLifted`, for a share at or over the first
limit that an overrule lifts, and once `GET /api/projects/ui/usage`, which `conditions.usage()` reads, has the
week's share, fresh. `usageStale()` has the latest poll fail, the figures going stale. After a spec that set the
usage, `restore()` puts both shares at 0.1, under every limit, which also ends an overrule the spec left holding,
and leaves nothing made ahead. A spec that makes one ahead sets the usage first, so that it is restored.
`fileText(env, '/work/.quota-limit-halt-requested')` reads the halt file, `""` while it is written and null once
deleted. Playwright's backends run the five-hour halt as the hard stop and the week's as the cooperative stop
(`loadAppBackendEnv()`, [`controller.md`](controller.md)). A spec that needs another setting sets it on the running
backend through `PUT /api/projects/testing/halt-settings` `{week_halt?, five_hour_halt?}`, in testing mode alone,
which sets both holders of the setting, `UsageHalts` and `HaltFileService`, a setting left out the one the app
booted with: before the reading that makes the halt, and back again once the usage is under the limits. None does:
how a halt of no new work reads is in `src/lib/utils/status-labels.test.ts`.

A run that stopped halfway is pinned in `test_halted_line.py`, what counts as the line and the reset
it names; `test_nudge_clock.py`, the clock by itself; `session_start/test_session_start_resume_halted.py`
and `test_session_start_resume_clock.py` beside it, when its nudge goes and in which words;
`usage_halts/test_usage_halts_during.py`, what held during a turn;
`relay/test_relay_service_usage.py`, a run that finishes under a halt or a pause; in the unit suite,
`src/components/timeline/work-nudge.browser.test.tsx` and
`src/components/overlay/session-log-nudge.browser.test.tsx`, its line and its session log with their
times; and, in the browser, in `nudge.spec.ts`, its way through the week's halt to its nudge, and
the reset its line names.
