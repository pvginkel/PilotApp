# Projects

A project as a signed-in person reads and changes it: the project list, a project's head, its
transitions and its members. The API is `backend/app/api/projects.py` on `ProjectService`
(`backend/app/services/project_service.py`), the screens are `frontend/src/components/projects/`,
the tables are [`record.md`](record.md)'s, and the frame the screens sit in is [`ui.md`](ui.md). The
timeline under a project's head, and its items, are [`timeline.md`](timeline.md)'s; a document's
tab in its place, the tab line under the head and the side panel beside them, with the project's
handbook, journal and project document, are [`documents.md`](documents.md)'s.
On a phone a project's screen is its own: the head in one line, the tabs at the bottom and the views
pushed over them (below).

A project starts as a draft, from New project in the list's head. It takes shape in its definition
chat ([`chats.md`](chats.md)) and in its draft, `project.md`, in the side panel's Draft tab
([`documents.md`](documents.md)). Create project opens it, places its setup, Pilot's first
background job ([`work.md`](work.md)), and pauses it, so that its work waits for a person's resume
once its plan is ready; a project a call starts unattended Pilot creates, finishes and archives
itself ([below](#an-unattended-project)). The dev seed and the record's testing endpoints (below) make
projects too.

## Reading them

- **`GET /api/projects`** answers `{projects: [tab]}`, the unarchived projects in the order they
  were created (`Project.number`); with `?archived=true`, the archived ones, in the same shape. A
  tab is `{id, address, name, ticket, state, finished_at, status, member, progress, badge}`.
  `address` is the project's address, the name its pages' URLs take ([below](#the-project-list)):
  its slug once Create project has given it one, else `draft-<number>`, its folder in the store's
  tree ([`sync.md`](sync.md)). `name` is null for a draft without a title. `finished_at` is the latest `finished` transition's time, null unless
  the project is finished. `status` is below. `member` is whether the caller has an open membership,
  false before they have a handle. `progress` is `{done, total, in_progress}` over the plan's steps,
  removed steps not counted, `in_progress` the titles of the steps in progress in the plan's order.
  `badge` is `{count, urgent, folded}`: `count` the project's open items waiting on the caller, which are
  its prose items but the opening, a notice only while it is urgent, and none that is Pilot's while
  its work on it is in flight, a registered document awaiting its read, under its pass or its
  clarification, or with every open block held ([`round-trip.md`](round-trip.md)); a work item
  whose session stopped or
  failed, a job of Pilot's own only until it is retried, and neither while its nudge is owed
  ([`usage.md`](usage.md)); never a wait nor a debrief's notice
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)), and never an item for another person (before the caller has a handle, every item for someone is another's); `urgent` whether one
  of them is urgent; `folded` how many of them are folded on the timeline
  ([`timeline.md`](timeline.md)). The three read one set, so an item Pilot is working on, a
  document under its pass among them, neither counts nor tints until that work ends.
- **`GET /api/projects/lookup?address=<address>`** answers `{id, address}`, the project an address
  names and the address its pages take now (`ProjectService.at_address`). An address that reads as
  an id is one; else a `draft-<number>` names the project by its `number`, which is never handed
  out again, so that it goes on naming a project Create project has given its slug, and is
  answered with that slug; else it is a slug. It reads an archived project too. No project at the
  address is a `404`, "Project <address> was not found", and no address a `400`.
- **`GET /api/projects/head?address=<address>`** answers the head of the project an address names,
  as `lookup` resolves it, and **`GET /api/projects/items?address=<address>&open=&kind=`** answers
  `{items}`, the index of its items as its `timeline.json` holds it ([`projection.md`](projection.md)),
  in `seq` order, each `{seq, kind, title, path, created_at, done_cause, for_handle, urgent, folded,
  awaiting_read, pilots_work}`, its `path` from the root of the projects' files and null for an item
  with no file: the open items alone unless `open` is false, and with a `kind` of `reference.json`'s
  those of that kind alone. `folded`, `awaiting_read` and `pilots_work` are what the item's timeline
  entry says of it at the same moment ([`timeline.md`](timeline.md#reading-it)), false, false and
  null once it is done: `timeline.json` holds none of them, so each read takes them from the record
  beside its rows (`TimelineService.marks`). No screen reads either route: they are the routes
  behind `pilot-projects`' `get_project` and `list_items` ([`mcp.md`](mcp.md#the-projects-surface)),
  whose `project` is an id or a folder, and which hand back only the fields listed there.
- **`GET /api/projects/<id>`** answers the project's head: `{id, address, name, ticket, repo, state,
  archived, autopilot, unattended, finished_with, status, member, members, creator, progress, tasks,
  notes, running_work, stopped_work, estimate, open_items, autopilot_may_take, create_refusal, url}`.
  A member is `{handle, name, initials, avatar_slot}`, in the order they joined, `avatar_slot` the
  person's own. `creator` is the person who created the project, drawn as a member is, whether or
  not they are a member still, and null where no person did: a service user creates a call's draft
  and an adopted project (D357). No screen shows it. A task is a step, `{id, title, status, notes}`,
  with its open notes; `notes` are the plan's own; a note is `{id, summary, content}`. `running_work` is `[{id, seq, title,
  environment, state, pilots_own, in_progress, steps_done, steps_total, eta}]`, in timeline order,
  the work items whose session runs, starts or is held, which Finish and Archive stop, `environment`
  the name of its Session's environment, null while it has none, `state` its Session's, `held`,
  `starting` or `running`, `pilots_own` whether it is one of Pilot's own jobs, as its timeline
  item's `work.pilots_own` says ([`work.md`](work.md#pilots-own-work)), `in_progress` the labels of
  its run's steps in progress in its list's order, a held or starting one's too, `steps_done` and
  `steps_total` the steps of its run's list done and in all, 0 and 0 while it has published none
  and for a job, which has no list ([`progress-and-debrief.md`](progress-and-debrief.md#its-progress)),
  and `eta` its badge in words, `{line, kind}`, null where it shows none, as only a running
  session's can (below). `stopped_work` is a list of the same shape, in timeline order: the open
  work items whose session stopped or failed and that wait on a person, a job of Pilot's own only
  until it is retried, and neither while its nudge is owed ([`usage.md`](usage.md)), each `state`
  `stopped` or `failed` and its `eta` null; it is the same for every caller, and a work item leaves
  it once resumed, retried or closed. A stopped or failed work item stands in that list of its
  own and never in `running_work`, so that the running sessions' line of Finish and Archive (below)
  and `get_project` name the running set alone, and `open_items` counts it among the items Finish
  closes (D352). A move of an entry's `state` raises `project_changed`, on which the head is read
  again; a change of its steps raises `work_moved` alone, whose `work.progress` is the list they
  count ([`work.md`](work.md#live)), so the head's counts stand as at its read. `estimate` is the badge of the time its running work still takes, one of `running_work`'s,
  null while none shows one ([below](#the-time-its-work-still-takes)). `url` is the project's page in the app, `<BASEURL>/projects/<address>`. `open_items` counts
  the project's open items but the opening, which is never done (D016), and those of
  `running_work`: those Finish closes unanswered, `stopped_work`'s among them; a finished project's
  is its archive question, while it is open (below). `autopilot_may_take` counts the open confirmations the switch would answer: the
  unanswered confirmation blocks of the project's open items whose reason does not ask under auto
  pilot, whether auto pilot is on or off ([`timeline.md`](timeline.md)). `create_refusal` is why
  Create project does not show now (below), null when it shows, and the project's standing for one
  that is archived or past its draft. `autopilot` is whether auto pilot is on now and `unattended`
  whether the project is unattended now ([below](#an-unattended-project)), the switches the head
  and its menu show. `finished_with` is `{autopilot, unattended}`, the two as they stood at the
  project's latest finish, null unless it is finished: its Finish turns auto pilot off and a
  person's the unattended flag, so a finished project's own two read off (P-542). It is derived
  from the transitions, nothing stored: auto pilot was on if an `autopilot_off` follows the latest
  `finished`, and the project was unattended if it still is or an `unattended_off` follows it, a
  later take-over from the menu's included. An archived project reads as it was left. An unknown
  id answers `404`.

**The status** (`project_status()` in `project_service.py`) is one for every viewer, derived on
each read and never stored: `paused`, or `pausing` while a Session of the project, a Chat's or a
Conversation's too, is `running`; else `running` while a work item or a job is `running`; `waiting_on_you` while an open
item waits on a member, the badge's set (for nobody while the project has a member, or for a
member); `waiting_on_event` while a wait is open; `done` while every step of a plan with steps is
done; `idle` otherwise. A draft and a finished project have none; an archived open one has its
status as it stands. A work item held or starting is not running.

## Changing them

**`POST /api/projects`** `{words}` starts a new project with the caller's first message to it
(D174) and answers `201` with the draft's head, `state` `draft` and `name` null: in one
transaction, the draft (`ProjectService.create`), the caller its one member, its draft,
`project.md`, born empty ([`engine.md`](engine.md)), and no transition; then the words sent to it
as any message to a draft with no chat open is, starting its definition chat
([`chats.md`](chats.md)). The head's `create_refusal` is then "Pilot is writing", the turn in
flight. Once it commits, `ManifestChanged` writes its folder, `draft-<number>`, into the store's
tree ([`sync.md`](sync.md)), which the chat's start waits for. It is a `400` with no words, and a
`409` for a caller who has not chosen a handle, while the store's update is unlifted ("Pilot is
updating") and with no controller configured or no store; a refused message rolls
the draft back with it, so that it leaves no project behind. A person's create names neither `title`
nor `for` and turns on neither `autopilot` nor `unattended`, each a `400`: "Cannot start a new
project with a title, for a person, with auto pilot or unattended because a call alone names
them"; a switch `false` is as one not named.

**By a call.** Called as a service user ([`sign-in.md`](sign-in.md)), as `pilot-projects`'
`start_project` calls it ([`mcp.md`](mcp.md#the-projects-surface)), `POST /api/projects` `{words,
title?, for?, autopilot?, unattended?}` makes a call's draft (`ProjectService.create_by_call`): the service user its creator
and no member of it; its members, from its creation, the person `for` names and every person whose
switch *Join projects started on my behalf* is on, in handle order, and nobody where there is
neither; `title`, one line, in the draft's front matter, so that it names the project at once until
Pilot writes its own; `autopilot` true writes `autopilot_on`, and `unattended` true `unattended_on`,
in that order, by the service user at the draft's creation, so that the draft is born with auto
pilot on, or unattended ([below](#an-unattended-project)). The words are the call's brief, sent as the service user's message, the first
Turn of the draft's definition chat under the brief by a call ([`chats.md`](chats.md)). The request's
`X-Pilot-Environment`, the id of the environment the call came from, is named for the brief by
Pilot's own Environment row, else by the controller's report, else by the id itself, and no row is
written for it ([`controller.md`](controller.md)). A `for` that is no person's handle, the service
user's own among them, is a `404`, "Person <handle> was not found", and nothing is started. A call
with `unattended` whose draft would have no member, no `for` and nobody's switch on, is a `409`,
"Cannot start an unattended project because it has nobody to reach: name a person for it, or start
it attended", and nothing is written. The create's other refusals refuse the call. At Create project the opening is the service user's, its
words the brief.

**The switch** *Join projects started on my behalf*, on the profile page under "Projects"
([`sign-in.md`](sign-in.md)), is the person's `join_calls`, on by default ([`record.md`](record.md)).
**`PUT /api/people/self/join-calls`** `{join_calls}` turns it and answers `200` with the person, as
the self read does; it refuses a caller without a handle and the service user, `409`. On, the person
is a member of every draft a call starts from then on; off, only of one whose `for` names them. A
draft a call started before the turn keeps its members. Its note reads "A member, from its start, of
every project a session outside Pilot starts here. Off, only of one started for you by name."

**`POST /api/projects/<id>/transitions`** `{kind, answer_confirmations?}` makes a transition as the
caller, now, and answers `201` with the head as it then stands. A transition is a
`project_transitions` row, and the project's cache it changes (`state_code`, `archived`, `autopilot`,
`paused` or `unattended`) is written with it:

| `kind` | Allowed on | Also |
|---|---|---|
| `opened` | a draft whose `create_refusal` is null | Create project (below) |
| `finished` | an open project | every session of the project running, starting or held stopped, as Stop stops one ([`sessions.md`](sessions.md)), and its open chat and conversations closed, `finished` ([`chats.md`](chats.md), [`conversations.md`](conversations.md)); while auto pilot is on, `autopilot_off`, and while it is paused, `resumed`, each at the same instant, by the same person; then every open item but the opening closed unanswered, and the archive question put (below) |
| `reopened` | a finished project | every session of the project running, starting or held stopped, which in a finished project is its read-only chat's and conversations' alone, and its open chat and conversations closed, `reopened`, so that the next message starts one that writes (D068); an open archive question closed as its Keep; auto pilot stays off and the project is not paused: a finished project's never are |
| `archived` | a draft, an open or a finished project | every session of the project running, starting or held stopped, and its open chat and conversations closed, `archived` ([`chats.md`](chats.md)), so an archived project has no chat or conversation open; an open archive question closed as its Archive; auto pilot and the pause are kept, so Bring back returns the project as it was |
| `brought_back` | an archived project | nothing started: the next message starts a chat |
| `autopilot_on` | an open project with auto pilot off | with `answer_confirmations` true, the switch's Yes: each open confirmation it would answer, the head's `autopilot_may_take`, answered `Yes` by the caller, `via: autopilot`, in timeline order, as the caller's own answer is, each doing what that answer does ([`work.md`](work.md), [`round-trip.md`](round-trip.md)) |
| `autopilot_off` | a project with auto pilot on | |
| `paused` | an open project that is not paused | every start in it held at the gate but a Chat's, a Conversation's and those of the jobs the pause lets through, Pilot's read of a document that a run left among them ([`sessions.md`](sessions.md)); a running turn runs out, with the halt file written where a work item of the project runs, and a work item that stops halfway for it, its turn ended on a `halted:` line, is not done but owed its nudge, one that finishes done as ever ([`usage.md`](usage.md)) |
| `unattended_off` | an unarchived project with the unattended flag on, in any state | the take-over: the flag off and nothing else ([below](#an-unattended-project)) |
| `resumed` | a paused project | once it commits, the gate opens for its held starts, the nudges owed go where nothing else holds them, and the halt file is deleted where nothing holds it any more |

An archived project takes `brought_back` alone, and an adopted project, which stands for a group
of work run before Pilot, archived from its birth ([`collection.md`](collection.md#the-adopted-project)),
takes none: "Cannot bring back <name> because it is adopted, and an adopted project stays as it was
born". A `kind` the table does not name is a `400`, `adopted` among them, which an adopted project
is born with and no request makes, and `unattended_on`, which only a call's draft is born with, and so is `answer_confirmations` with a kind but `autopilot_on`. A confirmation answered meanwhile is left as
it was answered, and one added after the Yes is not answered.
A transition that the project's standing does not allow is a `409`, and so is any write by a caller
who has not chosen a handle or by the service user, which is no person ([`sign-in.md`](sign-in.md)).
The refusal's reason is the error envelope's `error`, worded to be shown: "Cannot finish Recipe box
because it is a draft", "Cannot pause Recipe box because it is paused already", "Cannot take over
Recipe box because it is not unattended". An unknown project
is a `404`.

**Create project** (`ProjectService._create`) is made under the project's row and then its open
chat's Session, so a message's send under way makes it wait, then decide. It opens the draft, its
slug the one the draft's front matter names, and in the same transaction:

- the handbook and the journal are born empty beside the draft ([`engine.md`](engine.md));
- the opening comes first on the timeline, titled "<author's name> started this project": its words
  are the first message to the project's definition chat, verbatim, and its author that message's
  ([`timeline.md`](timeline.md));
- the draft as it stands is copied onto the opening, source `draft`, and then every attachment hung
  on nothing, by batch and then file name ([`documents.md`](documents.md));
- Pilot pauses the project, `paused` by the agent, right after `opened` and at its instant (D083),
  but at its own Create of an unattended draft ([below](#an-unattended-project));
- the setup is placed after the opening and let through the pause ([`work.md`](work.md));
- the definition chat closes, `created`, so the next message starts the project's chat
  ([`chats.md`](chats.md)).

It is refused with its reason while a Turn of the definition chat is in flight ("Pilot is writing").
It is refused while nothing is drafted ("nothing is drafted": `project.md` has no title and no body,
or the definition chat has had no message). It is refused while the draft names no slug ("the draft
names no slug"), or names one that is not lower-case letters, digits and hyphens, starts `draft-` or
is another project's ("the draft's slug `<slug>` …", [`block-dsl.md`](block-dsl.md)), or one that
reads as a project's id ("the draft's slug `<slug>` reads as a project's id"), so that every
address a project is given names it alone. And it is
refused with no controller configured or no store, which the setup needs. An ask the
draft leaves open never refuses it: the ask stays open, and unanswerable, in the project document.
The head's `create_refusal` gives each reason but the last. Two Creates racing to one slug end at
the record's unique index, a `409`. Past Create the store's ingest reads `project.md` under the
handbook's rules ([`engine.md`](engine.md)).

**A new project is paused once its plan is ready** (D083). Its setup runs under Create's pause, a
Retry of it too, writes the plan and places the first work items as it would in a running project,
and the gate holds their starts, each line "Paused" ([`sessions.md`](sessions.md)); the status reads
*pausing* while the setup's turn runs and *paused* once it ends. A person's resume, the status
icon's, releases them as it releases any paused project's held starts, and a resume while the setup
runs cancels the pause under way, so the work items it places start. While the project is open, not
archived, paused by that pause, Pilot's `paused` the transition after `opened` with no `resumed`
since, and its setup is done, its latest Retry's where it was retried, the ready box stands at the
timeline's foot, Create project's box holding Resume and "The project is set up and ready to start."
([`timeline.md`](timeline.md)). Its Resume is the status icon's resume, and the first resume takes
the box away for good; it is not in the badge. A person's pause never shows it, so a project opened
before Create paused one shows none. Every project a person's Create opens is paused so, and no
setting turns it off; Pilot's Create of an unattended draft writes no pause, and its project has no
ready box.

Finish's close is the engine's `RecordService.close_unanswered` ([`engine.md`](engine.md)): each
open item but the opening is marked done at the transition's instant, by the person who finished,
with the done cause `finished`, which offers no undo; the project's sessions are stopped and its
chat closed before it. Once a project is finished nothing of it starts but its chat, which reads
only; once it is archived nothing does, its chat included ([`chats.md`](chats.md)), and none of its
items takes a close or an Undo ([`timeline.md`](timeline.md), D012). Pilot finishes
a project through `finish` the same way, as Pilot ([`mcp.md`](mcp.md)).

**Finish and archive** (D189) is Pilot's `finish` with `archive` ([`mcp.md`](mcp.md)), on the finish
decision's option of that name: under one hold on the project's row and at one instant, the finish
by Pilot as above, then an `archived` transition with every effect of the menu's Archive, and no
archive question (`ProjectService.finish_and_archive`). The archive is the person's whose word the
call carries out: for a job, the person whose close of its trigger item placed it, or whose press of
Pilot's offer did, the offer's taker; for a chat, the
author of its turn in flight; Pilot's where no person stands behind the call, as for a job after a
worker's turn, a wait's run or the setup. A finish the record refuses archives nothing. Pilot's
`finish` of an unattended project is a Finish and archive whatever its `archive` says, the archive
Pilot's too ([below](#an-unattended-project)).

**The archive question.** After the close, every finish but a Finish and archive, an unattended
project's included, the dialog's and Pilot's `finish` alike, puts one item of the kind `archive_question` (`DocumentService.bear_archive_question`), the finished
project's one open item: titled "Archive the project?", its text one decision, `D1`, that offers
Archive and Keep, created by Pilot and by no session, so its close places no job
([`work.md`](work.md)). Its kind is fixed at its birth and kept on every publish. It is answered
through the item's answer route ([`timeline.md`](timeline.md)), Archive or Keep and nothing else:
Archive answers it and archives the project by the person who answered, in the same act, with every
effect of the menu's Archive (`ProjectService.archive_by_its_question`), and Keep closes it.
Archive sent again on a question the same person answered Archive, with the same note, answers
`204` and changes nothing; any other answer to it once answered is refused, "the item is done". It
takes no Undo, refused by its kind. The menu's Archive and Reopen close an open one first, as its
Archive and as its Keep, by whoever made the transition. Finish, Archive and Reopen keep their hold
on the project's row at `FOR NO KEY UPDATE` while they stop its sessions: the question's birth takes
its place under that hold and its close holds the question's document row alone, so that a chat's
send under way never deadlocks with them.

**`POST /api/projects/<id>/membership`** joins the project as the caller (`201`), and **`DELETE`**
on the same path leaves it (`200`), each answering the head. Joining opens a `project_members`
row, so a rejoin is a new row; leaving closes the open one (`left_at`). Each is refused with `409`
on an archived project, an adopted one with its own reason, to a caller without a handle, to a
member joining and to someone who is not a member leaving. A project may be left with no members. Pilot is never a member: the caller
is found by the token's subject, and Pilot's row has none. Nor is a service user: it joins and
leaves nothing, `409`, as any write in a person's name refuses it.

The `editor` role is the whole of the check: anyone who holds it changes any project. Every change
holds the project's row first (`FOR NO KEY UPDATE`), so two changes of one project never interleave;
the switch's Yes holds it `FOR UPDATE`, as a close holds it, and then each answered confirmation's
document row, in id order. A transition emits a `TreeHashMoved` of the project's `timeline.json`,
which shows its state, `archived` and `autopilot` ([`projection.md`](projection.md)); a pause, a
resume and a take-over, which the store's tree does not show, emit `ProjectChanged` alone, and so do a join and a
leave, which move no file. A transition that moves the pause, Finish's resume among them, moves the
reason on the project's held work items' lines and on those whose nudge is owed
([`work.md`](work.md)), and asks for the halt files' sweep once it commits
([`usage.md`](usage.md)). Archive and Bring back emit
`ManifestChanged` too: the project's folder leaves the store's tree, or comes back to it as the
record renders it, once the transition commits ([`sync.md`](sync.md)). So does Create project, whose
folder moves from `draft-<number>` to its slug.

### An unattended project

A project a call starts with `unattended` (above) is unattended: Pilot carries it through its
lifecycle itself, Create project, Finish and Archive, while its work runs as any project's, its asks
reaching the members as any project's do. The flag is the project's `unattended`, a cache of its
`unattended_on`, which the call writes at the draft's birth and nothing writes after, and of its
`unattended_off` ([`record.md`](record.md)). Nothing in the app switches it on: the head shows it as
an icon, and the menu's Take the project over switches it off ([below](#the-head), D307). Pilot's
briefs say it: the definition chat's that the draft is created when the turn ends, and every brief
that carries the auto pilot switch that Pilot finishes and archives the project itself
([`chats.md`](chats.md#the-brief)).

- **Create is Pilot's.** At a turn's end of the draft's definition chat, the server runs Create
  project as the button does, by Pilot (`ProjectService.create_as_pilot`), and writes no pause: the
  setup's work items start as in a running project, and no ready box stands. Auto pilot stays as the
  call set it, and the flag stays on. A refusal goes back to the chat in Create's words, a bounded
  number of times, and the draft is then left to a member's Create
  ([`chats.md`](chats.md#create-at-an-unattended-drafts-turn-end)).
- **Finish is Pilot's**: its `finish` archives the project with it, whatever `archive` says:
  `finished`, then at its instant `autopilot_off` and `resumed` where they apply and `archived`, each
  by Pilot, even where the call acts for a person, and no archive question
  ([`mcp.md`](mcp.md#the-brains-routes)). A finished unattended project leaves the list for Archived,
  its timeline whole.
- **A person's Create project, Finish or Reopen takes it over**: `unattended_off` by that person, at
  its instant, its last transition, after Create's pause and after Finish's `autopilot_off` and
  `resumed`, so that their Create pauses the project as any Create does and their Finish puts the
  archive question. Whose transition it is decides it (`ProjectService._taken_over`): Pilot's Create
  and `finish` leave the flag on, and so do a person's Archive, Bring back, auto pilot switch and
  pause.
- **The take-over**, `unattended_off` from the menu, switches the flag off and changes nothing else;
  the lifecycle is the members' from then. It is refused, "Cannot take over <name> because it is not
  unattended", where the flag is off, and on an archived project, which is brought back first. It
  emits `ProjectChanged` alone: the flag is not in the store's tree.

## The project list

The side column (`project-column.tsx`), at the narrow width the drawer and on a phone the home
([`ui.md`](ui.md), below). Off a phone it stands at the width it shares with Chat's list, which
either list's divider sets and the browser keeps, 300px until set ([`chat-screen.md`](chat-screen.md#the-list)),
one pane in the drawn scrollbar with 16px at its foot. **Its divider** (`ListDivider`,
`shell.side.divider`, "The list’s width"), a drag line ([`ui.md`](ui.md#the-shared-pieces)) over the
side column's right edge, sets that width, dragged or moved 16px a press by → and ← while it has
the focus, → widening it, from 240px to half the window; while dragged it sets `--tabs` on `.app`,
whose grid reads it, the page taking the width once the drag ends. The desk frame draws it while
it has no drawer: the narrow width's drawer has none, and a phone none.

**Its head** (`projects.head`), scrolling away with the tiles, is Chat's list's: the find field,
"Find a project" (`projects.find`, [`ui.md`](ui.md#the-shared-pieces)), then New project
(`projects.new`), an icon button of New chat's form, the project glyph with its plus at 18px. The
field filters the person's projects and *Other projects* as it is typed, case-blind, on the name
the tile shows, every group standing open while it has text, and "No project matches “<text>”"
(`projects.none`) stands where none does; Esc clears it. Finished and Archived are out of its
reach, and Finished's count reads the whole list. A press on *Other projects*' chevron while the
field has text keeps the group open and remembers it closed. New project is a link to `/projects/draft-new`, a
new project's definition chat with nothing behind it on the server (D174; `NewProject`,
`new-project.tsx`): the draft's head, "New project" and its Draft chip, the chat's empty state and
its composer, the focus in its field, and beside them the side panel's Draft and Documents, both
empty; on a phone a draft's tabs. Its words are kept in the browser until sent. Leaving it leaves
nothing behind. Its first message is the draft's start (`useStartProject`, `POST /api/projects`,
above), so that a message the server refuses makes nothing, its words back in the field. Sent, it
stands at once as the person's message, a stand-in ([`chats.md`](chats.md)), on the new project's
screen until the draft's chats are read and then on the draft's until its chat has streamed it;
the new project's composer, empty from the Send, waits until the route shows the draft's chats
(below), and the page shows
the draft at its address, `draft-<number>`, in the entry's place, the focus in its chat's field.
New project pressed while the page is on its way to that draft opens a new project afresh, its field
focused and taking words.

- **The groups.** The person's projects, the unfinished ones they are a member of, stand under the
  head with no group row; *Other projects* holds the unfinished rest. It is not drawn while it holds
  no project; it opens and closes on its chevron and shows its count, 10px under the person's
  projects with no rule over it. The browser remembers the chevron as last set, closed by default.
  Off a phone it also stands open while the project on screen is in it, until the person closes it.
- **Finished and Archived** are two rows at the list's foot, under *Other projects*
  (`projects.foot`, `projects.row.finished` and `projects.row.archived`), with no rule over them:
  each a tile's name in size and colour after Lucide's flag or archive at 15px, Finished with its
  count while it has one, Archived with none. Each opens its view in the list's place (D012), off a
  phone the column's own state, which the browser does not remember, under a back arrow ("Back to
  the projects") and the view's name; on a phone a view of its own over the home and its head
  (below). Finished's view holds every finished project, member or not, Archived's the archived
  ones in the API's order, each under a find field of its own, "Find a project"
  (`projects.<view>.find`), which filters it on the shown name as the head's does: "None yet" where
  the view holds none, "No project matches “<text>”" where nothing matches. A finished project on
  screen opens no view and marks no row.
- **A tab** (`project-tab.tsx`) is a flat row, a link to the project, on Chat's list's grid (below):
  its status icon, then its name ("New project" for a draft without a title) on one line, cut with an
  ellipsis, its whole name its tooltip, and at the line's end its marks; under it its status line, a
  step smaller, `--text-sm`, at most two lines, ellipsized, its whole text its tooltip: "Draft";
  "Finished" and the day it finished; "Adopted" for an adopted project, which is
  listed with the archived ones; else every step in progress, in the
  plan's order, " · " between them, or with none in progress the step reading's "Not started", "N of
  M done" or "All steps done" (`projectStatusLine()`, D181). The step reading, `stepReading()` in
  `frontend/src/lib/utils/status-labels.ts`, is the head's step button's and a work item's progress
  button's ([`progress-and-debrief.md`](progress-and-debrief.md#its-progress)): the first step in progress, ", …" after it while more are. A tab
  names no ticket. Its text links repos and environments ([`ui.md`](ui.md)) but no ticket id, its
  name and status line alike, as a step button's name links none, so that a tap meant for the tab
  never opens the tracker (D182); the plan popover's steps link theirs.
- **Its marks** (`projects.tab.marks`), at the name line's end, each 1.2 times the name's size:
  while `badge.count` is above 0 the badge, the count, "N waiting on you" its tooltip, then the
  plan's donut (`StepRing`, `projects.tab.ring`), its steps done, in progress and the rest, but on
  a draft or a plan with no steps, the badge first so that the donut keeps its place as the badge
  comes and goes. Every tile takes them, a finished one's too. The badge is white on the primary's
  strong blue, orange while `badge.urgent`, and a ring in that blue, its number blue on no fill,
  urgent or not, while the only item it counts is folded on the timeline (`isRing()`, `src/hooks/use-projects.ts`,
  `data-ring`), which the timeline's "N open above" mutes with ([`timeline.md`](timeline.md)). A
  ring is not tinted, so it brings no amber dot ([`ui.md`](ui.md#the-shell)). A fold's
  `project_changed` reads the list again, so the ring follows it live.
- **The grid** is Chat's list's: a tile's status icon centred 21.5px in, on the column of a chat
  row's status mark, on the name's line, and the name and the status
  line 34px in, where a chat's title starts; a draft's text, which has no icon, 34px in too, and a
  finished tile's, which has none either, 21px in; *Other projects*' chevron and the foot rows'
  icons centred 21.5px in and their names 34px in.
- **The status icon** (`status-icon.tsx`) stands before the name; the status line holds the step
  alone. It shows where the project
  has a `status`, its label in its tooltip: running, a filled dot, green and pulsing; waiting on you, a
  person; waiting on an event, an hourglass; done, a check in a circle; idle, a dashed circle;
  pausing and paused, the pause glyph, pausing pulsing. It is the pause: a click, a tap, Enter or
  Space asks first, in the one question under the icon ([`ui.md`](ui.md#the-one-question)), without
  opening the project: Pause, "Pause the project", for a project that is not paused, the pause glyph
  showing under the pointer and the focus, and Resume, "Resume the project", for one paused or
  pausing, the play glyph showing there, each in the primary with its glyph and no mark of Pilot's
  work; while it asks, the icon holds that glyph on its hover's tint, on a phone too. A press
  outside the question only dismisses it, a press on the tab's name included. The act is a press
  that writes, its spinner in the question, and the write reads the page's queries again, as the
  switch's does; landed, the question drops, the focus back on the icon. The tab being a link, the
  icon is a `span role="button"` that keeps its press and its keys from the link. On any touch
  screen a tap acts only where its own point lies inside the icon's box: Chromium hands a small
  control a tap from a few pixels beside it, and such a tap opens the project, as one on the tab
  does. On an archived project it is the status alone, since the record
  refuses its pause and its resume.

A project has its own address, `/projects/<address>`: its slug once Create project has given it
one, a draft's `draft-<number>` (D173). An address names its one project for good: a slug is set
once, a draft's number is never handed out again, and no slug starts `draft-` or reads as an id.
Its id opens it too, and so does a created project's `draft-<number>`, a link copied while it was
a draft; there the project's own address takes their place in the entry once its head is read, the
rest of the path and the entry's state kept, on the same screen. `/projects/draft-new` is
New project's, naming no project. The project's route resolves the address to the project's id
(`useProjectIdAt`, `hooks/use-project-address.ts`): an id as it stands, else from the project
lists' reads, else `GET /api/projects/lookup` (above), read once; each resolution is kept for the
page's life. The API and what the browser keeps name the project by that id, every link by the
address (`useShownProject()`). The bare address is a phone's home (below); off a phone it opens the
project the browser remembers while that project is in the list, else the list's first in the order
shown; with no project the centre reads "No projects yet" and the address stays `/`. Under it are an item's
address and a block's ([`timeline.md`](timeline.md)), a plan task's and a plan note's (below), and
a document's, an attachment's, the handbook's, the journal's and the project document's
([`documents.md`](documents.md)), at which the project's tab is current too: each a thing's link,
which lands through one landing, the bar then holding the thing's full link
([`permalinks.md`](permalinks.md#the-landing)). Off a phone the project's row in the list brings back the document's tab the
project was left on, but for the row of the project on screen, which shows its timeline in the
browser's entry's place, as every move within a project does, from a document's tab and from
an item's address alike, so that Back leaves the project (D217); any other arrival at the project's own
address, a fresh page's included, shows its timeline (D151). A tab of the line and a phone's view
are kept by their path within the project, `documents/<id>`, their address built from the one the
project is at (`pathWithin`, `addressUnder`, `lib/project-paths.ts`), so that a tab opened while
drafting shows at the slug after Create and a reload with no lookup; a line or a view a browser kept
by its address still opens. The project's screen is drawn afresh on each project, so whatever it opened (the plan, the
notes, the menu, a dialog, the session log's popover) is closed on the next one, while its tab line and its
side panel's tab come back as that project left them, and a phone shows its Timeline (below); the
narrow width's drawer closes on any change of address ([`ui.md`](ui.md)).

**A switch never blanks the screen** (`readFirst`, `lib/screen-reads.ts`): the project's route
reads the project's head and its timeline, or a draft's chats, before the router swaps it in, and
until they are in the router keeps the screen showing, another project's, the profile's or the new
project's chat, the loading bar telling of a wait past 200 ms ([`ui.md`](ui.md)). Its address
moves at once. An address gone to while another's reads are under way replaces it, the first never
shown. A project's tab preloads its route on hover or touch (`preload="intent"`), so that its reads
may be in by the click. What the cache holds stands, the screen reading it again. The page's first
screen waits for none. A route's read that fails is not tried again (`retry: false`): the screen is
swapped in at once and reads it itself, under the query client's retries, and shows the error once
they give up.

The list and the head are read again when the window regains focus, after each of the page's own
writes, which invalidate every query but the dashboard's figures, on the server's `project_changed` event but the one such a
write committed, and whenever the event stream comes up ([`timeline.md`](timeline.md)).

## The head

`project-head.tsx` draws the head off a phone in two rows, 10px above and below its tallest part,
its name at `--text-lg` as a phone's is: the name, its chip and the ticket and the
repo, then the auto pilot switch; below them the unattended icon while it shows, the step button, the
members, the plan's notes button and the project's menu. The two rows share one line. Nothing in it opens or closes the side panel,
which stands open beside it: the chat is the panel's Chat tab, the documents, the handbook and the
journal its Documents tab ([`documents.md`](documents.md)). While a document is open, the tab line stands under
it as its last row. A phone's head is its own, in one line (below). On both sizes the head, a new
project's included, stands on the project list's tint (`--side`, D194), the phone's tabs at the bottom
taking the same, its members' avatars ringed in it, and the tab line under it with it, the tab
showing on the page's colour.

**A tight head** gives way in one order (D073):

1. The repo goes first.
2. The name goes next, cut with an ellipsis, down to 250px, or its own width where that is less
   (D172).
3. The step's name goes next, down to a floor of 28px, or its own width where that is less.
4. Last, the members fold to the first avatars and a "+N" count, whose tooltip names the rest. One
   avatar always stays.

The badge of the time its work still takes, the ticket, the chips, auto pilot and the icons keep
their size, and the step button stands no
wider than 350px. A head whose parts, each at its floor, would still run its menu past it in one
line stands in its two rows, where the name takes what its row leaves beside its chip, the ticket
and the switch, with no floor. It is measured in one
line on every change of the head's width or its parts. So the switch, the menu and the icons stay
inside the head, and nothing overlaps, down to 1200px beside a 420px side panel.

- **The chips.** A draft shows "Draft", its name, the unattended icon while it shows, its members and
  its menu, and no switch, step or notes button: its Create project stands at
  its definition chat's end (below). A finished project shows the "Finished" chip in place of the
  switch. An archived project shows "Archived" after its name and the rest as it was left, the
  switch disabled, a phone's head having none.
- **The auto pilot switch**, on a phone the first row of the project's menu (below), the two pressing
  one flip (`useAutopilotFlip`), flips at once with a transition by the person, `autopilot_off` or
  `autopilot_on`, and stays pending until the page's queries are read again. A refused
  flip reads the head again: where the project already stands as the flip asked, as after a second
  tap's flip or one from a page left stale, the flip is done and nothing is toasted; any other
  refusal toasts the server's words. Turned on while the head's
  `autopilot_may_take` is above 0, it asks first, in a modal dialog (`autopilot-dialog.tsx`):
  "Answer what auto pilot would take?", the lines "N open confirmations ask only because auto pilot
  is off." ("One open confirmation …" for one), "Yes answers them Yes for you, and Pilot goes
  ahead." and "No leaves them open for you to answer.", the note "Auto pilot turns on either way.",
  and No, which takes the focus, beside Yes. Yes sends `autopilot_on` with `answer_confirmations`;
  No, Esc and a click beside the dialog send `autopilot_on` alone, so the next turn-on asks again.
  While the write is pending both buttons are disabled and Esc sends nothing. The dialog closes once
  the head is read again, and goes without an answer once the head shows auto pilot on, the project
  finished or archived, as another session may leave it.
- **The warning triangle** stands after the switch while a work item runs, starts or is held whose
  start was briefed under the switch's other setting (`work.autopilot`, as the timeline reads it),
  its tooltip "The change applies to work started from now on: a running session keeps the grants
  it was briefed with". On a phone it stands in the head where the switch would, a button whose tap
  shows those words in a popover under it (`SwitchWarning`, `autopilot.tsx`).
- **The unattended icon** (`Unattended`, `project-head.tsx`) stands while the head's `unattended` is
  true, in any state, archived included: Lucide's `Bot` in the primary colour (D307), an image and
  never a control, its tooltip and accessible name "Unattended: Pilot creates, finishes and archives
  this project itself". It stands first in the second row, just before the step button, and a
  draft's just before its members. Nothing in the head switches the flag; the menu's Take the project
  over switches it off (below).
- **The step button** (`StepButton`, `plan-popover.tsx`, on the shared `StepsButton`,
  [`ui.md`](ui.md)) shows the plan as a donut of its steps, done and in progress, and the step
  reading; its tooltip is "N of M steps done", then " · in progress: a; b" while any step is. It
  opens the plan popover, 400px wide, each step 5px above and below: "The plan · N of M done" ("The
  plan" alone with no steps), the steps in order, a done one ticked, every one in progress its mark
  half-filled and its title in the text's colour, neither bold nor tinted, one not started its ring
  in the same primary colour with nothing in it. It opens with its first step in progress, or with none
  its first not started, at the middle of the box it scrolls in (D201), a step too near an end of the list
  standing at that end, and a list with every step done at its top; placed once, on opening, it
  stays where it is as the list changes.
- **A step's notes.** A step with open notes has a sticky note at its row's end, and its whole row is
  its button, the sticky note the one the keyboard reaches: a press shows the notes under the step's
  title, the sticky note then in the primary, and a second hides them. The mouse over the row draws
  its tint and the pair, no note. A link in the title and the pair act alone, and a drag that
  selects words leaves the step as it stood. The notes, the step's own and those of Pilot's
  deferrals to it, are one list, each behind a rule in the dividers' colour, a size down, its
  summary bold over its content, muted. Several steps stand open at once, and one left open stays so
  while the popover is closed or another screen shows, until another project opens or the page is
  loaded again (`use-open-steps.ts`); the phone's Plan tab shows the same ones. Each step's row and each note carry the link icon and Discuss,
  the pair, which copies the step's or the note's link and quotes it into the chat, off a phone at
  opacity 0 until the row's or the note's hover or keyboard focus, their room kept
  ([`permalinks.md`](permalinks.md#the-link-icon-and-every-copy)). A step's link opens the popover
  at its row, a step's note's at the note, its step opened among those standing open, each at the
  middle of its list and flashed.
- **The plan's notes button** shows while the plan has open notes of its own, and opens "The plan's
  notes", each note its summary and then its content, with the pair; a link to one of them opens
  it at the note.
- **The members** are small avatars, overlapping by 2px, in the order they joined, in a group named
  "Members"; a tight head folds them (above).

The popovers and the menu close on a press outside them, which does nothing else (D202), and on Esc
([`ui.md`](ui.md)).

**A phone's head** (`PhoneHead`, `phone-head.tsx`) is one line, 52px high: the arrow to the home
([`ui.md`](ui.md)); the name and its chip, with no ticket (D192) and no repo, the badge of the time
its work still takes right after the name (below); auto pilot's warning triangle while it shows
(above), its switch being the menu's first row (below), or the Finished chip in its place; the
unattended icon while the project is unattended; the plan's donut alone (`PlanDonut`), with no button's chrome and no step's name, its
tooltip the step button's, a tap on it showing the Plan tab (below); the members, two circles at
most, the first member's avatar and then the second's, or a "+N", level with it, whose tooltip
names the rest; the
plan's notes button while it shows; and the project's menu. As off a phone, it has no Discuss,
Documents, handbook or Draft button: the tabs stand for them, the Documents tab listing the handbook
and the journal ([`documents.md`](documents.md)). The Archived and Finished chips show their icon alone, their word
the tooltip's and a screen reader's (D128). Only the name gives way, cut to nothing: an archived or
finished head with three members and the notes' button holds its line at 390px wide, and on a phone
narrower than its other parts its menu runs past the head's edge. A draft's has its name, the Draft
chip, the unattended icon while it shows, its members and its menu.

### The time its work still takes

**The head's badge** (`HeadEta`, `project-head.tsx`; `EtaBadge`, [`ui.md`](ui.md)) stands right
after the project's name on both widths (D248), and shows the badge of one of its running work
items, which the server picks (`project_estimate`, `backend/app/services/step_estimate.py`): of
those longer than usual, the first `outrun`, else the marked one with
the most time left; with none, the one with the most time left; of two alike, the first in the
head's order. So the head reads the alert's "—" where the badge of any of its work does, else
the time left of the marked one with the most, else the most time left
([`progress-and-debrief.md`](progress-and-debrief.md#the-time-it-still-takes)). Its figures
([`progress-and-debrief.md`](progress-and-debrief.md#its-figures)) open with the work item's title, or on the alert with its
sentence, which names the work item, "<title> has run 12 min, longer than such work usually takes:
it may be stuck."; on a phone they hang from the head, 8px in from each side and at most 420px
wide. The Plan tab shows none.

The head carries it as `estimate`, as it read when the head was built: a work item's `estimate`
([`progress-and-debrief.md`](progress-and-debrief.md#the-time-it-still-takes)) with `item_id`, the one of `running_work` it is of
(`ProjectEstimateSchema`, `backend/app/schemas/projects.py`), null while none of `running_work`
shows a badge. It rides no `work_moved`: the head is read again on `project_changed`, and by the
minute's read.

Each item of `running_work` carries its own badge in words as `eta` (`EtaSchema`), for the
projects surface's `get_project` and `read_work`, which hand back what the app shows and no
more ([`data-tools.md`](data-tools.md#the-digest)): `line`, written once
(`WorkEstimate.line`, `backend/app/services/step_estimate.py`), the time left as a screen reader
names the badge, "25 min left", or "1 h left" from the hour on; on the alert "It runs longer than
such work usually takes: it may be stuck.", and on a step its run marks as in trouble, outrun or
not, "Its run marks this step as in trouble: it may be stuck.", either sentence after "25 min
left. " where the badge keeps the time; and `kind`, the running step's kind as its run published it, the first of
several. None of the badge's figures on hover or press goes with it.

**`GET /api/projects/<id>/estimates`** answers `{estimate, work_items: [{id, estimate}]}`, the time
the project's running work still takes as it reads now: the head's `estimate`, and each open work
item's whose Session runs and that shows a badge, in timeline order (`ProjectService.estimates`). It
reads no item's body, no timeline and no plan; an unknown id answers `404`. `useEstimates`
(`frontend/src/hooks/use-estimates.ts`), on the project's page, reads it each minute while the head
or any work item shows a badge, by the wall clock, looked at every 5 s, so that a page that lived
through a suspend reads within 5 s of waking, and writes it over the head's and each work item's as read, a work
item it does not list losing its badge. A move that changed a work item's badge, or the mark its
sentence turns on, reads it at once, so that the head's follows. The read writes only over what stands as it stood when the read was sent,
so a `work_moved` heard meanwhile keeps its figure. The page computes nothing of an estimate.

## Create project

Create project (`CreateProject`, `create-project.tsx`) stands at the end of a draft's definition
chat, after its last message, and scrolls with it ([`chats.md`](chats.md)), at every width (D119).
It shows only once the project can be created: while the head's `create_refusal` gives a reason
there is nothing, and it is never shown disabled. It is a box with a border, as wide as what it
holds and centred: the button, "Create project", its tooltip "Hand the project to Pilot: it sets it
up and starts the plan", and the muted line "The project is ready to be created." at the small size,
the button left of the line, and above it on a phone. Pressed, it asks first
in the one question ([`ui.md`](ui.md#the-one-question)), its act *Create project* in the primary
with Pilot's mark under the mouse, the button's tooltip its act's. The act makes the `opened`
transition (above) and stays pending until the page's queries are read again, a press meanwhile
doing nothing. The head then reads the open project's, the route draws the timeline in the
definition chat's place, and the address moves to the project's slug, its `draft-<number>` still
opening it. A refusal the head cannot give, no controller or no store,
comes back as the request's error, the query client's toast.

## A project on a phone

**The home** (`PhoneHome`, `components/projects/phone-home.tsx`) is the bare address on a phone:
under the gold bar its head ([`ui.md`](ui.md)), and under it the project list as the side
column has it, the find field and New project at its head and Finished and Archived at its foot,
*Other projects* closed until opened and no row marked as on screen; at its foot the home's tab line, Projects and Chat, whose Chat tab opens Chat's list
over the home ([`chat-screen.md`](chat-screen.md#on-a-phone)). A row opens its project's Timeline over the home, never the tab it was left on. The
home's entry lies under every other screen a phone shows (`use-phone-home.ts`): what opens from the
home says so in its entry's state (`overHome`, `OVER_HOME`), and a screen's first entry that does
not — its address reached cold, a notification's link among them, a link from another project, a
window narrowed to a phone's width — has the home's entry put under it. Back from a project's
Timeline, and the head's arrow from any tab of a project's, a draft's or a new project's, and alone
on the profile page, show the home, never the project before; a draft made from a new project keeps
its place over the home. A reload keeps where you were. Finished and Archived, from their rows at the
list's foot, are each a view of their own over the home and its head, an entry of its own
(`homeView`, `finished` or `archived`), so that Back from a project opened there shows it again:
the view's name in its head after its arrow back, which is no arrow to the home and carries no
amber dot, and its find field the first row of the list under it; its arrow back, Esc outside the
field and Back take it off, and Esc in the field clears its text alone. A home row's status icon pauses and resumes as the list's does.

On a phone, a project's screen is `PhoneProject` (`components/projects/phone-project.tsx`):
the head in one line (above), the tab showing, and under it the tabs at the bottom: Timeline, Chat,
Plan and Documents for a project (`PROJECT_TABS`, `hooks/use-phone-tab.ts`), and for a draft its
Chat, the definition chat in the timeline's place with Create project at its end, then Draft and
Documents (`DRAFT_TABS`). The tabs are the shared tab line (`TabLine`, [`ui.md`](ui.md#the-shared-pieces)),
sharing the row alike, each its icon over its name, the one showing in the primary's tint, its icon
on a pill. Chat carries the unread dot, its name then
"Chat, a reply unread" ([`chats.md`](chats.md)), and Documents its count on the icon's corner.

- **Chat, Documents and Draft** are the side panel's tabs, drawn without the panel's head
  (`PhonePanel`, [`documents.md`](documents.md)).
- **Plan** is the plan popover's content as a page (`PlanPage`): "The plan · N of M done" ("The
  plan" alone with no steps), the steps in their rows at the base size, a tap on a step with notes
  showing them in place as a press does in the popover, its row tinted while the finger is on it, or
  "No steps yet." while the plan has none. The head's donut shows it too.
  It opens at its first step in progress, or its first not started, as the popover does (above); a
  step's link or a step's note's opens it at that row instead, and the plan's own note's opens the
  head's notes, the tab left as it is.
- **The Timeline**, or a draft's Chat, stays mounted under the other tabs, hidden and inert, so that
  it keeps its scroll.

**The tab is the history entry's** (`usePhoneTab`, `hooks/use-phone-tab.ts`, the entry's state), and
nothing of it is in the browser's storage, so that Back and a reload find it. An entry whose address
names Chat over the project's path is Chat's own, and the tab leaves it alone. A project's Timeline's
entry, at the project's own address or at an item's or a block's the Timeline goes to (below), lies
on the home's. Such an address followed on the project's screen, from any tab or view (a reference
in the chat or in a view, an old message's quote chip, a claimed action's link), goes back to the
Timeline's entry and takes its place there, as a tab's change takes the views off, so that Back
from it shows the home and a second Back leaves the app; what it lands on, the Timeline at its
item, the plan's place or the draft's ask, it lands on once it has taken that place. Reached cold,
a notification's link or a
reload of an item's document's view among them, it has the home's put under it, and so has one
followed where the way back to the Timeline's entry would leave the page for an earlier one's,
which loads afresh (D340). Leaving the Timeline is an entry of its own, pushed over
the Timeline's; a change between the other tabs replaces it, so that Back from any of them shows the
Timeline, and Back from the Timeline shows the home. An address gone to keeps no tab: a project
opens on its Timeline, always, and a draft on its Chat. A tab the project does not have, a draft's Draft
past Create, shows the Timeline. What the desktop keeps per project in the browser, the side
panel's tab and width and the tab line, is neither read nor written on a phone.

**What opens from a tab is a view** pushed over it: a document, an attachment, the project document,
the handbook, the journal, a session log ([`documents.md`](documents.md), [`work.md`](work.md)) and
a conversation's transcript ([`conversations.md`](conversations.md#its-transcript)). An item's
address, a notification's link among them, and a block's whose document is no card open no view:
the Timeline goes to the item or the block, as off a phone ([`timeline.md`](timeline.md#addresses)).
A view is the whole
screen over the head and the tabs, which take no focus under it. It is an entry of its own, pushed
over the one it was opened from, whose tab it keeps under it, and a view opened from a view lies on
top of it; the entry's state lists the views, bottom to top, each by its path within the project.
The view's arrow back, Esc and the
browser's Back take the one on top off, showing what lay under it where it was read, since a view
keeps its scroll while another lies over it ([`documents.md`](documents.md)). A view's address reached cold — a
link from another app, a typed address — lies over the project's Timeline,
entries of the home and the Timeline put under it, so that Back lands there and then on the home. Discuss and *In the chat* anywhere on
the screen show the Chat tab, a draft's its Chat, every view taken off first
([`chats.md`](chats.md)), and an ask of the draft gone to shows the Draft tab at it, past Create the
project document.

## The project's menu

`project-menu.tsx`, last in the head's second row, on a phone at its line's end. On an unarchived
project, a draft included: "Join the project" or "Leave the project"; "Finish the project…" on an
open project, "Reopen the project" on a finished one; "Take the project over" while it is unattended
(D307); and "Archive the project". On an archived project, "Bring back" alone, so an archived
project is taken over once it is brought back. An adopted project has no menu.

On a phone an open project's menu starts with auto pilot (`AutopilotRow`, `autopilot.tsx`): its
mark, "Auto pilot" and its switch at the row's end ([`ui.md`](ui.md#the-shared-pieces)). A press
turns it, as the head's switch does off a phone, and the menu stays open; where turning it on asks
first (above), the menu closes under the dialog, and the focus goes back to the menu's button as
the dialog closes. A draft's, a finished and an archived project's menu has no such row.

Join and Leave act at once, each with a toast: "You joined <name>." and "You left <name>. It moves
to Other projects.", on a finished project "You left <name>." alone, since it stays in Finished.

Finish asks first, in a modal dialog, and Archive, Reopen, Take over and Bring back ask in one shaped
as Finish's (D010): the title "<Act> <name>?", Take over's "Take <name> over?", the lines of what it does, a note, and Cancel beside the
act's button. Esc cancels. While
the write is pending, Esc, Cancel and a click beside the dialog do nothing; a refusal shows as a
toast and the dialog stays open. A confirmed dialog closes once the list and the head show the new
standing, and no toast follows it.

| Act | Lines | Note | Button |
|---|---|---|---|
| Finish | the running sessions' line (below); "N open items close unanswered." (only while there are any); "Pilot starts nothing more, and auto pilot’s permissions end with the project." | "The timeline and the chat stay, and the project can be reopened." | Finish project |
| Reopen | "Pilot takes the plan up where it stood."; "Auto pilot stays off until you turn it on." | | Reopen project |
| Take over | "From now on you create, finish and archive it; Pilot no longer does." | | Take it over |
| Archive | the running sessions' line; "It leaves the project list for Archived, at the list’s foot." | "Nothing is deleted: Bring back returns it where it was." | Archive project |
| Bring back | "It returns to the project list, where it was." | | Bring back |

The running sessions' line names the head's `running_work`, only while there is any: "The running
session stops: <title>." or "<N> running sessions stop: A, B and C.". No dialog line and no toast
names the notifications (D011).

## Testing it

The testing endpoints make what the UI cannot. The record's own, `backend/app/api/testing_record.py`
and, for Pilot's work, passes, chat's acts and waits, `testing_record_pilot.py`, whose blueprint is
nested in the first's, sit on the API blueprint, behind its sign-in and the `editor`
role as every route is, and answer on every `STAGE` but `prd`, whatever `FLASK_ENV` says (D027), so
that the dev stage's deployed check makes its invented record through them. On `prd`, which an unset
`STAGE` resolves to outside testing and development, each answers `400` "The record's testing
endpoints are not available on prd". Every other testing endpoint, the test sign-in among them,
answers only in testing mode ([`sign-in.md`](sign-in.md)).

- `POST /api/testing/people` `{handle, name?}` puts a person on the record as the handle step does,
  under a subject no one signs in with, and answers `201` `{handle, name, avatar_slot}`; it refuses
  what the handle step refuses.
- `POST /api/testing/service-users` `{handle, name, subject}` makes a service user's row as
  `create-service-user` does ([`deployment.md`](deployment.md)), on a stage where no one runs the
  command, and answers `201` with the same body; it refuses what the command refuses.
- `POST /api/testing/environments` `{id, name, store?}` puts an environment on the record (`409` for a
  taken id); with `"store": true` it is the store the record names, Pilot's own of use `store`
  created from PilotProjects' repository and exempt, as the store's update records the store it
  creates (`409` where the record names a store already).
- `POST /api/testing/projects` makes a project in the standing given and answers `201` `{id,
  folder}`, `folder` its folder in the store's tree, `draft-<number>` for a draft, else its slug:
  `name`, `state` (`draft`, `open` or `finished`, `open` by default), `archived`, `autopilot`,
  `paused`, `unattended` (in any state, its `unattended_on` the first transition), `members` (handles, at least one, the first the creator, joining in that order),
  `ticket`, `repo`, `tasks`, `notes`, `environment_id`, `open_items` and `opening`. The transitions
  to that standing are made at one instant by the first member, and the plan is saved through the
  engine: a project made so is paused only where `paused` says so, never by Create's pause, and a
  finished one has no archive question. A project past the draft is born with its opening first: the
  first member's words, `opening` (by default "An invented project, started for a test."), verbatim,
  titled by its name or "New project", and with its handbook and its journal, empty; its project
  document is `#
  <name>`. With an `environment_id`, an idle work session of the project there adds `open_items`
  open notices. A finished project with auto pilot on, a paused project that is not open, a member
  named twice, open items without an environment and a plan with a fault are each a `400`; a handle
  that is no person's, `agent` included, and an unknown environment a `404`.
- `POST /api/testing/projects/archive`, no body, archives every project the list shows in one
  statement and answers `200` `{projects}`, their ids; `POST /api/testing/projects/bring-back`
  `{projects}` lists those projects again and answers `204`, an id that names no project a `404`
  with none brought back. Both set and clear the flag alone: no transition is written and none of
  Archive's or Bring back's effects run, so a project brought back is exactly as it was.
- `POST /api/testing/projects/<id>/work` `{repo | environment, title, brief, cwd, step?, claims?,
  researches?}` places a work item by the repository `repo`, `owner/Name`, or in the environment
  `environment` by name, exactly one of them, else a `400`, its session to run in `cwd`, and starts
  its session through the gate, as every work item's starts ([`sessions.md`](sessions.md)): once the
  request commits, the start of one placed by repository takes or creates an environment of Pilot's
  own from it on the stage's own controller, and the start of one placed by name starts the
  environment named where it is stopped, which must be one the stage's controller reports, else a
  `404`. It answers `201` `{id}`, the item's, its Work's and its Session's. `step`
  is the id of a plan task it serves. `claims` names it for claimed actions by their blocks' ids,
  and `researches` for the blocks it checks a fact for, as a pass's `add_item` does
  ([`mcp.md`](mcp.md)). An unknown project, a step not in the plan, a claim's or a research's item
  not of the project or a block its document lacks is a `404`; a claim or a research the record
  refuses, no controller configured, the store's environment, or a finished or an archived project,
  a `409`. A work item is created by its own Session, so once one has started, the routes below that act by the project's
  session started last act by it.
- `POST /api/testing/projects/<id>/items` `{kind, title, text, by_pilot?}` adds a prose item as
  Pilot adds one, born through the engine's `bear_item` by the project's session started last, and
  answers `201` `{id}`. `kind` is a prose kind but the opening; the text, front matter and blocks
  included, says the rest ([`block-dsl.md`](block-dsl.md)). With `by_pilot` true, a job of Pilot's
  own adds it instead, a new idle one of the project's, made for it, so that a person's close of the
  item, but a notice's Read, places the job after it ([`work.md`](work.md)); an item added by the
  project's session, a worker's in the test data, places none. A project with no session, unless
  `by_pilot`, or a text with a fault, is a `409`.
- `POST /api/testing/items/<id>/saves` `{text}` ingests an agent's save of the item's file by that
  session, in a Turn of it in flight, opened when it has none, on the tree's current hash, as the
  store's sync does, and answers `200` `{held, faults: [{line, message}]}`. A held save leaves the
  item a concept until a clean one.
- `POST /api/testing/projects/<id>/plan/saves` takes a save of the project's `plan.json` as the
  store's sync does, a step left out removed and a note left out struck, and answers `204`, or
  `400` for a save with a fault, which changes nothing ([`projection.md`](projection.md#planjson));
  it tells no page of the change, so a spec that needs the page to hear it places an item after it
  (`projects.savePlan`).
- `POST /api/testing/projects/<id>/draft/saves`, `…/handbook/saves` and `…/journal/saves` `{text}`
  ingest a save of the project document, the handbook or the journal by the project's session, as
  an item's does, with the same answer. An unknown or archived project, and a draft's handbook or
  journal, are a `404`; a project with no session a `409`.
- `POST /api/testing/projects/<id>/turn-ends`, no body, ends the turn of the project's session
  started last as the relay does ([`engine.md`](engine.md)), its Turns in flight with it, and
  answers `204`: Pilot's writing flag cleared on every document the session was saving, each
  raising `project_changed`, and a `turn` Version cut of each whose text moved. An unknown project
  is a `404`, one with no session a `409`.
- `POST /api/testing/items/<id>/done`, no body, marks a document Done as Pilot does one it settled
  or deferred whole, by the project's session, and answers `204`: cause `settled`, a `done` Version
  cut, a registered document of one block taken as Pilot's `mark` takes it ([`mcp.md`](mcp.md)). An
  unknown item is a `404`; a project with no session, an item Pilot's Done does not take or one
  done, and a block unanswered a `409`.
- `POST /api/testing/items/<id>/attachments` `{files: [{title, filename, content_type, content}]}`,
  `content` base64, hangs the files on the item as the project's session attaches them in one call,
  and answers `201` `{batch, ids}`, the ids in the files' order: one batch, the project's next,
  after the item's own attachments, each copied from `<session's folder>/<filename>` and kept
  through the store ([`documents.md`](documents.md)). No file, a filename that is not one path
  segment (empty, `.`, `..`, or holding a slash or NUL) or is named twice, content that is not
  base64, and a file over 16 MiB are a `400`; an unknown item a `404`; a project with no session a
  `409`.
- `POST /api/testing/projects/<id>/attachments` `{files}`, as above, copies the files into a draft
  as its definition chat's `attach_file` with no `to` copies them: one batch, the project's next,
  hung on nothing until Create hangs it on the opening. It answers `201` `{batch, ids}` and refuses
  the files the item's route refuses; an unknown project is a `404`, and a project that is no draft
  or has no session a `409`.
- `POST /api/testing/items/<id>/registrations` `{path, tool_use_id?}` registers the document the
  work item `<id>`'s session wrote at `path` in its environment, as its worker's
  `register_document` does ([`mcp.md`](mcp.md)): the file read through the stage's controller and
  parsed now, and read again once the turn that ends its run commits
  ([`round-trip.md`](round-trip.md)). It answers `201` `{id}` for the document minted, `200` for
  the one its run registered from the path already; an unknown work item is a `404`, a session with
  no environment yet or a file that cannot be registered a `409` with the reason, and the
  controller's own failure a `502`. A minted one is the effect of the call `tool_use_id` names,
  while the session has a turn in flight.
- `POST /api/testing/items/<id>/worker-attachments` `{path, to?, tool_use_id?}` attaches the file or
  the folder the work item `<id>`'s session wrote at `path`, as its worker's `attach_file` does: one
  batch, hung on the item `to` names, else on the work item, the effect of the call `tool_use_id`
  names while its turn is in flight. It answers `201` `{ids}`; an unknown work item or a `to` of no
  item of its project is a `404`, a session with no environment yet or a file that cannot be copied
  a `409`, and the controller's own failure a `502`.
- `POST /api/testing/items/<id>/progress` `{steps: [{code, label, state?, why?, kind?, marked?,
  conversations?, duration?}]}` replaces the work item `<id>`'s list of steps as its worker's
  `set_progress` does ([`mcp.md`](mcp.md)), a step's kind, mark, conversations and duration taken
  as that tool takes them, its timing left with them, its status moved on every browser through
  `work_moved` where the list changed. It answers `200` `{steps}`, the list as it stands; a session
  with no turn running is a `403`, an unknown work item a `404`, a session with no environment yet,
  a repeated code or a duration on a step the call leaves not done a `409`, and a body outside the
  limits a `400`.
- `POST /api/testing/items/<id>/debrief` `{debrief, entries, subject?, completes?, figures?}` gives
  the work item `<id>`'s debrief as its worker's `register_debrief` does ([`mcp.md`](mcp.md)),
  while its session's turn is in flight; its done line carries the Debrief once the turn ends, and
  the end of the pass after that turn places the debrief's notice where the debrief completes
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)). It answers
  `201` `{entries}`, the number stored; a session with no turn running is a `403`, an unknown work
  item a `404`, a session with no environment yet or a debrief given already a `409`, and a body
  outside the limits a `400`.
- `POST /api/testing/items/<id>/notable` `{text}` writes Pilot's lines on the work item `<id>`'s
  debrief as the pass's `write_notable` does ([`mcp.md`](mcp.md)), with no pass and no turn
  running, before its notice is placed or after, replacing lines that stand there; the notice
  that carries the work item shows them. It answers `200` `{outcome}`, `written` or `replaced`;
  lines blank or over 16,000 characters are a `400`, an unknown work item a `404`, and one that
  gave no debrief a `409`.
- `POST /api/testing/items/<id>/writer-questions` `{questions: [{block, question}]}` asks the writer
  of the registered document `<id>` about its blocks, by their local ids, as the pre-ruling pass's
  `ask_writer` does, in one turn of a job's session of its project placed for it and ended once
  they are asked, nothing started. It answers `201` `{blocks}`, the blocks its writer is asked
  about; an unknown item or block is a `404`, and an item that is no registered document or is
  done, or a block answered or asked about already, a `409`.
- `POST /api/testing/items/<id>/notes` `{block?, text?, suggested_answer?, suggested_note?,
  offer?}` puts Pilot's note on a block of the open prose item `<id>`, by its local id, or without
  `block` on the item as a whole, as `note` does ([`mcp.md`](mcp.md)), in one turn of a job's
  session of its project placed for it and ended once it is written, nothing started; a body with
  none of the four takes the standing note off. `POST /api/testing/items/<id>/alerts` `{text,
  awaits}` puts Pilot's alert on it the same way, as `alert` does, and a body with neither takes it
  off. Each answers `200` `{outcome}`; an unknown item or block is a `404`, and what the tool
  refuses a `409` with its reason.
- `POST /api/testing/items/<id>/clarification` `{reply?}` places the clarification run of the pass
  that asked about the registered document `<id>` (`writer-questions` first), on the conversation of
  the run that registered it, as a pass's end places it ([`round-trip.md`](round-trip.md)), and
  answers `201` `{id}`, the run's. The pass that asked stands done, an ended job ([`work.md`](work.md)); with a `reply`,
  so does the run, its turn ended with the reply, nothing started; with none, the run starts through
  the gate and its turn's end records the reply. An unknown item is a `404`; an item whose writer was asked
  nothing, a pass with its clarification run already, and, with no reply, a finished or an archived
  project, a `409`.
- `POST /api/testing/projects/<id>/chat/answers` `{block, value, for, note?, to?, tool_use_id?}`
  records the person `for` names' answer to the block `<item id>/<local id>`, or a draft's
  `project.md/<local id>` in its definition chat, through the project's
  open chat, as its brain's `answer` does ([`mcp.md`](mcp.md)): the effect of the call
  `tool_use_id` names in the chat's turn in flight, the place *In the chat* goes to
  ([`chats.md`](chats.md)). It answers `201` `{effect}`, the effect's line; an unknown project,
  block or handle is a `404`, and a project with no chat open, a chat with no turn in flight or an
  answer the record refuses a `409`.
- `POST /api/testing/projects/<id>/chat/finish` `{archive?, tool_use_id?}` finishes the project
  through its open chat as its brain's `finish` does, with `archive` a Finish and archive, the
  archive under the author of the chat's turn in flight. It answers `201` `{effect}`; an unknown
  project is a `404`, and a project with no chat open, a chat with no turn in flight or a finish the
  record refuses a `409`.
- `POST /api/testing/store-update` `{lift?}` makes the store's update, `201`, or with `{"lift":
  true}` asks the unlifted one's lift, `200`, as `update-store` does; each answers the update's row,
  and a second make or a lift with none under way is a `409`
  ([`store-update.md`](store-update.md)).
- `POST /api/testing/standalone-chats/<id>/close`, no body, closes a chat on no project's open run
  now as the close timer closes one, and answers `204`; a chat stopped already or with a turn in
  flight is a `409`, an unknown one a `404` ([`standalone-chats.md`](standalone-chats.md#testing-it)).
- `POST /api/testing/projects/<id>/waits`, `/api/testing/tracker-events/<tracker>`,
  `/api/testing/waits/due`, `/api/testing/waits/<id>/run` and `/api/testing/waits/<id>/close` add a
  wait by the project's session, deliver a card's change of state past the endpoint's token, run the
  waits' timer's tick, place a wait's run past its quiet window and close a wait as Pilot's `mark`
  does ([`waits.md`](waits.md)).
- `POST /api/testing/scenarios` `{scenario, projects}` loads an invented scenario, `supper` or
  `tally`, its conversations
  published through the collector's publication service, and answers `201` `{transcripts}`
  ([`collection.md`](collection.md#testing-it)).
- `POST /api/testing/walks` ends a walk as a collector tells its end, through the same service,
  and answers `201` `{ended_at, announced}`, `announced` whether its `collection_changed` is sent
  ([`collection.md`](collection.md#testing-it)).
- `GET /api/testing/projects/<id>/sightings?handle=<handle>` answers `{item_ids}`, the items the
  person's open membership of the project was alerted of, which the reconcile's push writes off the
  request that made each wait ([`notifications.md`](notifications.md)); no person with the handle,
  or no open membership of theirs, is a `404`.

A project past the draft, born with its opening, an item placed, a work item placed, an item's save
posted, Pilot's Done, a wait's firing and attachments hung each raise `project_changed` through the
engine, so an
open screen follows them ([`timeline.md`](timeline.md)), and so do a save of the handbook, the
journal or the project document that changes its text or takes it for the session, and a turn's end, for each
document it lets go. The Playwright suite's `projects` fixture (`frontend/tests/support/projects.ts`)
wraps them (`make`, `makeWithSession`, `makeDraft`, which answers `{id, folder}`, `place`, `save`,
`saveProjectDocument`, `endTurn`, `doneByPilot`, `attach`, `attachToDraft`, `draft`, `register`,
`askWriter`, `clarify`, `note`, `alert`, `writeNotable`, `list`, `head`, `transition`,
`archiveListed`, `bringBack`, the item writes of [`timeline.md`](timeline.md), and the work item's of
[`work.md`](work.md)), and the page objects `projectList` and `projectHead` drive the screens, a
spec building a project's URLs with `projectAddress(id)`, the folder the testing route answered (a
draft created since is at its slug, `(await projects.head(id)).address`): `projectList.newProject`
is New project and `created()` waits for the draft its first message makes, the chats fixture's
`openingNew()` putting that draft's folder in the store, `projectList.find` is the head's field,
`row(view)` a foot row and `view(view)` its view, with its `back`, `divider` the list's divider,
dragged with `drag(by, drop)`, `projectList.statusIcon(name)` reads a tab's icon, its status and its
glyphs, `projectList.pauseAsk` its question, and `projectList.written(id, kind)` waits for its pause
or resume to be written; `projectHead.autopilot` is the head's switch and `autopilotRow` the phone's
menu's, `autopilotWarning` the triangle, `unattended` the unattended icon, `autopilotDialog` the
switch's dialog (`root`, `lines`, `yes`), `controls()` gives the head's controls' test ids in order,
`memberAvatars` and `membersMore` the members and their count, and on a phone `donut` the donut
alone; the definition chat's page object reads Create project (`definitionChat.createReady`,
`createButton` and `createAsk`, its question), and its `create()` presses it and its question's act
and waits for its success ([`chats.md`](chats.md)); `phoneTabs` (`phone-tabs-page.ts`) reads a
phone's tabs (`tab(key)`, a draft's Chat keyed `timeline`), the Chat tab's dot, the Documents tab's
count, the page over them and the Plan tab's page.

The browser suites are `frontend/tests/projects/`. They hold what the screens show of the record and
write to it, what comes live, an address and the way back: the list as the server fills it, its
chevron kept and the bare address in `project-list.spec.ts`, Finished's and Archived's views in
`list-views.spec.ts`, the status and the pause in `project-status.spec.ts`, the badge's count, and its
ring as an item is folded, in `badge.spec.ts`; in `project-head/`, the head read again and the auto
pilot switch with its refusals (`project-head.spec.ts`), the head on its page beside the side panel and
a phone's (`tight-head.spec.ts`), and the plan's steps left open (`plan-steps.spec.ts`); what the
switch's Yes answers in `autopilot.spec.ts`, its row in a phone's menu in `phone-autopilot.spec.ts`,
and what each act of the menu writes, Take the project over's among them, in `project-menu.spec.ts`;
New project in `new-project.spec.ts`, Create project, the setup's Retry and the pause at Create in
`create-project.spec.ts`; the addresses in `project-address.spec.ts`, where a link lands in
`landing.spec.ts` ([`permalinks.md`](permalinks.md#testing-it)), a switch that keeps the screen in
`tests/shell/screen-switch.spec.ts`; and a phone's tabs in `phone-tabs.spec.ts`, its views and Back in
`phone-views.spec.ts`, and its home in `phone-home.spec.ts`, where the bare address is the home
(`shell.home`, `shell.homeList`, the arrow `shell.homeButton`), `projectList.tab()` reading the home's
list where no side column shows, and a project's address reached by `page.goto` has the home under it,
so that Back from its Timeline is `/`.

What the screens draw of what they read, and what a press on them calls, is the unit tests', beside
the components in `frontend/src/components/projects/`:

- **The list**: its groups, its head and its find field (`project-list.browser.test.tsx`), its views'
  fields (`list-views.browser.test.tsx`), where its parts stand beside Chat's list's
  (`list-grid.browser.test.tsx`), a tile and its marks (`project-tile.browser.test.tsx`), the badge and
  its ring (`tab-badge.browser.test.tsx`), the status icon and its question
  (`status-icon.browser.test.tsx`, under a finger `status-icon.touch.test.tsx`), an adopted project's
  row and head (`adopted-project.browser.test.tsx`), and which project the bare address opens
  (`src/hooks/project-to-open.test.ts`).
- **The head**: its parts, the unattended icon among them (`project-head.browser.test.tsx`), how a
  tight one gives way (`tight-head.browser.test.tsx`), the switch, its question, its row in a phone's
  menu and its triangle by the files whose names begin with `autopilot`, the menu and its dialogs by
  those that begin with `project-menu`, and the plan's popover, its steps and the notes by those that
  begin with `plan`; the button of steps and its popover in
  `src/components/shared/steps-button.browser.test.tsx`, and how a plan reads in the head and on a tab in
  `src/lib/utils/status-labels.test.ts`.
- **Create project** with its question (`create-project.browser.test.tsx`); the setup, its Retry's
  question and the ready box are in `src/components/timeline/`, in `work-setup.browser.test.tsx`,
  `work-retry.browser.test.tsx` and `project-ready.browser.test.tsx`.
- **On a phone**: the head's one line (`phone-head-line.touch.test.tsx`,
  `tight-phone-head.browser.test.tsx`), the home (`phone-home.touch.test.tsx`), the tabs with their dot
  and their count (`phone-project.browser.test.tsx`, `phone-tabs-marks.browser.test.tsx`), and the tab
  shown for the one an entry keeps (`src/hooks/tab-kept.browser.test.ts`).

Each Playwright worker's database is a clone of the dev seed ([`record.md`](record.md)), so every
spec's list holds the seed's projects beside its own, and, since no worker's database is reset,
those of every spec the worker ran before it. A spec that needs the list empty, as "No projects yet"
in `project-list.spec.ts`, archives them with `archiveListed()` and brings them back with
`bringBack(ids)` after, one call each way whatever ran before it, so that its time does not grow
with the tests before it (D280).
