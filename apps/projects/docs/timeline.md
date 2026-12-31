# The timeline

A project's timeline as a signed-in person reads and answers it: the read, the writes on its items,
the live event, and the screen under the project's head. The read is `GET
/api/projects/ui/projects/<id>/timeline` in `backend/app/api/projects.py` on `TimelineService`
(`backend/app/services/timeline_service.py`); the writes are `backend/app/api/items.py` on
`ItemService`, which calls the engine's `RecordService` ([`engine.md`](engine.md)); the screen is
`frontend/src/components/timeline/`. The texts are written in the block DSL
([`block-dsl.md`](block-dsl.md)), and the project's head and list are
[`projects-screen.md`](projects-screen.md)'s. A document read on its own, the tab or the view it opens in, the
attachments and the side panel are [`documents.md`](documents.md)'s.

## Reading it

**`GET /api/projects/ui/projects/<id>/timeline`** answers the timeline whole, `{finished_at, archive_question,
items, conversations, ready_after, unhung_attachments}`, and `404` for an unknown project, built from the rows at
every read: no cache holds what Pilot is working on, which it carries, so it is never cached whole
(D162), and the texts it shows are parsed once ([`block-dsl.md`](block-dsl.md)). `finished_at` is
the latest `finished` transition's time while the project is finished, else null.
`archive_question` is the id of the archive question that finish put, the project's last item of
that kind, and null while the project is not finished or where an `archived` transition stands at
`finished_at`, a Finish and archive, an unattended project's finish among them, which puts none ([`projects.md`](projects.md)), so that the
question of a finish before a Reopen is never taken for the latest's. `ready_after` is the setup's work item,
its latest Retry's where it was retried, once it is done at its turn's end, while the project is
open, not archived, and stands paused by the pause Create wrote (D083, [`projects.md`](projects.md)),
so while the ready box stands (below); else null.
`unhung_attachments` are a draft's attachments hung on no item, by batch and then file name, in an
item's attachments' shape: what its definition chat attached, which Create project hangs on the
opening, so none past Create ([`documents.md`](documents.md)). `items` are every item, by `seq`,
each with:

- `id`, `seq`, `kind` (an item kind's code) and `form` (`prose`, `work`, `wait` or
  `debrief_notice`);
- `title`, null for a registered document whose text gives none or that has no text, and
  `file_name`, a registered document's file name from its source path, which its line shows while
  `title` is null;
- `awaiting_read`: whether it is a registered document whose file has not been read yet, at the end
  of the run that registered it ([`round-trip.md`](round-trip.md)); until then it has no text and
  takes no close;
- `created_at`; `step`, `{id, title}`, the plan task it serves with the task's title live from the
  plan (a removed task's last), or null; `urgent`; `for_user`, a person or null;
- `done`, null while open, else `{at, cause, by, undo}`: `by` is null when the server did it, and
  `undo` whether the record takes Undo now (`RecordService.offers_undo`);
- `folded`: whether the open item is folded on the timeline, the same for every member (below);
  false once done, and never read while Pilot works on the item;
- `close_starts_work`: whether a person's close of it on the page starts Pilot's work, read from
  the rows at every read as the close's own rule places work and never stored
  (`RecordService.close_starts_work`, [`engine.md`](engine.md)): an open item a session of Pilot's
  own added, but a notice, whose close places the job after it, and a registered document whose
  run's turn has ended and whose run's other documents are all closed, whose close continues the
  run; false once done and while the project is archived. The button that closes it says so
  under the mouse ([`ui.md`](ui.md));
- `concept`: whether a `parse` Save Error stands on its document's path, its latest save held, so
  that its text is the one last published (F78);
- `author`, who created it with no session: the opening's author, and Pilot on an archive question
  and on a debrief's notice; null on every other item;
- the opening's `words`, verbatim; null on every other item;
- `body`: every other prose item's text as drawn (`dsl.body`), its parts in order, `{type: prose,
  markdown, section}` and `{type: block, block}`, the front matter and the heading that is the
  title left out; null for the opening, work, waits and a debrief's notice, and for a registered
  document with no text, awaiting its read or after one that failed. A prose part's `section` is
  the local id of the block whose own section holds it, null outside every section ([`block-dsl.md`](block-dsl.md));
- `summary`: the front matter's `summary`, null where the text gives none and for the opening, work,
  waits and a debrief's notice;
- `word_count`, the text's own count (`dsl.words`), which no answer, Done or Undo moves, and
  `read_minutes`, that count at 230 words a minute, rounded half up, at least 1; both null where
  `body` is;
- `writing`: whether a session's running turn is saving the text (`Document.writing_session_id`).
  A save in its session's turn sets it, one landing after that turn ended never, and the turn's
  end clears it, each raising `project_changed` ([`engine.md`](engine.md));
- `edited_at`: the time of the latest `turn` Version that follows the first Version whose text has
  anything in `dsl.body`, the first text the item was shown with; null where no such Version
  follows it, and where `body` is null (D032);
- `attachments`, on every item, work included, in the order they hang on it: `{id, title, filename,
  content_type, size, batch, copied_at, source}`, `batch` the project's attach call it came in,
  from 1, and `source` where it was copied from, `<environment>:<path>`, null for the draft's copy
  that Create project hangs on the opening. Its bytes are streamed apart
  ([`documents.md`](documents.md));
- `clarifications`: Pilot's questions to a registered document's writer and the writer's reply, one
  per pre-ruling pass that asked about its blocks, in the order first asked, which is one in
  practice ([`round-trip.md`](round-trip.md)); empty on every other item. Each is `{asked_at,
  questions, reply, replied_at, split}`: `asked_at` when the pass first asked about the document;
  `questions` in their blocks' order, each `{block, question, asked_at, heading, reply}`, the local
  id, the words verbatim, the heading the writer was asked to answer it under, and its part of the
  reply, null until the reply comes and where the reply does not keep that heading or holds nothing
  under it; `reply`, the run's turn's final text whole, which may answer another document's
  questions too, and `replied_at`, both null until it comes; `split`, whether every question has
  its part, so the reply is shown per block, else whole;
- `work`, a work item's status, its Session as its line shows it, null for every other kind
  ([`work.md`](work.md));
- `wait`, a wait's own, null for every other kind ([`waits.md`](waits.md)): `cards` and `states`, a
  card wait's, as the brain gave them, and `due_at`, a timed wait's, each null on the other kind;
  `firings`, in order, each `{seq, cause, fired_at, transition, requested_by, outcome}`,
  `transition` `{card, from_state, to_state, at, by}` for a card's change of state and
  `requested_by` a person for a request, each null otherwise, and `outcome` what the brain did with
  it, `pilots_turn`, `left_open` or `closed`, null where it did nothing; `request`, `{label, open,
  refusal}`, the head's button, `label` *Check now* or *Skip wait*, `open` whether the wait takes a
  request now, and `refusal` why not, null while it does; and `note`, the brain's words at its close
  through `mark`, null while open and after Finish's close. A wait waits since its `created_at`;
- `debriefs`, a debrief's notice's own, null for every other kind
  ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)): the work items whose debriefs it carries, in timeline
  order, each `{id, title, ended_at, debrief, stage_time, notable}` as the work item stands at the
  read, `ended_at` the time it was done, `debrief` its stage session's own words, whole,
  `stage_time` the time its stage took, in whole seconds, and `notable` Pilot's lines on it,
  Markdown, null where the pass wrote none;
- `pilots_work`, what Pilot does on the item while it is Pilot's ([`round-trip.md`](round-trip.md)),
  null while it is the person's or done, and on every other item: `{doing, work, pulse, asked_in}`.
  `doing` is `awaiting_run`, it or another document its run registered awaiting its read;
  `pre_ruling`, its pass in flight, or the pass after the writer's reply; `asking_writer`, the
  clarification run its pass asked for in flight; and, with every open block held, `doing` or
  `researching` while something of the run holding them is in flight and `waiting_on_answer` while
  that run waits on the person. `work`, `{id, title}`, is what its line goes to: the work item that
  registered it while `awaiting_run`, the pass's job while `pre_ruling`, the work item the standing
  claim or research of its first held block names otherwise, and null while `asking_writer`.
  `pulse` is whether the session doing that work is queued or held, starting or running, never
  while `awaiting_run` or `waiting_on_answer`. `asked_in`, `{id, title}`, the title the line's, the
  file's name where the text gives none, is the run's first open document on the timeline that is
  the person's with no block held, else its first open document, while `waiting_on_answer`, else
  null ([`round-trip.md`](round-trip.md)). `awaiting_read` tells a document with no text from one already
  read while another of its run awaits its read, both `awaiting_run`;
- `cancel`, the Cancel the item offers ([`round-trip.md`](round-trip.md)), null while it offers none:
  `{takes_back, also_closes}`. `takes_back` are the blocks the run holds, in timeline order, each
  `{document, block, heading, kind, research}`, its document `{id, title}`, its local id, its own
  section's heading or null, its kind, and whether the run holds it as a research rather than a
  claimed action; `also_closes` the run's other open documents, `{id, title}` each, in timeline
  order, which the Cancel closes with this one;
- `job`, Pilot's job that shows on it, whatever the job's state ([`work.md`](work.md)), null where
  none does: `{id, title, work}`, the job's work item, its title and its `work` as the job's own
  entry carries it. On a registered document it is the pass over what its run registered, or the
  pass after its writer's reply; on any other item the job it triggered. The latest placed shows
  where several stand on it, a Retry over the job it retries; never a withdrawn job, nor the setup;
- `after_turn`, a worker's run's: the job after its turn, its latest Retry where it was retried, in
  `job`'s shape, wherever that job shows, which its session log's head carries; null until it is
  placed, and for every other item;
- `pilots_note`, Pilot's note on the document as a whole, in a block's `pilots_note` shape (below),
  its `text` alone, null where none stands and on every item but a prose item;
- `send_alert`, Pilot's alert for what the item's Send starts ([below](#pilots-note-on-an-ask)),
  `{text, awaits}`, `awaits` the ask to answer first, `{item, title, block}`, its item, that item's
  title as its line shows it and the block's local id; null where none stands, once this item or
  the awaited one is done, and on every item but a prose item.

A block is `{id, kind, confirmation, because, proposal, default, check, options, answer, by, at,
note, via, done, claim, held, deferral, writer_asked, pilots_note, section}`. `id` is its local id; `because` is a
confirmation's reason, `{code, name, description, asks_under_autopilot}`, the grants table's name
and the line the agent reads, not the card's words, and whether it asks under auto pilot too;
`options` are `{label, text, recommended}` in order; `via` is `app` for a person's answer whose text
names no channel; `in_chat` is where in a chat the answer or an action's Done was recorded,
`{chat, seq}`, the chat's id
and the number in its records of the `server` record placing the latest `answered` effect on the
block, read through the session's records route ([`sessions.md`](sessions.md)), and null unless
`via` is `chat` and that effect's call ran in a chat; `claim` is an action Pilot claimed and has not
done, `{work, undone}`, `work` the work item that does it, `{id, title}`, the one named for it last,
or null while none is ([`engine.md`](engine.md)), and `undone` whether Pilot's work left it undone,
the run of that work item having handed it back, done with it, failed, stopped or cancelled, false
while it is held and while no work item is named for it; null on every other block; `held` is what
holds a block while Pilot's work holds it, a claimed action or a block a research checks a fact for
([`round-trip.md`](round-trip.md)), `{doing, work, pulse, asked_in}` as `pilots_work` has them,
`doing` one of `doing`, `researching` or `waiting_on_answer` and `work` the work item its standing
claim or research names, and null while it is not held; `writer_asked` is whether Pilot asked the
registered document's writer about the block; `pilots_note` is Pilot's note standing on it
([`mcp.md`](mcp.md)), on a block Pilot answered or holds too, null where none stands: `{id, text,
suggested_answer, suggested_note, offer, offer_taken, differs, late, at}`, `differs` whether its
suggested answer is not, compared exactly, the answer the block's recommendation would record,
false where it suggests none and on a block with no recommendation, an action among them, and
`late` whether it was written after the block last came to a person, its `handed_at`
([`round-trip.md`](round-trip.md#when-an-ask-became-the-persons)), on the document as a whole after
the latest of its blocks did, false where none did, derived and never stored; `deferral` is `{to, title}` while `answer`
is `deferred`, `title` the task's title live from the plan and null for `to: plan`, the project's
end; `section` is the block's own section, `{heading}`, the heading's text, or null. A person,
Pilot or a service user, wherever one is named, is `{kind, handle, name, initials, avatar_slot}`,
Pilot `kind: agent` and a service user `kind: service`, each with no slot.

`conversations` are the project's conversations with sessions outside Pilot, open and closed,
whoever opened them, in the order they opened: beside the items and never among them, so that no
reader of the items meets one. Each is `{id, before, opened_at, title, environment: {id, name},
session, answering, answering_since, closed_at, close_cause}`: `id` its Session's; `before` the
item it stands before, null where it stands after the last; `session` the name of the caller's
session, null where the call named none; `answering` whether Pilot answers in it, and
`answering_since` when the turn it answers began, null unless `answering`; `closed_at` and
`close_cause` null while it is open. Its place and its title are read as
[`conversations.md`](conversations.md#on-the-timeline) has them.

## Answering it

Ten routes under `/api/projects/ui/items/<item_id>`, each the record's own write, as the caller, now, through
the app, answering `204` with no body:

| Route | Body | Does |
|---|---|---|
| `POST blocks/<block_id>/answer` | `{answer, note?}` | a block's answer: an option's label, `Agree` to a proposal, `Yes` or `No` to a confirmation, or free words; the note, an action's paste-back or a No's reason |
| `POST blocks/<block_id>/done` | `{note?}` | Done on an action without options, the note what was pasted back |
| `POST blocks/<block_id>/offer` | `{note_id}` | the offer of Pilot's note on an action taken, once: who took it and when, and Pilot's job that starts the offered work placed ([`work.md`](work.md)); the action stays the caller's, with its Done |
| `POST done` | | Done on a document, with its recommendations |
| `POST read` | | Read on a notice, and a member's on a debrief's notice ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)) |
| `POST reviewed` | | Reviewed on a review |
| `POST undo` | | Undo of a done item's answer or mark, whoever gave it |
| `POST request` | | a wait's firing requested by the caller, *Check now* on a card wait, *Skip wait* on a timed wait, which the wait's next run is briefed with ([`waits.md`](waits.md)) |
| `POST fold` | | the open item folded on the timeline, for every member (`ItemService.fold`) |
| `POST unfold` | | its fold undone, for every member |

Stop and take over, `POST take-over`, and the Cancel, `POST cancel`, are
[`round-trip.md`](round-trip.md)'s. An answer, an action's Done, a document's Done and an offer's
taking are refused while the item is Pilot's or the block is held, with "Pilot is working on …"
(there). The offer names the note the read gave, `pilots_note.id`: one not on that block is a `404`,
and the taking is a `409` with its reason where the offer was taken already, the note was replaced
or taken off since, offers no work, or the action is done ("the offer on A1 was taken already",
"Pilot's note on A1 was replaced", "… was taken off", "… offers no work", "action A1 is done").

A close the done item holds from the caller already, sent again as a browser resends a request when
its page comes back, answers `204` and changes nothing (D184): the same answer and note to the same block,
an action's Done with the same paste-back, a document's Done, a notice's or a debrief's notice's Read
or a review's Reviewed the caller's own mark closed, and Archive on an archive question the caller answered Archive
([`engine.md`](engine.md)). Another answer or note, or the same close by another person, is refused
as any close of a done item, "the item is done".

An answer or a Done on a one-ask item is the item's done. Neither body takes `to` or `via`, and
neither takes another key (`400`): the page never defers. The archive question takes `Archive` or
`Keep` alone, and its Archive archives the project in the same act ([`projects.md`](projects.md));
its Undo is refused. An unknown item answers `404` "Item <id>
was not found", and a block the item lacks, any block of a work item or of the opening, `404`
"Block <item>/<block> was not found". A caller who has not chosen a handle, and every refusal of the
record, an archived project's close or Undo among them, "its project is archived" (D012), answer
`409` with the record's reason ([`engine.md`](engine.md)); Undo, the fold and the unfold take no
person, so they need no handle. A fold or an unfold is refused on a done item, on an item Pilot is
working on, on one the timeline draws no box of its own for, the opening and a job on another
item, and while the project is archived; one that stands so already is
taken and changes nothing. A fold raises `project_changed` alone: the store's tree holds no fold,
and the brain sees none. A request on an item that is no wait, or on a wait that takes none now, is a
`409` with the reason, "Pilot is checking" among them ([`waits.md`](waits.md)). The routes are behind the API's sign-in and `editor` role
([`sign-in.md`](sign-in.md)).

## Live

Once a change to what a project's timeline, head or tab shows commits, the engine's
`ProjectChanged` ([`engine.md`](engine.md)) goes to every person's and every service user's
connections as the SSE event `project_changed`, `{"project_id": "<id>"}`, the writer's own browser
included, with `"sender": "<page>"` where the request that committed it named its page in
`X-Sender` (`ProjectEventService`, `backend/app/services/project_event_service.py`;
`backend/app/utils/sender.py`). A person is a user with a handle, so a connection whose user has
none hears nothing; a service user's is a client's outside the browser, on the stream under its
bearer ([`sign-in.md`](sign-in.md#the-service-user)). Only the process that holds a connection
delivers to it, and [Core's channels](core.md#its-events-on-cores-channels) have it beside that. A
work item's status moves on an event of its own, `work_moved`, which carries it and moves nothing
else ([`work.md`](work.md)).

`useProjectEvents` (`frontend/src/hooks/use-project-events.ts`), called by the shell, reads again,
on the event, the project lists and the named project's head, timeline, handbook, journal, project document,
chats ([`chats.md`](chats.md)), and every document read of an item of it
([`documents.md`](documents.md)), events that arrive together once after them; and on every rise of
the stream's `isConnected`, the first included, every one of those reads, which covers an event sent
from a process that does not hold the browser's stream. A read the event finds under way, which may
predate it, is left to land, and its query is read again once it has: a read made over it would
cancel it, and events closer together than a read takes would then let none land, nor end what
awaits the query's read, as Create project's success does ([`projects-screen.md`](projects-screen.md)). A
page's own write reads every query again once it is answered, but those whose `meta` holds
`WRITES_PASS_OVER`: the dashboard's figures, which the walk's event keeps current, and its values'
labels, kept once found ([`dashboard-screen.md`](dashboard-screen.md#kept-current)). The filter
is `READ_AFTER_A_WRITE`, which Auto pilot's flip reads with too. Its generated mutation hook names
the page in the request's `X-Sender` header (`SENDER`, `frontend/src/lib/api/generated/hooks.ts`), and
the page skips the event that names it, so a click reads each query once. A caller's `onSuccess`
runs beside that read, and the hook returns both, so that the write stays pending until the read
ends; `UNTIL_READ` (`lib/api/until-read.ts`) is the options of a write whose button must take no
second press before the screen shows the first, and adds nothing more. Another page reads on it,
the same person's included. Each `work_moved`'s status it writes into the timeline as read, with no
read.

## The timeline

`Timeline` (`timeline.tsx`) stands under the project's head. It reads the timeline (`useTimeline`,
`hooks/use-timeline.ts`) and holds its writes (`useTimelineWrites`, `hooks/use-timeline-writes.ts`),
and `Feed`, beside it, draws from what it is handed. It draws every item in its order, the opening first. Every project it draws has its opening: a draft draws its definition chat in the
timeline's place ([`chats.md`](chats.md)).

- **Dividers** (`rows.ts`). A day divider falls at each new date in the browser's time zone,
  "Thursday 22 October"; a step divider where the step changes, the task's title in the page's face
  at the divider's size (D198), cut with an ellipsis where it is wider than the feed, 24px of line before
  it and at least 24px after it. An item serving
  no step starts no divider and ends no step. No divider falls between consecutive work items: a
  run of them stands under its last member's day and step dividers, placed before the run. A
  conversation stands under the day divider of the day it opened, starts no step divider and ends
  no step, and a run of work items it stands in is two runs.
- **At its top, following its end.** A timeline shorter than the page stands at its top (D164),
  the feed padded 20px 24px, 12px on a phone, and nothing reserved under its last item. It opens at
  its end, and at its end it follows what arrives, an item or a fold settling, and its own height
  changing, until the reader scrolls more than 48px away from it. The reader's own open or close
  never moves the top of what they read: a press of a control inside the feed, a button, a
  `summary` or an element in a button's role, takes what lays out up to two frames after it for
  theirs (`hooks/use-own-growth.ts`), and at the end the timeline then stops following its end
  once that is out of reach, and follows it again once their close brings it back in reach. An
  item or a conversation that arrives after the first read flashes once.
- **The ready box** (`ProjectReady`, `project-ready.tsx`). While `ready_after` names a setup, Create
  project's box stands at the timeline's foot, after the last item and before the Finished divider
  (`ReadyBox`, `components/shared/ready-box.tsx`): a border, as wide as what it holds and centred,
  round Resume, a small primary button with Lucide's play, and the muted line "The project is set up
  and ready to start."; off a phone the button left of the line, on a phone above it. It is
  stuck 12px above the timeline's foot, lifted by a shadow over what scrolls under it, and stands at
  the timeline's end once scrolled there, on a phone as off it. Resume makes the `resumed`
  transition, by the person, as the status icon's does, and the read after it names no setup, so
  the box goes ([`projects.md`](projects.md)).
- **The opening** (`opening.tsx`) is a bubble beside its author's avatar, on the primary's light
  blue (`--primary-muted`), as a person's message in the chat is ([`chats.md`](chats.md)), "<who> started this
  project · <time>" over it, "You" for the signed-in person and the full name for the other; its
  words verbatim and whole, and its attachments under them. It has no head, never folds and is
  never done.
- **An open item** (`item.tsx`) is its head, its title (`title`, else `file_name`), its text and
  its attachments. The title (`.item-title`) is one line on every kind and on a phone, never
  wrapping, cut with an ellipsis, the whole title its tooltip, a conversation's box's too; a document and a review draw as [below](#documents-and-reviews). The head
  (`item-head.tsx`) is the kind's icon and label (`kinds.ts`; a confirmation's is "Confirm", a
  document's "Document · N" with its most common block's icon, a debrief's notice's the Debrief's
  notebook and "Notice"), the time, the full stamp as its
  tooltip, a confirmation's auto pilot mark (below), Pilot's job on it where one shows
  ([`work.md`](work.md)), a confirmation's reason line, the Urgent chip and "for
  <full name>" while it is for someone, and at its end the link icon and Discuss, the pair, which
  copies the item's link and quotes it into the chat ([`permalinks.md`](permalinks.md#the-link-icon-and-every-copy),
  [`chats.md`](chats.md)), then the icons the head shows always: a work item's Session log and
  Stop, a wait's request, and an action's copy button, "Copy the action’s text" (`CopyButton`,
  [`ui.md`](ui.md)): its prose as Pilot wrote it, the parts a blank line apart, without its block;
  an action with no prose, and every other kind, has none. Off a phone the pair shows on the item's
  hover or keyboard focus, taking no room until then, and the icons beside it touch; on a phone it
  shows always, and up to 600px wide stands at the end of the head's first line, those icons left
  of it. The kind never wraps, and where the
  head's parts are wider than the card the head wraps, so that none leaves it or widens the page.
  Each dot and the part after it, the time, the auto pilot mark, Pilot's job and the reason line,
  are one group of the wrap (`Dotted`), so that no row ends on a dot (D197); a part wider than the row
  wraps, or a job's title is cut, behind its dot.
  At 600px and below the "for" chip stands on a line of its own under the rest of the head, led by
  a person icon, and the pair stays at the end of the head's first row however the rest wraps
  (D166). The text's prose is GFM
  (`Markdown`, [`ui.md`](ui.md)), shown whole, nothing in the timeline cutting it short, the ask in
  its block's place; a notice's Read stands alone under its text. A concept has a
  dashed border. An open work item is its session's: its env chip once its start has an
  environment, the badge of the time it still takes while it runs, its one line and its Stop or Resume, Close beside a worker's run's Resume, the setup its Retry once it failed or stopped; every
  other job of Pilot's own draws no item of its own, showing on the item it follows from
  ([`work.md`](work.md)). A debrief's notice open is its box (`debrief-notice.tsx`): its head and
  title, then each work item it carries with its stage's time, Pilot's lines where the pass wrote
  any, and *Details*, closed, holding per work item its head, its debrief whole, *Full debrief* and
  *Session log*; its Read under the whole ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)).
- **A folded item** (`fold.ts`, `item.tsx`). The kind in an open box's head is a button, "Fold, for
  everyone" its tooltip, that folds the item in its place for every member (`POST fold`): folded, the
  box is its head, its title and about one line more, the last fading out (`.item.folded`,
  `timeline.css`), everything in it drawn and inert, and the box itself one button, "Unfold", whose
  press or Enter anywhere unfolds it (`POST unfold`). Every open box folds, a work item and a wait
  among them; a done line, the line of an item Pilot is working on, the opening, and an item drawn
  off the timeline, alone or in an opened document, never do. The fold shows again once Pilot's
  work on the item ends, and a close clears it, so an item opened again by Undo comes back unfolded.
  This browser's own press moves the focus onto the box it folded and back onto the kind of the box
  it unfolded; another member's moves none. While the press waits the kind's icon is the spinner
  ([`ui.md`](ui.md)), the kind staying enabled. An archived project's items keep the folds they
  were left with and take neither press (D012). An unfold at the timeline's end follows the end, as
  an arrival does.
- **An item Pilot is working on** (`PilotsLine`, `item.tsx`), its `pilots_work` set, is one line,
  as a done line is: a dashed circle in the time's grey in its kind's place, "Pilot is working on
  it" its tooltip; the title (`title`, else `file_name`), which opens the document once its text is read; Open once
  its text is read; the link icon and Discuss; what Pilot does; and the time it was placed. Its
  Open and the pair show under the mouse, as a done line's do (below); on a phone they leave the line, and a tap on it
  opens the document, or before the read the menu of its Discuss. What Pilot does (`PilotsButton`, `pilots.tsx`) is a ghost
  button: a pulsing dot while `pulse`, Pilot's mark, and the words `pilotsDoingLabel()` gives
  `doing` (`status-labels.ts`), "Awaiting the run", "Pre-ruling", "Asking the writer", "Doing it",
  "Researching" or "Waiting on your answer". It goes to `work`'s address, "Go to the work item:
  <title>" its tooltip, or while `pre_ruling` to the pass's session log, "Open the session log of
  Pilot’s job: <title>"; while `work` is null its words stand still, "Pilot is working on this: it
  comes to you once Pilot is done". On a phone it takes a row of its own under the title.
  The line takes no answer and is not open: it is neither tinted urgent nor a concept, "N open
  above" leaves it out, and no urgent banner stands for it until Pilot's work ends. No job's button stands beside what Pilot
  does: the pass's job shows in the opened document's head ([`documents.md`](documents.md)).
- **An open wait** (`wait.tsx`) is its head, its title and what it waits on
  ([`waits.md`](waits.md)). Its head's kind is "Wait", with the ticket for a card wait and the
  hourglass for a timed wait, and just after the pair, touching it, stands the request's one button:
  an icon alone, the operator's hourglass, two chevrons in place of its lower bulb's right half
  (`hourglass-skip.tsx`), its label its tooltip, *Check now* on a card wait and *Skip wait* on a
  timed wait. A press records
  the request. While the wait takes none the button is disabled, its tooltip the reason, "Pilot is
  checking", "The wait is done", "Its project is finished" or "Its project is archived", and it
  stays disabled from a press until the read holds the firing the press made. A card wait shows its
  cards, each a ticket link, and its states, "SR-1, SR-4 → Done or Won't fix", then "Waiting since
  <time>" and its firings, a line each: "SR-4 → Done", the card a ticket link, or "Check requested
  by <handle>", then its time and, where the brain did anything with it, what: "Pilot’s turn", "left
  open" or "closed", " · " between them. A timed wait shows its due time from now in one coarse
  unit, minutes to weeks, rounded, a count that reaches the next unit's size moving up to it: "Due
  in 7 minutes", "Due now" within a minute either side, "Due 5 minutes ago", counted again every
  15 s, and once its due time fired it what the brain did, "Due 5 minutes ago · Pilot’s turn". Its
  requests, "Skip requested by <handle>", are its firings' lines. Every time has its full stamp as
  its tooltip, and one off today shows its date.
- **A conversation** with Pilot from a session outside it (`ConversationItem`, `conversation.tsx`;
  [`conversations.md`](conversations.md#on-the-timeline)) is no item and never an ask: its article
  carries no `data-actionable`, and it has no fold, no Discuss and no Undo. It stands before the
  item the read places it before, where that item falls among the lines when it is one of Pilot's
  jobs, which draw none, and after the last line when it is placed after the last item; one placed
  after the archive question, opened after the finish that put it, stands under the question, with
  no day divider. Open, it is a box as a running work item's (`.item.open`): its head the incoming
  call's phone (`PhoneIncoming`, `CONVERSATION` in `kinds.ts`) and "Conversation", then the
  caller's environment in a work item's env chip, going nowhere, at 600px and below its icon alone
  with its popover (`EnvironmentChip`, [`ui.md`](ui.md), D312), and behind its dot the session
  where the call named one, and while Pilot answers the pulse, with its running time once
  the turn it answers has begun, and Stop at the head's end in a work item's Stop's red, taken at
  once with no question first ([`conversations.md`](conversations.md#its-stop)); under the head
  its title, a link to its transcript, underlined under the mouse. The head has no time. Closed, it
  is a done item's line (`.item.collapsed`), never a quiet one: the phone, the title, a link to its
  transcript, Open under the mouse, "Open the transcript" its tooltip, and the time it closed. On a
  phone the line has no Open, and a tap on it, anywhere but on a link or a button of its own, opens
  the transcript.
- **Attachments** (`attachments.tsx`) are chips, the clip and the title, a long one cut short:
  after a one-ask item's or a notice's text, at a confirmation card's end, in the opening's bubble,
  after an inline document's text and on a card. A chip opens the attachment, off a phone in a tab of its
  own ([`documents.md`](documents.md)).
- **Pilot asked the writer.** A block whose writer Pilot asked about it (`writer_asked`) carries
  Pilot's mark and "Pilot asked the writer" in its head (`WriterAsked`, `writer-asked.tsx`), a link
  to the document's clarification address, `/projects/<project>/documents/<item>/clarification`,
  which opens the document at the box of Pilot's questions and the writer's reply
  ([`documents.md`](documents.md)); in an opened document it is a button that goes to the box there. A
  one-ask item's block and a confirmation's, whose head is the item's, carry it in the item's head.
  A held block's line carries none, opened or not, and a settled section's line none, though its
  block's head does once opened; a card and a done line show nothing of it.
- **The auto pilot mark** (`autopilot-mark.tsx`) stands on an open confirmation the switch would
  answer while the project's auto pilot is off: its reason does not ask under auto pilot
  (`because.asks_under_autopilot` false), it is unanswered and its item open (`may-take.ts`). It is
  Pilot's mark with a filled bolt cut out at its foot (`AutopilotIcon`, [`ui.md`](ui.md)), bare, in
  the time's grey, at a kind icon's size, its hover "Auto pilot will handle this for you": after the time in a confirmation card's
  head, and beside the kind in a confirmation block's head, inline and opened. A document's
  card carries it as a chip last among its counts, "N auto pilot may take", hovering "Auto pilot
  will handle these for you" (or "this" for one). It goes once the block is answered or auto pilot
  turns on, and comes back when it turns off; the handbook's, the journal's, the project document's
  and a draft's blocks never carry it. Turning auto pilot on while any stands asks first
  ([`projects-screen.md`](projects-screen.md)).
- **Pilot writing.** While a session's turn saves an item's text (`writing`), Pilot's avatar and
  three dots, one at a time brightening, end the open item, every kind but the opening. The save
  that makes the turn the text's writer and the turn's end each raise `project_changed`, so the
  dots come and go as they happen.
- **Urgent.** An open urgent item is tinted, its kind's label in the urgent colour. One banner at
  most is pinned at the top of the timeline (`UrgentBanner`, D185), for the first open urgent item in
  their order that Pilot is not working on: the triangle, "Urgent", the item's title, "+<n>" after
  it while n more such items are open, "<n> more urgent item(s)" its tooltip, and "Show", with no
  dot between them. The title takes the room the other parts leave, cut with an ellipsis, and Show
  has 16px on its left; at 600px and below "Urgent" is a screen reader's alone, the triangle saying
  it, as in an item's head. Its click brings that item's top to the top of the view, under the
  banner, whatever its height, and flashes it. The banner
  passes to the next item once its own is answered, and an urgent item Pilot is working on gets
  none until Pilot's work on it ends, each through the timeline's read; a finished project's
  timeline pins none.
- **"N open above"**, a chip under the banner, counts the items to act on whose end is scrolled out
  above them (D186; `isActionable`, `hooks/use-timeline.ts`; each item's article carries it as
  `data-actionable`): an open prose item but the opening that Pilot is not working on, a notice
  urgent or not and an item for whichever member alike, a debrief's notice until a member's Read,
  and a work item stopped or failed, until it is retried and not while its nudge is owed. An item of any kind, a done line or a wait included,
  counts too while the job it shows is failed or stopped with its Retry offered (`offersRetry`),
  as the badge counts it. Work that runs, starts, is held or is idle, and a done line or a wait with
  no Retry on it never count. Its click scrolls the nearest of them to the top. While the project's
  badge is a ring, the only item it counts folded ([`projects-screen.md`](projects-screen.md#the-project-list)),
  the chip is a plain button in the muted colour (`useBadgeRing()`, `data-muted`), whatever it
  counts besides. The chip counts
  what anyone could act on; the project's badge, its status and the notifications count what waits
  on the person ([`projects.md`](projects.md), [`notifications.md`](notifications.md)).

## Documents and reviews

`document.tsx`, by what `document-state.ts` reads of the item. A document of up to 150 words of its
own (`word_count`) stands inline; a longer one, and every review, leaves a card (`isCard`). No
answer moves the count, so a document stays as it stands while it is answered.

- **Its head** is an item's head, then *Edited <time>* and *Unsent* (below).
- **Inline**, it is its head; its title; its prose and its blocks in order, each block answered in
  place as a one-ask item's is ([below](#answering-inline)), its own head naming its kind; its
  attachments; Pilot's dots; and the segment bar beside *Send answers*, the bar empty where it has no
  block.
- **A card** is its head over a box: the title, the summary, the count chips, the segment bar, or "N
  min read" (`read_minutes`) for a text with no block, as every review is, the attachments, and
  Open, its word whether the document is *Unsent* or not (D188), beside Reviewed on a review; Pilot's
  dots follow the box. The chips count the blocks by kind, a confirmation as a decision, an action
  Pilot claimed among the actions while it is open, but for Pilot's answers: "N settled by Pilot",
  and "N deferred" for its deferrals; a count of none has no chip. The auto pilot chip comes last.
  The count chips set their words a pixel higher in their pills than the shared chip does, the
  pills as high, as the project head's Draft chip does (`.draft-chip`, `project-head.css`).
  Open goes to the document's address, which opens it, off a phone in its tab
  ([`documents.md`](documents.md)); none of the text shows on the card. Reviewed (`POST reviewed`)
  makes the review a done line.
- **A registered document with no text** after a failed read is a review's card titled by its
  file's name, with no "N min read", a warning chip beside the name, *Did not load*, which stays in
  the title's line, a long name cut before it, and its Reviewed, which closes it ([`round-trip.md`](round-trip.md)). Awaiting its read, it is Pilot's
  line (above). Its text, once read, gives it its title and its blocks live, on a review's card as
  any other.
- **The segment bar**: a segment per block, filled once the block is answered, a claim only once
  its action is done, and a held block's in the plan donut's in-progress colour (`.seg.held`), its
  tooltip what the block asks, its section's heading, else its kind, and whether it is answered,
  open or one Pilot is working on. Inline, a segment
  goes to its block, landing where its address lands (below), and the block flashes; on a card it
  opens the document at the block's address.

**Unsent and Send answers** (D026, D033). A document reads *Unsent* while it has an answer and no
Done: a person's answer or Pilot's, an action's Done among them. A deferral alone is no answer here,
since it asks nothing of the person, and neither is a recommendation or a claim not yet done; a held
save, `concept`, has nothing to do with it (`isUnsent`). The document's Done is *Send answers*,
which fixes the answers and sends them back while the work goes on (`POST done`). It enables once
every unanswered block has a recommendation and no block is held. A block Pilot's note differs on
(`differs`, [above](#reading-it)) counts as one with none, here and in the record's Done, which
refuses it while it is unanswered ("these blocks have neither an answer nor a recommendation: D1
(Pilot's note on D1 suggests another answer than its recommendation)"); nothing else marks it, and
the page never compares answers itself (`recommendationOf`, `document-state.ts`). The tooltip names
such blocks first, "Pilot’s note on <ask> suggests another answer than recommended: answer it
first", a held block left out of it; else, while a block is held, "Pilot is working on a block of
it: send once Pilot is done"; a phone shows neither. With any block unanswered it asks first, in
a dialog,
"Send with the recommendations?", a line per unanswered block, "<ask> · <answer>", a proposal's
answer "Agree: <proposal>" and a confirmation's "Yes: <proposal>", whose Confirm sends, the record
answering each block with its recommendation. An action's Done keeps its name, and a one-ask item,
its answer being its done, has neither.

***Edited <time>*** (D032), Pilot's mark and the clock in a document's head, on the timeline and,
beside its status, opened ([`documents.md`](documents.md#a-document)), says that Pilot changed
the document in a turn after the first text it was shown with (`edited_at`). No read is recorded:
the label means changed since first shown, not since you read it.

**A settled section** (`sections.ts`, `settled.tsx`). A block's own section
([`block-dsl.md`](block-dsl.md)) whose answer is Pilot's, a deferral included, stands collapsed to
one line in its block's place, inline and opened alike: Pilot's mark, the heading's words,
"·", the answer as the closed block shows it ("Deferred to <task>", a proposal agreed to as the
proposal, an action's Done), a chevron, and the note as a second muted line, each clipped;
off a phone, on its hover or keyboard focus, the link icon and Discuss for the block, taking no room
until then, the chevron moving left as they show; consecutive lines are one list. A click on it, a segment of its document's bar or the block's
address opens it, under a head of its own in its heading's place, Pilot's mark, the heading's words
and a chevron up ("Show only the line"), whose click folds it back to its line (D165); the
section's address opens it once, so that a section folded back there stays folded. A press on the
line or on the head hands the keyboard focus to the head or the line that takes its place
(`hooks/use-handed-focus.ts`); a segment or an address that opens a section leaves the focus where
it is. Opened, it
stays open on that page, the timeline or the opened document, each its own, while the page is
shown, until it is folded back. A person's answer is not Pilot's, so it opens the section for good, and Undo,
which never gives Pilot its answer back, leaves it open. A block with no section never collapses.
The count, the bar and *Send answers* are the same whether it collapses or not.

**A held block** (`held.tsx`). In a document that is the person's, a held block's own section
stands as one line in its block's place, inline and opened alike, as a settled section's
does: Pilot's mark, the heading's words (the kind's label where the block has no section), "·",
what Pilot does as the line's button, without Pilot's mark, and a chevron; the claim's note as a
second muted line. A click on the line or its chevron, a segment of its document's bar or the
block's address opens the section under it, its prose and the block's controls, disabled; a click
closes it again. In a document that is Pilot's every block is drawn whole, under the opened document's strip
([`documents.md`](documents.md)).

## Answering inline

A one-ask item's block, and each of a document's (`block.tsx`), is answered in its place; each
answer posts through the timeline's or the document's writes (`useItemWrites`, `hooks/use-item-writes.ts`),
which the block takes as calls of its own and shows being saved (`useAnswer`, `hooks/use-answer.ts`). In a document a press answers. In a
one-ask item a press only chooses, on the timeline, in its tab and in a phone's view
(`useChoice`, `hooks/use-choice.ts`): an option, Agree, Yes or No, an action's option,
Archive or Keep shows as chosen, a soft button or a filled row, and another press moves the
choice. Other and a No are choices too, their field's words the choice while it stands open; their
console has no Send of its own, and its cross gives back the option chosen before it. The block's
one Send (`SendChoice`, `send-choice.tsx`), the primary with Lucide's send, at the right end of the
block's last row, a decision's in a row of its own under its rows, is disabled until something is
chosen, Other holding words, and sends the choice; Ctrl+Enter in the console's field is that Send.
The browser keeps the choice beside the unsent words ([`ui.md`](ui.md)), so a reload shows it
again and every drawing of the block the same one, and nothing of it reaches the server until the
Send. A done item keeps none: a choice on an item answered elsewhere since is dropped, so that an
Undo brings it back with nothing chosen. A block Pilot answered reads Pilot's answer while closed,
the person's choice in the opened block alone. A question's Send and an action's Done send as they
are. While an answer saves, the button pressed shows the spinner once it has waited
([`ui.md`](ui.md)). The block's form, `BlockPanel`, is
the one every ask is drawn with: an item's (`Block`), the handbook's, the journal's and the project
document's,
opened, read only (`DocumentBlock`), and a draft's in its Draft tab, answered through the
draft's routes (`DraftBlock`, `useDraftWrites`, [`documents.md`](documents.md)). A one-ask item
becomes its done line once the screens read it back; a document's block stays, answered, until *Send
answers*.

- **A decision** (`decision.tsx`): its options as full-width rows, each its label, Recommended at
  the label's end on the recommendation, and its line under the label at every width (D187); a proposal is
  one row, tinted as recommended, that answers `Agree`; Other comes last, "Something else", and
  opens a console; words typed in Other and left show in its row, unchosen, under another choice.
  While an answer saves, its row fills and the others fade, disabled, Other among them, a
  document's row being saved holding the spinner at its end; Other is absent only from a done
  item's block.
- **A question** (`question.tsx`): the field, "Your answer", or "Default: …" where the block has a
  default, and Send, with Lucide's send. Send with the field empty answers the default; with no
  default it is disabled while the field is blank. While the answer saves it stands boxed in the
  field's place, beside the Send, disabled.
- **An action** (`action.tsx`): without options, a paste-back field, "What to paste back, if
  anything", over Done; with options, a button each, and Other…, whose console sends its words as
  the answer: in a document the first is the primary and a press answers, in a one-ask item every
  one is plain and a press chooses. In a document an option's press closes Other's console, as a
  confirmation's Yes closes No's. The paste-back goes as the note of the Done, the option or the
  words. While the answer saves its controls stand, disabled. An action Pilot claimed is open until its `done`. Unless its held line says so, it reads,
  while nothing saves, Pilot's avatar, "Pilot does it" and " · " the work item that does it, linked
  to its address, with the claim's note under it, over the controls: disabled in a document that is
  Pilot's, and a person's where no work item is named for it. One Pilot's work handed back
  (`claim.undone`) reads nothing of the claim: its head, drawn in a one-ask item too, says "Pilot’s
  work left it undone", "<work item> ended without doing it: it is yours again" its tooltip, and its
  controls are a person's, whose Done is answered as any person's is.
- **A confirmation** (`confirmation.tsx`, `confirm-answer.tsx`) is drawn as an action is, on a card:
  its head with the reason line, plain words by the reason's code with the ground as its tooltip
  (`item-head.tsx`'s `WHY`: "Auto pilot off", "Always asks: cannot be undone", and so on; a code
  without words of its own shows `because.name`); the title; the proposal as its text, full width;
  and under it its block, an action's panel holding Yes and No, plain buttons in an action's row, Yes
  the primary, neither tinted, chosen or not, with no paste-back and no Other; in a one-ask item
  both are plain, the one chosen a soft button, and the block's Send ends the row. No opens a console
  for the reason, which may stay empty: in a document its own Send, "Send No", sends it, in a
  one-ask item the block's Send. Answered, the block reads "Yes" or "No", the reason under it, as an
  action's option reads; while it saves the buttons stand, disabled; answered by Pilot it reads
  closed, that line alone, and opens on its chevron to its buttons. Under
  the block, Details, on the left, unfolds the prose, and Less folds it. Inside a document a
  confirmation is a block, its proposal inside it over the same Yes and No. A standing grant, a
  permission meant to outlast the project or reach past it, is a reason of its own,
  `standing-grant`, which asks under auto pilot too, so the switch never answers it (D086): "Always
  asks: a lasting permission", its tooltip "The permission would outlast the project or reach past
  it; Pilot asks even under auto pilot".
- **A notice** has Read, alone under its text; it starts no work.

A console (`console.tsx`) is the growing text field with Send and a cross, Cancel, inside its
border; Ctrl+Enter (Cmd+Enter on a Mac) sends it and Esc closes it, and so does the answer it sends once that is saved; its Send is disabled while
it is blank, a No's excepted. In a one-ask item it has no Send of its own, the block's Send standing
under it in view, and its cross gives the choice back. While its field has the focus, a resize of the window, as a phone's
keyboard makes as it opens, scrolls the console back into view. Its words, and every field's here,
are kept in the browser until sent ([`ui.md`](ui.md)).

**An answered block on an open item**, Pilot's answer or a deferral, has a head: its kind, a
chevron, "Show expansion list" while the block is closed and "Show only the answer" while it is
open, a closed decision's row named as the first, Answered, the time and the avatar of who answered, Pilot's mark for Pilot, and before the
time *In the chat* where the answer was given in the chat (`in_chat`), which goes to the message
that gave it ([`chats.md`](chats.md)). An answer that is not a person's reads closed, the answer
alone, and opens, on a click or the chevron, to the block's controls, live, so that the person can
replace it. A deferral reads "Deferred to <task>", or to *the project's end*, with its note; opened,
the controls stand under that line with nothing chosen. A note stands under its answer with the note
icon. In a document every block has that head, its kind named, once answered Answered, and at its
end the link icon and Discuss, left of who answered and when, off a phone on the block's hover or
keyboard focus; a one-ask item's block has no pair of its own, its item's head standing for the
item. In a done item, as Open shows it, every answered block reads closed, a
person's answer too, and a decision, an action and a confirmation open on their chevron to their
controls, all disabled, a confirmation to its proposal, Yes and No. A done question has no chevron,
since opening it would show no more than its answer.

## Pilot's note on an ask

What only Pilot knows about an ask left to a person stands on the ask, where the person answers it:
Pilot's note (`block.pilots_note`, `pilots-note.tsx`), written through `note`
([`mcp.md`](mcp.md)), beside the document and never in its text. It stands inside the block, between
its head and its controls, at the top of an open one-ask panel, which draws no head, wherever `Block`
draws the block: the timeline, an inline document, a document's tab, a phone's view and a one-ask
item. `Block` passes none for a confirmation, in a document that is Pilot's, on a held block and on
a block Pilot answered, and the handbook's, the journal's, the project document's and a draft's
blocks have none.
Nothing of it shows in the block's head, on its segment or on the document's card, and the writer's
text, the recommendation and the option's Recommended stay as written.

- **Opened**, it is a box on the page's colour (`.pilot-note`) under an amber triangle (`.pn-mark`),
  "Pilot’s own note on this ask, not the writer’s" its tooltip, with ", written since it came to you"
  where the note is `late`; nothing else marks a note new or read. Under it, each where the note has
  it: its text as Markdown; "Pilot would answer" and the suggested answer in bold, or "Pilot would
  add" where it suggests a note alone, the suggested note under it with the note icon; and on an
  action "Work Pilot would do" and the offer in bold.
- **Once its block is answered**, or its offer taken, it is one line: the triangle, "Pilot would
  have answered **<answer>**", "Work Pilot would do: **<offer>**" or, taken, "Started as a work
  item: **<offer>**", else the first line of its text or of its suggested note, and a chevron. A
  click on the line, "Open the note", opens it whole, a long note too, and a chevron in it, "Fold
  the note to its line", folds it back. No control puts a note away.
- **Taking it** (`takeOf`, `take-note.ts`): while the block takes an answer, a small button after
  what the note suggests puts it into the block as the person's own. In a document, "Take this
  answer" answers with the suggested answer and its note at once, words no option has as free
  words, theirs to change until *Send answers*, a question's field opening on that answer, the words
  typed in it before cleared once it saves; it is gone once the block holds both. In a one-ask
  item it makes the choice, as a press would: an option, words no option has in Other's field, which
  opens, a question's in its field; the suggested note goes into the field the Send carries, an
  action's paste-back, or the note field of a decision or a question (`sent-note.tsx`, "Your note
  with the answer, if any", kept under `<block key>/note`, [`ui.md`](ui.md)), which shows once it
  holds words. A suggested note alone on an open action is "Take this note", into its paste-back,
  the Done still the person's. The first field the take fills takes the focus, as the mockup's
  take gives it (`taken-focus.ts`): a question's answer field, Other's field, else the note field or
  the paste-back, in the drawing whose button was pressed, not the block's other drawing under its
  tab; a take in a document that answers through the record moves none. A note with an offer has no
  take.
- **The offer**, on an action: while the action is open and unanswered, its item open, the project
  not archived and the block not held, the note's primary button "Start a work item", "Pilot puts a
  work item for this on the timeline; the action stays yours, with its Done" its title and its icon
  the job's mark under the mouse ([`ui.md`](ui.md)), takes it once (`offer` of
  `useItemWrites`, the form `timeline.offer`), naming the note it shows (`POST blocks/<block_id>/offer`, above). The
  note then folds to its line, Pilot's job shows on the item ([`work.md`](work.md)), and the action
  stays the person's, with its Done; nothing of the work shows in the document or is written on the
  block. A refusal is a toast in the API's words.

**Pilot's note on the document** as a whole (`DocumentNote`), `pilots_note` on the item, is the same
box, its text alone, its triangle's tooltip "Pilot’s own note on this document, not the writer’s":
at the top of an inline document, at the top of a one-ask item's panel on the timeline, under its
alert, and under the summary in the opened document ([`documents.md`](documents.md)), in a document
that is Pilot's too.

**Pilot's alert** (`SendAlert`, `send-alert.tsx`), the item's `send_alert`, says what the document's
Send starts where another open ask has to be answered first. It is a rounded gold box, as the halt's
popover is ([`ui.md`](ui.md)), the document's width: the triangle, its text, and, as the popover's
button, the awaited item's title, "Go to <local id> of “<title>”, to answer it first" its title,
which opens that ask (`useOpenBlock`). It stands first in an inline document, above the note on the
document, and is the opened document's head's last line, under the segment bar, not scrolling, while
the document is the person's ([`documents.md`](documents.md)). On a phone it is one line, cut with
an ellipsis, its chevron "Show the whole alert" or "Show the alert’s first line only", a tap
anywhere on it opening and closing it, closed each time the document opens. It blocks nothing, and
the read drops it once the item of the ask it names is done. A one-ask item on the timeline, a
document of one block among them, draws its alert and its note on the item at the top of its panel,
over Pilot's note on its block (`askOf` in `item.tsx`), as an inline document draws them at its
top.

## Done lines and Undo

A done item is one line that does not expand: its kind's icon, or a confirmation's check for Yes
and cross for No, both in the primary as a kind's icon is, their answer the icon's title; a line
done `cancelled`, of any kind, leads with the cancelled mark instead, its kind's icon in the time's
grey with a small cross cut into its foot, "Cancelled" its title (`CancelledMark`,
`cancelled-mark.tsx`): a run's document closed by its Cancel ([`round-trip.md`](round-trip.md)), an
ask the chat called off for a person ([`mcp.md`](mcp.md)) and a work item closed for good
([`work.md`](work.md)); its title; its actions, the mark of Pilot's job on it once the job ended,
Open, Undo while `done.undo`, a worker's run's Close while it waits on its documents (D314) and
the link icon and Discuss; a work item's Debrief,
where its stage session gave a debrief; its attachments' indicator; Pilot's job on it while not
ended ([`work.md`](work.md)); and the time it was done. The
title of every line but a wait's and a debrief's notice's is the link to what is behind it, the one Open goes to (`Behind`,
test id `timeline.line.title`, its ticket ids nested), underlined under the mouse off a phone, so
that the line opens from the keyboard and a screen reader too. Off a phone, on a screen whose
pointer hovers, the actions show only while the mouse is on the line or the focus in it, and take
no room until then (`.line-acts`, `timeline.css`): hidden, each is a box of no size that still takes
the focus, which shows them, so that a tab or a log opened from Open gives the focus back there as
it closes. Shown, they add no height to a line, a quiet one included. The Debrief, the attachments'
indicator and a job not ended show always, after the actions, the Debrief first, then the
indicator, the first of the two touching the actions while they show, so that an icon shown always
stands right of those shown on hover and never moves (D158). Under the title stands a
person's answer to a one-ask item, the other person's after their avatar, its note after " · " with
the note icon: an option, the words, or "Deferred to <task>"; a confirmation's Yes or No shows only
its note, and nothing of Pilot's shows. After an answer given in the chat stands *In the chat*,
kept whole however the answer is cut ([`chats.md`](chats.md)).
Undo ("Undo, until a session has taken it") opens the item again, and a one-ask item's block
unanswered. A worker's registered documents lose it together, as the close of the last of their run
places the continuation that takes their answers ([`round-trip.md`](round-trip.md)). An item of
Pilot's own whose close placed the job after it loses it once that job's brief goes out, at once in
an idle project, and an Undo before then withdraws that job ([`work.md`](work.md)).

- **Open**, on every done line but a wait's and a debrief's notice's, opens the item's document at its address, off a phone
  in its tab, as Done fixed it ([`documents.md`](documents.md)).
- **The attachments' indicator**, where attachments hang on the item, whatever its kind: the clip
  opening the one attachment, as the chips carry it, set apart from Open's document icon beside it
  (D039), or a documents icon opening a menu of them, which drops under its button at the line's
  end, no wider than the line.
- **A document Pilot marked Done** (cause `settled`, which no unanswered block allows) is a done
  line as any other, and its foot, opened, names Pilot.
- **A work item's line** is quieter than the others: set in behind a rule that runs down a run of
  consecutive work lines, in muted text, its icon, its time and its buttons smaller. Its Open and its
  title open its session log ([`work.md`](work.md)), and it never offers Undo. A worker's run's line
  carries the job after its turn where the run registered no document for it to go over, adding no height
  to the quiet line. A worker's run whose turn ended while a document of its conversation is open
  has Close among its actions, while the timeline marks it `waiting_on_documents`, which asks first
  in the one question under it, Close staying shown while it asks ([`work.md`](work.md#closed-for-good)). A work item closed for
  good leads with the cancelled mark, and where Pilot closed it, its reason stands under its title
  (`work.note`). A work item whose stage session gave
  a debrief carries the Debrief, the notebook, "Debrief" its tooltip, which opens the debrief where
  the session log opens ([`progress-and-debrief.md`](progress-and-debrief.md#its-debrief)): one control more on the line, which
  still does not expand (D218).
- **A wait's line** has nothing behind it: no Open, and never Undo, Pilot's close being consumed on
  the spot ([`waits.md`](waits.md)). Under its title stands the note Pilot closed it with, as linked
  text; a wait Finish closed has none.
- **A debrief's notice's line** has nothing behind it either: its title, plain, and the time it was
  read, with no Open, its Undo kept while `done.undo` ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)).
- **On a phone** a done line has Undo and a waiting run's Close alone among its actions: no Open,
  no Discuss and no mark of an ended job, the Debrief and its attachments' indicator staying, and a job not ended takes a row
  under its title. A tap on the line, anywhere but on a link, a button or a menu of its own, goes where its
  title goes, the document's address or the session log's, which opens it as a view whose head
  carries Discuss ([`projects-screen.md`](projects-screen.md)); the title is the line's way in from the keyboard
  and a screen reader. A wait's line or a debrief's notice's, with nothing behind it, opens instead
  the menu of its actions in a row under it (`MenuLine`), Pilot's job on it where one shows, then
  *Copy link*, which keeps the menu open for its check, then Discuss, which a tap elsewhere, Esc or
  a tap on the line again closes.

**Finished.** Finish closes every open item but the opening, so a finished project's timeline is its
opening and done lines, and ends in "Finished · <stamp>", "22 Oct 2026, 14:05". Under that divider
stands the archive question its latest finish put, the one the read names, `archive_question`, and
none after a Finish and archive, an unattended project's finish included (`archive-question.tsx`;
[`projects.md`](projects.md)): open, its head "Question" with the archive box, "Archive the
project?", Archive and Keep, plain buttons that choose, the one chosen a soft button, and Send at the
row's end, disabled until one is chosen, all three disabled from the Send until the answer is read
back; answered, its done line, the answer under its title. No line offers Undo while the
project is finished, a line answered before Finish included (D028); Reopen brings it back.

**Archived.** An archived project takes Bring back alone (D012), so its timeline reads as it was
left: every close of an open item stands disabled, not hidden, as a work item's Resume does
([`work.md`](work.md)): a decision's options, a question's field and Send, an action's
paste-back, Done, options and Other…, a confirmation's Yes and No, a one-ask item's Send, a
notice's Read, a review's Reviewed, a document's *Send answers*, and an opened document's foot's
([`documents.md`](documents.md)), each reading the head's `archived` off the project shown (`useShownProject`). No line
offers Undo while the project is archived, and its items keep the folds they were left with, the
kind no button; Bring back gives every close, Undo and the fold back.

## Addresses

An item's address is its link, `/projects/<project>/items/<number>-<slug>`, or `inbox/…` for an
item whose document is filed there, a block's `…/blocks/<local id>-<slug>` under its item's, under
the project's address ([`projects-screen.md`](projects-screen.md)); the ids decide and the slug is read for
nothing, and the addresses by the item's id, `items/<item id>` and its blocks, land too
([`permalinks.md`](permalinks.md)). Once landed, the bar holds the item's or the block's full,
current link. The project's route (`routes/_shell/projects/$address.tsx`) draws the timeline at
them, on a phone its Timeline tab, and the child routes draw nothing of their own. Opened there,
the timeline jumps to the item, the block or a confirmation card's row, and flashes it with the
jump's flash ([`ui.md`](ui.md#motion)), landing where reading starts: an item's top at
the top of the view, under the urgent banner, whatever its height, and a block's own section's start
where the block has a section of its own — the prose its heading opens, or the settled line or the
opened head that stands for the section — else the block's top. Each lands at its scroll margin,
80px for an item and the opening, 90px for a block (`timeline.css`), and never centred; a press
on a reference ([`permalinks.md`](permalinks.md#a-reference)), an old message's quote chip and the
banner's Show land an item the same way. A block the timeline does not draw, as in a done item's
line, goes to its item; a link to an item or a block the project does not hold says so in a toast
([`permalinks.md`](permalinks.md#the-landing)), and an address by id whose item the timeline does
not draw leaves it at its end with that toast. Each
address is gone to once, when the timeline is read or when Back reopens it, and again at each later
press on a reference or a quote to it ([`permalinks.md`](permalinks.md#the-landing)), and the jump
stops the timeline following its end. A block's address in a folded item goes to its box, which flashes:
the block lies under the fold's cut. An address whose item the timeline as read lacks, read before the item
came, as a link in the chat can open it, waits: the timeline is read again, a read under way
cancelled for it, and the address goes to its item once a read draws it, or leaves the timeline
where it stands once that read has landed without it. A block in a collapsed section opens its section first. A block's
address whose document is a card, done or open, also opens the document at the block, off a
phone in its tab; a document's own address, an attachment's, the handbook's, the journal's and the
project document's are
[`documents.md`](documents.md)'s, and a conversation's transcript's,
`/projects/<project>/conversations/<conversation>`, is
[`conversations.md`](conversations.md#its-transcript)'s.

**On a phone** an item's address, a notification's link among them
([`notifications.md`](notifications.md)), opens the project's Timeline tab gone to the item, landing
and flashing as off a phone, a folded item staying folded. Followed inside the project, from any
tab or view, it goes back to the Timeline's entry and takes its place; reached cold, a
notification's tap among them, its entry lies on the home's, so that Back shows the home
([`projects-screen.md`](projects-screen.md)). A block's address waits for the read of its
item: where the block's document is a card it opens the document at the block, a view over the
Timeline, as at every width, and otherwise the Timeline goes to the block. There an open item's
option rows are at least 48px high, a thumb's height (`.feed .option`, on a phone), and
Other's console keeps above the keyboard (above).

**On a narrow window.** At 600px and below a block's head wraps, and Answered shows its icon
alone, as *In the chat* does, their words left to a screen reader. An item's head, at 600px and
below, sets its parts 4px apart, a work item's running time 8px from what precedes it, as off a
phone, Urgent shows its triangle alone, at the chip's size and centred on the capitals of the
head's text as the kind's icon is, and *Edited* a pencil in place of
its word, Pilot's mark and the time staying, in an opened document's head too, the words again left to a
screen reader; a work item's env chip, and an open conversation's, is its icon ([`work.md`](work.md)). At 390px a work
item's head with its env chip, its running time and Session log's and Stop's icons holds one line;
a document's head with Urgent, *Edited* and its count keeps inside its card, its last parts
wrapping, since the link icon and Discuss take the end of its first line.

## Testing it

The engine's side is pinned in `backend/tests/engine/`, the read in
`tests/services/timeline/` and `TestGetTimeline` (`tests/api/projects/test_projects_timeline.py`), the
writes and the event in `tests/api/items/`, `tests/services/item_service/` and
`tests/services/test_project_event_service.py`. The browser suites are `frontend/tests/timeline/`,
with `tests/projects/badge.spec.ts`. They hold what only the page on its backend shows: an answer, a
mark, an Undo, a wait's request and a fold saved and read back (`decision.spec.ts`,
`question.spec.ts`, `action.spec.ts`, `confirmation.spec.ts`, `document.spec.ts`,
`archive-question.spec.ts`, `undo.spec.ts`, `waits.spec.ts`, `fold.spec.ts`), what arrives live
(`live.spec.ts`, `urgency.spec.ts`), an address opened in the app and the way back
(`addresses.spec.ts`, `phone-items.spec.ts`, `line-actions.spec.ts`), and, with what a session writes,
the documents (`card.spec.ts`, `settled.spec.ts`), Pilot's note and its alert (`pilots-note.spec.ts`,
`send-alert.spec.ts`), Pilot's jobs on their items (`jobs.spec.ts`), a conversation
(`conversations.spec.ts`, [`conversations.md`](conversations.md#testing-it)) and the debrief's notice
as it is placed (`debrief-notice.spec.ts`). `tests/work/close.spec.ts` has a work item closed under
the cancelled mark, `tests/chat/cancel-ask.spec.ts` an ask the chat calls off, done as cancelled,
`frontend/tests/work/timeline.spec.ts` the work items ([`work.md`](work.md)), and the `waits` fixture
a wait, its firings and its run ([`waits.md`](waits.md)).

What the timeline draws of what it read, and what a press on it calls, is the unit tests', beside the
components in `frontend/src/components/timeline/`:

- **The feed**: where it stands and what it follows (`timeline.browser.test.tsx`), where an address
  and a segment land (`timeline-landing.browser.test.tsx`), its urgent banner and "N open above"
  (`timeline-urgent.browser.test.tsx`, what counts there in `src/hooks/use-timeline.test.ts`, muted
  beside a ringed badge in `open-above-muted.browser.test.tsx`), its end once finished, its folded
  items, and the order of its rows, their dividers and their conversations (`rows.test.ts`).
- **An item**: its head with the parts it carries and its wraps on a phone, its title on one line, its
  text, its fold, a done line with its actions, its answer, its job and its menu on a phone, by the
  files whose names begin with `item`, a cancelled one's mark (`cancelled-mark.browser.test.tsx`), the
  link icon beside Discuss wherever the two stand (`link-pair.browser.test.tsx`), and *In the chat* on
  a done line and in a block's head (`src/components/chat/in-chat-button.browser.test.tsx`).
- **A block**, from its choice to the answer the record holds, closed, opened and drawn twice: a file
  for each kind (`block-decision.browser.test.tsx` and its like), Pilot's note in it
  (`block-note.browser.test.tsx`), which buttons have the mark of Pilot's job
  (`starts-work.browser.test.tsx`), and what an archived project disables
  (`archived.browser.test.tsx`).
- **A document**, inline, as its card, its settled sections and its *Send answers* with its dialog, by
  the files whose names begin with `document`, the rules they draw by in `document-state.test.ts`.
- **The rest**, each in a file of its component's name: a confirmation's card, the archive question, a
  wait, a conversation, the debrief's notice, Pilot's alert, a job's Retry, the ready box
  (`project-ready.browser.test.tsx`).

A spec makes its project with `projects.makeWithSession`, places items with `projects.place`, a
text written in the block DSL, and posts an agent's save with `projects.save`; `projects.answer`,
`markDone`, `send`, `reviewed`, `undo`, `timeline` and `block` drive the routes above, and `endTurn` and
`doneByPilot` end the session's turn and mark a document Done as Pilot ([`projects.md`](projects.md)
has the testing endpoints they call). A text with one block makes its item that block's kind, so a
spec's document carries two blocks or more. A spec measures where a jump lands with the page
objects' `topOf(part)`, the timeline's, the `overlay`'s and the panel's, against `ITEM_MARGIN` or
`BLOCK_MARGIN` (`tests/support/landing.ts`). The `timeline` page object
(`tests/support/page-objects/timeline-page.ts`) opens a project's timeline (`open`), or an
address (`openAt`), and reads its items, blocks, segments, cards, settled lines, attachments,
the urgent banner (`banners`, one or none) and done lines, their title (`lineTitle`, a link), Open,
Undo and Discuss, shown in a desktop spec only after `item.line.hover()` or the focus in the line,
and *In the chat*, Pilot's job on an item (`item(id).job`: `root`, `pulse`, `retry`), an opened
settled section's head (`settledHead(blockId)`), an item's head that says Pilot asked its writer
(`item(id).writerAsked`, pinned in `src/components/timeline/writer-asked.browser.test.tsx`), a
block's head that says so, a claimed action's line and its work item's link, and the mark of Pilot's
work that left it undone (`writerAsked`, `claim`, `claimWork`, `undone`, pinned in
`tests/work/clarification.spec.ts` and `claimed.spec.ts`), Pilot's line and its button
(`item(id).pilots`, `data-doing` the API's `doing`), a held block's line (`held`), the auto pilot
marks and chip
(`autopilotMark`, `autopilotChip`), the archive question's
buttons and Send (`archiveQuestion`), the ready box (`ready`, `{root,
resume, line}`, its Resume's form event `timeline.ready.resume`, pinned in `create-project.spec.ts`),
a block's Send (`block.answerSend`, `confirm.answerSend` on a confirmation's card), an open item's
kind and its fold (`timeline.item.kind`, `item.fold`, the box's `data-folded`), a conversation's
box and line (`conversation(id)`: `environment`, `session`, `live`, `running`,
`stop`, `title`; `lineTitle`, `open`, `lineTime`) and a wait's
button, what it waits on, its firings and its note (`item(id).wait`), the work
items a debrief's notice carries with their stages' times, Pilot's lines and its Details
(`item(id).stages`, `item(id).stage(workId)`, `item(id).notable`, `item(id).debriefDetails`) and the
parts under it (`item(id).carried(workId)`), Pilot's note in
a block (`pilotsNote`: `root`, `mark`, `text`, `answer`, `note`, `line`, `toggle`, `take`,
`start`), on an inline document or a one-ask item (`item(id).pilotsNote`) and its alert
(`item(id).alert`: `go`), which `projects.note(itemId, {block?, text?, suggested_answer?, suggested_note?,
offer?})` and `projects.alert(itemId, {text, awaits})` write as the pass does
(`tests/timeline/pilots-note.spec.ts`, `send-alert.spec.ts`); `slowNetwork`
(`tests/support/network.ts`) holds a write on its way, to see what shows while it saves, or a read,
until the call it returns, which lands it at once: made as soon as the held state is seen, it has the
spec wait for no delay. `holdAnswers`, beside it, holds the answers of one address of the API's, `*`
in it standing for any part, or of the requests there with one query, and lets every other request
pass, for a spec that sees one answer come and the next not yet: a delay for that would be one to
beat, which a busy host loses. A request held for over 8 s, the
dashboard's aside, brings the connection's tint over the page, which takes every click, so what a
spec presses while it holds one it presses by the keyboard; and a wait for one of the page's test
events has 10 s from its call, so it is made just before the held answers are let go.
What shows for a second or two only is held or noted as well. `holdFlashes(page)`
(`tests/support/flash.ts`), called before the act, has every flash, a jump's (`flash`) and an
arrival's (`fresh`), stand from its start until the call it returns, on the page as it is and on
those it opens after; `endFlash(part)` ends a jump's, which a spec does before it looks for a second
one on the same element, and `expectNoFlash(part)` sees that nothing at or in a part flashes, held
too, since a look that comes late finds no flash anywhere. `pressCopy(page, button, words)`
(`tests/support/clipboard.ts`) presses a copy button and sees its answer, the check, which the page
notes as it comes, and the toast; `allowClipboard(context)` and `copied(page)`, beside it, read what
was copied (`copy.spec.ts`). Whether an item counts for "N open above" is its article's
`data-actionable`. A spec asserting a live update waits for the stream first
(`deploymentSse.ensureConnected()`).
