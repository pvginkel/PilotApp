# The record

Everything Pilot owns lives in PostgreSQL, the content of every document included. The store's
tree of Markdown and JSON files is rendered from it ([`projection.md`](projection.md)), and the
engine keeps the two in step ([`engine.md`](engine.md)). This page is the schema as built: the
models in `backend/app/models/` and the Alembic revisions in `backend/alembic/versions/`.

[Agents' side of the app](agents.md) has tables of its own beside the record, [in a schema of their
own](#agents-tables). No key leads from a table of one to one of the other, and no query goes across.

## The tables

**People and projects**

- `users`: a person who signs in, Pilot itself, or a service user, each a copy of [a User of
  Core's](../../core/docs/people.md) by its id. Core makes and changes them, and what is Core's of a row
  is written by the copying alone ([`core.md`](core.md#the-copy-of-cores-users)). Pilot is the one row of
  kind `agent`, with the handle `agent` and the name `Pilot`; it has no `subject`, email, avatar slot or
  `alarm_seen_at`. A person has a `subject` and an `avatar_slot`, each unique. A service user, kind
  `service`, the party a session outside Pilot calls as, has a `subject`, the service account of the
  Keycloak client whose credential it calls with, and no email, avatar slot or `alarm_seen_at`
  (`ck_users_service`). A handle is lower-case letters, digits and hyphens, unique, and `agent` is no
  person's. Two columns are this app's own. `join_calls`, the switch *Join projects started on my
  behalf*, is on by default and makes a person a member of every draft a call starts while it is on
  ([`projects.md`](projects.md)); it is on for Pilot's row and a service user's too, and read for a
  person alone. `alarm_seen_at`, none until an alarm push moves it, says when a person was last alerted
  of the conditions that alarm, and only moves forward ([`notifications.md`](notifications.md)).
- `followed_apps`: how far this app has come in the events of each app that it follows, `core` and
  `agents`: the number of the last event handled, `last_event`. No row of one until what it tells is
  taken as a whole ([the root's page](../../../docs/events.md#following-an-app)).
- `projects`: `number` (an identity, which names a draft's folder), `slug` (none while the project
  is a draft or adopted and set once it is opened, `ck_projects_unopened_slug`; lower-case letters,
  digits and hyphens, never starting with `draft-`), `name`, the state (`draft`, `open`,
  `finished`, `adopted`), `archived`, `autopilot`, `paused`, `unattended`, and the plan's `ticket`
  and `repo`.
  An adopted project stands for a group of work run before Pilot: its `adopted_group`, the group's
  key, set exactly while its state is `adopted` and unique (`ck_projects_adopted_group`), and it is
  archived (`ck_projects_adopted_archived`), born so by its one transition, `adopted`, its creator
  and that transition's the stage's service user's, with no member; that creator and that one
  transition are the adoption's to keep ([`collection.md`](collection.md#the-adopted-project)).
- `project_members`: a membership from `joined_at` to `left_at`; one open membership per user and
  project, and a rejoin is a new row; nothing makes Pilot a member. `notification_sent_at` is when
  the member's last pushes of the project's items were tried, taken or not, which the two seconds
  between their pushes read ([`notifications.md`](notifications.md)).
- `project_transitions`: each change of a project's state, archived flag, auto pilot switch, pause
  or unattended flag, with when and by whom ([`projects.md`](projects.md)); an adopted project's
  `adopted`, its one, which nothing follows; an unattended project's `unattended_on`, written by the
  call that started it at its draft's birth and never after.

**The plan**, which `plan.json` renders and is parsed back into

- `plan_tasks`: keyed by project and the agent's `task_id`, with `position`, `title`,
  `status_code` (`pending`, `in_progress`, `done`) and `task_number`, the number a `t<k>` id
  carries in decimal, null for an id of any other form, written with the row and never changed;
  `plan.json`'s `highest_task_number` is read from every task row of the project
  ([`projection.md`](projection.md)). A task is never deleted: a removed one keeps its row with
  `removed_at`, and loses its position.
- `plan_notes`: a note on a task, or on the plan itself with no task: the agent's `note_id`,
  `summary`, `content`, `created_at`, and `note_number`, the number an `n<k>` id carries in
  decimal, null for an id of any other form, written with the row and never changed; `plan.json`'s
  `highest_note_number` is the highest of a project's rows ([`projection.md`](projection.md)). A
  note is never deleted either: a struck one keeps its row with `deleted_at`. One open note per `note_id` and project; a note's task is of its own project.
  An id names one thing for good: a save may not bring a new note under a struck note's id, so a
  link to a note never comes to name another ([`permalinks.md`](permalinks.md)).
- `plan_note_references`: the blocks a note's `refs` name.

**The timeline and its documents**

- `items`: an entry on a project's timeline, numbered by `seq` from 1 within the project, of an
  item kind. The opening is a person's (`created_by_user_id`), and an archive question and a
  debrief's notice Pilot's, by no session; every other item was added by a Session
  (`created_by_session_id`; `ck_items_created_by`). A debrief's notice has no row beyond its Item's
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)). Its done is `done_at` with `done_cause_code`, and
  `done_by_user_id` when a user did it; `consumed_at` with `consumed_session_id` is a session
  taking its answers: a registered document's, the continuation of the run that registered it, from
  its placement ([`round-trip.md`](round-trip.md)); a wait's, the session whose `mark` closed
  it, at the close ([`waits.md`](waits.md)); and an item of Pilot's own's, the job after it at its
  brief, or at the close the chat's Session that recorded a person's close of it (D225) or the
  Session whose save wrote its last open block's `done` (D226) ([`engine.md`](engine.md)). `folded` is an open item folded on the timeline, the
  same for every member, false by default: no done item is folded (`ck_items_folded`, `NOT folded OR
  done_at IS NULL`), and every write of `done_at` that closes the item clears it in the same
  `UPDATE` ([`timeline.md`](timeline.md), [`engine.md`](engine.md)).
- `documents`: a Markdown file of a project's folder, `path` relative to the folder. A prose item's
  document shares its item's `id`, and its own columns are `summary` and, for a registered
  document, the source environment and path, both or neither, `read_failed_at` (its read at its
  run's end failed, so it has no text: `ck_documents_read_failed`), `written_back_at` (its closed
  text written to its file) and `write_back_refused_at` (that write refused by the controller, a
  document with a text not written back: `ck_documents_write_back_refused`). The draft
  (`project.md`), the handbook (`handbook.md`) and the journal (`journal.md`) are a project's
  documents instead, with `project_id` and `role_code` (`draft`, `handbook`, `journal`), one of each
  per project (`uq_documents_project_role`). A document holds two
  texts, each with its sha256 and time: `published_*`, the truth, and `ingested_*`, the agent's
  latest save with its session; a registered document has no published text until its file is read,
  and none after a failed read.
  `writing_session_id` with `writing_since` is the session whose turn is writing it.
  `ask_category_code`, a label, the labeller's, is the category of the asks it puts
  ([`collection.md`](collection.md#the-labels)).
- `document_versions`: a published text fixed, numbered from 1 per document, with its cause
  (`born`, `registered`, `turn`, `done`) and the session it is of, if any.
- `blocks`: an ask inside a document, unique by document and `local_id`, with what its text says:
  kind, `confirmation`, `because_code`, `proposal`, `default_value`, `check_text`, and the answer
  (`answer`, `answered_by_user_id`, `answered_at`, `note`, `via_code`, `done_at`,
  `deferred_to_task_id`); and `handed_at`, the server's and read from no text: when the block last
  came from Pilot's side to a person's to answer, none while it is Pilot's and none on one a
  person's from its put ([`round-trip.md`](round-trip.md#when-an-ask-became-the-persons)).
- `block_options`: a block's choices in order: `label`, `text` (none for a bare label),
  `recommended`. Deleting a block deletes its options.
- `save_errors`: a fault the engine holds against the latest save of a path, the path from the
  tree's root, under the Environment whose save raised it: `parse` (the save is held) or `reverted`
  (what the merge put back or took out), with its line and message.
- `attachments`: a copy of a file kept for the reader, never edited, at
  `attachments/<batch>/<filename>` of its project's folder: its bytes, `title`, `content_type`,
  `size`, `sha256`, and its source environment and path, which the draft's copy has none of,
  and `copied_at`; a file a session copied has that session (`created_by_session_id`), and its
  `filename` may hold slashes, a folder's file named by its path relative to the folder. Its
  bytes, `content`, are read and written through the engine's `AttachmentStore` alone: a loaded row
  never holds them ([`documents.md`](documents.md)). `item_attachments` hangs one on an item, in a
  position among the item's; a draft's material hangs on none until Create project hangs it on the
  opening, after the draft's copy ([`projects.md`](projects.md)).

**Sessions and environments**

- `environments`: a KubeCoder environment Pilot has touched, keyed by its environment id, as [the copy of
  what Agents has](agents.md#the-copy-of-an-environment), whose page says what such a touch is: its `name`,
  its `repo`, the environment's own repository, `owner/Name`, never one of the extras it declares, and
  its `last_state`, KubeCoder's word for its status, or `gone`. `as_of` is the number of the newest of
  Agents' events that the copy reflects, none for an environment that Agents never told of, whose name is
  its id. `halt_requested_at` is this app's own and no part of the copy. It says the halt file may be there:
  set before its write goes out, cleared once its delete is answered; while it is set and the file wanted,
  the file is written again at every tick ([`usage.md`](usage.md)).
- `lease_registrations`: a lease that this app holds at Agents, and the truth of it
  ([`leases.md`](leases.md)). Its `id` is the lease's at Agents too, one that can't be guessed. It is for
  a work item or a job, `work_id`, for a chat on no project, `standalone_chat_id`, or with neither for a
  store, at most one of each (`uq_lease_registrations_work_id`, `uq_lease_registrations_standalone_chat_id`,
  and for the stores `uq_lease_registrations_store` on the environment). `environment_id` is none until its
  start has saved the environment, and for a store until the record names it. `reason` is a line for a
  person, `strength` a Lease Strength, and `since` when what it is for was placed. One from the pool has
  `repo`, and `environment_name`, what its environment is to be named after, where its project has a slug.
  `ahead_since`, a chat's alone, says that a message to it is on its way. The sequence `lease_list_numbers`
  numbers the lists. All of it but the ids is worked out from the rest of the record, and written by the
  step that makes a list alone, and the mark by who sends the message.
- `sessions`: a run of a Claude Code conversation in one environment, none while its start has not
  provided one, for one project, but a run of a chat on no project, Session Kind `standalone`, which
  is for none (`ck_sessions_project`), of a session kind, in a state (`held`, `starting`, `running`, `idle`, `stopped`, `ended`, `failed`), the held
  ones indexed by `created_at`, the gate's order, and all of them (`ix_sessions_created_at`), the
  order a dashboard series finds them in before its range ([`dashboard.md`](dashboard.md#the-answers)):
  `controller_session` names its headless session at the controller and `conversation_id` its
  Claude conversation; `current_line`, a JSON object, says what its turn in flight is doing, and is
  null while none is ([`sessions.md`](sessions.md)). `token_hash` is unique, so a bearer token
  resolves to one session: the sha256 of the token its latest create carried, and of one no one
  holds before its first ([`mcp.md`](mcp.md)). `nudge_owed_at`, indexed where it is set, is when
  its nudge came to be owed: a hard stop, a turn's end on a `halted:` line, or a turn's end at the
  quota wall; none once the nudge's Turn goes out ([`usage.md`](usage.md)). `ended_at` is when it
  became `ended`, which only the close timer's close of a project chat, a conversation or a run of a
  chat on no project does ([`chats.md`](chats.md#the-close)). `(id, kind_code)` is unique, for a
  chat run's key.
- `work`: a work item, the extension table its Item and its Session share their id with
  ([`work.md`](work.md)): `project_id`, `session_kind_code` (`work` or `job`, never a Chat's),
  `trigger_code` (a job's Work Trigger; a worker's run has none) and `trigger_item_id` (an item of
  the same project, never the work item itself; a continuation's, the registered document whose
  close released it), `trigger_note_id`, the Pilot Note whose offer's taking placed the job, set
  exactly for trigger `offer_taken`, which then names no trigger item (`ck_work_trigger_note`), `repo`, the repository a worker's run is placed by (none for a job, nor for
  a work item placed in an environment by name, whose Session is there from its birth),
  `autopilot`, the switch's setting at its brief, and `retried_by_id`, the job a person's Retry of
  this failed or stopped one placed: only a job is retried, never by itself, by a job of the same
  project, and a job retries one at most (`ck_work_retried_by`, `uq_work_retried_by_id`); and
  `done_note`, Pilot's reason for closing a work item for good, the words `stop_work` or
  `add_item`'s `replaces` gave, set with its Item's `done_at` at that close and never changed, null
  for one a person closed, one done any other way and an open one ([`work.md`](work.md)); `brief`,
  the brief `add_item` gave a worker's run, as given, without the server's lines its first Turn has
  after it, set with the Work and never changed, which only a worker's run has (`ck_work_brief`),
  that only a run `add_item` or the testing route started has one, never a later run of its
  conversation, being the server's ([`projection.md`](projection.md)); and `debrief`, the stage session's own
  account of how its run went, set once with its `debrief_entries` and never changed, which only a
  worker's run has (`ck_work_debrief`), that a Work has entries exactly when it has a debrief being
  the server's ([`progress-and-debrief.md`](progress-and-debrief.md#its-debrief)); `debrief_subject` and `debrief_completes`, the
  subject the debrief names and whether it completes it, given with it and never changed, none on a
  debrief given before they were taken; `debrief_figures`, the loop's figures as the workflow gave
  them with the debrief, never changed; and `debrief_notable`, Pilot's lines on the debrief, which
  the pass after its turn writes and a later write replaces ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice));
  none of the four without a debrief, and a debrief that does not complete naming its subject
  (`ck_work_debrief_fields`); and `debrief_notice_id`, the debrief's notice that
  carries the debrief, set once at the notice's placing, beside `debrief_notice_kind_code`, that
  Item's kind, so that the key to `items (id, kind_code)` reaches a debrief's notice alone, and only
  on a debrief with its `debrief_completes` (`ck_work_debrief_notice`); that the notice is of the
  Work's project and carries one subject is the server's
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)). `ix_work_debrief_uncarried`, on `(project_id,
  debrief_subject)` where a subject is named and no notice carries it, serves a completing done's
  read of its subject's debriefs. Its keys
  reach its Item and its Session through the one project. A `work`-kind Session may stand with no
  `work` row, as the seed's idle session and a testing project's do.
- `claim_assignments`: a claimed action given to a work item, the `work` and the `block`, both the
  key, one row each time a work item is named for the block; never changed, and of a block's rows
  the one whose work item has the highest `seq` stands ([`engine.md`](engine.md)).
- `research_assignments`: a block a work item checks a fact for, or whose run's resume waits on
  that work item's change, the `work` and the `block`, both the key, indexed by `block`, one row
  each time a work item is named for the block, in its `researches` or through `add_researches`
  while it is already going ([`mcp.md`](mcp.md)), and `named_at`, the naming's time, an
  `add_item`'s its work item's Item's `created_at`; never changed, and of a block's rows the one
  with the latest `named_at` stands, of namings at one instant the one whose work item has the
  highest `seq` ([`engine.md`](engine.md)).
- `progress_steps`: a step of a work item's list, as its run publishes it ([`progress-and-debrief.md`](progress-and-debrief.md#its-progress)),
  the `work` and the step's `code` the key: `label`; `position`, its place in the list, from 1
  (`ck_progress_steps_position`), unique in the work item's list (`uq_progress_steps_work_id_position`),
  which is checked at the commit, so that a replace reorders a whole list in its transaction;
  `state_code` (`pending`, `active`, `done`); `started_at`, which an `active` or `done` step has
  (`ck_progress_steps_started`); and `ended_at`, set exactly while it is `done`
  (`ck_progress_steps_ended`); and `why`, the short line the run gave with the step, `kind_code`,
  the kind it gave it (`step_kinds`), and `marked`, its mark, each as the last list gave it, none
  where it gave none; and `listed_ahead`, the server's, written with the step's first start:
  whether it stood pending on the list before it began, none before it begins and where that is
  unknown. That the positions run without a gap, the code's, the label's, the why's, the kind's,
  the conversations' and the list's limits, and that only the work item's own session writes it
  are the server's checks at the call ([`mcp.md`](mcp.md)).
- `step_transcripts`: a step's naming of a conversation that did its work, its `work`, its `code`
  and `session_id`, Claude Code's id of the main thread, the key, deleted with its step (`ON DELETE
  CASCADE`). It holds no transcript's id: a read joins `transcripts` on the session id and no
  `agent_id` (`names_main_thread()`, `backend/app/models/step.py`), and finds none until a
  collector has published the thread. `ix_step_transcripts_session_id` serves the placement of a
  round under a continuation ([`collection.md`](collection.md#a-launch-of-pilots)).
- `step_timings`: a finished step of a work item's run, kept whatever becomes of the list, no key
  reaching a progress step from it ([`mcp.md`](mcp.md)): its `work`, `kind_code`, `ended_at`,
  `duration`, whole seconds from 0 (`ck_step_timings_duration`), `listed_ahead` and `marked`. One a
  run's `set_progress` left has its step's `code`, a code of a work item timed once
  (`uq_step_timings_work_id_code`); a seeded one has the seed's `key` and no mark
  (`ck_step_timings_seeded_marked`), and none has both or neither
  (`ck_step_timings_code_or_key`). `repo` is its work item's (below); a keyed one has one
  (`ck_step_timings_seeded_repo`), and a repo has one timing of a key (`uq_step_timings_repo_key`,
  over the keyed rows). A kind's last timings by their end, those listed ahead and those not apart,
  are read through `ix_step_timings_kind_code_listed_ahead_ended_at` and, in one repo,
  `ix_step_timings_repo_kind_code_listed_ahead_ended_at`, both ending on `id`, which orders two
  timings of one instant.
- `debrief_entries`: an account in a work item's debrief, as the workflow gave it, written with the
  `work` row's `debrief` at its one call and never changed, the `work` and its `position`, its place
  in the order given from 1 (`ck_debrief_entries_position`), the key: `section`, `round` (1 or more,
  `ck_debrief_entries_round`), `role`, `duration` in whole seconds (0 or more,
  `ck_debrief_entries_duration`), `words` and `passed`, at most one of them
  (`ck_debrief_entries_result`), and `why`. Every value is stored and shown as given and read for
  nothing else; that the positions run without a gap and the text's limits are the server's checks
  at the call ([`mcp.md`](mcp.md)).
- `clarification_runs`: the role of a work item that puts a pre-ruling pass's questions to the
  writer, sharing its id with its `work` row: `pass_id`, the pass's job, one run a pass
  (`uq_clarification_runs_pass_id`), never the run itself (`ck_clarification_runs_pass`); and
  `reply`, the run's turn's final text, with `replied_at`, set together
  (`ck_clarification_runs_reply`) ([`round-trip.md`](round-trip.md)).
- `turns`: a message sent to a session and the reply it produced, numbered by `seq` from 1 within
  the session: its `message`, what was sent; its `author_user_id` (none for the server's own, such
  as a start's brief) and its `words`, the person's own, verbatim with their links or quote tags, which a
  Turn has exactly when it has an author, its `message` ending with them; the item or the block it
  quotes (one at most, only on a Turn with words; a quoted block's removal clears the key;
  `ck_turns_words`; a file quoted by its path stays in the words alone), `started_at`, `ended_at`,
  the `error` of a turn that failed, and its own `cost`, from its `result` line, `numeric`, in US
  dollars ([`usage.md`](usage.md)); and `cause_code`, why Pilot sent it, its Turn Cause, given at the
  write and never changed: `person` exactly on a Turn with an author (`ck_turns_cause`)
  ([`sessions.md`](sessions.md#a-turns-cause)). `started_at` is indexed (`ix_turns_started_at`),
  for a dashboard series' Turns before its range.
- `token_counts`: the tokens of one Token Kind a Turn used, `tokens`, summed over every model its
  run called, the turn's own: one per turn and kind, of the four kinds within none (`input`,
  `cache_write`, `cache_read`, `output`, `ck_token_counts_kind`), never negative
  (`ck_token_counts_tokens`), written as the turn's `result` line is recorded
  ([`usage.md`](usage.md)).
- `holds`: a period in which Pilot kept one Session from running for one reason outside it: the
  `session`, `kind_code`, its Hold Kind (`week_halt`, `five_hour_halt`, `pause`, `store_update`,
  `outage`, `slot`, `queue`, `conversation`), `started_at`, and `ended_at`, none while it holds and
  never before its start (`ck_holds_period`). A Session has one open at a time
  (`uq_holds_open_session_id`). Written by the server alone. What becomes of a start's environment is
  decided from them: from a held one's open one whether it is kept up, and from the last one of a
  pause or a usage halt, an ended one too, whether its tree is made afresh once more
  ([`sessions.md`](sessions.md#the-holds)).
- `chats`: a project's chat, sharing its id with its Session, one of kind `chat` of the same project
  (`session_kind_code`, held `chat`): its kind, `definition` or `project`, and its close,
  `closed_at` and `close_cause_code` (`timeout`, `created`, `finished`, `reopened`, `archived`, never
  `ended`, `ck_chats_close_cause`) set together (`ck_chats_close`). A project has one chat open at a
  time (`uq_chats_open`) ([`chats.md`](chats.md)).
- `conversations`: a session outside Pilot's conversation with a project's brain, sharing its id
  with its Session, one of kind `conversation` of the same project (`session_kind_code`, held
  `conversation`): `caller_environment_id`, the Environment it was opened from, indexed for a
  caller's list; `caller_session`, the name of the session that opened it there, null where the
  call named none, an empty one stored as null; and its close, `closed_at` and `close_cause_code`
  (`ended`, `timeout`, `finished`, `reopened`, `archived`, never `created`,
  `ck_conversations_close_cause`) set together (`ck_conversations_close`). Who opened it is its
  first Turn's author, which no column holds, and a project has several open at once
  ([`conversations.md`](conversations.md)).
- `chat_reads`: a person's place in a project's chat, one per user and project, `read_at`.
- `effects`: a change a session's tool call made to the record, of the Turn the call ran in and
  placed by that Turn's `server` record (`record_id`), with `at`: its kind (`added`, `answered`,
  `marked`, `stopped`, `finished`, `attached`, `registered`) and what it changed, an item for
  `added`, `marked`, `stopped` and `registered`, an attachment for `attached`, a block for
  `answered`, set null when the merge deletes a draft block, and nothing for `finished`
  (`ck_effects_names`) ([`mcp.md`](mcp.md)).
- `writer_questions`: the pre-ruling pass's question to a registered document's writer about one of
  its blocks: the pass's Turn, the Block, the `question` verbatim and `asked_at`; one per block
  (`uq_writer_questions_block_id`).
- `pilot_notes`: Pilot's note on an ask a person answers, written through `note`
  ([`mcp.md`](mcp.md)): its item, its Block, none for the item as a whole, the Turn that wrote it,
  `text`, `suggested_answer`, `suggested_note` and `offer`, one or more of the four and on the item
  as a whole `text` alone (`ck_pilot_notes_holds`, `ck_pilot_notes_on_the_item`), `created_at`,
  `withdrawn_at`, and `offer_taken_at` and `offer_taken_by_user_id`, set together once a member
  takes its offer, on a note with one (`ck_pilot_notes_offer_taken`). A place's standing note is
  its latest, the highest `id`, unless withdrawn; a replaced one is kept. That its Block is of its
  item is the server's check, which no key holds.
- `send_alerts`: Pilot's alert on a prose item for what its Send starts, written through `alert`:
  its item, `awaits_block_id`, a Block of another item of the project, the Turn, `text`,
  `created_at` and `withdrawn_at`; an item's standing alert is its latest unless withdrawn.
- `session_records`: every session's list, chat and work alike, in one table, numbered by `seq`
  from 1 within its session without a gap, which its writer holds under the session's row lock:
  `kind_code` (`claude`, `result`, `send`, `server`), the `payload`, its turn (`turn_id`, a turn of
  its own session), and `at`. A `claude` or `result` record is a line or the end of the controller
  session's raw stream: it falls in a turn and carries its `controller_session` and `raw_offset`,
  which no other kind has. A `claude` payload is never a `stream_event` line. A `send` has no
  payload, its words and author being its turn's (`words`, `author_user_id`), and a turn has one at
  most; every other kind has a payload.

**Chat's chats** ([`standalone-chats.md`](standalone-chats.md)), on no project

- `standalone_chats`: a chat, `kind_code` `environment` or `pilot`, set at its first Send and never
  changed; a chat in an environment's `environment_id` and `cwd`, the environment it is bound to and
  its folder, which a chat with Pilot has neither of (`ck_standalone_chats_binding`), its binding
  moved by a pick, the bind back and the store's switch; `model_code` and `reasoning_effort_code`,
  values of Model Family (`sonnet`, `opus`, `fable`) and Reasoning Effort (`low`, `medium`, `high`,
  `xhigh`, `max`), set at its first Send; `conversation_id`, the Claude conversation of the first of
  its runs to come up, set once; `title`; `created_at`; and `last_message_at`, its latest message's
  send, the list's order (`ix_standalone_chats_last_message_at`). A chat is never deleted.
- `standalone_chat_runs`: a run of a chat, the extension table its Session shares its id with,
  `session_kind_code` `standalone` (`ck_standalone_chat_runs_session_kind`) so that its key reaches
  `sessions (id, kind_code)`; `standalone_chat_id`, and `closed_at`, set once at its close. A chat
  has at most one open run (`uq_standalone_chat_runs_open`); its runs go in their Sessions'
  `created_at` order.
- `standalone_chat_reads`: a person's read mark in a chat, `read_at`, one per person and chat, kept
  across its runs; that its user is a person is the server's to keep.

**The transcripts** ([`collection.md`](collection.md)), a collector's publications, which no key
reaches a person or a member from

- `transcripts`: a Claude Code conversation as one file on the fleet's home records it, a main
  thread or one sub-agent's thread, unique by `session_id`, Claude Code's id of the main thread, and
  `agent_id`, the sub-agent's, none on a main thread, which counts as a value
  (`uq_transcripts_session_id_agent_id`). A sub-agent's thread has `main_id`, empty until its main
  thread is held, its `agent_type` and `description`, `spawned_by_tool_use_id`, the name its record
  gives its spawning call, and `spawned_by_id`, the Tool Call of that name once a thread of its
  conversation holds it, emptied when that Tool Call goes; a main thread has none of them
  (`ck_transcripts_main_thread`). `working_directory`, `repository_id`, and on a main thread alone
  `environment_id` (`ck_transcripts_environment`) and `adopted_project_id`, the adopted project of
  the group its last labelling named, none where it named none
  (`ck_transcripts_adopted_project`). `file_size`, `file_modified_at`, `collected_at`, the server's
  time, and `read_under_id`, the collector's Component Version, are its last publication's;
  `replayed_size`, `bigint` as `file_size` is, the file's size at its last whole one, at most
  `file_size` (`ck_transcripts_replayed_size`). `labelled_under_id` is the labeller's own version
  that wrote its labels, held whole, a Component Version of the Component `labeller`, and
  `records_stamp` the stamp the labeller handed back with them, of all it read for them besides the
  file; a publication with no labelling keeps the version and leaves no stamp, and a stamp has a
  version (`ck_transcripts_records_stamp`) ([`collection.md`](collection.md#the-labels)). No key
  holds `read_under_id` or `labelled_under_id` to its Component: the publication's write names it.
  `first_call_at` and `last_call_at`, caches, are the `completed_at` of its first and its last Call
  by `position`, both none while it has no Call; `first_call_at` is indexed
  (`ix_transcripts_first_call_at`), for a dashboard series' conversations before its range.
- `launches`: a run of Claude Code on a main thread, as its transcript's file shows it, from the
  file's first line with a time, the first such line after a cost line, or where a line names
  another version of Claude Code than the run's
  ([`collector.md`](collector.md#a-transcripts-facts)): `started_at` its first line's time and
  `ended_at` its last's that carries one, the open run's the last so far; and Pilot's own two,
  `session_id`, the Session that ran it, and `turn_seq`, that Session's Turn that started it, a Turn
  of that Session by its key, never without the Session (`ck_launches_turn`), each set by the
  placement ([`collection.md`](collection.md#a-launch-of-pilots)), once for a Launch a Turn
  started. `sessions.conversation_id` is
  indexed for it (`ix_sessions_conversation_id`). Its label is `work_unit_id`, the lowest Work Unit
  it carried out.
- `component_versions`: a released version of one Component, unique by both, with `released_at`;
  `launch_components`: one Launch's use of one, one version of each Component a Launch
  (`launch_id`, `component_code` unique).
- `prompts`: an input a Launch received, `received_at`, `source_code` and `characters`, carrying its
  Launch's Transcript; `hook_runs`: a hook command's run at the end of a Prompt's run, `command`,
  `duration_ms`, `failed` and `prevented_end`.
- `compactions`: a compaction of a Transcript's context, `at`, `trigger_code`, `tokens_before`,
  and `tokens_after` and `duration_ms` where the version records them.
- `calls`: a request a Transcript made to the model, with its response: `message_id`, unique in its
  Transcript; `position`, its place among its Transcript's Calls from 1, unique in it and checked at
  the commit (`uq_calls_transcript_id_position`), so that a publication moves Calls up or down in
  its transaction; its `prompt_id`, `predecessor_id` and `compaction_id`, each of its own
  Transcript; `sent_at`, `completed_at`, `model_code`, and `requested_model_code` only where it
  differs (`ck_calls_requested_model`); `effort`, `stop_reason_code`, `thinking_tokens`, a part of
  the output's, `attributed_skill`, `attributed_plugin` and `miss_cause_code`; and its tokens, a
  column per Token Kind nothing is within, required, 0 where the file gives none:
  `input_tokens`, `cache_write_5m_tokens`, `cache_write_1h_tokens`, `cache_read_tokens` and
  `output_tokens`; `context_tokens`, the sum of the input and cache kinds', a generated column
  PostgreSQL stores; and the caches the publication derives ([below](#the-caches)): `cost`,
  `waited_seconds`, `rewind`, `cache_miss`, `past_ttl` and `launch_id`, the Launch it was made in,
  set null when that Launch goes (`ix_calls_launch_id`). `completed_at` is indexed, a plain B-tree
  (`ix_calls_completed_at`), for the dashboard's reads bounded in time, a quota week's among them;
  not a BRIN index, the rows lying in no time order on disk. Its labels are `wait_cause_code`,
  `call_class_code`, `avoidable_kind_code` and `segment_position`, the Segment it falls in by that
  Segment's place, under a key to `segments (transcript_id, position)` checked at each statement, so
  that a Segment a Call names cannot go.
- `prices`: a rate in US dollars per million tokens for one Model and one Token Kind nothing is
  within (`ck_prices_kind`), from `effective_at` on, with `above_context`, the context size in
  tokens from which it applies, none for the base rate; unique by the four, a none counting as a
  value. Its rows are the price file's: one is added and none is changed or removed
  ([`collection.md`](collection.md#a-calls-cost-and-caches)).
- `tool_calls`: a call of one tool a Call requested, with its result, carrying its Call's
  Transcript, its `tool_use_id` unique in it: `tool_code`, `first_argument`, `requested_at`,
  `returned_at`, `failed`, `exit_code` where it was not 0 (`ck_tool_calls_exit_code`),
  `interrupted`, `denial_kind_code`, `hook` only on a failed call
  (`ck_tool_calls_denied_by_hook`), `result_characters` and `saved_characters`. Its labels are
  `command_class_code`, `effect_kind_code` and `effect_subject`, the id of what that change touched,
  a card's or a fieldnote's, only with a kind (`ck_tool_calls_effect_subject`).
- `events`: an occurrence on a Call at one moment that no other table records, `kind_code`, `at`
  and `detail`, never of the ten kinds a Compaction, a Call, a Tool Call or a Hook Run records
  (`RECORDED_ELSEWHERE`, `ck_events_kind`); `context_parts`: a part of what a Call carried that no
  earlier Call of its Launch did, `kind_code`, `name` and `characters`. On both, `labelled` says
  whether the row is a label the labeller gave rather than one the collector read off the file,
  false by default, so that the collector's rows and the labeller's stand apart under one Call.
- `repositories`: a git repository the fleet works in, by the unique `name` of its checkout.
- `walks`: a walk of the collector's over the fleet's home, `ended_at` when the server took its
  end, the latest 20 kept ([`collection.md`](collection.md#a-walks-end)).

A Launch's delete takes its versions and Prompts, a Prompt's its Hook Runs, a Call's its Tool
Calls, Events and Context Parts, and a Tool Call's its Rule Breaches, Test Runs, CI Waits and File
Edits (below); nothing follows a Transcript's, which no publication deletes.

**The labels** ([`collection.md`](collection.md#the-labels)), the workflow's labeller's: what it
recognised in a Transcript and in the run records. A Work Unit, a Test Suite, a Test and a CI Build
are written by their keys and stay at a relabel, since no one Transcript's labels own them; every
other row here, and each label column above, is a label of one Transcript's, replaced with its
labels.

- `work_units`: a piece of work at any level the Work Unit Kinds declare, by the labeller's unique
  `key`, the same at every relabel: `kind_code`, `title`, `variant`, `role`, `round` (1 or more,
  `ck_work_units_round`), `outcome_code`, `rework_kind_code`, `started_at`, `ended_at`, `card`, and
  `occasioned_by_id`, the unit it was done for. `part_of_id` is the unit it sits in, beside
  `part_of_kind_code`, that unit's kind, set together (`ck_work_units_part_of`): the key to
  `work_units (id, kind_code)` cascades a kind the outer unit takes, and the key to
  `work_unit_kind_nestings (inner_code, outer_code)` lets a unit sit only where a nesting pairs the
  two kinds, both deferrable so that a write that gives units other kinds checks them once its units
  stand. No unit is part of or occasioned by itself (`ck_work_units_not_itself`); through others,
  the writer's to keep. `started_at` is indexed (`ix_work_units_started_at`), for a dashboard
  series' units before its range.
- `work_unit_measures`: a figure the labeller read for one Work Unit, of one Unit Measure, its
  `amount` `numeric` in that measure's unit, the unit and the measure the key; written with its
  unit.
- `segments`: a stretch of one Transcript classified by what it was doing, `kind_code`, at
  `position` among the Transcript's Segments from 1 (`ck_segments_position`), unique in it, which
  its Calls name; that the positions run 1 to their number and cover the Calls in order is the
  writer's.
- `rule_breaches`: one Rule a Tool Call broke, the two the key, deleted with the Tool Call.
- `test_suites`: a suite of tests a project can run, by the labeller's unique `code`, with its
  `name`; `tests`: a test case, its `name` unique in its suite.
- `test_runs`: a run of one Test Suite on one tree by exactly one of a Tool Call, a Work Unit and a
  CI Build (`ck_test_runs_runner`): `started_at`, `ended_at`, `passed`, `tests` and
  `retries_allowed`, how often a failing test is tried again, neither negative
  (`ck_test_runs_counts`). `transcript_id` is the Transcript whose labels carry it, on every run: a
  Tool Call's run its Tool Call's, held by the key to `tool_calls (transcript_id, id)`, which takes
  the run with the Tool Call, and a Work Unit's the Transcript whose labels gave it
  (`ix_test_runs_transcript_id_tool_call_id`).
- `test_failures`: a Test that failed at least one attempt in one Test Run, `attempts` (1 or more,
  `ck_test_failures_attempts`) and `flaky`, whether a later attempt passed; it carries its run's
  `suite_id`, so that two keys hold its Test to that suite, and goes with its run.
- `ci_builds`: a Jenkins build a Tool Call waited on, or a pipeline it triggered that the wait
  followed, unique by `job` and `number` (1 or more, `ck_ci_builds_number`): `commit_sha`, the hash
  the wait's command named, `queued_at`, `started_at`, `ended_at`, `result_code` and `deployed_at`,
  when the deploy it triggered finished; `ci_waits`: one Tool Call's wait on one CI Build, the two
  the key, deleted with the Tool Call.

**The commits and the files** ([`collection.md`](collection.md#commits-and-file-edits)), the work
a Tool Call did in a Repository, as its call showed it and as the Repository's history gives it

- `commits`: a git commit in a Repository, one a Tool Call made, `tool_call_id`, or one no
  Transcript made, which the Repository's history alone gives: `subject`; `sha`, the hash as the
  call showed it, abbreviated or whole, or none, until the Repository gives it whole, unique in its
  Repository; and `made_at`, its author's time, and `lines_read_at`, when its File Changes were
  read, set together and only with a hash (`ck_commits_read`)
  ([`collection.md`](collection.md#a-repositorys-commits)). A Commit has a Tool Call or a
  `lines_read_at` (`ck_commits_source`): the key sets a read one's `tool_call_id` none when its
  Tool Call goes, and the publication deletes one no read completed first, finding a Tool Call's
  through `ix_commits_tool_call_id`.
- `files`: a file in a Repository by its `path` within the checkout, unique in it, made the first
  time a File Edit or a File Change names it and never removed; a file that moved is two. Its label
  is `class_code`, its File Class, none until it is classed
  ([`collection.md`](collection.md#the-files-classes)); `ix_files_unclassed`, a partial index over
  the Files with none, serves the walk's read of those that wait.
- `file_changes`: a change one Commit made to one File, `lines_added` and `lines_removed`, neither
  negative (`ck_file_changes_lines`), deleted with its Commit; it carries `repository_id`, under keys
  to `commits (id, repository_id)` and `files (id, repository_id)`, so that its Commit and its File
  are of one Repository.
- `file_edits`: an edit of one File by one Tool Call, a successful Edit or Write, `lines_added` and
  `lines_removed`, neither negative (`ck_file_edits_lines`), the two the key, deleted with the Tool
  Call. Its File may be of another Repository than its Transcript's.

**The waits** ([`waits.md`](waits.md))

- `waits`: a wait, the extension table its Item shares its id with, both kinds in one table, its
  `kind_code` its Item's, carried so that its key reaches an item of the same kind and its checks
  read it (`ck_waits_kind`): a timed wait's `due_at`, a card wait's `cards` and `states`, text
  arrays of one name or more, exactly one kind's (`ck_waits_halves`); and `done_note`, the brain's
  words at a close through `mark`, null while the wait is open and after Finish's close, a rule
  across `items` and `waits` the server keeps. That neither list names one twice, `states`
  case-insensitively, is the server's check at the add. `ix_waits_due_at` indexes every timed wait
  for the timer and `ix_waits_cards`, GIN, every card wait for the match; whether the wait is open
  is the query's, since a partial index reads no other table.
- `wait_firings`: one occasion a wait fired, `wait_id` with its kind, `wait_kind_code`, numbered
  by `seq` from 1 within the wait: `cause_code` (`transition`, `due`, `requested`), with
  `transition_id` exactly for a transition's and `requested_by_user_id` exactly for a request's
  (`ck_wait_firings_cause`); a transition firing a card wait alone and the due time a timed wait
  alone (`ck_wait_firings_kind`); `fired_at`, the server's time at its record; and `job_id`, the
  run that took it, null while it is pending (`ix_wait_firings_pending`). A timed wait fires `due`
  once (`uq_wait_firings_due`), and a transition fires a wait once
  (`uq_wait_firings_transition_id_wait_id`).
- `card_transitions`: a card's change of state the tracker reported, recorded only when it fired a
  wait: `card`, `from_state` (null where the tracker gave none), `to_state`, `at`, the tracker's
  time of the change, `by`, its login, or null, and `received_at`, the server's.

**The subscription's usage** ([`usage.md`](usage.md))

- `usage_readings`: a reading of the subscription's usage the controller served and Pilot recorded,
  one a poll, never changed and never pruned: `taken_at`, when the poll got its figures, null while
  the controller has read none since its start; `received_at`, when this server received it;
  `stale`; and `answer`, the usage endpoint's whole answer, `jsonb`, null where none came, which a
  loaded row leaves out: a read names the column. A row has a `taken_at` or an `answer`
  (`ck_usage_readings_taken_at_or_answer`). The latest by `id` that carries figures, a window's
  share or two, is the one the halts read, and `id` orders the readings as they were received.
- `window_shares`: a window's figure in a reading, written with it, one per reading and window:
  `window_code` (`five_hour`, `seven_day`), `share`, a fraction of the window's quota that may pass
  1, `double precision` so that a reading's float compares equal to the one recorded, and
  `resets_at`.
- `quota_weeks`: a seven-day window of the subscription's usage, from the reset that opened it to
  the one that closes it, `starts_at` and `ends_at`, the end exclusive (`ck_quota_weeks_period`),
  no two overlapping (`ex_quota_weeks_overlap`, a GiST exclusion), written by the server from the
  readings ([`usage.md`](usage.md#the-quota-weeks)). The latest is the running week, and its
  `ends_at` alone moves.
- `quota_overrules`: a person's overrule of the week's usage halt, made at the halt or ahead of it:
  `kind_code` (`allowance`, `run_out`), `made_by_user_id`, `made_at`; `took_hold_at`, when it began
  to lift the halt, its `made_at` for one made at the halt, and for one made ahead none until it
  takes hold, nor ever where it ended unused; `target`, the allowance's week share at which it ends,
  which run-out has none (`ck_quota_overrules_target`); and `ended_at`, written once. Of those with
  no `ended_at` at most one holds, its `took_hold_at` set (`uq_quota_overrules_holding`), and at
  most one waits, with none (`uq_quota_overrules_waiting`).

**The store's update** ([`store-update.md`](store-update.md))

- `store_updates`: an update of the store, the hold on the store's work while it is not lifted:
  its act, `act_code` (`reset`, `create`, `restart`), and `made_at`, written by its make. The server
  writes the phases, each once, in order: `stopped_at`, which a restart never writes, `acted_at`,
  when its act returned the store running, and `reconciled_at`, though a reset's or a create's
  `reconciled_at` can come before `acted_at`. Then `lift_requested_at`, written by a lift's ask, and
  `lifted_at`. `error` is the sequence's last
  failure, cleared at the next attempt. At most one is not lifted, its `lifted_at` none
  (`uq_store_updates_unlifted`). `environment_id` is the environment that it created, reset or restarted,
  none until it comes to its act: the store is the one that the latest `create` made, unless that is gone
  ([`controller.md`](controller.md#the-store)). No column names the jobs an update stopped: they are read from
  their stop, a job's Session stopped by Pilot while the update stood.

**What the dashboard stores** ([`dashboard.md`](dashboard.md#what-the-dashboard-stores)), each row
everyone's but a person's favourites, its stored expressions kept as a view's state writes them and
read whole

- `saved_views`: a view kept under a name, `origin_code`, an enum, `pilot` (Pilot's own, changed by
  its release), `workflow` (loaded from the workflow's file) or `person`; `system`, a stored
  generated column, true for the first two; `key`, a system view's alone, unique within its Origin,
  by which a release or a load matches it (`ck_saved_views_key`); `name`, unique among the system
  views and among the others (`(system, name)`); `state`, the view whole in its normal form without
  `#dash/`; `note` and `saved_at`.
- `view_stars`: one person's star on one saved view, `starred_at`, deleted with its view (`ON DELETE
  CASCADE`).
- `dimension_favourites`: one person's dimension, the catalogue's key, marked a favourite in one
  list, `menu_code`, an enum, `by` or `color`.
- `quick_filters`: a filter under a `label`, turned on by its unique `code`: `condition`, a chip as
  a state writes it, never with a leading `~` (`ck_quick_filters_condition`), `marks` whether it
  marks rather than filters, `amount_figure`, the figure summed beside its count, `note` and
  `saved_at`. Revision 0054 wrote the five the dashboard ships with.
- `custom_ratios`: two measures under a `name`, `numerator` and `denominator`, of Origin `workflow`
  or `person` (`ck_custom_ratios_origin`), its `system` and its name's uniqueness as a saved view's;
  `key`, unique, what a state names it by after `r:`, a word of lower-case letters, digits and
  underscores (`ck_custom_ratios_key`), beginning `person_` exactly when a person made it
  (`ck_custom_ratios_key_space`); `format_code`, its Number Format, an enum, `usd`, `tokens`,
  `count`, `seconds` or `share`, which a person's ratio has and a loaded one has not
  (`ck_custom_ratios_format`). Revision 0056 gave each person's ratio made before it the format its
  two measures gave it at each read until then.

**The notifications** ([`notifications.md`](notifications.md))

- `push_subscriptions`: a browser's subscription with its push service, a person's: `endpoint`,
  unique, and the browser's keys `p256dh` and `auth`, base64url as the browser gives them, with
  `created_at`. Written when the person turns notifications on in that browser, an endpoint another
  person held becoming theirs; deleted when they turn them off or sign out there, or when a push
  service answers the subscription gone. Pilot has none.
- `app_pages`: a page of Pilot open in a browser while its person is active in it: `project_id`,
  the project it shows, or none, and `beat_at`, its last beat. Written at its first beat, which
  mints its `id`; deleted at its away, or once its beat is ninety seconds old. A person is online
  while a page of theirs counts, derived and never stored, and read by nothing today.
- `item_sightings`: a member's having been alerted of an item that waits on them, keyed by the
  membership and the item: a push of the item that some browser of theirs took. Written by the
  reconcile's push alone, of the items of the membership's project, and by no page; deleted by the
  reconcile once the item no longer waits on the member, and at Archive and Leave, and by the
  publish that turns the item urgent ([`notifications.md`](notifications.md)). It keeps no time:
  when a member was first alerted of an item is stored nowhere, and when an ask became a person's
  is its Block's `handed_at` (D231).

### Agents' tables

They are in the schema `agents`, their classes in `backend/app/agents/models/`. An environment and a lease
have a row on each side, so a class of one name is in both packages, or a registration beside a lease.

- `agents.environments`: an environment of KubeCoder's fleet, each that a report of the controller's has
  reached, whether Pilot ever touched it or not. One that left the fleet stays, `gone`. The fleet stream keeps
  its `name`, `repo`, `last_state`, `last_seen_at` and `exempt` current
  ([`controller.md`](controller.md#the-fleet-stream)).
  - **Pilot's own** have `server_created_at`, when the server created it, and so the `repo` it was made from,
    and `pooled` says which of them are the pool's, set at the create and never changed
    (`ck_environments_repo`).
  - **Pilot's claim** is `server_started_at` and `started_pod_at`, that Pilot started it and the pod's start
    that bring-up settled on, and `stop_due_at` is when the claim's stop stops it
    ([`controller.md`](controller.md#environments-on-demand)).
  - `delete_due_at` is when Pilot deletes it while it stays free, which only the pool's has
    (`ck_environments_delete_due_at`).
  - `started_for_person_at` is Pilot's latest start of it for a person, a new chat's pick of a folder, a
    chat's turn or the Environments popup's Start or Retry, stamped at every ask whether the environment ran or
    not, a join of a start under way included. It is no claim, and counts as use for the idle stop and the room
    made at the node's cap ([`controller.md`](controller.md#the-start-for-a-person)).
  - `closed_for_starts_at` and `closed_for_starts_words`, both or neither, are since when no start under a
    lease goes there, and what the app that closed it says for that
    ([`leases.md`](leases.md#an-environment-that-an-app-runs-itself)).
- `agents.leases`: the copy of each lease, by its holder's last list: `id`, `holder`, `held_for`, the holder's
  own word for what it is for, `reason`, `strength`, `since`, `repo` and `environment_name`. Two columns are
  Agents' own: `environment_id` of one from the pool, the environment that Agents gave it, and `fresh_for`, the
  last try that its tree was made afresh for ([`leases.md`](leases.md#a-start)).
- `agents.lease_holders`: an app that has sent the list of its leases, its `name` and the number of the newest
  list that Agents took, `last_list`.
- `agents.app_events`: [Agents' events](agents.md#its-events), as [every
  app's](../../../docs/events.md#saving-an-event).

## The reference values

Most of Pilot's own are PostgreSQL enum types, each a `StrEnum` in
`backend/app/models/reference.py`, the Turn Cause and the Hold Kind among them; five are tables with
rows, because each value carries a fact. The revisions write the rows; a value is added by a
revision and nowhere else, and the backend starts once its revisions are applied. So a process keeps
each row it looks up for its life (`References`, [`engine.md`](engine.md)), a kind's form, a cause's
undo and a confirmation reason, each read on its code's first lookup.

| Table | Rows |
|---|---|
| `item_kinds` (`name`, `form`, `icon`) | prose: `opening`, `decision`, `confirmation`, `question`, `action`, `notice`, `document`, `review`, `archive_question`; work: `work`; wait: `card_wait`, `timed_wait`; debrief_notice: `debrief_notice` |
| `done_causes` (`name`, `undo_offered`) | undo offered: `answered`, `marked`, `settled`; not: `turn_ended`, `finished`, `cancelled` (a run's documents a person's Cancel closed, an ask the chat called off on a person's word, a work item closed for good, a job its Retry replaced), `withdrawn` (a job an Undo of its trigger item, or its wait's close, withdrew before its brief, which never ran) |
| `confirmation_reasons` (`name`, `asks_under_autopilot`, `description`) | asked only while auto pilot is off: `auto-pilot-off`, `rider`; asked under auto pilot too: `irreversible`, `product-hold`, `self-approval`, `standing-grant` |
| `session_kinds` (`name`, `surface`, `on_timeline`) | `chat` (`pilot-store`, not on the timeline), `conversation` (`pilot-store`), `work` (`pilot-work`), `job` (`pilot-store`), `standalone` ("Standalone chat", no surface, not on the timeline) |
| `token_kinds` (`name`, `within_code`, the coarser kind it is part of) | within none: `input`, `cache_write`, `cache_read`, `output`; within `cache_write`: `cache_write_5m`, `cache_write_1h` |

A confirmation reason's `description` is the line `reference.json` gives the agent, which picks a
confirmation's `because` from it.

The collector's ten are tables too, keyed by `code` with a `name`, which no revision writes: a
publication writes a code's row, its `name` the code, when it first names it
([`collection.md`](collection.md)): `components`, `models` (with `priced_as_code`, the Model whose
Prices one with none of its own takes; the price file's load writes a model it names too,
[`collection.md`](collection.md#a-calls-cost-and-caches)), `tools` (with `mcp_server`),
`prompt_sources`, `stop_reasons`, `miss_causes`, `denial_kinds`, `compaction_triggers`,
`event_kinds` (with `is_error`) and `context_part_kinds`. So is `step_kinds`, a step's kind, whose
row a `set_progress` or `seed_step_timings` call writes when it first names the kind
([`mcp.md`](mcp.md)).

The labeller's lists are tables too, sixteen, and no revision writes them either: the labeller
declares them, through the collector, by `PUT /api/projects/collector/vocabularies`
([`collection.md`](collection.md#the-labellers-vocabularies)), so that Pilot's code names none of
their values. Fourteen are its own: `work_unit_kinds`, `unit_outcomes`, `rework_kinds`,
`unit_measures` (with `unit`, what it counts), `segment_kinds`, `wait_causes`, `call_classes`,
`avoidable_kinds`, `command_classes`, `build_results`, `file_classes` (with `counted`, whether its
Files count in the figures), `tool_effect_kinds`, `rules` (with `home`, the file that states the
rule) and `ask_categories`. Each value is its `code`, `name`, `description`, the line that says
what it is, and `position`, its place in its list from 1 (`ck_<table>_position`), unique in the
table and checked at the commit (`uq_<table>_position`), so that a declaration reorders a list in
its transaction; PostgreSQL takes no deferrable constraint as an `ON CONFLICT` arbiter, so an insert
into these tables names `code`. The other two, `event_kinds` and `context_part_kinds`, hold the
labeller's values beside the collector's: a value the labeller declares carries a `description`
and a `position`, one the collector alone met neither, and a value with a place has a line
(`ck_event_kinds_described`, `ck_context_part_kinds_described`). A value the labeller no longer
declares is removed where no row names it and kept with no `position` while one does.
`work_unit_kind_nestings`, `inner_code` and `outer_code`, both Work Unit Kinds and the key, is a
pairing the labeller declares, units of the inner kind sitting in units of the outer; one no longer
declared goes by the same rule, before the values do, so that a kind whose last nesting goes can go
with it.

## The caches

Some columns are caches of a document's published text, rebuilt in the transaction of every change
to it ([`engine.md`](engine.md)):

- a prose item's `kind_code`, `title`, `plan_task_id`, `urgent` and `for_user_id`, and its
  document's `summary`, read from the front matter and the blocks; `title` is none while the text
  gives none;
- the document's `blocks` and `block_options`, rewritten in place by local id;
- the project's `name`, the draft's title.

The opening's text is read for nothing: it has no `blocks`, and its item keeps the kind, title and
caches it was born with. An archive question keeps the kind it was born with too; its block and its
other caches are read as any item's.

The project's `state_code`, `archived`, `autopilot`, `paused` and `unattended` are caches of its
transitions,
written with each one ([`projects.md`](projects.md)). A session's `turns`, `turn_started_at` and
`turn_ended_at` are caches of its turns, which the send, the turn's end and the session start
refresh ([`sessions.md`](sessions.md)).

A Call's `cost`, `waited_seconds`, `rewind`, `cache_miss`, `past_ttl` and `launch_id`, and a
Transcript's `first_call_at` and `last_call_at`, are caches of the transcripts' facts and the
Prices, derived in the transaction that takes a publication and, for what a server before them
left without, at each deploy after the migrations
([`collection.md`](collection.md#a-calls-cost-and-caches)). The three flags are none together only
on a Call no derivation has reached yet.

A step timing's `repo` is its work item's when the row was written, its `repo` label, else the
`repo` of its Session's environment, none with neither (`repo_of_work()`,
`backend/app/models/step.py`), stored once so that a unique index holds one key per repo, and never
refreshed: a work item's label is set at its placement and nothing changes it, and one with none
keeps the environment it was placed in by name.

## Physical notes

- The three document text columns (`documents.ingested_text`, `documents.published_text`,
  `document_versions.text`) are `text` compressed with `lz4`, which the revision sets and a model
  cannot carry. They keep an empty text; every other text column stores an empty or blank value as
  NULL (the template's empty-string normalisation).
- A hash is the sha256 of the text's UTF-8 bytes, in hex. Every time is `timestamptz`.
- Two references no key can reach are the engine's to check: a block's `deferred_to_task_id` names
  a task of its document's project, and a plan note's reference names a block of its project's
  items.

## Changing the schema

- **A change is a new revision.** A green build of `main` deploys it, and the `migrate` init
  container applies the revisions ([`deployment.md`](../../../docs/deployment.md)), so a revision on `main` is
  never edited.
- **The suite holds the models to the revisions.** Every test database is built by the revisions;
  `test_models_match_revisions` (`backend/tests/test_database_schema.py`) fails on any difference
  between the models and them, in every schema. Autogenerate compares no enum type, so `TestEnumTypes`
  (`backend/tests/models/test_reference.py`) holds the `ENUM_TYPES` of `app.models.reference` to those
  of the schema `public`: a value a revision adds goes into the `StrEnum` with it. It sees no type of
  Agents', so the test of the model that declares one holds its values (`TestLease`,
  `backend/tests/agents/models/test_lease.py`).
- **A table of Agents' is made in the schema `agents`**, which the revisions themselves make, as the app's own
  role: production's read-only role reads what that role creates
  ([`deployment.md`](../../../docs/deployment.md#the-databases)). Its class is in
  `backend/app/agents/models/`, which `backend/app/models/__init__.py` imports whole and hands nothing of on.
- **An enum type is created once.** The revision that first needs it creates it, and every column,
  in that revision or a later one, references it with `postgresql.ENUM(name=…, create_type=False)`;
  a model uses `app.models.reference`'s type. One of Agents' can't, since [Agents' side imports nothing
  of the rest](change-rules.md#agents-side-and-the-rest-import-nothing-of-each-other): it declares its
  own, in the schema `agents` (`backend/app/agents/models/lease.py`), which the revision names too.
- **Names.** `db.metadata` has no naming convention, so every check constraint and index is named
  (`ck_<table>_…`, `ix_<table>_…`, `uq_<table>_…`); primary, foreign and unique key constraints
  take PostgreSQL's names. A reference value's column is `<attr>_code`, a reference to a row's
  `<attr>_id` or `<role>_user_id`.

## The seed

`cli load-test-data --yes-i-am-sure` recreates the dev database from the revisions and loads an
invented record into it, `TestDataService.load_all()` in
`backend/app/services/test_data_service.py`; it refuses to run on `STAGE=prd`, production's stage.
Core's dev database is recreated with it, by Core's own command of that name, both [while the stack is
down](../../../docs/slice-test-plan.md#the-dev-stack).
Playwright's global setup builds its seed database with the same command and analyses it
(`ANALYZE`), and each worker clones it, PostgreSQL's statistics included. Beside it, by Core's
command, it builds one for the Core that each worker runs (`loadAppSeeds()`).
The documents, the record's writes and the plan go through the engine's own operations, so the seed
is a record the engine could have produced, and its times are those of the run:

- Pilot and the people `ada` and `ben`, in avatar slots 1 and 2, as Core's own seed has them
  ([Core's page](../../core/docs/people.md#the-dev-seed-and-the-testing-routes));
- a draft, `Garden planner`, ada's, its draft holding one unanswered question;
- the open project `recipe-box`, ticket `RB-12`, ada's and ben's, in the environment
  `example-recipes-1`: an opening; items a work session added, with asks open, answered by a person
  and by Pilot, deferred to a task and to the plan, and done; an attachment; a planning and a run
  on the task `build`, done, their debriefs naming one subject, "Slice 3 · The recipe card page",
  each with one turn, 23 minutes and 1 hour 40, the run's debrief with Pilot's lines, and the
  debrief's notice that carries both; and a plan whose notes point at blocks, one of its
  tasks removed;
- the finished project `bike-log`, `Bike repair log`, ben's and ada's, both its steps done, auto
  pilot turned off as it finished, its archive question open under the end;
- the archived project `photo-album`, `Photo album`, ada's, one step in progress and one not
  started.

Each project past the draft has its handbook and an empty journal.

After it the seed's history (`load_history`, run by `load_test_data_hook` after `load_all`) gives
the dashboard something to read: 63 days of the fleet's work up to the load, today's those
conversations over by then, some fifteen Calls a weekday, fewer at the weekend, on three open
projects of its own, `seed-swap`, `tide-table` and `kite-shop`, ada's with ben a member, of every
kind of session Pilot runs. Each day is drawn by `pilot_scenario.history` from a fixed seed and its
date, in invented words, and published as a collector would publish it
([`collection.md`](collection.md#testing-it)).

Tests find its rows by slug, handle and item title.
