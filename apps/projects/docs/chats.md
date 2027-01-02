# The chats

A project's chat is how a person reaches its brain: a headless Claude Code session in the store
environment, which a message starts, briefed, and which takes the messages after it while it is
open. A draft's chat is its definition chat, in which Pilot drafts the project with the person; it
stands in the timeline's place until Create project closes it. A chat closes after a quiet spell, or
when its project is created, finishes, reopens or is archived, and the next message starts the
project's next chat. This page is the chat as built: a message and the way it goes, the chat's start
in the store and its brief, what the server puts before a message's words, the server's follow-up
turn, Create at an unattended draft's turn end, the Stop of Pilot's answer, the close, the chats as a person reads them, `chat.md`, the chats
as the brain reads them, and the chat's screens: the side panel's Chat tab or a draft's definition
chat, its composer, Discuss, the unread dot and *In the chat*. A session outside Pilot talks to the
brain in a conversation of its own, beside the chat, which shares its start, its notice, its
follow-up turn, its Stop, its close and `chat.md`, and has a tab of its own
([`conversations.md`](conversations.md)). What the brain may do through its
tools is [`mcp.md`](mcp.md)'s, the start, the send and the relay that carry a chat's turns are
[`sessions.md`](sessions.md)'s, the panel's shell is [`documents.md`](documents.md)'s, and the
tables are [`record.md`](record.md)'s. The skill the brief opens with is PilotProjects'
`.claude/skills/chat/SKILL.md`, and the definition chat's `create/SKILL.md`.

| Service | Does |
|---|---|
| `ChatService` (`chat_service.py`) | a person's message: sent to the project's open chat, or the chat started with it; and the Stop of Pilot's answer |
| `BriefService` (`brief_service.py`) | the chat's brief, the definition chat's, a conversation's and each job's ([`work.md`](work.md)), the follow-up turn, a resumed wait's run's first turn ([`waits.md`](waits.md)), and the server's lines after a worker's brief ([`mcp.md`](mcp.md)) |
| `ChatCloseService` (`chat_close_service.py`) | a chat's close and a conversation's: at Create project, Finish, Reopen and Archive, at a conversation's end, and on the timer `chat-close` |
| `ChatReadService` (`chat_read_service.py`) | a project's chats in their order, and a person's place in them |
| `ProjectChatUse` (`project_chat_use.py`) | the chat's Session's use, a draft's definition chat's with it, what the shared steps ask of it ([`sessions.md`](sessions.md#a-sessions-use)): its project's box and row, its project and `chat.md` told what moved, its close, the follow-up turn and an unattended draft's Create |
| `project_uses.py` | what the project's uses share, a brain session's box among it (`project_scope`): its cwd, its folder, its surface, its `PILOT_PROJECT` and its `PILOT_SESSION`, which every create of it is handed (`scoped_create`, [`sessions.md`](sessions.md)) |

All are in `backend/app/services/`; `chat.md` is the engine's `ViewService.chat`
(`backend/app/engine/views.py`).

## A message

**`POST /api/projects/ui/projects/<id>/chat/messages`** `{words}`, behind the API's `editor` gate, sends Pilot a
message as the signed-in person, the words verbatim, and answers `201` `{chat, seq, state, error}`:
the chat's id, which is its Session's, the message's Turn's number in it, the Session's state, and
the error of a send the controller failed, the Turn ended with it ([`sessions.md`](sessions.md)).
It is a `400` with no words, a `404` for an unknown project, and a `409` with the reason for a
caller who has not chosen a handle, in an archived project ("its project is archived"),
while the store's update is unlifted ("Pilot is updating", [`store-update.md`](store-update.md)),
while the chat's start is under way or held ("its chat is starting"), while a turn of it is in
flight ("a turn is in flight", the controller's `409 session-busy`, or "a turn of its chat is in
flight"), and with no controller configured or no store.

The message is a Turn of the project's chat: its author the person, its `words` the words as they
came, links and all, and its `message` what goes to the session, the words with what the server
puts before them ([below](#before-the-words)). Its `send` record stands in its place among the
chat's records. A quote travels in the words as the thing's link ([`permalinks.md`](permalinks.md)),
which Discuss and a paste put in the field as a chip ([below](#the-chat-tab)), and which the person may
also type.

The Turn's quote is what the first link in the words to an Item or a Block of the chat's own
project names, a block of its draft among them (`ChatService._linked`); a link to anything else (a
plan task, a plan note, one of the project's own documents, an attachment, another project's thing,
what is gone, nothing) quotes nothing, and the next link is read. A block whose document's blocks
are not read yet quotes nothing either. A project's chat carries the item the Turn's quote names,
as it stands, before the words, on the brief and on a later message alike
([below](#before-the-words)); the brain resolves every further link itself, by `pilot.py` or from
the project's folder (PilotProjects' `chat` skill).

Words sent from a page loaded before links carry a quote tag instead, the closing tag repeating
the attribute and the quoted thing's title between the two, and are read by their first tag alone:

- `<quoted_item id="<item id>">…</quoted_item id="<item id>">`, an item;
- `<quoted_block id="<item id>/<local id>">…</quoted_block id="…">`, a block, a draft's
  `project.md/<local id>`;
- `<quoted_path path="<path>">…</quoted_path path="<path>">`, a file of the project's folder by its
  path there (D070): `handbook.md`, `project.md`, `journal.md`, or an attachment's
  `attachments/<batch>/<filename>`, the batch from 1 and the filename keeping the slashes of a
  folder it came in, with no empty, `.` or `..` segment. To the server, as to the UI, a tag naming
  any other path is no quote.

Such a Turn's quote is the Item or the Block of the project the first tag names, a block of its
draft among them, and none for a path's tag, nor for a tag that names neither, an unknown or
malformed id or another project's. The words are stored as they came either way, so an old
message keeps its tags, which the app still draws as chips.

Which way a message goes is the project's open chat's to say, read with its Session:

- **None open**: a Chat is opened with a Session of kind `chat`, its kind `definition` in a draft
  and `project` otherwise, in no environment until its start takes the store, its `cwd` the store
  repo's root, `/work/PilotProjects`, and its model and effort `BRAIN_MODEL` and
  `BRAIN_REASONING_EFFORT` (below). Its Turn 1 is its kind's brief followed by the words, and the
  Session starts through the gate (below). A project has one chat open at a time.
- **Open and up**, its Session `idle`, `running`, `ended`, or `stopped` with a conversation: the
  words go to it as a Turn through the relay's send, which first creates the controller session
  again where it is gone, its name holding another conversation among it, so that the words reach
  the chat's conversation, never a job's that took the name meanwhile
  ([`sessions.md`](sessions.md)). The chat's Session is locked from before
  the send to the commit, after its project's row held shared, the lock order of a turn's end, so
  no close and no stop comes between them: a message that finds the chat
  closed meanwhile starts the project's next chat, and one that finds its project archived is
  refused.
- **Starting or held**: refused, "its chat is starting".
- **Failed, or stopped before its brief went out**, as the chat's Stop during its start leaves it:
  the start is made again in the same Chat, in a headless session of its own, its controller session
  cleared, its next Turn carrying the brief and the words; while the stopped Turn is still ending,
  "a turn of its chat is in flight". No close is a failure or a stop, so the Chat stays the open
  one.

A start is written under the project's row, locked as a change of its standing locks it
([`projects.md`](projects.md)), then the chat's Session's: two starts of one project's chat, or a
start and a Finish, go one after the other, the second start "its chat is starting".

**A finished project's chat reads only.** A message starts its chat as it does an open project's,
and that chat's create is boxed with nothing under `/work` it can write, the store repo read-only
and no folder writable, its project's included, and is handed no `pilot-store`, whose every tool
changes the record; its home directory stays writable, and the fleet's tools stay, as for every
brain session. Its brief says the project is finished. **An archived project** takes no message.
Archive closed its chat (below), so the refusal guards a send racing the archive; after Bring
back, which starts nothing, the next message starts a chat, briefed with the project's state: in a
draft, a fresh definition chat.

## The start in the store

The chat's Session passes the gate as a work item's does ([`sessions.md`](sessions.md)), held while
the store's update is unlifted and while the controller is unreachable, never for the pause or a
usage halt, and taking no slot (`SessionStartService.start_brain`); it is refused with no controller
configured or no store, the store being the one the record names, else the one
`STORE_ENVIRONMENT_ID` names ([`controller.md`](controller.md#the-store)). A chat's turn that dies
at the quota wall fails as any failed turn does, with no nudge after it: the person sends again
(D096, [`usage.md`](usage.md)). Its start loop takes the store: the copy of the store's environment
made from the controller's report where Pilot has none yet, the Session's Environment written under
its lock with "Starting <store's name>…", and the store started and its settle awaited, as a stopped
store is started on demand ([`controller.md`](controller.md)). No stop of the upkeep sweep's and no
room made at the node's cap ever stops the store, which has a lease of its own
([`controller.md`](controller.md#the-store)): only the store's update stops and resets it, stopping
a chat's running turn first and leaving the chat open, or restarts it when its images drift
([`store-update.md`](store-update.md)). Then "Creating the session…", and the create as
`scoped_create` derives it ([`sessions.md`](sessions.md)): the cwd read-only, the project's folder,
`/work/Projects/<folder>`, the one folder under `/work` it writes, `PILOT_PROJECT` naming that
folder, `PILOT_SESSION` its own Session's id, and `pilot-store` handed to it ([`mcp.md`](mcp.md)).

A create boxed with a folder to write that the controller refuses `422` meets that folder not on
disk yet, as `pilot-sync` writes it a moment after the record changes, a new draft's
`draft-<number>` among them: it is made again every 2 s until 60 s have passed since its first
refusal, and then fails the start, as any other refusal does, `409 capability-unavailable` (the
store's pod composed without the sandbox) among them. A finished project's create has no folder to
wait for, and its `422` fails the start at once. Once created, the Turn is sent, and its relay
records the turn.

## The brief

The brief is the first Turn of a chat's session (`BriefService.project_chat`), Markdown, its blocks
a blank line apart; a line that does not hold is left out, never written as "none":

- `/chat`, the skill line alone, which loads PilotProjects' chat skill and hands it the rest as its
  arguments ([below](#the-brief-stands-once));
- `Pilot's brief · the project's chat · project "<name>" · /work/Projects/<folder> · <UTC stamp>`,
  and `a finished project's chat` for a finished project's, and on the line under it `The
  project's link: https://<stage>/projects/<folder>/`, its base the stage's `BASEURL`, from which
  the brain writes a thing's link ([`permalinks.md`](permalinks.md)), as every brief's frame
  carries it;
- in an open project, `Auto pilot: on — the granted column holds for this session
  (rules/grants.md).` or `Auto pilot: off — the granted column asks for this session
  (rules/grants.md).`, the switch the session keeps, then, while the project is unattended
  ([`projects.md`](projects.md#an-unattended-project)), `Unattended: Pilot finishes and archives
  this project itself; nobody is asked whether to finish it.`, and, while the project is paused, `The
  project is paused since <stamp>: anything you start is held until it resumes — say so.`; in a finished
  one, `This project is finished (<stamp>): you read only — no `pilot-store`, nothing under `/work`
  you can write. Answer from the tree, the records and the fleet tools; what you would change, say
  so and name who can.`, the stamp its latest `finished` transition's;
- the project's state and its handbook, open or finished ([below](#the-projects-state));
- once a chat of the project has closed, `Earlier chats of this project are in chat.md; the latest
  closed <stamp>.`, the close the latest of every chat of the project, a definition chat's included;
- where the record changed since the last message of the chat before, what changed
  ([below](#what-changed-in-the-record)), counted from that message and not from the close, so that
  a change between the two is in it;
- where the words quote an item or a block of one, the item as it stands
  ([below](#before-the-words));
- `The message, from <handle> (member):`, or `(not a member):`, then the words verbatim, which the
  brief ends with.

**A definition chat's brief** (`BriefService.definition_chat`) has no switch, no pause line, no
state and no handbook, none of which a draft has:

- `/create`, which loads PilotProjects' create skill;
- `Pilot's brief · the definition chat · /work/Projects/draft-<number> · <UTC stamp>`, with
  `project "<name>"` before the folder once the draft has a title, and under it the project's
  link, its folder `draft-<number>`;
- `The draft: project.md, empty. The person who started it: <handle> (member).`, `project.md.` once
  its published text is not blank and `(not a member)` for a starter who left, then `Attachments so
  far: none.`, `1 file (timeline.json lists it).` or `<N> files (timeline.json lists them).`, every
  attachment of the project counted. A draft a call started, its starter the service user
  ([`projects.md`](projects.md)), has `Started by a call from <environment name>, for <handle>.` in
  place of the person who started it, a clause the call did not name left out, its first chat's
  message the call's brief. A later definition chat of it, which a person's message starts, names
  the call as the first brief did, that sentence taken whole from the first brief, and carries the
  call's brief under `The message:` before the person's message, while no chat of the draft has
  reached Pilot, none of their Sessions having a conversation: its first start failed, or was
  stopped before its brief went out. An earlier member's message whose start failed too is not
  carried. Once a chat of the draft has reached Pilot, a later one has `Started by a call.` and the
  person's message alone, the environment and `for` being in the first brief's words alone. An
  unattended draft's, the first and every later one, ends the group with `Unattended: the draft is
  created when your turn ends, and nobody will answer an ask in it.`;
- `The message:` and the words verbatim, or `The message, from <handle> (member):` or `(not a
  member):` where someone other than the draft's starter sends the message that starts the chat.

### The brief stands once

Every brief that opens on a skill line, a chat's, a conversation's and a job's alike, stands once in
its session: as the message that runs the skill (D383, D398). Claude Code repeats the arguments of a
skill at the skill's end where the skill takes none of them, so each of PilotProjects' four skills,
`create`, `chat`, `pre-rule` and `plan`, takes the brief's first word alone, by a named argument,
and reads the brief above it, in that message. Claude Code splits arguments as a shell does, so the
word that opens on `Pilot's brief` runs to the next apostrophe. The line under the kind line holds
one at the latest, in its opening, `The project's link:`, or on no project `The stage's address:`,
so the word ends there at most; a test holds the two openings to it
(`backend/tests/services/brief/test_brief_frame.py`).

### The project's state

Every brief of the brain's but the definition chat's carries the project's state as the record
holds it when the brief is composed, and the handbook whole, so that its skill acts on the turn the
brief opens with no read before it (D241): a project's chat's, open or finished, a conversation's
([`conversations.md`](conversations.md)) and each job's, the setup's included
([`work.md`](work.md)). It comes after the switch, or the finish line, in a chat's or a
conversation's brief and after the trigger's payload in a job's, each part a block of its own, and a part with nothing in it is left out, its heading
too (`BriefService._state`). Each line is the one the matching `pilot.py` listing prints, so that
the brain meets one shape whichever it reads:

- a job's seqs, `This job is seq <n> on the timeline; the item its trigger names, seq <m>.`, an
  offer's naming the item its Pilot Note is on and the setup's the first clause alone; a chat and
  a conversation have none;
- ``The plan's tasks not done, in its order, as `pilot.py plan task list` prints them:`` and a line
  per task, `<task id> · <status> · <title>`, then ` · notes <note id>, <note id>` where it has open
  notes;
- ``The open items, as `pilot.py items list --open` prints them:`` and a line per open item in
  `seq` order, a job's own among them: `<seq> · <kind> · <title> · open`, an open work item's, a
  job's included, with its Session's state after `open`, as `timeline.json` holds it
  (`5 · work · Write the importer · open · running`), then, where they hold,
  `for <handle>`, `step <task id>`, `urgent`, a wait's `due <stamp>` or `on <cards> for <states>`
  and its firings, `no firings` or `<n> firings` with `, <n> pending` for those no run has taken,
  then its document's path, or `no document` where none is published, and its id;
- ``The open plan notes, whole, as `pilot.py plan note list` prints them:`` and each open note,
  `<note id> · <task id> · <summary>` or `<note id> · plan · <summary>`, then, indented four spaces,
  its content and a line per block it names, `<item id>/<local id> · <item title> · <answer>`, the
  answer as it stands: `answer: <answer>`, with ` → <to>` for a deferral, `done: <stamp>`, then
  ` by <handle>` and ` via <channel>` where given, or `no answer`. The tasks' notes come in the
  plan's order, then the plan's own, each in the order made. Every brief carries every open note
  whole, never by summary (D242). In the same block, the job after an item of Pilot's own is done,
  after an offer taken and after a wait's firings has its return list, `Your return list, the open
  notes of task <task id> and the plan's own: <note id>, <note id>.`, or `Your return list, the
  plan's own open notes: …` where its item names no task, left out where it would name none; then
  `Deferrals without a home (a note names none of these blocks — write one, or answer the block anew
  in a new item):` and a line per such deferral, as the store's hooks print it
  ([`sync.md`](sync.md)), which a finished project's brief leaves out, its session reading only;
- `The project's handbook, handbook.md, whole:` and its published text, left out while it is blank.

The project's journal is no part of the state: the chat reads `journal.md` from the tree when a member
asks how the project's runs have gone or quotes it (PilotProjects' `chat` skill), and only the brief
of the pass after a worker's turn carries it ([`work.md`](work.md#pilots-own-work)).

The state serves the turn the brief opens. A later turn of the session, a chat's next message or a
wait's resumed run ([`waits.md`](waits.md)), carries none of it, and the store's skills read what
such a turn acts on fresh. A later message of the project's chat brings what changed in the record
since the message before it, and a chat's later turn is told of a changed handbook by the server's
notice ([below](#before-the-words)).

## Before the words

A message sent to the open chat goes as the person's words, with up to four things before them, in
this order: the handbook's notice, what changed in the record, the quoted item and the line naming
the author. A definition chat's message carries neither the list nor a quoted item.

**The author's name.** Where the chat's previous Turn with an author is another person's, the line
the brief ends with names this one, `The message, from <handle> (member):` or `(not a member):`,
then a newline and the words (`BriefService.message_from`). The previous author is that of the
chat's latest Turn with one that reached the brain: a server's Turn has no author, and a Turn whose
send failed never went out, so a message retried after a failed send is named again. A message
without the line is from the person the latest such line named, the brief's included, and the chat
skill records a ruling for that person.

**The quoted item.** In a project's chat, where the Turn's quote is an
item of the project or a block of one, the item as it stands when the message is sent goes before
the name and the words, a blank line after it, as the brief carries the first message's
(`BriefService.quoted`): `The item the message quotes, as it stands now:`, or `The item whose block
<local id> the message quotes, as it stands now:`, then the item's line as `pilot.py items list`
prints it, its open items' shape ([above](#the-projects-state)) with `open` or, closed, `done
<stamp> (<cause> by <handle>)` and a closed wait's or work item's note, `note: <note>`, then a line
per block of its published text, `<local id> · <kind> · <its section's heading> · <answer>`, the
heading left out where the block has no section of its own and the answer as a note's block has
it. A path's quote and a draft's block carry nothing, nor does a definition chat's message or a
conversation's.

**The handbook's notice.** Where the project's handbook was published later than the chat's latest
Turn that reached the brain was sent, by anyone but the chat itself, the server's notice goes first,
a blank line before what follows it (D052): a Turn whose send failed never went out, nor its notice,
so a message retried after a failed send carries the notice again.

```
<store_notification>
The handbook (handbook.md) changed since your last turn.
</store_notification>
```

The notice is counted once the send went out, `pilot_chat_handbook_changed_total{project}`, by the
project's id, a conversation's with the chat's. A start's Turn carries the brief instead, the
handbook whole in it. A publication since that Turn is the chat's own, and brings no notice, when every Version
of the handbook cut since is the chat's Session's and the published text is the latest Version's
(`ChatService._handbook_changed`); a Version of no Session, a save made with no write lock held
([`sync.md`](sync.md)), counts as a change.

Whatever goes before them, the Turn's `words`, and so its `send` record, are the words alone.

### What changed in the record

A message of a project's chat, its brief and each later one alike, carries what changed in the
project's record since the message before, and nothing where nothing changed (`what_changed`,
`backend/app/services/what_changed.py`). A definition chat's message, a conversation's and that of a
chat on no project carry no list. Under `What changed in the record since the chat message before
this one, oldest first:` comes a line per change, `<stamp> · ` and one of:

- `item <seq> added · <kind> · <title>`;
- `item <seq> closed (<cause> by <handle>) · <kind> · <title>`;
- `item <seq>'s <local id> answered by <handle> · <kind> · <title>`, or `done by`;
- `note <note id> added on task <task id> · <summary>`, or `on the plan`, or `struck`;
- `the project paused by <handle>`, or `resumed`.

A `by` is left out where the record names no one. Whoever made a change, the chat itself included,
it is listed. Each is dated by the time the record keeps for it, as no log of them is kept, so a
task's status move, which no time dates, is not among them. Changes at one instant go added,
answered or done, closed, note added, struck, then paused or resumed. The list names the newest 30
(`LISTED_MAX`), and where there are more, a line under the heading counts the rest, `<n> earlier
changes not listed`, or `1 earlier change not listed`.

**The message before** is the latest one with an author that reached the brain, in any chat of the
project, a definition chat's included, the call's brief that started a draft among them. A server's
Turn has no author. A message whose send failed, one stopped before it went out, and a chat's
opening whose start failed or that was stopped before the brain spoke are passed over, so that the
changes before them are in the next list. While no message of the project's chats has reached the
brain there is no list: the first brief carries the project's state.

**What it counts from** is that message's `send` record, whose time is never later than the
composing of its text; the Turn's `started_at` moves once the controller accepts the send. So a
change made while a chat's opening waits on its start is in the next message's list. A change can
also reach the record after the time it carries: an answer of Pilot's has the time its script wrote
in the file, an item that of the start of the transaction that adds it. So the list reaches an hour
further back (`LATE`), though never before the first message that reached the brain, and leaves out
what earlier messages brought already, read off the lists in their Turns' `message`, a line for the
rest counting for as many changes as it says. Where the record has more changes from before the
oldest one named than that line counted, some of them came late and nothing tells which, so those
still in reach are listed again. A change dated more than an hour before the message before, and
saved after it went out, is in no list.

## The follow-up turn

A brain session's turn that ends with a save of its own still held, the paths the engine's turn end
returns ([`engine.md`](engine.md)), and that leaves the Session `idle`, gets a turn of the server's
(`follow_up`, `project_turn_ends.py`, the chat's, the conversation's and the job's uses' next turn;
`BriefService.follow_up`): no author, a line per held path,
``Your save of `<path>` is held: `<path>:<line>: <message>`, `…`.``, the path from the tree's root
and each parse fault as the store's hooks print it (`<path>: <message>` with no line), then `Fix
it and end your turn.`. It is written in flight in the transaction that ends the turn, the Session
staying `running` with it, and the relay sends it once that commits. A job's follow-up is its
second turn and keeps the job's place in its project's queue ([`work.md`](work.md)). A work item's
turn gets none.

A turn gets one follow-up, and a follow-up gets none (D065): one that itself ends with a save
still held leaves that save held, its item showing its last published text, and the next turn of
any session of the project meets the fault through the hooks ([`sync.md`](sync.md)). A save is a
session's when its ingest names that session: in the store, the session that held the project
folder's write lock as the sidecar read the file ([`sync.md`](sync.md)). A save made with no lock
held is no session's, and brings no follow-up; nor does one that lands after its session's turn
ended, which no turn's end returns ([`engine.md`](engine.md)): held, it stays so, its item a
concept, as one a follow-up left, and the next turn of any session of the project meets the fault
through the hooks.

## Create at an unattended draft's turn end

A turn of an unattended draft's definition chat ([`projects.md`](projects.md#an-unattended-project))
that leaves its Session `idle` with no Turn after it, one ended in error included, is followed in
the transaction that ends it by the server's Create project, by Pilot
(`ProjectChatUse.next_turn`, `ProjectService.create_as_pilot`): the project opened as the
button opens it, not paused, and the chat closed `created`. A turn a person stopped is not, nor one
that gets the follow-up turn, whose own end is the one that runs it, nor one a member's message
already follows, whose turn's end runs it instead. So that it can, such a chat's turn end takes the
project's row `FOR UPDATE` from the start, as Create takes it ([`sessions.md`](sessions.md)), and
no message lands between the turn and Create, which "Pilot is writing" would refuse.

A refusal writes nothing, Create running in a savepoint, and goes to the chat as the server's next
Turn, written in flight in the same transaction as the follow-up is: no author, cause
`create_refusal` (D305), three lines, `<name>` the project's name or "the untitled project" and
`<cause>` Create's own ([`projects.md`](projects.md)):

```
The server tried to create the project at your turn's end, and Create was refused:
Cannot create <name> because <cause>
Mend the draft and end your turn: the server tries to create it again then.
```

The refusals are bounded (D306): `CREATE_REFUSALS_MAX`, three by default, counted from those Turns
across the draft's definition chats. Once that many went, the end of the turn the last one started,
carried on through a follow-up or a re-create's turn included, tries Create once more; refused then,
nothing is sent, and no later turn end of the draft tries again, a member's message's included. The
draft then waits for a member's Create, which takes it over as any person's Create does.

## Stopping Pilot's answer

**`POST /api/projects/ui/projects/<id>/chat/stop`**, no body, stops Pilot's answer in the project's open chat
where it is, as the signed-in person, whoever sent the message: one conversation, one turn
(`ChatService.stop`, `SessionStartService.stop_chat`, a work item's Stop's own path,
[`sessions.md`](sessions.md)). A turn in flight is interrupted once the request commits, the
conversation kept, so the next message continues it; a start held at the gate or under way ends its
Turn unsent, and the next message starts the chat afresh in the same Chat, briefed (above). Its
Session is `stopped`, and the chat closes on its timeout as after any turn. A controller that does
not answer lets the turn run out. Until the interrupted turn has ended, a message is refused as one
sent while a turn is in flight.

It answers `200` the chat as the list gives it (below), `answering` false. It is a `404` for an
unknown project, a `409` for a caller who has not chosen a handle, and a `409` "Cannot stop Pilot in
<project> because …" where "no chat is open", "it is not answering", "it was stopped already", "its
session failed to start" or "its session has ended".

## The close

A chat closes for one of five causes, `Chat.closed_at` and `close_cause_code` written together, and
is never sent to again: the next message starts a chat of its own.

- **`timeout`**: the timer `chat-close`, on each round of the scheduler ([`jobs.md`](jobs.md)),
  closes every open project chat, and every open conversation, whose Session's last turn ended
  `CHAT_CLOSE_TIMEOUT` ago or more, with no Turn in flight. Each in a transaction of its own under its Session's lock, skipping one
  another transaction holds, a message's send among them: its controller session, where it has one,
  ended first, a `404` or a `409` counting as ended, and so does its name holding another
  conversation than the chat's, another session's, which the close leaves as it is; and its Session
  `ended`, `ended_at` the chat's `closed_at`, then the chat closed. A chat with no controller
  session is closed with its Session's state as it was, and no `ended_at`.
  A controller that does not answer leaves the chat open for the next round. A definition chat
  never closes by timeout. The same timer, on the same setting, closes the open run of a chat on
  no project ([`standalone-chats.md`](standalone-chats.md#the-close)).
- **`created`**: Create project closes the draft's definition chat in its transaction, once the
  opening and the setup are placed ([`projects.md`](projects.md)), so the next message starts the
  project's chat. Create waits for the end of a turn in flight, so the chat has none; Pilot's Create
  of an unattended draft runs in that turn end's own transaction (above).
- **`finished`**: Finish closes the project's open chat in its transaction, after it stopped the
  project's Sessions, a turn the chat had running among them ([`projects.md`](projects.md)).
- **`reopened`**: Reopen does the same for a chat opened while the project was finished, and stops
  that chat's running turn first, as Finish stops one (D068), so that the close stays the chat's
  last record and the next message starts a chat that writes. An idle chat needs no stop: a closed
  chat is never sent to.
- **`archived`**: Archive closes the project's open chat in its transaction, after it stopped the
  project's Sessions, as Finish does, so that an archived project has no chat open. Bring back
  starts none: the next message after it starts a chat under the project's state then.

Finish, Reopen and Archive close every open conversation of the project too, with their cause,
and a conversation's caller closes it `ended` ([`conversations.md`](conversations.md#the-close)): a
conversation never closes `created`, and a chat never `ended`.

A chat's box is fixed at its create, so a close at a change of the project's state keeps every
chat in the state it was opened under. Finish, Reopen and Archive call no controller: the chat
keeps its controller session, idle or interrupted, and nothing sends to it again.

The close's `server` record, `{"type": "closed", "cause": <cause>}`, is the chat's last. The close
writes it when no Turn of the chat is in flight, and otherwise the end of that Turn does, as the
relay records the turn a stop interrupted, so its `at` can be later than `closed_at`. A chat's
open and its close move `chat.md` and raise `ProjectChanged` ([`engine.md`](engine.md)).

## The chats read

**`GET /api/projects/ui/projects/<id>/chats`** answers `{chats, runs_on, read_at, unread}`: the project's chats, the
definition chats first, where the project has had any, then its other chats, each in the order they
opened, each `{id, kind, opened_at, closed_at, close_cause, answering}`, open or closed with its
cause; `runs_on`, `{model, reasoning_effort}`, what a message to the project's chat runs on, its open
chat's, fixed when it opened, else the brain's as deployed, which the chat the message opens takes;
and the caller's place in them, `read_at` null for a caller with no handle.
**`GET /api/projects/ui/projects/chat-model`** answers the brain's `{model, reasoning_effort}` as deployed, what a
new project's first message runs on. `answering` is
whether Pilot is answering in the chat, its Session `held`, `starting` or `running`, the states the
Stop ends: false once that ends, however it ends, and for a closed chat; each move of it raises
`ProjectChanged`, as every move of a chat's Session's state does ([`work.md`](work.md)). A chat's
records are its Session's, read and followed as any Session's are ([`sessions.md`](sessions.md)).
No conversation is among the chats: the project's timeline carries them
([`conversations.md`](conversations.md#on-the-timeline)).

**`PUT /api/projects/ui/projects/<id>/chat/read`**, no body, says the signed-in person has seen the project's
chat to its end now, on whichever device: their Chat Read, one per person and project, written at
the transaction's start, the records' own clock. It answers `{read_at, unread}`, and is a `409` for
a caller who has not chosen a handle. `unread` is whether Pilot replied after `read_at`, or at all
while there is none: a reply is a main-thread `assistant` record with text of one of the project's
chats. The place is the project's, not a chat's, so the next chat keeps it. A Chat Read's write
emits nothing live; a reply reaches the browsers through its turn's end, whose state move raises
`ProjectChanged`. The chat's routes are behind the API's `editor` gate, and `404` for an unknown
project.

## `chat.md`

Every syncing project's folder holds `chat.md`, read-only ([`projection.md`](projection.md)): the
project's chats and its conversations as the brain reads them, rendered from the records
(`ViewService.chat`). Its paragraphs stand a blank line apart:

- first `<!-- a projection of the record; an edit is reverted — the timeline is edited through the
  tools -->`, which a folder with no chat and no conversation holds alone;
- per chat and per conversation, the definition chat first, then every other chat and every
  conversation in the order they opened: a chat under `## Chat · opened <UTC stamp>`, and a
  conversation under `## Conversation with a session in <environment name> (<environment id>,
  session <name>) · opened <UTC stamp>`, its caller named as its brief's kind line names it,
  `, session <name>` left out where the call named none ([`conversations.md`](conversations.md));
- a person's message as `**<handle>** · <stamp>`, then their words verbatim, links and quote tags as sent; a
  conversation's caller's under the service user's handle, so that the heading, not the handle,
  says whose they are;
- Pilot's run as `**agent** · <stamp>`, then each main-thread text block of its `assistant`
  records, and each effect's line, `<verb> · <label>`, where its call ran: after the `assistant`
  record that holds its tool-use id, whichever was written first, else in its own record's place
  ([`mcp.md`](mcp.md));
- last, `Closed <stamp>`, the stamp the brief's "the latest closed" gives, or `Open`.

The server's own turns, the brief's frame, the follow-up and Create's refusal among them, are not in
it: Pilot's
reply to a follow-up continues its run. A record of a chat's or a conversation's Session that the
file shows, a `send`,
an effect, Pilot's text or a main-thread tool call, moves it in the record's own transaction
(`SessionRecordService.append`, through its use's `recorded`); a record that shows nothing moves
nothing, and no work item's record moves it. A render reads an open chat's or conversation's
records, three kinds of record, filtered, a page at a time. A closed one's paragraphs are kept (`ClosedChats`,
`backend/app/engine/closed_chats.py`, a singleton of the container) with the id of its last record,
read before them, and handed back while that id is still its last: no id is handed out twice, so a
record the chat takes after its close gives it a last id of its own, and its paragraphs are read
again. They hold 4,000,000 characters at most, the chat read least recently dropped first.

## The Chat tab

The side panel's first tab, the one a project not opened before shows ([`documents.md`](documents.md)
has the panel's shell), is the project's chat (`ProjectChat`, `frontend/src/components/chat/project-chat.tsx`,
`home="panel"`), from the chats read (`useProjectChats`, `hooks/use-chats.ts`), read again when the
window regains the focus and on `project_changed` ([`timeline.md`](timeline.md)).

**A draft's chat** stands in the timeline's place instead (`home="feed"`), once the head is read and
says it is a draft. It is the same chat: the chats before it, *In the chat*'s place, the seen mark
and Stop. Only where it stands changes: its transcript is in the timeline's column, and its composer
lies over its foot in that column, its glass the column's width. Once the project can be created, Create
project stands after its last message, scrolling with it ([`projects-screen.md`](projects-screen.md)). Beside it,
the side panel holds the Draft and Documents tabs ([`documents.md`](documents.md)), on a phone among
the tabs at the bottom, where the definition chat is the Chat tab. Under a document's tab it takes no
focus, as the timeline does. Once Create project reads the head open, the route draws the timeline
in its place, and the definition chat stands in the panel's Chat tab, above the line where it
closed.

- **What it shows.** The project's latest chat: the open one, or with none open the latest closed
  one, standing at the top of the transcript where it is shorter than the view (D164). Above it,
  "Load previous" (D170) loads the chat before above what is in view, the date divider over its
  first message giving its day, the line at the top of the view kept in its place until the
  reader's own wheel, touch, click or key; a latest chat shorter than the view keeps no place, the
  view stopping at the chat's end. A chat that opens while the tab shows comes in below. How far
  back it shows is kept in the page by the project for the page's life (`useChatReach`,
  `hooks/use-chat-reach.ts`): back from another project or from the Documents tab it shows the
  chats loaded before, after a reload the latest alone; and where a chat has opened since it last
  showed, it shows the latest alone, waiting, on a list the cache holds while a read of it is under
  way, for that read before it decides: meanwhile it shows the chats it left, or none where a
  `project_changed` named the project's chats while no screen showed them (`changedUnshown`,
  `use-project-events.ts`), so that the chats left never show before the one that opened. Nothing stands in it while the list's read is under
  way, and "The chat did not load." while its latest read failed. A project with no chat reads "Ask
  Pilot about this project: how a session is going, what an item means, a change to the plan.
  Discuss on an item quotes it here.", and a draft's "Tell Pilot what to manage", over "A card, a
  handover, or the idea in your own words. Pilot drafts the project beside the chat as you talk, and
  nothing is created until you press **Create project**."
- **A chat** (`chat-section.tsx`) streams its records from the first, as the session log does
  ([`work.md`](work.md)), drawn as `buildChatView` places them: each person's message, Pilot's
  reply to it, the working cue while Pilot answers, and the phantom of the text under way; a date
  divider over its first message and wherever the day turns; and where it closed, "Chat closed ·
  <time>", its cause not shown, or a bare line where Create project closed it. What comes live fades
  in, what loads does not. A turn its records leave open ends once the list says Pilot no longer
  answers. Every viewer streams the chats it shows, so another member's message and Pilot's reply to
  it come to them as to the sender. A conversation's transcript is drawn so too
  ([`conversations.md`](conversations.md#its-transcript)), its closed line "Conversation closed ·
  <time>".
- **A person's message** (`person-message.tsx`) stands on the right, a bubble with no frame, its
  radius `14px 14px 4px`, the tail at its foot, on `--bubble`, the primary's light blue, a step
  darker than the opening prompt's `--primary-muted` in the light theme and lighter in the dark, so
  that a person's words stand on the same blue in the chat and on the timeline; its words drawn as
  Markdown, as Pilot's replies are (`<Markdown typed>`, [`ui.md`](ui.md)), but that a single
  line break stays a break and HTML shows as typed; ticket ids, repos and environments linked, and
  every link but a reference underlined; a link of Pilot's own the thing's icon and name at 80
  characters, with its popover ([`permalinks.md`](permalinks.md#a-reference)); a long word wrapped
  inside the bubble. An old message's quote tags still draw as chips: those it opens with as a line
  over it (`leadQuotes`), the rest where they stand. Under it the time and the avatar, another
  person's name before the time. The definition chat and a conversation's transcript draw a
  person's message so too.
- **Pilot's reply** (`Reply`, `reply.tsx`, the reply of whichever party answers) is a reply's body
  as the session log draws it, bare in the column, the cue under it while its turn runs; an ended
  turn closes on the party's mark, here Pilot's avatar, and its time, " · Stopped" after an interrupted one or one stopped before it was sent, as
  a Stop while its chat came up leaves it, and " · Failed" after a failed one. After the time stands
  a copy button, "Copy the reply" (`CopyButton`, [`ui.md`](ui.md)): what Pilot said in the turn, its
  texts as written, a blank line apart; a running reply has none, nor one that said nothing, and
  the row keeps its height. The cue's "Thinking ·
  N s" counts from the press of Send, by this page's clock where this page sent the message, a new
  project's first aside, else from the message's record, else from the turn's first record. Once
  the model has ended its own turn on a task it left running in the background, the cue reads
  "Waiting on a background command · <description> · <time>", the time counted from that end, as
  the session log's tail does ([`work.md`](work.md)).
- **It sticks to its end** while it grows (`useStickyBottom`), and while its view gets shorter, as
  under a phone's keyboard or in a window made shorter, so that it is at its end still when the view
  grows back; a reader who scrolled away keeps their place, the top of their view where it stood.
  Only the reader's own scrolling up
  lets go, and their message sent from the composer, or a Discuss, takes it back to the end. The
  reader's own open or close of a step list or a card never moves the top of what they read: at
  the end, the chat stops following its end once that is out of reach, and follows it again once
  their close brings it back, as the timeline does ([`timeline.md`](timeline.md)). A view at its
  end stays there as the composer grows.

On a phone it is the Chat tab among the tabs at the bottom, the same column between the project's
head and the tabs ([`projects-screen.md`](projects-screen.md)).

**The composer** (`ProjectComposer`, `project-composer.tsx`) is the shared one (`Composer`, `composer.tsx`) with the
project chat's own part over it, the archived line: the shared one has no project in it, and takes from its use the
key its words and its stand-ins are kept by, the send, the stop, what the chat runs on, and the party, who answers,
whom its field and Stop name and whose mark a reply ends on (`PILOT`, `party.ts`: the field "Message Pilot" to a
screen reader, "Stop Pilot’s answer" and "Waiting for Pilot", the cue before a reply's first step). It is the box
every chat takes, Chat's included ([`chat-screen.md`](chat-screen.md)) (D353): the field over a foot inside one
border (`ComposerBox`, `.composer-box`), the field's placeholder "At your service" with Pilot's mark in salute over
the empty field whoever answers (`.composer-hint`), and at the foot's right the model and effort the chat runs on,
"Opus · Extra" (`runsOnName`, `lib/chat/runs-on.ts`: a model by its family, an effort by the name claude.ai gives
it, `xhigh` "Extra", one with no name there shown as it is set), its tooltip "The model and effort of your next
message", then Send, its tooltip naming the key that sends, "Send (Ctrl+Enter)" or "Send (Enter)", or Stop in its
place. The project chat's and the definition chat's foot reads the chats read's `runs_on`, a new project's
`GET /api/projects/ui/projects/chat-model`; nothing stands at the foot's left, the project chat having no menu. It
lies over the transcript's foot, across it, with no divider, the transcript's drawn scrollbar ([`ui.md`](ui.md))
ending at its top: the transcript scrolls under its frosted glass, three backdrop blurs, each masked to a band, over
a tint, the glass the composer's box, in a draft the column's width alone (`ChatColumn`, `.composer .glass` in
`panel.css`). The transcript is padded at its foot by the composer's height as measured, `--composer-h`, which a
scroll into view keeps clear of too. Its field (`ChatField`, `chat-field.tsx`), the same in every composer, the
project chat's, the definition chat's, a new project's and Chat's, is plain text and Markdown, a
`contenteditable="plaintext-only"` box and no rich text editor, holding the words and, inline, a chip per thing of
Pilot's it names: the thing's icon and its name cut at 40 characters, and its cross, *Leave it out*, which drops the
chip and the space after it, the chip held inside the field's width, its label's end cut short where a long name
would pass it. The field's text is its words, a line break a newline and each chip its thing's full link, set apart
from the words by white space, so the message Send writes carries the link. A paste brings plain text alone, each
link of the stage's in it a chip at the caret; a text put in the field from outside, the words kept in the browser
or a link Discuss puts, is drawn with each link of the stage's as a chip; a link typed by hand stays words until the
field is drawn again from its kept text. A chip whose link names nothing or what is gone turns back into its words.
A copy or a cut from the field gives its text, a chip its link. It grows to five lines, and Send stands at the foot,
disabled while the field is empty and while a message is on its way.

**What Enter does is the person's pick** (D508, `hooks/use-enter-sends.ts`), which they make [on the shell's profile
page](../../core/docs/shell.md#what-enter-does-in-a-chat), once for the chat of a project or a draft and once for Chat,
each browser for itself. At first Enter breaks the line and Ctrl+Enter, Cmd+Enter on a Mac, sends. Picked, Enter sends and
Ctrl+Enter breaks the line. Shift+Enter breaks it under either, and an Enter that ends a word of an input method is that
word's alone. An open chat goes by a pick at once.

A message with no chat open starts one, which the tab shows where it opens.

**A sent message shows at once** (D200, `hooks/use-stand-ins.ts`). Send takes the words out of the field,
its chips with them, and the message stands at the chat's end as the person's own, a stand-in
(`data-stand-in`, no `data-seq`): in the open chat it goes to, after Pilot's last reply, or, where it
opens a chat, after the last one under its day's divider, the empty state gone. The chat goes to
its end at the press. The message's record takes the stand-in's place where the chat's stream
brings it, ahead of the server's answer to the send or after it, with no fade and never beside it:
the earliest message of the person's with its words that the stream did not hold at the Send.
Meanwhile the field takes the next words, and Send waits until the server has answered. A send the
server refuses takes the stand-in away and puts the words back in the field, what was typed since
under them on a new line, the chips with them, the refusal the query client's toast in the API's
words. Stand-ins are kept in the page by their composer's key, the project's `chat/<project id>`, a new
project's `new` until its draft is made and its draft's from then on ([`projects-screen.md`](projects-screen.md)),
and only the project's latest chat draws them.
While Pilot answers in the latest chat (`answering`), Stop stands in Send's place, in every member's
composer whoever sent the message, and the field stays open for the next message. Neither button
takes the focus from the field, and Send and Stop put it back there for a keyboard press. Its words
are kept in the browser, by the project (`chat/<project id>`, [`ui.md`](ui.md)), until the server
takes the message they were sent in, before what is typed after them, so that a reload while a
send is on its way finds them in the field (`useUnsentText`'s `leave()`). Each answer writes
whether Pilot answers into the list as read. In an archived project the field and Send are disabled
under "The project is archived: bring it back to message Pilot."

**Discuss** (`discuss-button.tsx`) quotes what it stands on into the chat, the link icon
immediately left of it, the two a pair (`DiscussPair`, [`permalinks.md`](permalinks.md#the-link-icon-and-every-copy)).
It ends an open item's head, every kind's, a document's block's head, where a one-ask item's is its
item's, and the head of an ask in a draft's Draft tab; stands last among a done line's actions, off
a phone, shown with them, and on a settled section's line ([`timeline.md`](timeline.md)); stands in
the head of an opened document (the item), an attachment, the handbook, the journal, the project
document, and on a phone a session log's view (its work item), the popover having none; and on a
plan task's row and a plan note ([`projects-screen.md`](projects-screen.md)). A click puts the thing's full link
at the start of the project's composer's field, drawn there as a chip, a second Discuss putting its
own before the first (`hooks/use-discuss.ts`), and shows the panel's Chat tab; in a draft it goes
to the definition chat, the first tab of the tab line, showing it where a document's tab shows. On
a phone it shows the Chat tab, a draft's Chat, every view taken off first. The field takes the
focus once nothing covers it, and the transcript goes to its end. The link is among the composer's
unsent words, which the browser keeps by the project (`chat/<project id>` in `pilot.unsent`,
[`ui.md`](ui.md)), so that a reload finds its chip where it stood (D171).

**The unread dot** (`useChatDot`) stands on the Chat tab, on a phone the
Chat tab at the bottom, while the list's `unread` says Pilot replied after the person last saw the
chat to its end, and this page does not show it at its end. At its end means the Chat tab shown, on a
phone no view over it, its transcript pinned to its end, and the page visible; there, while
the list says a reply is unread, the seen rule a project's chat shares with Chat's chats
(`useSeen`, `hooks/use-seen.ts`, keyed here by the project) marks the chat seen, by `useSeenMark`'s
mark (`PUT …/chat/read`), which writes the answer into the list, so a reply watched as it arrives
leaves no dot. A failed mark is made again once the chat is shown again. No other browser hears of
the mark: each drops its dot at its next read of the list.

***In the chat*** (`InChatButton`, `in-chat-button.tsx`), the chat icon and "In the chat", stands on
a block whose answer, or an action's Done, was given in the chat (`in_chat`,
[`timeline.md`](timeline.md)): in its head
before the time, the icon alone at 600px and below, and in a one-ask item's done line after the
answer, kept whole. A click (`hooks/use-in-chat.ts`) shows the panel's Chat tab, with
nothing quoted; in a draft it goes to the definition chat as Discuss does, and on a phone it shows
the Chat tab as Discuss does. The tab loads the chats before until the one holding the answer's
record, lets go of its end, and once that chat's stream has read to the record scrolls the person's
message of the turn that holds it, the latest at or before it, into the middle of the view, flashes
it and holds it there until the reader scrolls. On its way there the chat is not at its end, and so
not seen.

## Settings and metrics

| Setting | Default | |
|---|---|---|
| `BRAIN_MODEL` | `opus` | the model of every brain session, the chat's, a conversation's and every job's |
| `BRAIN_REASONING_EFFORT` | `xhigh` | their reasoning effort |
| `CHAT_CLOSE_TIMEOUT` | `CACHE_EXPIRATION_TTL`'s, 3300 | the seconds after its last turn ended at which an open project chat or conversation, or the open run of a chat on no project, with no turn in flight closes, by default the prompt cache's 55 minutes, the TTL within which a wait's run resumes its previous run's conversation ([`waits.md`](waits.md)); above 0 |
| `CREATE_REFUSALS_MAX` | 3 | the refusals of Create project the server sends an unattended draft's definition chats before it tries once more and then no more ([above](#create-at-an-unattended-drafts-turn-end)); above 0 |

The brain runs on one model and one effort, for the chat and every job alike, each a setting of the
deployment (D066): no chat and no task has its own, and the brain has no tool to change its own; it
starts sub-agents where it wants another model. Each stage's values set the first three
([`deployment.md`](../../../docs/deployment.md)), and `CREATE_REFUSALS_MAX` is the backend's default on both. The chat's counter is
`pilot_chat_handbook_changed_total{project}` (above).

## Testing it

The tests are in `backend/tests/services/` (`chat_service/`, `test_chat_close_service.py`,
`test_chat_read_service.py`, `brief/`, `test_session_scope.py`, the chat's use's
`test_project_chat_use.py` and what the project's uses share `test_project_uses.py`, and the brain's
start and the chat's Stop in `session_start/`, its follow-up turn in
`relay/test_relay_service_turn_end.py`), `backend/tests/api/test_chats.py` and `backend/tests/engine/views/test_views_chat.py`
(`TestChatView`); `backend/tests/support/chats.py` writes a chat's records. On the fake controller
([`controller.md`](controller.md)), a boxed create needs its cwd and each folder it writes on the
environment's tree, so a chat's start in the store needs a file under `/work/PilotProjects` and one
under the project's folder (`put_file`), or its create is `422`.

The browser suites are `frontend/tests/chat/` (`chat-tab/chat-tab.spec.ts` for a chat as it streams
to every viewer, `chat-tab/closed-chats.spec.ts` for the chats before it, over a tab, a project and a
reload, and a read that fails, `composer.spec.ts` for what the server takes, refuses and stops and the
words kept, `composer-box.spec.ts` for the box of a draft's and a new project's chat,
`discuss.spec.ts` for a thing's link from Discuss or a paste to the message sent, and the unread dot,
`in-chat.spec.ts` for *In the chat* into an earlier chat and on a phone, `steps.spec.ts` for a run of
calls and an agent's as the session streams them, and `cancel-ask.spec.ts` for an ask the chat calls
off), `tests/timeline/quotes.spec.ts` for a quote's chip outside the chat, and
`tests/projects/new-project.spec.ts`, `create-project.spec.ts` and `draft-panel.spec.ts` for the
definition chat.

How the chat's pieces are drawn, and what a press on one calls, is the unit tests', beside them in
`frontend/src/components/chat/`:

- **A chat in its column**: its day, its messages and its reply, on a phone too
  (`chat-section.browser.test.tsx`), the column under the composer (`chat-column.browser.test.tsx`)
  and a new project's empty chat (`chat-empty-state.browser.test.tsx`).
- **The project's chat whole**: before it has a chat to show (`project-chat-read.browser.test.tsx`),
  how far back it shows (`project-chat-reach.browser.test.tsx`), a message from its Send until its
  record (`project-chat-sent.browser.test.tsx`), and the message *In the chat* goes to
  (`project-chat-gone-to.browser.test.tsx`), its button in `in-chat-button.browser.test.tsx`.
- **The composer**: its box with its hint, its foot and its Stop (`composer.browser.test.tsx`), its
  field with the chips, a paste and the text as Send writes it (`chat-field.browser.test.tsx`), and
  its keys, its writes and an archived project's (`project-composer.browser.test.tsx`).
- **A person's message**: its bubble (`person-message.browser.test.tsx`), its words and an old
  message's quotes (`person-message-words.browser.test.tsx`).
- **A reply**: its texts and their fades (`reply.browser.test.tsx`), its steps with their icons, their
  spinner and their hold (`reply-steps.browser.test.tsx`), a run of them opened
  (`reply-steps-run.browser.test.tsx`), the cue's Thinking (`reply-cue.browser.test.tsx`), and its end
  with its copy (`reply-end.browser.test.tsx`), whose links are the full ones by
  `src/lib/permalinks-full.browser.test.ts`.

What a turn's records come to is in `src/lib/chat/`, and what keeps the chat at its end and marks a
reply seen in `src/hooks/use-sticky-bottom.browser.test.tsx`, `use-kept-line.browser.test.tsx` and
`use-seen.browser.test.tsx`.

The Playwright backends start every chat in the store environment of their own fake,
`playwright-store`, which `recordStore()` (`frontend/tests/support/chats.ts`) puts there, running
and exempt, and records as the store the backend's record names (`POST /api/projects/testing/environments`
with `store`), once per backend before its first test. `stock()` puts the store repo on its tree, on
every call, since the store's update's reset clears the tree
([`store-update.md`](store-update.md)), and `stocked()` says whether it is there. `chats.start(project, words, other?)` sends a message and answers
`{chat, session}` once the store's session works, and `chats.opening(project, folder?)` readies the
store for a message sent from the composer and answers a wait for its session; `ready(project,
folder?)` stocks the store and puts the project's folder on its tree, an open project's slug unless a draft's
`draft-<number>` is named, as `projects.makeDraft` answers it, so `ready(project, slug)` before
Create lets the setup start; the spec plays a turn with `controller.play` and `finish` on
`chats.store`. `send`, `working(session)`, `idle(project)`, `stop`, `seen`, `list` and `other(name,
handle)`, another person on a connection of their own, do what they say; `answer(project, block,
value, handle, {note, toolUseId})` records a person's answer as the chat's brain does, while a turn
of the open chat is in flight, through the record's testing route ([`projects.md`](projects.md)),
the place *In the chat* goes to, a draft's ask by `project.md/<local id>`. The `chat` page object
(`tests/support/page-objects/chat-page.ts`) reads the tab, its dot, the transcript and the composer,
its `box`, `hint`, `foot` and `runsOn`,
the field's chips (`chips`, `chipLabels`, `chipRemoves`) and its text as it stands there, a chip by
its name (`words()`, `expectWords()`; what Send writes of it is the record's; `fill()` replaces the
chips too, so a spec types after a Discuss with
`pressSequentially`), the stand-ins (`standIns`, `standInTexts`) and, with `watchMessages()`, the messages and the
stand-ins among them at each change of the page, and `acted('send' | 'stop' | 'read')` waits for
that write's success; the `definitionChat` fixture
is the same page object on a draft's chat in the timeline's place, which reads Create project's box
too (`createReady`, `createButton`, `createAsk`), and whose `create()` presses it and waits for its
success.
