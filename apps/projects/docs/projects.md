# Projects

A project as a signed-in person reads and changes it: the project list, a project's head, its
transitions and its members. The API is `backend/app/api/projects.py` on `ProjectService`
(`backend/app/services/project_service.py`), the tables are [`record.md`](record.md)'s, and the
screens are [`projects-screen.md`](projects-screen.md)'s.

A project starts as a draft, from New project in the list's head. It takes shape in its definition
chat ([`chats.md`](chats.md)) and in its draft, `project.md`, in the side panel's Draft tab
([`documents.md`](documents.md)). Create project opens it, places its setup, Pilot's first
background job ([`work.md`](work.md)), and pauses it, so that its work waits for a person's resume
once its plan is ready; a project a call starts unattended Pilot creates, finishes and archives
itself ([below](#an-unattended-project)). The dev seed and the record's testing endpoints (below) make
projects too.

## Reading them

The project list, one project's head and the start of a project answer at two addresses each, by one
handler: under `/api/projects/ui`, as they are named here, for the screen, and under `/api/projects`
for another program, `/api/projects/projects` and `/api/projects/projects/<id>`
([`change-rules.md`](change-rules.md#the-apis-addresses)). What a service reads of the projects through [the
external API](external-api.md#the-projects) stands on the same functions, `ProjectService.listed` and `one`,
which say what every viewer sees alike.

- **`GET /api/projects/ui/projects`** answers `{projects: [tab]}`, the unarchived projects in the order they
  were created (`Project.number`); with `?archived=true`, the archived ones, in the same shape. A
  tab is `{id, address, name, ticket, state, finished_at, status, member, progress, badge}`.
  `address` is the project's address, the name its pages' URLs take ([`projects-screen.md`](projects-screen.md#the-project-list)):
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
- **`GET /api/projects/ui/projects/lookup?address=<address>`** answers `{id, address}`, the project an address
  names and the address its pages take now (`ProjectService.at_address`). An address that reads as
  an id is one; else a `draft-<number>` names the project by its `number`, which is never handed
  out again, so that it goes on naming a project Create project has given its slug, and is
  answered with that slug; else it is a slug. It reads an archived project too. No project at the
  address is a `404`, "Project <address> was not found", and no address a `400`.
- **`GET /api/projects/projects/head?address=<address>`** answers the head of the project an address names,
  as `lookup` resolves it, and **`GET /api/projects/projects/items?address=<address>&open=&kind=`** answers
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
- **`GET /api/projects/ui/projects/<id>`** answers the project's head: `{id, address, name, ticket, repo, state,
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
  session's can ([`projects-screen.md`](projects-screen.md#the-time-its-work-still-takes)). `stopped_work` is a list of the same shape, in timeline order: the open
  work items whose session stopped or failed and that wait on a person, a job of Pilot's own only
  until it is retried, and neither while its nudge is owed ([`usage.md`](usage.md)), each `state`
  `stopped` or `failed` and its `eta` null; it is the same for every caller, and a work item leaves
  it once resumed, retried or closed. A stopped or failed work item stands in that list of its
  own and never in `running_work`, so that the running sessions' line of Finish and Archive ([`projects-screen.md`](projects-screen.md#the-projects-menu))
  and `get_project` name the running set alone, and `open_items` counts it among the items Finish
  closes (D352). A move of an entry's `state` raises `project_changed`, on which the head is read
  again; a change of its steps raises `work_moved` alone, whose `work.progress` is the list they
  count ([`work.md`](work.md#live)), so the head's counts stand as at its read. `estimate` is the badge of the time its running work still takes, one of `running_work`'s,
  null while none shows one ([`projects-screen.md`](projects-screen.md#the-time-its-work-still-takes)). `url` is the project's page in the app, `<BASEURL>/projects/<address>`. `open_items` counts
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
  person's the unattended flag, so a finished project's own two read off. It is derived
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

**`POST /api/projects/ui/projects`** `{words}` starts a new project with the caller's first message to it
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
`start_project` calls it ([`mcp.md`](mcp.md#the-projects-surface)), `POST /api/projects/projects`
`{words, title?, for?, autopilot?, unattended?}`, or [the external
API's](external-api.md#the-start-of-a-project) `POST /api/projects/start`, which [the fleet's MCP
server](../../mcp/docs/server.md) calls, makes a call's draft
(`ProjectCallService.start`, `ProjectService.create_by_call`): the service user its creator and no
member of it; its members, from its creation, the person `for` names and every person whose switch *Join projects started on my
behalf* is on, in handle order, and nobody where there is neither; `title`, one line, in the draft's
front matter, so that it names the project at once until Pilot writes its own; `autopilot` true
writes `autopilot_on`, and `unattended` true `unattended_on`, in that order, by the service user at
the draft's creation, so that the draft is born with auto pilot on, or unattended
([below](#an-unattended-project)). The words are the call's brief, sent as the service user's
message, the first Turn of the draft's definition chat under the brief by a call
([`chats.md`](chats.md)). The request's `X-Pilot-Environment`, the id of the environment the call
came from, is named for the brief by Pilot's own copy of it, else by the controller's report,
else by the id itself, and no row is written for it ([`controller.md`](controller.md)). A `for` that
is no person's handle, the service user's own among them, is a `404`, "Person <handle> was not
found", and nothing is started. A call with `unattended` whose draft would have no member, no `for`
and nobody's switch on, is a `409`, "Cannot start an unattended project because it has nobody to
reach: name a person for it, or start it attended", and nothing is written. The create's other
refusals refuse the call. At Create project the opening is the service user's, its words the brief.

**The switch** *Join projects started on my behalf*, on [the shell's profile
page](../../core/docs/shell.md#the-profile-page), which calls this app for it, is the person's `join_calls`, on by default
([`record.md`](record.md)). It is this app's own, and Core, which has the rest of the person, knows
nothing of it. **`GET /api/projects/ui/people/self/join-calls`** answers `{join_calls}`, and
**`PUT`** at the same address with that body turns it and answers the same; each refuses a caller
without a handle and the service user, `409`. On, the person is a member of every draft a call
starts from then on; off, only of one whose `for` names them. A draft a call started before the turn
keeps its members. Its note reads "A member, from its start, of every project a session outside
Pilot starts here. Off, only of one started for you by name."

**`POST /api/projects/ui/projects/<id>/transitions`** `{kind, answer_confirmations?}` makes a transition as the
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

It is refused with its reason while a Turn of the definition chat is in flight ("Pilot is writing"). It is refused
while nothing is drafted ("nothing is drafted": `project.md` has no title and no body, or the definition chat has
had no message). It is refused while the draft names no slug ("the draft names no slug"), or names one that is not
lower-case letters, digits and hyphens, starts `draft-`, is another project's, or is `chat` or `dashboard`, "the
address of one of Pilot's own screens" ("the draft's slug `<slug>` …", [`block-dsl.md`](block-dsl.md)), or one that
reads as a project's id ("the draft's slug `<slug>` reads as a project's id"), so that every address a project is
given names it alone. And it is refused with no controller configured or no store, which the setup needs. An ask the
draft leaves open never refuses it: the ask stays open, and unanswerable, in the project document. The head's
`create_refusal` gives each reason but the last. Two Creates racing to one slug end at the record's unique index, a
`409`. Past Create the store's ingest reads `project.md` under the handbook's rules ([`engine.md`](engine.md)).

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

**`POST /api/projects/ui/projects/<id>/membership`** joins the project as the caller (`201`), and **`DELETE`**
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
an icon, and the menu's Take the project over switches it off ([`projects-screen.md`](projects-screen.md#the-head), D307). Pilot's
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

## Testing it

The testing endpoints make what the UI cannot. The record's own, `backend/app/api/testing_record.py`
and, for Pilot's work, passes, chat's acts and waits, `testing_record_pilot.py`, whose blueprint is
nested in the first's, sit on the API blueprint, behind its sign-in and the `editor` role as every
route is, and answer on every `STAGE` but `prd`, whatever `FLASK_ENV` says (D027), so that the dev
stage's deployed check makes its invented record through them. On `prd`, which an unset `STAGE`
resolves to outside testing and development, each answers `400` "The record's testing endpoints are
not available on prd". Every other testing endpoint answers only in testing mode, and so does the
test sign-in, which is Core's ([`sign-in.md`](sign-in.md#testing-it)).

- `GET /api/projects/testing/people` answers `{up_to_event, handles}`: the handle of each User this app
  has, Pilot's among them, in order, and the last event of Core's that it handled, null until it has
  taken Core's Users as a whole ([`core.md`](core.md)). Who is made at [Core's testing
  routes](../../core/docs/people.md#the-dev-seed-and-the-testing-routes) and never calls here comes by
  Core's event alone, so whoever makes them waits on this before naming them.
- `POST /api/projects/testing/environments` `{id, name, store?}` puts an environment on the record, at
  Agents and in the app's copy (`409` for a taken id); with `"store": true` it is the store the record
  names, Pilot's own, created from PilotProjects' repository and exempt, with a store's update of act
  `create` that made it, lifted (`409` where the record names a store already).
- `POST /api/projects/testing/projects` makes a project in the standing given and answers `201` `{id,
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
- `POST /api/projects/testing/projects/archive`, no body, archives every project the list shows in one
  statement and answers `200` `{projects}`, their ids; `POST /api/projects/testing/projects/bring-back`
  `{projects}` lists those projects again and answers `204`, an id that names no project a `404`
  with none brought back. Both set and clear the flag alone: no transition is written and none of
  Archive's or Bring back's effects run, so a project brought back is exactly as it was.
- `POST /api/projects/testing/projects/<id>/work` `{repo | environment, title, brief, cwd, step?, claims?,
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
- `POST /api/projects/testing/projects/<id>/items` `{kind, title, text, by_pilot?}` adds a prose item as
  Pilot adds one, born through the engine's `bear_item` by the project's session started last, and
  answers `201` `{id}`. `kind` is a prose kind but the opening; the text, front matter and blocks
  included, says the rest ([`block-dsl.md`](block-dsl.md)). With `by_pilot` true, a job of Pilot's
  own adds it instead, a new idle one of the project's, made for it, so that a person's close of the
  item, but a notice's Read, places the job after it ([`work.md`](work.md)); an item added by the
  project's session, a worker's in the test data, places none. A project with no session, unless
  `by_pilot`, or a text with a fault, is a `409`.
- `POST /api/projects/testing/items/<id>/saves` `{text}` ingests an agent's save of the item's file by that
  session, in a Turn of it in flight, opened when it has none, on the tree's current hash, as the
  store's sync does, and answers `200` `{held, faults: [{line, message}]}`. A held save leaves the
  item a concept until a clean one.
- `POST /api/projects/testing/projects/<id>/plan/saves` takes a save of the project's `plan.json` as the
  store's sync does, a step left out removed and a note left out struck, and answers `204`, or
  `400` for a save with a fault, which changes nothing ([`projection.md`](projection.md#planjson));
  it tells no page of the change, so a spec that needs the page to hear it places an item after it
  (`projects.savePlan`).
- `POST /api/projects/testing/projects/<id>/draft/saves`, `…/handbook/saves` and `…/journal/saves` `{text}`
  ingest a save of the project document, the handbook or the journal by the project's session, as
  an item's does, with the same answer. An unknown or archived project, and a draft's handbook or
  journal, are a `404`; a project with no session a `409`.
- `POST /api/projects/testing/projects/<id>/turn-ends`, no body, ends the turn of the project's session
  started last as the relay does ([`engine.md`](engine.md)), its Turns in flight with it, and
  answers `204`: Pilot's writing flag cleared on every document the session was saving, each
  raising `project_changed`, and a `turn` Version cut of each whose text moved. An unknown project
  is a `404`, one with no session a `409`.
- `POST /api/projects/testing/items/<id>/done`, no body, marks a document Done as Pilot does one it settled
  or deferred whole, by the project's session, and answers `204`: cause `settled`, a `done` Version
  cut, a registered document of one block taken as Pilot's `mark` takes it ([`mcp.md`](mcp.md)). An
  unknown item is a `404`; a project with no session, an item Pilot's Done does not take or one
  done, and a block unanswered a `409`.
- `POST /api/projects/testing/items/<id>/attachments` `{files: [{title, filename, content_type, content}]}`,
  `content` base64, hangs the files on the item as the project's session attaches them in one call,
  and answers `201` `{batch, ids}`, the ids in the files' order: one batch, the project's next,
  after the item's own attachments, each copied from `<session's folder>/<filename>` and kept
  through the store ([`documents.md`](documents.md)). No file, a filename that is not one path
  segment (empty, `.`, `..`, or holding a slash or NUL) or is named twice, content that is not
  base64, and a file over 16 MiB are a `400`; an unknown item a `404`; a project with no session a
  `409`.
- `POST /api/projects/testing/projects/<id>/attachments` `{files}`, as above, copies the files into a draft
  as its definition chat's `attach_file` with no `to` copies them: one batch, the project's next,
  hung on nothing until Create hangs it on the opening. It answers `201` `{batch, ids}` and refuses
  the files the item's route refuses; an unknown project is a `404`, and a project that is no draft
  or has no session a `409`.
- `POST /api/projects/testing/items/<id>/registrations` `{path, tool_use_id?}` registers the document the
  work item `<id>`'s session wrote at `path` in its environment, as its worker's
  `register_document` does ([`mcp.md`](mcp.md)): the file read through the stage's controller and
  parsed now, and read again once the turn that ends its run commits
  ([`round-trip.md`](round-trip.md)). It answers `201` `{id}` for the document minted, `200` for
  the one its run registered from the path already; an unknown work item is a `404`, a session with
  no environment yet or a file that cannot be registered a `409` with the reason, and the
  controller's own failure a `502`. A minted one is the effect of the call `tool_use_id` names,
  while the session has a turn in flight.
- `POST /api/projects/testing/items/<id>/worker-attachments` `{path, to?, tool_use_id?}` attaches the file or
  the folder the work item `<id>`'s session wrote at `path`, as its worker's `attach_file` does: one
  batch, hung on the item `to` names, else on the work item, the effect of the call `tool_use_id`
  names while its turn is in flight. It answers `201` `{ids}`; an unknown work item or a `to` of no
  item of its project is a `404`, a session with no environment yet or a file that cannot be copied
  a `409`, and the controller's own failure a `502`.
- `POST /api/projects/testing/items/<id>/progress` `{steps: [{code, label, state?, why?, kind?, marked?,
  conversations?, duration?}]}` replaces the work item `<id>`'s list of steps as its worker's
  `set_progress` does ([`mcp.md`](mcp.md)), a step's kind, mark, conversations and duration taken
  as that tool takes them, its timing left with them, its status moved on every browser through
  `work_moved` where the list changed. It answers `200` `{steps}`, the list as it stands; a session
  with no turn running is a `403`, an unknown work item a `404`, a session with no environment yet,
  a repeated code or a duration on a step the call leaves not done a `409`, and a body outside the
  limits a `400`.
- `POST /api/projects/testing/items/<id>/debrief` `{debrief, entries, subject?, completes?, figures?}` gives
  the work item `<id>`'s debrief as its worker's `register_debrief` does ([`mcp.md`](mcp.md)),
  while its session's turn is in flight; its done line carries the Debrief once the turn ends, and
  the end of the pass after that turn places the debrief's notice where the debrief completes
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)). It answers
  `201` `{entries}`, the number stored; a session with no turn running is a `403`, an unknown work
  item a `404`, a session with no environment yet or a debrief given already a `409`, and a body
  outside the limits a `400`.
- `POST /api/projects/testing/items/<id>/notable` `{text}` writes Pilot's lines on the work item `<id>`'s
  debrief as the pass's `write_notable` does ([`mcp.md`](mcp.md)), with no pass and no turn
  running, before its notice is placed or after, replacing lines that stand there; the notice
  that carries the work item shows them. It answers `200` `{outcome}`, `written` or `replaced`;
  lines blank or over 16,000 characters are a `400`, an unknown work item a `404`, and one that
  gave no debrief a `409`.
- `POST /api/projects/testing/items/<id>/writer-questions` `{questions: [{block, question}]}` asks the writer
  of the registered document `<id>` about its blocks, by their local ids, as the pre-ruling pass's
  `ask_writer` does, in one turn of a job's session of its project placed for it and ended once
  they are asked, nothing started. It answers `201` `{blocks}`, the blocks its writer is asked
  about; an unknown item or block is a `404`, and an item that is no registered document or is
  done, or a block answered or asked about already, a `409`.
- `POST /api/projects/testing/items/<id>/notes` `{block?, text?, suggested_answer?, suggested_note?,
  offer?}` puts Pilot's note on a block of the open prose item `<id>`, by its local id, or without
  `block` on the item as a whole, as `note` does ([`mcp.md`](mcp.md)), in one turn of a job's
  session of its project placed for it and ended once it is written, nothing started; a body with
  none of the four takes the standing note off. `POST /api/projects/testing/items/<id>/alerts` `{text,
  awaits}` puts Pilot's alert on it the same way, as `alert` does, and a body with neither takes it
  off. Each answers `200` `{outcome}`; an unknown item or block is a `404`, and what the tool
  refuses a `409` with its reason.
- `POST /api/projects/testing/items/<id>/clarification` `{reply?}` places the clarification run of the pass
  that asked about the registered document `<id>` (`writer-questions` first), on the conversation of
  the run that registered it, as a pass's end places it ([`round-trip.md`](round-trip.md)), and
  answers `201` `{id}`, the run's. The pass that asked stands done, an ended job ([`work.md`](work.md)); with a `reply`,
  so does the run, its turn ended with the reply, nothing started; with none, the run starts through
  the gate and its turn's end records the reply. An unknown item is a `404`; an item whose writer was asked
  nothing, a pass with its clarification run already, and, with no reply, a finished or an archived
  project, a `409`.
- `POST /api/projects/testing/projects/<id>/chat/answers` `{block, value, for, note?, to?, tool_use_id?}`
  records the person `for` names' answer to the block `<item id>/<local id>`, or a draft's
  `project.md/<local id>` in its definition chat, through the project's
  open chat, as its brain's `answer` does ([`mcp.md`](mcp.md)): the effect of the call
  `tool_use_id` names in the chat's turn in flight, the place *In the chat* goes to
  ([`chats.md`](chats.md)). It answers `201` `{effect}`, the effect's line; an unknown project,
  block or handle is a `404`, and a project with no chat open, a chat with no turn in flight or an
  answer the record refuses a `409`.
- `POST /api/projects/testing/projects/<id>/chat/finish` `{archive?, tool_use_id?}` finishes the project
  through its open chat as its brain's `finish` does, with `archive` a Finish and archive, the
  archive under the author of the chat's turn in flight. It answers `201` `{effect}`; an unknown
  project is a `404`, and a project with no chat open, a chat with no turn in flight or a finish the
  record refuses a `409`.
- `POST /api/projects/testing/store-update` `{lift?}` makes the store's update, `201`, or with `{"lift":
  true}` asks the unlifted one's lift, `200`, as `update-store` does; each answers the update's row,
  and a second make or a lift with none under way is a `409`
  ([`store-update.md`](store-update.md)).
- `POST /api/projects/testing/standalone-chats/<id>/close`, no body, closes a chat on no project's open run
  now as the close timer closes one, and answers `204`; a chat stopped already or with a turn in
  flight is a `409`, an unknown one a `404` ([`standalone-chats.md`](standalone-chats.md#testing-it)).
- `POST /api/projects/testing/projects/<id>/waits`, `/api/projects/testing/tracker-events/<tracker>`,
  `/api/projects/testing/waits/due`, `/api/projects/testing/waits/<id>/run` and `/api/projects/testing/waits/<id>/close` add a
  wait by the project's session, deliver a card's change of state past the endpoint's token, run the
  waits' timer's tick, place a wait's run past its quiet window and close a wait as Pilot's `mark`
  does ([`waits.md`](waits.md)).
- `POST /api/projects/testing/scenarios` `{scenario, projects}` loads an invented scenario, `supper` or
  `tally`, its conversations
  published through the collector's publication service, and answers `201` `{transcripts}`
  ([`collection.md`](collection.md#testing-it)).
- `POST /api/projects/testing/walks` ends a walk as a collector tells its end, through the same service,
  and answers `201` `{ended_at, announced}`, `announced` whether its `collection_changed` is sent
  ([`collection.md`](collection.md#testing-it)).
- `GET /api/projects/testing/projects/<id>/sightings?handle=<handle>` answers `{item_ids}`, the items the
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
switch's dialog (`root`, `lines`, `yes`), `controls()` gives the head's controls' test ids in
order, `memberAvatars` the members, and on a phone `donut` the donut alone; the definition chat's
page object reads Create project (`definitionChat.createReady`, `createButton` and `createAsk`, its
question), and its `create()` presses it and its question's act
and waits for its success ([`chats.md`](chats.md)); `phoneTabs` (`phone-tabs-page.ts`) reads a
phone's tabs (`tab(key)`, a draft's Chat keyed `timeline`), the Chat tab's dot, the Documents tab's
count, the page over them and the Plan tab's page.
