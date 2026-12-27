# The engine

The engine keeps the record and the store's tree in step. Documents are born in the record, or
registered from a worker's file and published once it is read, with their caches; an agent's save
comes through the parse gate and is merged by ownership; the record's own writes are spliced into
the published text; and an event says what moved. It is a module of the Flask server,
`backend/app/engine/`, its services wired in `backend/app/services/container.py`. Every operation
writes in the caller's transaction, and nothing it emits is delivered before that transaction
commits.

| Service | Does |
|---|---|
| `DocumentService` (`documents.py`) | the births, a worker's registration and its read, `publish()`, the document's row lock, versions, the turn's end |
| `IngestService` (`ingest.py`) | an agent's save of a path of the tree, an item of Pilot's own closed by the save that writes its last open block's `done`; the faults of a text Pilot's own item is to be born with |
| `RecordService` (`record.py`, over its layers in `record_close.py`, `record_work_items.py` and `record_answers.py`) | a person's answer, Done, undo, Read, Reviewed; Finish's close and the archive question's; the switch's Yes; a work item placed, done and closed for good, and named for the claimed actions it does and the blocks it researches; a run's continuation released; the job after a close of an item of Pilot's own placed, and withdrawn by its Undo; a debrief's notice placed, and Pilot's lines on a debrief |
| `of_notice`, `stage_times` (`debriefs.py`) | the work items a debrief's notice carries or takes, and the time each one's stage took ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)) |
| `PlanService` (`plan.py`) | `plan.json`, rendered and saved; the deferrals without a home |
| `TreeService` (`tree.py`) | what a path names, the bytes it must hold, its tree hash; the manifest; each in the tree of its scope's projects, the store's or the file reads' ([`projection.md`](projection.md#hashes)) |
| `ViewService` (`views.py`) | `reference.json`, `timeline.json` and `chat.md` ([`chats.md`](chats.md)) |
| `References` (`references.py`) | the reference rows the reads look up, a kind's form, a cause's undo and a confirmation reason, kept for the process's life, each read on its code's first lookup ([`record.md`](record.md)) |
| `ClosedChats` (`closed_chats.py`) | a closed chat's or conversation's paragraphs in `chat.md`, kept with the id of its last record ([`chats.md`](chats.md)) |
| `AttachmentStore` (`attachments.py`) | an attachment's bytes, kept, read and deleted ([`documents.md`](documents.md)) |
| `AttachService` (`attachments.py`) | files a session copied from its environment, hung on an item as one batch, or a draft's on nothing ([`mcp.md`](mcp.md)); at Create project, the draft's copy and the draft's material hung on the opening |
| `EngineBus` (`bus.py`) | the events, one bus per process |

The grammar the engine reads is [`block-dsl.md`](block-dsl.md), the tree and its files
[`projection.md`](projection.md), the tables [`record.md`](record.md), and the sync between the
engine and the store's tree [`sync.md`](sync.md).

## Born in the record

Every document of Pilot's own is born in the record, published, before any agent edits it, with
version 1 cut, cause `born`; a worker's is registered (below):

- `bear_draft(project, text="")`: the draft, `project.md`, at New project
  ([`projects.md`](projects.md)).
- `bear_handbook(project, text="")`: the handbook, `handbook.md`, at Create project.
- `bear_journal(project, text="")`: the journal, `journal.md`, beside the handbook at Create
  project ([`documents.md`](documents.md#the-handbook-the-journal-and-the-project-document)).
- `bear_item(project, kind, title, session, text="")`: a prose item of Pilot's own, of any prose
  kind but the opening, which `session` added; its version is of that session. It takes the next
  `seq` under the project's row lock, and its path from the title. The title is written first into
  the text's front matter, one opened at the top where the text has none, unless the front matter
  gives a `title` already (`dsl.with_title`), so the text carries its title from birth. The
  brain's `add_item` bears one ([`mcp.md`](mcp.md)) once `IngestService.born_faults(project, text)`
  finds no fault in its text, which it reads as a save of it is read, the title rule and the
  record's facts included, with one fault more: a block whose `by` names a person, since a born text
  has no published one to hold that person's answer.
- `bear_opening(project, title, user, text)`: the opening, the words of the person who started the
  project, taken as written: at Create project, the first message to its definition chat. The record
  reads nothing from its text: it has no blocks, and its kind, title and caches stay as it was born.
- `bear_archive_question(project)`: the archive question, after a finish
  ([`projects.md`](projects.md)), of the kind `archive_question`, created by Pilot and by no
  session: "Archive the project?", one decision, `D1`, offering Archive and Keep. Its caller holds
  the project's row `FOR NO KEY UPDATE`, as a change of its standing does, and its `seq` is taken
  under that hold, the one every other birth's `next_seq` waits on. `bear_item` refuses its kind as
  it refuses the opening.

The births, and a work item's placing, take the Item's `seq` from
`DocumentService.next_seq(project)`, under the project's row lock until the transaction ends
(`lock_project(project)`, which `pilot-work`'s registration takes first to read its Session again,
[`mcp.md`](mcp.md)), so that items in one project take theirs one at a time. A work item has no
document:
`RecordService.place_work(project, session, title, plan_task_id=None, *, repo=None, trigger=None,
trigger_item_id=None, trigger_note_id=None, brief=None)` writes its Item, kind `work`, created by its own `session` and sharing its
id, on the plan's task when given (a task not in the plan is a `RecordNotFoundException`), and its
Work, `autopilot` the project's switch as it stands and `repo` the repository it is placed by, none
for one placed in an environment by name ([`sessions.md`](sessions.md)) and for a job, which has instead the `trigger` that started it and the Item that set it off,
`trigger_item_id`, where it has one ([`work.md`](work.md)), and `brief`, the brief a worker's run
`add_item` added keeps, whose file in the project's folder it tells the bus of before the timeline
([`projection.md`](projection.md));
`work_done(work_id, at)`, at its turn's end, a job's at its last, marks the Item done at `at`, by no
one, cause `turn_ended`, under the Item's row lock, and leaves one done already, as Finish's close
leaves it ([`sessions.md`](sessions.md)); it places no debrief's notice. A worker's run's notice is
placed at the end of the pass after its turn, `debrief_notice_after_pass(project, job)`, in the
caller's transaction, which holds the project's row exclusively: for the job after a worker's turn,
the notice of the run whose turn it followed, through `place_debrief_notice(project, work_item)`,
which the dev seed calls itself; `close_work`'s close for good of an open one places it too
(`_place_debrief_notice`). It is placed where the Work's debrief completes and no notice carries the
Work yet: an Item of the kind `debrief_notice`, created by Pilot, at the next `seq`, carrying that
debrief and the debriefs of its subject that do not complete and no notice carries, each Work naming
it; none in a finished or an archived project ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)). Each moves
`timeline.json`. `write_notable(work_id, text)` writes Pilot's lines on a Work's debrief, a later
write replacing them, under the project's row held exclusively, the row a notice's placing takes,
and moves `timeline.json` where a notice carries the Work; one with no debrief is refused, "it gave
no debrief".

A birth but the opening's refuses a text with a fault of its own (an unclosed fence, a body that is
no mapping, and the like) and then writes nothing. The opening's is never refused, whatever it
holds.

## A worker's registered document

A document a work item's session wrote in its environment and registered ([`mcp.md`](mcp.md)) has
no text until the end of the run that registered it ([`round-trip.md`](round-trip.md)):

- `register(project, session, source_path) -> Registration(item, minted)`: the document `session`
  registered from `source_path` already, else one minted at the project's next `seq`, under the
  project's row lock, so a path registered twice at once is minted once: a `review` (a text with no
  block keeps it), created by `session`, with no title, no text and no version, its source the
  session's environment and the path as given, its own path `inbox/<seq>-<slug>.md` from the
  file's stem (`inbox/<seq>.md` with no ASCII letter or digit in it).
- `awaits_read(item, document)`, and `awaiting_read()`, its twin as a query's condition: a
  registered document still open with no text and no failed read. Such a document takes no close.
- `publish_read(document, text, session_id)`: the file as the run left it, published as written,
  which gives the document its kind, title, summary and blocks from its text, and its file in the
  tree; then its version 1, cause `registered`, of that Session. `fail_read(document)` stamps
  `read_failed_at` and emits `ProjectChanged`: the document keeps no text, and closes with
  Reviewed as any document with no block.
- `wrote_back(document)` stamps `written_back_at`, and `refuse_write_back(document)`
  `write_back_refused_at`.

`IngestService.worker_version(project, content)` reads a registered file's bytes as a text of the
project's: its decoding's faults, its own and those against the record, in line order, outside the
title rule ([`block-dsl.md`](block-dsl.md)). A text with any fault is neither registered nor
published; `listed(faults)` says them as a worker reads them, `line N: …; …`.

## Publishing

`DocumentService.publish(document, text)` is the one write of a published text: an agent's merged
save and the record's writes both go through it. It refuses a text with a fault of its own, the
opening's excepted, which it never reads; it sets the published text, hash and time, and rebuilds
every cache in the same transaction:

- the document's blocks, rewritten in place by local id; a block the text lost is deleted with its
  options, and a block's options are rewritten only when they changed;
- for a prose item but the opening, its kind (a single block gives its kind, `confirmation` for a
  confirmation; several make it a `document`; with none it keeps its kind; an archive question keeps
  its kind whatever its blocks), its title, the text's
  alone and none while the text gives none, its task (`step`), `urgent`, its addressee (`for`) and
  its document's summary. The opening's text rebuilds nothing;
- for the draft, the project's name: its title, or none.

It validates nothing against the record and cuts no version. A publish that changes the published
text, an item's, the handbook's or the project document's, raises `ProjectChanged` (below), and a
registered document's first text gives it its file in the tree, with a `TreeHashMoved` for its path.

## The ingest

`IngestService.ingest(path, content, base_hash, environment, session)` takes the store's save of
`path`, from the tree's root: `base_hash` is the hash the sidecar last synced for the path, none
when it has none, and `session` the Session whose save it is, none when none is: in the store, the
brain session that held the project folder's write lock as the sidecar read the file
([`sync.md`](sync.md)). It answers an `Ingested`:

- `kind`: what the path names, `document`, `plan` or `view` (any read-only path, an attachment
  included);
- `content`: the bytes the file must now hold, none when the save already holds them;
- `hash`: the path's tree hash after the save, except for a held save of `plan.json`, which is
  answered with the save's own hash while the tree hash stays the rendering's;
- `stale`: whether the base hash was other than the path's tree hash when the save came; a save
  with no base hash is stale;
- `held`, and `faults`: what held the save, or what the merge put back or took out.

A save of a document runs in one transaction, under its project's row, then the row lock of the
session it is credited to, when it is one's, then the document's, the order a turn's end, a start,
a close and a tool call take them in, so that a save and its session's turn end are taken one after
the other. It holds the project's row shared, `FOR KEY SHARE`, which waits only for an exclusive
holder, never for another save; a save of an item of Pilot's own holds it `FOR UPDATE`, as a close
takes it, since the save may close the item (step 6), and so does a save of a draft's `project.md`,
which may write its title to the project's row:

1. The bytes are decoded. Bytes that are not UTF-8, and NUL, which PostgreSQL's `text` cannot
   hold, are replaced by U+FFFD with a fault at the line of the first; the answer carries the
   replaced text.
2. The save is stored as the document's ingest, with its session. A session given that has a Turn
   in flight and is not the one writing the document becomes the writer from now, which raises
   `ProjectChanged`: Pilot's dots show on the document. A save that lands after its session's turn
   ended is late: it makes no writer, and leaves the document's writer as it is.
3. The path's `parse` Save Errors go, in every environment: the save's faults replace them.
4. The text is validated against the record ([`block-dsl.md`](block-dsl.md)): every user's
   handle but a service user's, the plan's tasks and removed tasks, the confirmation reasons, the other projects' slugs,
   the published text's deferrals, and the title of a save Pilot makes of an item.
5. With any fault the save is **held**: a `parse` Save Error per fault, under the save's
   environment. The published text stays as it was, and the tree keeps the agent's save.
6. With none, the save is merged by ownership against the published text and the result
   published, with a `reverted` Save Error per fault the merge reports; the answer carries the
   merged text where it differs from the save. The `reverted` rows of earlier saves stand. A save
   of an item of Pilot's own, one a chat or a job added (`RecordService.pilots_own`) and no
   registered document, that writes the `done` of its last open block, every block answered after
   it and one open before it now `done`, closes the item (`RecordService.done_by_its_save`,
   D138): a `done` version cut, as Pilot's Done cuts one, and the item done at the save by Pilot,
   cause `settled`, with no job after it, consumed on the spot by the Session the save is credited
   to, so that it offers no Undo (D226), as a wait Pilot marks. A save no Session's took nothing,
   and the item it closes keeps its Undo. An answer of Pilot's alone closes nothing, and an item
   done already or of an archived project stays as it is.
7. A late save not held cuts its session's `turn` version at once, where the published text moved
   since the last version (`cut_turn_version`, below), and raises `ProjectChanged`: no turn's end
   is left to cut it, and the document's *Edited* time is the save's (D113). A held one cuts
   nothing. A document the turn saved can so take two `turn` versions of the one session, when the
   turn's end commits before the late save.

`project.md` is read as a draft while its project is one, and past Create project under the
handbook's rules ([`block-dsl.md`](block-dsl.md)): a person's answered block frozen, a dropped one
restored, and its `slug` read by nothing. The journal is read under the same rules, and no check is
made of which session saves it.

A save of the opening is never read: steps 4 and 5 pass it by, and the decoding's fault with them,
so it is never held. A save that differs from the published text, an undecodable one included, is
reverted whole, with one `reverted` fault: `the opening is the record's: the save is reverted`.

A path is held while a `parse` Save Error stands on it, in any environment, so held means that the
path's latest save was. A held document's tree hash is its ingest's, so a fix-up sent with the held
save's hash as its base is not stale. A held item shows as a concept, its text as last published,
and a save that holds an item or ends its hold raises `ProjectChanged`.

A save of `plan.json` takes the project's row lock, removes the path's `parse` Save Errors and is
parsed back into the plan's rows ([`projection.md`](projection.md)); a held one writes a `parse`
Save Error per fault and changes no row. A save of a read-only path stores nothing. Any other path
is refused with `RecordNotFoundException`.

`IngestService.write_down(paths)` is the manifest reconcile's ([`sync.md`](sync.md)): a held
`plan.json` among the paths the store is to write down is written down canonical, so under the
project's row lock its `parse` Save Errors go, in every environment, with `ErrorsResolved`.

## The record's own writes

`RecordService`'s writes each take the document's row lock first, so that a write and an ingest of
one document never interleave. Every close takes the project's row before it, so that it
serialises with Archive and reads the archive as it stands: an archived project's item takes no
close and no Undo (D012). An item's close takes the row `FOR UPDATE`, the lock order of the start
that places a continuation or a job, so that it serialises with Finish, with an Undo and with every
other close; a close in the draft holds it shared, as an Undo does, and the archive question's
close holds its document's row alone (below).
A write that touches the text splices it into the published text and publishes it, while the
path's latest save is held too: the tree keeps the agent's save then, and the next clean save's
merge carries the write to the file.

- `answer(document, local_id, user, answer, *, via=AnswerChannel.APP, note=None, to=None)`: a
  person's answer to a block, `deferred` with `to` naming a task in the plan or `plan`. It replaces
  the block's answer, Pilot's included. An answer to the one block of a one-ask item, an item with a
  single block, marks the item done, cause `answered`, at the answer's time. Outside the draft, a
  person's answer freezes its block against the agent's next saves ([`block-dsl.md`](block-dsl.md)),
  and so does an action's Done. An archive question takes `Archive` or `Keep` alone; its Archive is
  `ProjectService.archive_by_its_question`'s, which answers it and archives the project in one act.
- `done_action(document, local_id, user, *, via=AnswerChannel.APP, note=None, session_id=None)`: Done
  on an action without options, through the app or the chat; on a one-ask item it is the item's done
  as well. The chat's, in the brain's Session `session_id`, is refused on an action that is done
  already ("action A1 is done already"), so that it writes over no Done; the app's writes over the one
  an open item's action holds.
- `undo(item)`: clears a done prose item's mark while no session has taken its answers, its done
  cause offers undo and its project is neither finished (D028) nor archived (D012); a registered
  document's `written_back_at` and `write_back_refused_at` go with it, so that its next close writes
  it again; and the job its close placed, while it is still held before its brief, is withdrawn
  (below). An archive question offers none. A debrief's notice's Read it clears too (`_undo_read`),
  under the project's row held shared and then the notice's own, with no job to withdraw. On cause
  `answered` it also takes out the answer lines
  of the block the person answered, which unfreezes the block. It holds the project's row shared
  before the document's, so Finish and Reopen, which change the project's state under its row lock,
  never interleave with it, and locks that job's Session before it reads the item again, so that the
  job's brief, which consumes the item under that lock, and the Undo never both take effect.
  `offers_undo(item)` says whether `undo` would take the item now, by the same rule.
- `done(item, user, *, via=AnswerChannel.APP)`: Done on a document. A person's first answers
  every unanswered block that has a recommendation with it, `via: recommended`, and is refused
  while a block has neither an answer nor a recommendation, a claimed action not yet done among
  them, and a block Pilot's standing note differs on counted as one with none
  ([`timeline.md`](timeline.md#documents-and-reviews)); its cause is `marked`.
  Pilot's is refused while any block is unanswered, a claim counting only once its action is done
  ([`block-dsl.md`](block-dsl.md)); its cause is `settled`. Pilot's also takes a registered
  document of one block, whose item has its block's kind, once that block is answered, deferred, or
  claimed and done; a person's Done on one, and Pilot's on a one-block item of its own, stay refused
  by its kind, an action of its own closing at its block's `done` instead (step 6 of the
  ingest). Then a `done` version is cut and the item marked done.
- `read(item, user, *, via=AnswerChannel.APP)` on a notice and `reviewed(item, user, *,
  via=AnswerChannel.APP)` on a review: the item's mark, cause `marked`, the text untouched. On a
  debrief's notice, which has no text, `read` is a person's alone (`_read_debrief_notice`), under
  the project's row held exclusively and then the notice's own: done `marked` by them, no job after
  it and no session consuming it, Pilot refused ("Pilot reads a debrief's notice only on a member's
  word").
- `cancel(project, document_ids, user, operation)`: a person's Cancel on a run's documents
  ([`round-trip.md`](round-trip.md)). Each open one of `document_ids`, locked in id order, is marked
  done by `user`, cause `cancelled`, which offers no undo; the texts are untouched, no Version is
  cut, and like Finish's close it owes no write-back and continues nothing (`ENDS_RUN`). It refuses
  Pilot as the user and an archived project.
- `call_off(item, user)`: the chat's cancel of an ask Pilot added, on the word of the person `user`
  ([`mcp.md`](mcp.md)): an open decision, confirmation, question, action or document that a session
  of Pilot's own added (`pilots_own`), marked done at once by `user`, cause `cancelled`, which
  offers no undo. Its text and its blocks stand as they are; no Version is cut, no write-back owed,
  no job placed after it and no run ended, so it raises `timeline_moved` alone. It refuses, in this
  order, a work item, a wait or a debrief's notice ("a <kind> item is no ask"), an archived project, Pilot as the user
  ("Pilot calls off no ask on its own word"), a registered document, which its page's Cancel calls
  off, a notice ("a notice asks nothing, and takes its Read"), an item of any other kind or one no
  session of Pilot's own added ("it is no ask Pilot added"), and a done item.
- `close_work(project, work_id, user, operation, *, note=None)`: a work item's close for good, a
  person's Close or Pilot's, through `stop_work` or `add_item`'s `replaces` with its reason
  ([`work.md`](work.md#closed-for-good)), in the caller's transaction, which holds the project's row
  exclusively and the work item's Session, `stopped` or `failed` while its item is open, or as it
  stands where the item waits on its documents: the item done at once by `user`, cause
  `cancelled`, which offers no undo, its done at its turn's end written anew where it had one, and
  `note`, Pilot's reason, its Work's `done_note`. An open one has the debrief's notice its close
  places, no pass following it; one whose turn had ended has its notice from the pass after that
  turn, and the close places none. No document is closed, no job is placed and nothing continues
  its conversation. It refuses an archived project and a done item that waits on no documents
  (`close_refusal`): "it is closed for good" for one closed so and "it is done" for one done
  otherwise (`done_refusal`, which a Resume reads too), "its conversation has gone on" for one done
  at its turn's end that is not the latest run of its conversation, and "no document of its
  conversation is open" for one whose conversation has none open. `waiting_on_documents(db,
  run_ids)` gives the ids, among `run_ids`, of the workers' runs that wait on their documents, the
  timeline's `waiting_on_documents`: done at their turn's end, in a project not archived, on the
  two conditions `close_refusal` reads.
- `fold(project, item, folded)`: a person's fold of an open item on the timeline, or its unfold
  ([`timeline.md`](timeline.md)), taken on an item the timeline draws as a box of its own: a prose
  item but the opening, a worker's run, the setup's job, and a wait. The item's
  row is held and read again, so a close committed before it refuses the fold; one that stands so
  already is taken and changes nothing. It raises `ProjectChanged` alone, never `timeline_moved`,
  the store's tree holding no fold. It refuses an archived project and a done item; the caller
  refuses an item Pilot is working on. Every write of an item's `done_at` that closes it clears
  `folded` in the same `UPDATE` (`Item`'s validator, `backend/app/models/item.py`), so no close
  leaves a fold behind ([`record.md`](record.md)).
- `close_unanswered(project, user, at)`: Finish's close ([`projects.md`](projects.md)). Every open
  item of the project but the opening, which is never done, is marked done at `at` by `user`, cause
  `finished`, which offers no undo; the texts are untouched, and a registered document so closed
  owes no write-back and continues nothing. It takes the row lock of each open
  prose item's document first, in id order, so a write to one of them waits for the close or finds
  its item done.
- `close_archive_question(project, user, answer)`: the project's open archive question, if it has
  one, answered `Archive` or `Keep` by `user`, its done `answered`: the menu's Archive closes it as
  its Archive and Reopen as its Keep. It holds the question's document row alone, under the hold of
  the project's row its caller took `FOR NO KEY UPDATE`, so that a change that stops the project's
  sessions never takes the row `FOR UPDATE`, which a chat's send under way holds shared across the
  controller's call.
- `autopilot_yes(project, user)`: the switch's Yes ([`projects.md`](projects.md)), under the
  project's row held `FOR UPDATE`: the documents of the confirmations it answers locked in id order,
  the confirmations read again within them, and each answered `Yes` by `user`, `via: autopilot`,
  through `answer`, so each does what a person's answer does. `autopilot_may_take(project)` is the
  query of those confirmations, in timeline order: unanswered confirmation blocks of the project's
  open items whose reason does not ask under auto pilot. The head's count and the dialog read it.

**A claimed action** (D085) is an action of a registered document the pre-ruling pass answered
`Pilot does it`, `by: agent`, and whose `done` is not yet written: open, Pilot's, until then
([`block-dsl.md`](block-dsl.md)). An open action of an item of Pilot's own (`pilots_own`), one Pilot
hands to a work item, is claimed the same way (D224): the plan skill or the chat claims it, and the
`done` the job after the work's turn writes closes the item on its last open block (above, step 6),
so that it leaves the person's queue (PilotProjects' `rules/routing.md`). The work item that does it
is the record's, not only its note's: Pilot names the block in the `claims` of that work item's
`add_item` ([`mcp.md`](mcp.md)), the work item first and the claim after it, and each naming is a
Claim Assignment ([`record.md`](record.md)). `claimable(project, block_ids, operation)` checks the
named blocks before the work item starts, each document's row locked in id order after the
project's: a block of another project's item, or one its document lacks, is a
`RecordNotFoundException`; an item that is neither a registered document nor an item of Pilot's
own, is done or has not been read yet, a block that is no action or is answered, a claim not yet
done excepted, and a block named twice are refused. `give(project, work,
blocks)` writes one row each once the work item is placed. A block named again later keeps its
earlier rows, and the one whose work item has the highest `seq` stands (`claims.standing()`); a
claimed action whose rows are none has no work item named. `claims.claimed()` is the claim as a
query's condition on a block. A claimed action is held, Pilot's, through the run of its work item,
and the person's again once that run hands it back, its claim standing
([`round-trip.md`](round-trip.md)). The record takes a person's Done on it at any time: the item
routes refuse the app's controls on a held block before the record is reached
([`timeline.md`](timeline.md)).

**A researched block** is a block of a registered document the pass left open for a work item that
checks a fact its answer rests on, or for another task's work item already going whose change the
run that asked it needs before it resumes, named in the `researches` of that work item's
`add_item` or through `add_researches` ([`mcp.md`](mcp.md)), each naming a Research Assignment
([`record.md`](record.md)). `researchable(project, block_ids, operation)` checks the named blocks as
`claimable` does, under the same locks: a block with an answer, a claim's included, or a `done` is
refused, "block <id> of <path> is answered" or "… is done", of any kind; `research(project, work,
blocks)` writes one row each once the work item is placed, named at its Item's `created_at`, and
`research_going(project, work, blocks, at, operation)` one each for a work item already going,
named at `at`, refusing a block the work item names already, "it names block <id> of <path>
already"; that the work item is a worker's run in flight is its caller's check. The latest naming
stands, of namings at one instant the one whose work item has the highest `seq`
(`researches.standing()`, `backend/app/engine/researches.py`), and the block is held through that
work item's run as a claimed action is.

Each refuses with `InvalidOperationException`, its message saying why: Pilot as the actor of an
answer, an action's Done, Read, Reviewed or a Cancel, since Pilot answers in the file with `by:
agent`; any
write on a done item, but a close sent again (below); a blank answer; `deferred` without `to`, `to` without `deferred`, or a `to`
naming neither `plan` nor a task in the plan; an answer to an action without options other than a
deferral; Done on an action with options or on a block that is no action; Done on an item that is
not a `document`, Pilot's on a registered document of one block excepted, Read on one that is not
a notice or a debrief's notice, Reviewed on one that is not a review; any close of a registered document awaiting its
read ("its file has not been read yet"); any close of an archived project's item ("its project is
archived", D012); an answer but Archive or Keep to an archive question; undo of an item that is
neither a prose item nor a debrief's notice, is an archive question, is not done, has been consumed, was done by a cause that offers
none, or is of a finished or an archived project. A block the text does not have is a
`RecordNotFoundException`, and the opening has none, nor a registered document whose read failed:
an answer or a Done on either is refused so.

**A close sent again** is taken as done (D184): it returns, writing nothing, cutting no Version and raising
no event, before any refusal, the archived project's and the done item's included, where the done
item holds that close from the same person already. That is an answer through the app whose block
the published text holds `by` the person's handle with the same answer, note and `to`
(`answered_so`); an action's Done whose block holds the person's Done with the same note; and a
document's Done, a notice's or a debrief's notice's Read or a review's Reviewed through the app on an
item of that kind done by the person's own mark, cause `marked`. So a request a browser sends twice is not refused the
second time. Another answer or note, the same close by another person, and Pilot's, whose closes
are the file's, are refused as before; so is one through the chat, whose tool call would show in
the chat as a close given. `ProjectService.archive_by_its_question` takes Archive sent again on an
archive question the same way ([`projects.md`](projects.md)).

The close of a registered document by anything but Finish or a Cancel (`ENDS_RUN`), a one-ask
answer, an action's Done that closes it, Done or Reviewed, emits `WriteBackOwed` for the Session that
registered it while its text is owed to its file (`owes_write_back`, and `write_back_owed()` as a
query's condition). Once that Session's work item is done `turn_ended` and none of the documents it
registered is open or closed by Finish or a Cancel, and while the latest worker's run of its
conversation, by its Item's `seq`, is not closed for good (`closed_for_good`), the close also
releases its continuation (`_release`): the work item that continues
the run's conversation, placed through the port `Continuations` (the session start's
`continue_run`, [`sessions.md`](sessions.md)) with the message naming the files, and every
document of the run consumed by it, `consumed_at` and `consumed_session_id`, with
`ProjectChanged` ([`round-trip.md`](round-trip.md)). `retry_write_backs(continuation_id)`, in a
Resume of a continuation, clears `write_back_refused_at` on the documents it carries, each owed
again with its `WriteBackOwed`.

**The job after an item of Pilot's own.** A person's close of an item a session of Pilot's own
added, one whose Session Kind's surface is `pilot-store` (a chat's, a conversation's or a job's), places the job after
it in the close's transaction, through the port `Jobs` (`JobService.item_done`,
[`work.md`](work.md)): an answer that marks a one-ask item done, an action's Done that does, Done
and Reviewed. A close given `via` `chat`, which `pilot-store`'s `answer` and its `mark` with `for`,
on an item or on one action, record on a person's behalf ([`mcp.md`](mcp.md)), places none: the
chat's own turn carries the
ruling out (D139), and the item is consumed on the spot by the chat's Session, which the record of
a close through the chat names, so that it offers no Undo after it, as after a job's brief (D225).
Neither do a notice's Read, Pilot's own Done, its close at a save (above), Finish's close, a
registered document's close, an item a worker's session added, and the archive question and a
debrief's notice, which no session added. A notice's Read through the chat, which carries nothing out, keeps its Undo, as the
app's does, and so does Pilot's own Done through `mark` with no `for`. `close_starts_work(db, project, items)` reads these two
branches for the page, from the rows at each read (`close_starts_work` on a timeline entry,
[`timeline.md`](timeline.md)): an open item a session of Pilot's own added, but a notice, and a
registered document whose close would release its run's continuation; none while the project is
archived, and it sends no statement where nothing can be found. Every
close of an item holds its project's row `FOR UPDATE`, a close in the draft alone holding it shared.
The job's brief consumes the item, which takes its Undo ([`sessions.md`](sessions.md)). An Undo
before that, while the job is held behind the project's other jobs or by the pause, withdraws it
(`JobService.withdraw`): its Session `stopped` by no one, with no Turn, and its Item done at the
Undo, cause `withdrawn`, by no one, which offers no undo. An Undo that finds the job briefed
meanwhile is refused, the item consumed.

The writes but the close, which takes its caller's time, record their times to the second; they
trim every value and read a blank note as none.

## The turn's end

`DocumentService.turn_ended(session)` clears the writing session of every document `session` was
writing, cuts a `turn` version of each whose published text changed since its last version, its
`created_at` the clock's at the cut (`cut_turn_version(document, session_id)`, which a late save
calls too), and
returns the paths, from the tree's root and sorted, of those whose latest save is still held. It
raises `ProjectChanged` for each document it lets go, whatever the Session's state. The relay calls
it in the transaction that ends a turn on the controller's `result` frame, and in the one that ends
a turn its environment was stopped under ([`sessions.md`](sessions.md)). The paths it returns at the
`result` of a brain session's turn that leaves the Session `idle` are the server's follow-up turn
([`chats.md`](chats.md)); every other turn's end drops them. It reads no file: the documents a work
item's run registered are read once the transaction that makes the work item done commits
([`round-trip.md`](round-trip.md)).

## The bus

`EngineBus` is the container's singleton: `subscribe(callback)`, `unsubscribe(callback)` and
`emit(event)`. An event is delivered once the transaction that emitted it commits, and never if it
rolls back, to every subscriber, in the order the transaction emitted them; an event equal to one
already emitted in the transaction is delivered once.

| Event | Emitted |
|---|---|
| `TreeHashMoved(path, hash)` | when a path's tree hash moved: a birth, a publish, a save, an attachment hung; `timeline.json` when what it shows moved, a done mark or its undo, a project's transition and a work item's or a job's state moved or its environment or controller session set or cleared included; a brief's file at the placement of the worker's run that keeps it; `plan.json` when a save moved its rendering; `chat.md` when a record it shows is written, and at a chat's or a conversation's open and close |
| `DocumentModified(project_id, path)` | on every save of a document, held or published; the record's own writes raise none |
| `ErrorsRaised(project_id, path)` | on every held save |
| `ErrorsResolved(project_id, path)` | on a clean save after a held one, and when a held `plan.json` is written down |
| `ManifestChanged()` | when the set of syncing projects or their folders changed: a draft started from New project, a project created, archived or brought back ([`projects.md`](projects.md)), and the sync's testing endpoint |
| `ProjectChanged(project_id)` | when what the project's timeline, head or tab shows moved: with every `TreeHashMoved` of its `timeline.json` but one for a work item's or a job's state, environment or controller session alone (the work item's and the job's uses' `run_moved`, [`sessions.md`](sessions.md#a-sessions-use)); on a publish that changes the published text of an item, a record write on a held item included, of the handbook or of the project document; on a save that holds an item or ends its hold; on a save that makes its session a document's writer, on a late save that cuts its session's `turn` version, and for each document a turn's end lets go; on a save of `plan.json` that moved its rendering; on a pause, a resume, a join and a leave ([`projects.md`](projects.md)); on every move of one of its Sessions' state; on a chat's or a conversation's open and close ([`chats.md`](chats.md), [`conversations.md`](conversations.md)), and on a conversation's message whose send the controller failed, which moves its title on the timeline ([`conversations.md`](conversations.md#on-the-timeline)); on a registered document's failed read, and on a continuation released, which takes Undo from its run's documents ([`round-trip.md`](round-trip.md)). `ProjectEventService` sends it to the browsers ([`timeline.md`](timeline.md)), and it starts the project's notification reconcile ([`notifications.md`](notifications.md)) |
| `WriteBackOwed(session_id)` | on a close that owes a registered document's text to its file, and on a Resume that owes a refused one again; the write-back service hears it ([`round-trip.md`](round-trip.md)) |
| `WorkMoved(project_id, work_id)` | when what a work item's line shows of its Session moved: its state, its current line, its start, its error or its steps ([`work.md`](work.md)). `ProjectEventService` sends it with the work item's status |

## Testing it

The engine's tests are in `backend/tests/engine/`, the block DSL's in its package's `tests/`
with the corpus ([`block-dsl.md`](block-dsl.md)). Two fixtures of `backend/tests/conftest.py`
serve them: `engine_events`, every event the bus delivers during the test, and `fake_sidecar`, the
store's sidecar played against the sync routes ([`sync.md`](sync.md)): `save()` writes a file and
puts it, and `drain()` fetches what the change stream says moved. The bus delivers on a commit, so
a test reads events after committing through `scoped_session(container)` or a request context.
A save credited to a session is late unless that session has a Turn in flight: a test that saves as
a session and expects it writing calls `turn_in_flight(db, run)` from
`backend/tests/support/turns.py` first, and `end_turns(db, run)` ends its Turns as a turn's end
does.
