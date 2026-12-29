# A work item's progress and debrief

What a work item's run tells of itself through `pilot-work` ([`mcp.md`](mcp.md)): its progress,
with the time it still takes, which the server reads from it, and its debrief, with the notice that
carries it. The work item itself, its status, its line and its session log, and Pilot's own work
are [`work.md`](work.md)'s, and their tests are listed with the work item's
([`work.md`](work.md#testing-it)).

## Its progress

A work item's run says which steps it goes through, so that where it stands shows on its tile
without its log. Its session publishes them while its turn runs, through `pilot-work`'s
`set_progress`, the whole list in order, and `set_progress_step`, one step's state
([`mcp.md`](mcp.md)): each step a code, the run's name for it, a label, its words on the tile, a
state, `pending`, `active` or `done`, and where the run gives one a why, a short line the
workflow writes on the step that opens a repeat round, saying why the round before did not settle
it. A step also carries, where the run gives them, its kind, its mark and the conversations that
did its work, by which the rounds its driver started are counted on the work item that ran them
([`collection.md`](collection.md#a-launch-of-pilots)), and the step going done its duration, which
the server keeps as the step's timing
once, for the time a running work item still takes ([below](#the-time-it-still-takes)). The server
stamps each step's start and end by its own clock, and with its start whether it stood listed
ahead (`progress_steps`, [`record.md`](record.md)); the status's `progress` carries none of
them, nor a step's kind, mark or conversations. The stamps are the progress shown: a timing's
duration is the run's own measure. Each work item has a
list of its own: Stop and Resume keep it, and a continuation, a work item of its own, starts with
none ([`round-trip.md`](round-trip.md)). A job has none: its session is given `pilot-store`.

A change of the list moves the work item's `progress` through `work_moved` ([`work.md`](work.md#live)), and
nothing else: it writes no effect, so the session log shows no line for it, only the call where the
session's agent made one; no notification shows it, so a change of it sends nothing
([`notifications.md`](notifications.md)); and the store's tree does not carry it
([`projection.md`](projection.md)).

**The progress button** (`Progress`, `work.tsx`) leads the row under the line on every open work
item whose list is not empty, whatever its state, an `idle` one whose nudge is owed included, its
line what the nudge waits for ([`work.md`](work.md#on-the-timeline)) (D122); never on the done line.
It goes once the list is emptied. It is the plan's step button over the run's steps
(`StepsButton`, [`ui.md`](ui.md); [`projects-screen.md`](projects-screen.md)): the donut of the steps `done`,
`active` and the rest, drawn as the plan's done, in progress and the rest, and beside it the first
active step's label, ", …" after it while more are active, or with none active "Not started", "N of
M done" or "All steps done"; its tooltip is "N of M steps done", then " · in progress: a; b" while
any step is active. It stands first in the row, so an open popover stays open across a Stop or a
Resume. On a phone the label stays beside the donut. The donut and the label's capitals stand at
the button's middle, as the head's step button's do, a top margin on its donut under
`.progress-anchor` setting the button's baseline.

**Its popover**, "Progress", lists the steps in order, a done one ticked and every active one in
the plan popover's look of a step in progress, its mark half-filled and its label in the text's
colour ([`ui.md`](ui.md#the-shared-pieces)), under the heading "Progress · N of M done", with no
notes. It is 320px wide, less where a phone's card holds no more, each step 4px above and below: the
plan popover's wider size is that popover's alone (D391). A step's why stands under its label, on a
line of its own close under it, a size down and muted, and wraps where it is long, a long path in it
breaking anywhere, nothing cutting it. Only the popover shows the why: the button, its tooltip and the tile's line never do. It opens with its first
active step, or with none its first not started, at the middle of the list's box, as the plan
popover does ([`ui.md`](ui.md)). It follows the list live, opens from the button's left edge,
within the card's margins on a phone, and opens above the button where it does not fit below in
the timeline and has more room there. A press outside it, which does nothing else, or Esc closes
it.

## The time it still takes

A running work item shows how long it still takes, so that when the work ends shows without
asking, and on hover or press the figures behind it. The server estimates it from the list as it
stands and the Step Timings of its steps' kinds, which a run's finished steps and the seed leave
([`mcp.md`](mcp.md)), at every read, and stores none (`work_estimates`,
`backend/app/services/step_estimate.py`). It reads a step's label only to name its row of the figures, matches a step's code only to
its own on the run's other work items' lists, and orders no kinds: a kind is the run's, read as
given.

**A kind's timings** are read at two levels (D267), the repo being the work item's `repo` label,
else its environment's. A step not begun is priced, and the repeats' share comes, from the repo's
own timings of its kind as soon as the repo's window holds one listed ahead, and from all repos'
until then, a repo with ten or more of the kind and none listed in its window included. A running
step, its row of the figures and "longer than usual" with it, is read against the repo's own
timings once the repo holds ten of the kind, and all repos' until then. Either needs five timings
of the kind in all repos, a price read from fewer of the repo's own too; a timing whose
listing is unknown counts in none of it, the ten and the five included. The kind's window is
its last `ESTIMATE_WINDOW_STEPS` timings by their end, 20 by default; a step's **price** is the
window's total time divided by the number of its timings that were listed ahead, the mean with the
unlisted repeats in it, not the median; and the **repeats' share** is the price less the mean of
the window's listed timings, never below zero.

**The time left** is the sum of three parts:

- each step not begun, at its kind's price;
- each running step, at the median of what longer steps still took: of the last
  `ESTIMATE_RUNNING_STEPS` timings of its kind, 60 by default, that began as it did, listed ahead or
  not, those that ran at least as long as it has, each less the time it has run; the kind's last 60
  taken whole where fewer than five began as it did or its listing is unknown. They are of the
  timings that had ended when the step began, one that ended at that instant among them, the
  repo's ten and the five counted among them too, so that they hold still while it runs; those that
  end since count in its kind's price alone. Its time run is counted by the server's clock from the
  later of the step's start and the start of the session's running turn, so that a step resumed
  after a stop counts no time it stood;
- the repeats owed: a step listed ahead owes its kind's repeats' share while it runs and, done,
  until the next listed step on the list is done or a step of its kind that was not listed ahead
  has begun after it; with no listed step after it, for as long as a step is left to do. A step
  not begun counts as listed.

**No estimate** stands while the work item's Session is not `running`, a held, starting or idle one
included; once the work item is done, though its Session runs on; while no step is left to do,
none published or every one done; while a step left to do has no kind; while a kind it needs, a
step's left to do or a done step's that still owes its share, has fewer than five timings in all
repos, or a running step's had fewer when it began, however many have ended since; and while the
window a kind is priced from holds no listed timing, which is all repos' once the repo's holds none.

**Longer than usual** (D250) is the badge's alert. Once every timing a running step is read against
ran shorter than it has run, the step has outrun its kind: the alert stands with an em dash, "—",
where the time stood, and no time left is given. A running step the workflow marked
([`mcp.md`](mcp.md)) that has outrun nothing turns the badge to the alert too, with the time left
as the estimate gives it, or the alert alone where the work item has no estimate. With no estimate,
for want of a step's kind or a kind's timings, an outrun step shows nothing; only a marked one
does, and with the em dash, as where there is an estimate (D286). Its sentence says its run marks
it either way (D268, [below](#its-figures)).

**The rounding** is the server's (`WorkEstimate.minutes`): under 55 minutes the time left to the
nearest five minutes and at least five, from 55 to 89 an hour, from 90 the nearest hour.

A work item's status carries it as **`estimate`** ([`work.md`](work.md#its-status)), `{minutes,
longer_than_usual, marked, kind, ran_seconds, step_figures, run_figures}`, as it read when the
status was built (`EstimateSchema`, `backend/app/schemas/timeline_work.py`): `minutes` the time left as
rounded, 5 to 55 by fives, 60, then whole hours as 120 or 180, null where the badge shows no time;
`longer_than_usual` `outrun` where a running step has outrun its kind, any one where the work item
has an estimate but for the outrun and a marked one where it has none, `marked` where the workflow
marked a running step and none shows outrun, or null on a badge at rest, where `minutes` is always
set; `marked` whether the workflow marks a running step, outrun or not; `kind` the first
running step's kind as published, null where no step runs or it has none; `ran_seconds` the run's
time so far in whole seconds, as its row of the figures counts it, which the alert's sentence says;
and `step_figures` and `run_figures` the figures' rows ([below](#its-figures)). It is null wherever
the badge shows nothing. `work_status` asks the estimate for the work items whose Session is
`running` alone, and the estimate reads one statement, whatever the number of work items, steps and
timings, so that it reads one snapshot of the record: the runs, their lists, their conversations'
listings and every kind's last timings a run can read. The three settings are `backend/app/app_config.py`'s and reach every reader
through `StepEstimates`, a singleton of the service container: the 20 and the 60, both counted in
steps, and `ESTIMATE_RUN_SLOW_FACTOR`, the run's slow over its normal, 1.6 by default and at least
1, the 90th percentile of past runs' work over their list's price, set from the backtest each time
it is run.

**The badge** (`Eta`, `work.tsx`; `EtaBadge`, [`ui.md`](ui.md)) stands in the head after the
running time (D248), alone, with no kind and no count of steps after it. Where the head's row wraps
with it in it, it stands on a line of its own under the row, as high as the head's row, the row as
it was (`eta-below`, `timeline.css`), measured on every change of the head's width or its parts; on
a phone always. It opens its figures ([below](#its-figures)) on hover off a phone and on a press,
at rest and as the alert, on a phone spanning the page under it, 8px in from each side and at
most 420px wide; a badge at rest with no row of them to show is words alone, with no hover and no
press. The done line shows none.

**Kept current.** A work item's `estimate` rides its timeline item and each `work_moved`, so a
step's move, a kind and a mark reach its badge with no read of its own. A step of its kind timed or
seeded elsewhere moves it with no event: while any badge shows, the page reads the project's
estimates each minute and writes them over the work items' and the head's
([`projects-screen.md`](projects-screen.md#the-time-its-work-still-takes)), a work item the read does not list
losing its badge.

### Its figures

**The figures** are a table of three columns, *So far*, *Normal* and *Slow*: "this is us, this is
normal, and this is slow". The server computes them with the estimate, at every read, and stores
none (`StepFigures` and `RunFigures`, `step_estimate.py`); the page computes nothing of them, and
no tool of Pilot's MCP server hands them back.

- **A running step's row**, several running steps a row each in the list's order
  (`step_figures`, `{kind, label, so_far_minutes, normal_minutes, slow_minutes, longest_minutes,
  timings}`, `label` the step's words on the tile, as the progress button lists it): so far its time run, as the time left counts it; normal the median
  of the timings it is read against, its 60 as they stood when it began; slow their 90th
  percentile, within their range; and their longest, past which the step has outrun its kind and
  the badge turns red, `timings` how many it read, fewer than 60 while those they are drawn from
  hold fewer. A step with no kind, or whose kind had fewer than five timings in all repos when it
  began, has no row. A row stands whatever the time left: on a marked step of a work item with no
  estimate, and on an outrun step, its so far then never under its longest.
- **The run's row** (`run_figures`, `{so_far_minutes, normal_minutes, slow_minutes}`), none of it
  by phases. The run is the work items on the running one's conversation, the running one alone
  where it has none, and its start the start of its first work item's first turn. So far is the
  durations of the Step Timings its work items' finished steps left, the seed's not among them, and
  its running steps' time run. Normal is every step on the running work item's
  list that stood listed ahead, at its kind's price as the timings stood at the run's start, a step
  not listed ahead adding nothing, its cost in the price, so that it holds still while the run goes
  on and grows only as the list gains a step; a begun step whose listing the work item does not
  know, one a continuation's first list brings, takes the listing of the earliest of the run's other
  work items that knows it, and counts as listed where none does. Slow is normal times
  `ESTIMATE_RUN_SLOW_FACTOR`. No run row stands on a list of one step, on one where no step was
  listed ahead, which would price nothing, where a step listed ahead has no kind, or where its kind
  had no price at the run's start.

So far and the longest are to the nearest minute, normal and slow to the nearest minute under an
hour and to the nearest five minutes from one, not by the badge's rounding; the page words them
"18 min", "1 h", "2 h 10 min" (`minutesWords()`, `status-labels.ts`).

**Opened** (`EtaBadge`, [`ui.md`](ui.md)), the badge's pop has on the alert its sentence first;
else, in a project's head, the work item's title ([`projects-screen.md`](projects-screen.md)), and on the work
item nothing; then the table, naming no kind: the running step's row *This step*, or where the
server gives several, each by its label, and the run's row last as *The run*; then, muted, a line
under it per running step's row, "Red past 52 min: none of the last 60 such steps ran longer."
(`estimateRedLine()`). A badge with no row and no alert opens nothing; an alert with no row opens
its sentence alone.

**The alert's sentence** (`estimateAlertSentence()`) says, on a step the workflow marks, "It has
run 12 min, and its run marks this step as in trouble: it may be stuck.", and otherwise "It has run
12 min, longer than such work usually takes: it may be stuck.", "It" the work item's title in a
project's head. Its time is the run's so far, `ran_seconds`, the run row's *So far* where it
stands, on a list of one step too, and never the Session's clock, which a Resume restarts. A marked
step keeps the marked sentence once it has also outrun its kind (D268): the table already shows the
outrun, its so far past the red line, and only the sentence can say the run marked it, which keeps
its words through a stuck step.

## Its debrief

A worker's run may carry a debrief: the stage session's own account of how the run went, and every
account the run's roles gave, an entry each, in the order given, as a workflow's run gives it in
the turn its loop completes in. Its session hands it over once, before its turn ends, through `pilot-work`'s `register_debrief`
([`mcp.md`](mcp.md)), and the record keeps it as given (`work.debrief` and `debrief_entries`,
[`record.md`](record.md)), with the loop's figures where the workflow gives them
(`work.debrief_figures`), which the pre-ruling pass after the run's turn reads
([`work.md`](work.md#pilots-own-work)) and nothing shows. A job has none. The work item shows it once it is done, and the
debrief's notice carries it ([below](#its-debriefs-notice)): nothing of it shows while the item is
open, and a run that gave none shows nothing. Every value in it, a section's
name, a round, a role, a why, is the workflow's, shown as given; Pilot groups and counts the entries
and reads nothing else of the workflow's shape from them (D159).

**`GET /api/projects/ui/items/<id>/debrief`** (`TimelineService.debrief`) answers `{debrief, sections}`: the
stage session's words, and the entries in their sections, `{name, rounds, duration, entries}`,
each entry `{round, role, duration, words, passed, why}`, every value as given. A section is a run
of consecutive entries of one section's name, compared exactly, in the order given, so that the same
name further on starts a section of its own (`debrief_sections`); `rounds` counts the distinct
rounds in it and `duration` sums its entries' times, in whole seconds. It answers `404` for an id
that names no work item, one not done, and one whose session gave no debrief.

**The Debrief** (`DebriefButton`, `components/timeline/debrief-button.tsx`) stands on the done line
of a work item whose `debriefed` is true ([`timeline.md`](timeline.md)): an icon button, the
notebook, "Debrief" its name and its tooltip, shown always and on a phone too, right after the
line's actions shown under the mouse, so that it never moves as they show (D158). The line still
does not expand (D218). It opens the debrief at `/projects/<project>/sessions/<session>/debrief`,
under the session log's address, which the project's route opens where the session log opens and
as the log does ([`work.md`](work.md#the-session-log)): off a phone in the log's popover over the tab showing,
replacing the entry, the Debrief pressed again closing it; on a phone as a view pushed over the
tabs. On a phone the session log's view carries the Debrief in its head too, before the link icon and Discuss, and it
pushes the debrief over the log.

**The debrief** (`DebriefOverlay`, `components/overlay/debrief-overlay.tsx`): its head the notebook
and "Debrief", over the item's title and the time its turn ended, and *Full debrief* at its end;
its body the stage session's words as Markdown, the frame's full width. An address that names no
work item of the project, or one whose read fails, reads "The debrief did not load."

**The full debrief**, behind *Full debrief*, at `…/debrief/full`: off a phone in the same popover,
taller, at most 640px high, the arrow back to the debrief at the left of its head, each move
between the two replacing the entry, and Esc giving the focus back to the line's Debrief; on a
phone a view pushed over the debrief's. Its head is the notebook and "Full debrief" over the item's
title. Its body is first the sections as a table, Section, Rounds and Time: a row per section, its
name on one line, cut short with an ellipsis, the whole name its tooltip, its rounds, bold past one,
and its time; a row clicked, or its name pressed from the keyboard, scrolls the body to its section.
Then the sections, each its name and its entries in the order given, each with its role and its
time: its words as Markdown, its role bold; or its pass or fail, "passed" or "failed", muted, a fail
in the warning's colour; or neither, its role and its time alone, muted. An entry that carries a why
opens its round with a line of its own, "Round N" and the why. A time reads "<1m" under a minute,
then "17m", "1h 40m".

## Its debrief's notice

A debrief may name its `subject`, what it is an account of, as the workflow names it, and says
whether it `completes` that account: false where a later debrief of the same subject completes it,
true where left out ([`mcp.md`](mcp.md)). The `dev` plugin's stages name the slice, `Slice <number>
· <title>`, the planning's debrief not completing it and the run's completing it. Both are kept
with the debrief and never changed (`work.debrief_subject`, `work.debrief_completes`,
[`record.md`](record.md)); a debrief given before Pilot took them has neither.

**Its placing.** A work item whose debrief completes has the debrief's notice placed once the
pre-ruling pass after its turn has ended ([`work.md`](work.md#pilots-own-work)), so that Pilot's lines (below)
are in it when it is first seen; or at the close for good of one still open
([`work.md`](work.md#closed-for-good)), which no pass follows, in the close's transaction. Every end of the pass places it, in the transaction of
that end or on a loop of its own once it commits, under the project's row held exclusively
(`RecordService.debrief_notice_after_pass`, [`engine.md`](engine.md)):

- its last turn's end, idle or failed, and a start of it that failed, its first turn's or a
  continuation's, before the clarification run of a pass that asked its writer
  (`ClarificationService.pass_ended`, [`round-trip.md`](round-trip.md)); and a reading that decides
  the quota wall missed ([`usage.md`](usage.md));
- a person's Stop and take over of what the pass holds
  ([`round-trip.md`](round-trip.md#stop-and-take-over));
- a turn of it interrupted from outside Pilot, and a stop made elsewhere ([`sessions.md`](sessions.md));
- for a pass the store's update stopped, the end of the job the lift retries, or the lift itself
  for a job whose retry it left to a person ([`store-update.md`](store-update.md)).

A pass that failed or was stopped places it with no lines but those it wrote before; a person's
Retry of the pass finds it placed and writes its lines into it. Finish and Archive, which stop the
pass, place none, nor does any end in a project finished or archived by then.

The notice is an item of the kind `debrief_notice`, a form of its own with no document, created by
Pilot and by no session, taking the timeline's next place, on the work item's plan task, never
urgent and for no one: placed at a pass's end, it follows the pass's own line, and comes before the
clarification run of a pass that asked. Its title is "Debrief · <subject>", or "Debrief · <the work item's title>" for a
debrief that names no subject. It carries that debrief and, where it names a subject, the debrief
of every done work item of the project with the same subject that does not complete and that no
notice carries yet: a slice's planning and its run in one notice, a slice planned twice carrying
both plannings. Each Work it carries names it (`work.debrief_notice_id`), so a debrief is carried
once, and an end that finds its run carried already places none. A debrief that does not complete
places none, nor does one given with no `completes`, since nothing is backfilled; a run that gave
no debrief, and every job, places none.

**The stage's time.** Each work item the notice carries comes with the time its stage took
(`stage_times`, `backend/app/engine/debriefs.py`), read from the record at every read and stored
nowhere: the turns that have ended of the work item and of every work item of the project on its
conversation placed before it, the runs a hand-back continued and the clarification runs among
them, each from its start to its end, summed in the database and rounded once to whole seconds.
The time between two turns, waiting on a person's answers, counts nothing, nor does a turn still
running; a work item whose session has no conversation counts its own turns. A planning and a run
each have a conversation of their own, so a slice planned twice shows three times, each with its
work item's title.

**Pilot's lines.** The pass after the run's turn may write Pilot's lines on its debrief, what it
finds notable in the stage read against the project's journal
([`documents.md`](documents.md#the-handbook-the-journal-and-the-project-document)), through
`pilot-store`'s `write_notable` ([`mcp.md`](mcp.md)): Markdown, kept on the work item
(`work.debrief_notable`), a later call, a Retry's included, replacing them. Lines written before the
notice is placed show once it is; lines written to a work item a notice carries move the notice's
row in `timeline.json` and its box at once. What is notable is the pass's to judge, and
PilotProjects' `pre-rule` skill has a planning's pass write the journal alone, so a notice's lines
are normally its run's.

**Its read.** On the timeline it has `form` `debrief_notice`, `author` Pilot, and `debriefs`, each
work item it carries as `{id, title, ended_at, debrief, stage_time, notable}`, in timeline order,
read from the work item at every read: `ended_at` the time it was done, `stage_time` its stage's
time in whole seconds and `notable` Pilot's lines on its debrief, null where there are none
([`timeline.md`](timeline.md)). Its row in `timeline.json` is an item's row with `notable`, the
lines of each work item it carries that has them, in timeline order, `[]` where none has, and with
no file and none of the debriefs' words ([`projection.md`](projection.md)); `add_item` makes none.

**Its box** (`DebriefNotice`, `components/timeline/debrief-notice.tsx`): its head, the Debrief's
notebook and "Notice" in the kind's place, with the time and Discuss; its title; then each work
item it carries, in timeline order, its title and its stage's time in the full debrief's format
([above](#its-debrief); `took`, `lib/utils/time-format.ts`), the times in a column of their own
beside titles that wrap; then Pilot's lines as Markdown, with no heading of the box's own, each
work item's that has them one under the other in timeline order, nothing saying which work item
they are about, and nothing standing there where the pass wrote none; then *Details*, closed, with
the confirmation's chevron, *Less* once open. Under it stands, per work item in timeline order, a
head with the item's title and the time it was done, its debrief whole as Markdown, and under it
*Full debrief* and *Session log*, which open that item's full debrief ([above](#its-debrief)) and
its session log ([`work.md`](work.md#the-session-log)) at their addresses, off a phone in the log's popover
and on a phone as views pushed over the tabs; no line stands beside a work item's part, and its
head is sized halfway between the body's text and the box's title (D246). Under the whole, its
Read. Whether *Details* is open is the page's own and recorded nowhere: it stays open through a
live read of the timeline and an overlay opened over it, and the box is drawn closed after a reload
and after Read and its Undo. It folds as any open item, and Discuss quotes it by its title, the
brain reading Pilot's lines from its row in `timeline.json`.

**Its Read** is a member's alone: Read in the app (`POST /api/projects/ui/items/<id>/read`), or the brain's
`mark` `read` with `for` them, on their word ([`mcp.md`](mcp.md)). It is done `marked` by them,
places no job and is consumed by no session, so its Undo stands, which opens the same notice again.
Pilot never reads one on its own ("Pilot reads a debrief's notice only on a member's word"); Done,
Reviewed and the chat's cancel are refused on it, and Finish closes it as every open item,
`finished`, with no Undo. Read, it is a done line with nothing behind it, as a wait's: its title,
plain, and the time it was read, with Undo and Discuss and no Open, and on a phone a tap on it
opens the menu of its Discuss ([`timeline.md`](timeline.md)).

**It waits on nobody.** The badge, the project's status and the notifications leave it out, since
what waits on a person is read by form ([`projects.md`](projects.md)); "N open above" counts it
until it is read ([`timeline.md`](timeline.md)). It holds nothing up: its Read starts no work. What
the pass makes of a debrief for the operator is its lines in it: PilotProjects' `pre-rule` skill
writes no note or notice of a debrief and makes no card of it. The work items' lines and their
Debrief stay as they are.

The plugin's half went out with the slice's run, not after Pilot's promotion (D238): it sends
`subject` and `completes` only to a Pilot whose `register_debrief` lists both, so that a Pilot
without them stores the debrief alone, on its work item, and places no notice, and `figures` only
to a Pilot whose `register_debrief` lists it.
