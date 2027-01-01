# Chat's chats

Chat's chats are chats on no project: a **chat in an
environment**, a Claude Code session in a folder of an environment of the fleet a person picked, and
a **chat with Pilot**, Pilot's brain in the store, reading every project and changing nothing. Each
is a Standalone Chat, everyone's, made by its first Send and kept for good, and it runs as one or
more runs, each a Session of Session Kind `standalone` on no project, one open at a time. This page
is the server as built: the records, Chat's use on the session seam, a message and its sender's
line, Stop, the close and the resume, the title, what happens to a chat's environment, the store
over the chats in it, the routes, a chat's transcript and live frames across its runs, and each
person's read mark. Chat's screen, which draws them, is [`chat-screen.md`](chat-screen.md)'s; a
project's chat and a draft's definition chat are [`chats.md`](chats.md)'s; the picker and the
Environments popup [`environments.md`](environments.md)'s.

| Service | Does |
|---|---|
| `StandaloneChatService` (`standalone_chat_service.py`) | a chat's first Send, of either kind, and each later message; Stop; the pick on a chat whose environment is gone; a run's close on demand; what a new chat offers to pick |
| `StandaloneChatUse` (`standalone_chat_use.py`) | Chat's use on the seam, for both kinds ([`sessions.md`](sessions.md#a-sessions-use)) |
| `StandaloneChatTitles` (`standalone_chat_title.py`) | the title KubeCoder reports for a chat's session, read at its turns' ends |
| `StandaloneChatReadService` (`standalone_chat_read_service.py`) | the list and a chat as a person reads them, their read mark, and a chat's transcript |
| `StandaloneChatStreams` (`standalone_chat_stream.py`) | a view of a chat's live frames that follows it into each new run |
| `CoreBadges` (`core_badges.py`) | the dot of Chat, as Core is told it ([`core.md`](core.md#what-stands-now)) |

All are in `backend/app/services/`; the routes are `backend/app/api/standalone_chats.py`.

## The records

A chat is a row of `standalone_chats`, its runs rows of `standalone_chat_runs`, keyed by their
Sessions' ids, and each person's read mark a row of `standalone_chat_reads`
([`record.md`](record.md)). A chat's kind, its folder, its model and effort and `created_at` are set
at its first Send and never change; its `conversation_id` is set once, at the end of a turn of the
first of its runs to come up; its binding, its title and `last_message_at` are current state. A
chat in an environment is bound to that environment and has its folder; a chat with Pilot has
neither. A chat runs while it has an open run, a run with no `closed_at`, and is stopped otherwise.
A chat stands on no project's timeline, in no project's chat and in no `chat.md`, and no project's
act reaches it: no project's event names it, and Finish, Archive or a pause touch none of its runs.

## Chat's use

Every run of either kind is a Session of Kind `standalone`, which works no Project, has no surface
and is off the timeline. Its use, `StandaloneChatUse`, answers the seam's questions per Session,
reading its chat's kind where the two differ ([`sessions.md`](sessions.md#a-sessions-use)):

- **The gate** holds a run's start while the controller does not answer, and, for a run in the
  store, while the store's update is unlifted: a chat with Pilot's, and one whose chat is bound to
  an environment that is or was the store (`EnvironmentStore.was_a_store`). Never for a project's
  pause, a usage halt, the slot or the queue: a run takes no slot.
- **Where it starts.** A chat in an environment's run is placed in its chat's environment and
  folder from its birth, and its start brings that environment up by Pilot's start for a person,
  which takes no claim and stamps the environment's `started_for_person_at`
  ([`controller.md`](controller.md#the-start-for-a-person)), joining a start of it under way; a
  call there the controller does not answer holds the run at the gate as the outage, and a start
  that fails fails the run with the controller's words. Before each create of its session the
  start lists the chat's folder in that environment, a stopped one's too, a folder missing there
  failing the start ([`sessions.md`](sessions.md#the-session-start)): KubeCoder leaves an unboxed
  create's folder unchecked and would fail its first turn instead. A chat with Pilot's run takes the store as
  the record names it at its start, started where it is stopped, its cwd the store repo's root,
  `/work/PilotProjects`, as a project chat's start takes it ([`chats.md`](chats.md#the-start-in-the-store)).
  Where no store is configured, a chat with Pilot is refused and a chat in an environment goes on.
- **The box.** A chat in an environment's create has no box and no surface, as a session the
  operator starts there themselves: Pilot's server is not handed to it ([`mcp.md`](mcp.md)), so its
  turns record no Effect and add no Item. A chat with Pilot's create
  reads only (`reading_scope`, `session_scope.py`): boxed as a finished project's chat, its cwd
  read-only and nothing under `/work` writable, no surface, its `env` `PILOT_SESSION=<its
  Session's id>` and no `PILOT_PROJECT`, so the store's hooks take no write lock for it.
- **The lock order.** A send, a Stop, a failed start and a turn's end take the chat's row, `FOR NO
  KEY UPDATE`, before the run's Session's (`lock_chat`), as the project's uses take their project's.
- **A turn's end**, however it ended, makes the conversation the run started its chat's where the
  chat has none, and asks for the title (below). No follow-up turn and no nudge follow a turn: one
  that ends in an error, at the quota wall among them, leaves its Turn's error and the run open.

## A chat's first Send

`POST /api/projects/ui/chat` `{kind, environment_id?, cwd?, model?, reasoning_effort?, words}` makes
a chat with the signed-in person's first message, in one transaction: the chat, its first run, the
run's Session and its first Turn, its `send` record in its place, the Turn's cause `person`; the
Session then passes the gate as a start does ([`sessions.md`](sessions.md#the-session-start)). A
chat in an environment names the environment and the folder the pick yielded, taken as given; a chat
with Pilot names neither. It answers `201` the chat. A refused Send writes nothing.

- **Its model and effort** are the picked values of two lists, Model Family (`sonnet`, `opus`,
  `fable`) and Reasoning Effort (`low`, `medium`, `high`, `xhigh`, `max`), in their menus' order.
  A Send that names none takes the brain's, `BRAIN_MODEL` and `BRAIN_REASONING_EFFORT` as deployed,
  for both kinds of chat, one default for every new chat with nothing of Chat's own to deploy
  (D331). A value off its list is refused "'<value>' is no model on the list", or "no effort". Both
  stay the chat's for good, each run's Session taking a copy. **`GET /api/projects/ui/chat/offer`**
  answers the two lists and the defaults, `{models, reasoning_efforts, default_model,
  default_reasoning_effort}`.
- **A chat in an environment's** environment is asked for on Pilot's first touch of it, before anything
  is written, and [the app's copy of it](agents.md#the-copy-of-an-environment) is made with the chat; an
  environment the controller does not have is a `404`, and a controller that does not answer, or fails,
  that touch a `502`.
- **Its title** is its first message's words as KubeCoder titles a prompt (`prompt_title`): its
  lines joined with spaces and trimmed, then, past 200 UTF-16 code units, cut there, trimmed and
  ended with "…".
- **The refusals**, `409` "Cannot send a message because …", or "… send a message to Pilot
  because …" for a chat with Pilot: a caller who has not chosen a handle; a model or an effort off
  its list; "no controller is configured"; for a chat with Pilot, "Pilot has no store environment"
  and, under an unlifted store's update, "Pilot is updating"; for a chat in an environment that is
  or was the store, under an unlifted update, "Pilot is updating its store". A body with no words,
  a chat in an environment naming no environment or folder, or a chat with Pilot naming one, is a
  `400`.

## A later message

**`POST /api/projects/ui/chat/<id>/messages`** `{words}`, as the signed-in person, whoever started
the chat, is taken under the chat's row's lock, held to the commit, so of two people's messages at
once the first is taken and the second meets its turn in flight. With the chat's run open, the
message is a Turn of it, sent as `RelayService.send` sends one, which re-creates a controller
session that is gone ([`sessions.md`](sessions.md#the-send)). Outside the store it goes out only
once Agents has [the chat's lease for it](leases.md#a-message-to-a-chats-open-run), for which the
chat's row is let go and everything checked again under it; with no answer of Agents' the Turn is
written ended, as where the controller failed the send. With none open, it is the first Turn of the
chat's next run, whose Session takes the chat's folder, model, effort and conversation: it resumes
the conversation where the chat has one, and starts afresh where none of its runs came up. A chat in
an environment's next run is in the environment the chat is bound to then; a chat with Pilot's in
the store as the record names it then. Every message moves the chat's `last_message_at` and tells
`turn_began`. It answers `201` `{chat, run, turn, error}`, `error` the send's failure where the
controller failed it, the Turn written ended. It is a `409` for a caller with no handle, "a turn is
in flight" while a turn of the chat is, its start held or under way or a stopped turn still ending
among it, "no controller is configured", "Pilot has no store environment" for a chat with Pilot,
and, under an unlifted store's update, "Pilot is updating" for a chat with Pilot and "Pilot is
updating its store" for one bound to an environment that is or was the store: chats in every other
environment go on. A message whose send began before the update was made lands with its run's start
held at the gate. An unknown chat is a `404`.

**The sender's line.** A Turn's message is the person's words after the line `The message, from
<handle>:` where the chat has no conversation to resume, or where the chat's latest Turn with an
author, across all its runs, is another person's or there is none, and the words alone otherwise. So
the first message of a run that starts afresh, after runs that never came up, names its sender even
where the same person sent the message before, which Claude never saw (D333). The line names no
standing: a chat on no project has no members. The message quotes no item. The Turn's `words`, and
so its `send` record, are the words alone.

**A chat with Pilot's brief.** The first Turn of a chat with Pilot's run that starts its
conversation afresh, its first run's or one after runs that never came up, carries the brief before
the message (`BriefService`'s `pilot_chat`), its blocks a blank line apart: `/chat`, which loads
PilotProjects' chat skill; `Pilot's brief · a chat with Pilot · <UTC stamp>`, naming no project,
and on the line under it `The stage's address: https://<stage>/projects/`, where a project's link
would stand, before which a link puts its project's folder ([`permalinks.md`](permalinks.md));
the line that it changes no project, ``You change nothing of a project's — you have no
`pilot-store`, and nothing under `/work` is yours to write.``; then the message, its sender's line
always before the words, since the chat has no conversation to resume. It carries no project's
state, no handbook and no switch. A run that resumes the conversation is sent no brief.

## Stop

**`POST /api/projects/ui/chat/<id>/stop`**, no body, as the signed-in person, whoever sent the
message, ends the chat's turn in flight where it is, under the chat's row's lock, through the path a
project chat's Stop takes (`SessionStartService.stop_chat`, [`sessions.md`](sessions.md)): a turn
running is interrupted once the request commits, its run left open and its conversation kept, and a
controller that does not answer lets it run out. A turn stopped before its run's Session came up,
its start held, its environment starting or its controller session being created, ends unsent, and
the run closes at that Turn's end, the environment's start carrying on: the next message starts the
chat's next run. It answers `200` the chat. It is a `409` "Cannot stop Claude's answer because no
turn is in flight", or "it was stopped already" for a stopped turn still ending, and for a caller
with no handle; an unknown chat is a `404`.

## The close

A run closes once, `closed_at` set and `closed` told; the chat keeps everything it holds, its
transcript, binding, folder, model, effort and conversation, and its next message starts its next
run. A run closes at five things:

- **The close timer**, `chat-close`, as it closes a project chat
  ([`chats.md`](chats.md#the-close)): an open run whose last turn ended `CHAT_CLOSE_TIMEOUT` ago or
  more, with no Turn in flight, under its Session's lock: its controller session, where it has one,
  ended first and its Session then `ended`; a controller that does not answer leaves it open for the
  next round.
- **The store's update** of act `reset` or `create`, at its `stopped_at`: every open run in the store
  not `held` (below).
- **Its environment stopped or gone** under it (below).
- **A failed start**, at its failed Turn's end, in the failure's transaction, its Session `failed`.
  Its `start-failed` record's reason and its Turn's error are the controller's words alone, the
  environment start's reason or a refusal's title, a folder's listing's among them
  (`StandaloneChatUse.start_reason`); where the controller gave none, the reason is empty and the
  Turn's error "Failed", so that the turn reads failed with no reason. The Session's error keeps
  the start's own sentence.
- **A Stop before its Session came up** (above).

The first three write the close's `server` record, `{"type": "closed", "cause": <cause>}`, its
cause `timeout`, `store_update` or `environment_stopped`, the run's last: now where no Turn of it is
in flight, and otherwise at that Turn's end (`ChatCloseService.record_close`). A failed start and a
Stop before come-up write none: their Turn's end says it. A chat's Stopped divider is that record,
never `closed_at`.

## The resume

A stopped chat's next message, whoever sends it, starts a run that resumes the chat's conversation
in its environment and folder, on its model and effort: a fresh session where the chat has no
conversation, none of its runs having come up. A resume that fails ends its Turn with its reason,
as any failed start does, and closes the run; no fresh session stands in for it.

## The title

From its first Send a chat holds the title of its first message. Once its first run's first Turn
has ended with no `error`, each turn's end of its runs asks for the title KubeCoder's worker derives
for the latest run's controller session, read on a loop of its own, `chat-title:<chat id>`, once the
end commits, while that session's name still holds the run's conversation
(`ControllerSessions.get_session_holding`); the snapshot's `title` ([`controller.md`](controller.md)).
KubeCoder reports a title as a string alone, so Pilot tells what it is from what it holds
(`reported_title`):

- the session's name, KubeCoder's fallback, keeps the title shown;
- a message sent in the chat, as KubeCoder may report it, is a prompt: whole, as its prompt rule
  titles it, or, for one that opens with a slash command, as Claude Code records the command, its
  name, a space and the rest trimmed, whole or so titled; the title is then its person's words by
  the prompt rule, never the sender's line or a chat with Pilot's brief, and a message of the
  server's own keeps the title shown;
- the command a message opens with, a chat with Pilot's `/chat`, keeps the title shown;
- anything else, a title set or generated or a summary, is the title as it reads.

A read that fails, the outage's among them, keeps the title shown. A title changed is written under
the chat's row and told `titled`. A chat whose first start failed keeps its first title for good.

## A chat's environment

A chat names its environment as KubeCoder names it now, by [the app's copy of
it](agents.md#the-copy-of-an-environment), which follows Agents' events; once KubeCoder no longer has it,
by its last name, keeping its repository, `repo` as the controller last reported it; and by its id where
no report of it reached Pilot. It is **gone** once its copy's `last_state` is `gone`: deleted from the
popup or elsewhere. A stopped environment is not gone.

**What holds it.** A turn of a chat holds its environment by [a lease](leases.md#what-has-a-lease), from
before its message goes out to its end: no stop of Pilot's stops the environment, and no start takes it.
Between its turns nothing holds it, so one of the pool's whose chat is between turns may be taken or
deleted.

**Stopped or gone under it.** Its environment stopped, by a person, by KubeCoder or by the room made
at the node's cap, or deleted, closes its open run, its close's record `environment_stopped`, the
chat keeping its binding: at the end of a turn in flight, which the relay ends where it is, or, with
none in flight, once the copy of the environment says so (`EnvironmentStops`,
[`sessions.md`](sessions.md#an-environment-restarted-or-stopped-under-the-turn)). A turn in flight
its environment's deletion ended fails, "It was deleted". A restart under a turn closes nothing: the
relay carries the turn on once the environment is back.

**The pick.** **`PUT /api/projects/ui/chat/<id>/environment`** `{environment_id}` binds a stopped
chat whose environment is gone to another environment of the same repository, running or not, in its
own folder, for everyone, under the chat's row's lock, and tells `bound`. It starts nothing: the
next message resumes the chat there. The environment is asked for on Pilot's first touch as the
first Send asks for it, and the pick is checked again behind the answer. It answers `200` the chat.
It is a `409` "Cannot pick an environment because …": "a chat with Pilot is bound to no
environment", "its environment is not gone", "it is still running", "<name> is deleting" or "<name>
is gone", and "<name> is not of the chat's repository"; a `404` for an unknown chat or an
environment the controller does not have, and a `502` for a controller that does not answer, or
fails, the touch.

**The bind back.** A run whose start finds the chat's folder missing from its environment, by the
listing before its create (`MissingFolder`, above), fails as any start does and binds its chat back,
in that transaction, to the environment it ran in before, where that is another, told `bound`: the
environment of the chat's latest earlier run that came up, else of its first run. A failure of any
other kind, a create's refusal among them, keeps the chat where it is bound. A chat whose picks
failed one after another is bound back to its gone environment each time.

## The store over the chats in it

A run is in the store while it runs in an environment that is or was the store, or, holding none
yet, is a chat with Pilot's ([`store-update.md`](store-update.md#the-sequence)). The store's update
stops those `running` or `starting` as it stops a project chat's, and at its `stopped_at`, in that
transaction, closes every open run in the store not `held`, its close's record `store_update`; a
held one's start goes on at the lift, and the next message after the lift to a closed one's chat
resumes it in a run of its own. The restart on drift waits while one runs or starts. The switch to
a new store binds every chat bound to the store it replaces to the new one, in its own folder, told
`bound`, before the store's Sessions move: its next message resumes its conversation there.

## The list and a chat

**`GET /api/projects/ui/chat?find=&offset=&limit=`** answers `{chats, more}`: the chats Chat's first
Send made, everyone's, by `last_message_at`, newest first, `limit` (20 by default, 1 to 200) after
the first `offset`, and `more`, how many the list holds after the page. No project's chat,
conversation or session, and no session started elsewhere, is one of them. `find`, case-blind,
matches the title, the environment's repository or name, and, where its text is part of "pilot", a
chat with Pilot. **`GET /api/projects/ui/chat/<id>`** answers one chat, `404` for an unknown id.

A chat reads as `{id, kind, title, running, answering, unread, people, environment, cwd, model,
reasoning_effort, last_message_at}`: `running` while it has an open run; `answering` while that
run's Session is `held`, `starting` or `running`; `people`, the distinct authors of its Turns across
its runs, in the order of their first, read and never stored; `environment`, `{id, name, repo,
gone}` as above, null for a chat with Pilot.

**Unread and the read mark.** A chat is unread for a person only while they are among its people
and a Turn of it ended after their read mark, or, with none, after their first message to it.
**`GET /api/projects/ui/chat/unread`** answers `{unread}`, whether any chat is unread for the
signed-in person, over every chat by that rule, whatever page of the list a browser holds, for
Chat's tab; false for a caller with no handle.
**`PUT /api/projects/ui/chat/<id>/read`**, no body, writes their mark, one per person and chat, at
now, and answers `{read_at, unread}`; their own connections alone are told `read`, so that their
other devices drop the dot at once. It is a `409` for a caller with no handle, `404` for an unknown
chat. [Core has the dot too](core.md#what-stands-now), by the same rule and two seconds after a
reply's end, for every person for whom a chat is unread.

## The transcript and live frames

**`GET /api/projects/ui/chat/<id>/records?run=&after=&limit=`** answers `{runs, records, more}`:
every run of the chat, in order, each `{id, opened_at, closed_at, resumes}`; and up to `limit` (200
by default, 1 to 1,000) records after the position, the run `run`, the chat's first where none is
given, and the record number `after` in it, across the runs in order, each `{run, record}`, the
record in a Session's record shape ([`sessions.md`](sessions.md#the-stream)), read through the one
read. A `send` record's `message` is the person's words alone. A run `resumes` where its Session's
conversation is one an earlier run of the chat started and it is open or its session came up, its
Session's `started_at` set: a resume closed at a failed start or by a Stop before come-up resumes
nothing. A chat's runs go in their Sessions' `created_at` order. An unknown chat, or a run not the
chat's, is a `404`.

**`POST /api/projects/ui/chat/<id>/stream`** `{request_id, view}` opens a view of the chat's live
frames on the caller's connection, across its runs: its latest run's and those with a Turn in flight
from now on, then each new run's once the transaction that made it commits, before the browsers
hear of the turn it began. They travel as every Session's frames do, the SSE event `session`, its
`session` naming the run, each run's hub keyed `standalone-chat:<chat id>:<view>`. A view reads what
came before by the records route, again from its position when it hears `made` or `turn_began`, and a
record it gets both ways is the same run and `seq`. It answers `204`, `409` `NOT_CONNECTED` where
this process holds no connection under `request_id`, `403` for another user's connection and `404`
for an unknown chat. **`DELETE`** on the same path closes the view, `204`, `403` for another user's
connection. A view's close and the follow of a new run exclude each other: the close drops the view
and reads its runs in one step, and a follow that took the run before it looks again once it has
subscribed, letting the run's hub go where the view went meanwhile, so that a closed view follows
nothing.

## Chat's event

What the browsers are told of a chat is the SSE event `standalone_chat_changed`, `{chat_id,
change}`, to every person's connections once the transaction commits: `made` (its first Send),
`turn_began` (a later message), `turn_ended` (a turn ended, however it ended, a failed send among
them), `closed` (a run closed), `titled` (its title changed) and `bound` (bound to another
environment, by a pick, the bind back or the store's switch); and `read`, a person's mark moved, to
that person's connections alone. At Core it goes on [a channel for all but `read`, and on one of the
person's for that](core.md#its-events-on-cores-channels).

## Who calls

Every route is behind the API's `editor` gate, and every chat is everyone's. A caller who has not
chosen a handle reads, but sends no message, stops nothing and marks nothing read
(`require_person`); the pick takes no person. A chat is addressed by its own id alone, never by a
run's Session or KubeCoder's session, and a message goes through these routes alone: no route sends
to a run's Session.

## Its cost

A chat's turns keep their tokens and cost as every Turn does ([`usage.md`](usage.md)), and the
analysis dashboard reads them on no project, in the sitting they fell in, under the Source "Chat"
and the Work types "Chat in an environment" and "Chat with Pilot" ([`dashboard.md`](dashboard.md)).
The labeller is handed a run's conversation as a Session of Kind `standalone`, its `repo` none
([`collection.md`](collection.md#the-inventory)).

## Testing it

**`POST /api/projects/testing/standalone-chats/<id>/close`**, no body, one of the record's testing routes
([`projects.md`](projects.md)), closes the chat's open run now as the close timer closes one,
`timeout`, for the dev stage's checks, which cannot wait out the timer: `204`, `409` "Cannot close
the chat because it is stopped" or "… because a turn is in flight", `404` for an unknown chat, `502`
for a controller that does not answer, or fails, the session's end, and `400` on `prd`.

The tests are `backend/tests/services/standalone_chat/`,
`test_standalone_chat_use.py` and `test_environment_stops.py`, `backend/tests/api/standalone_chats/`,
and `backend/tests/models/test_standalone_chat.py` with the revision's
`backend/tests/migrations/test_0074_standalone_chats.py`, on the fake controller
([`controller.md`](controller.md#the-fake)), which titles a session as the worker does.
`tests/support/environments.py`'s `chat_run` makes a chat in an environment with its open run, and
`tests/support/dashboard.py`'s a run of either kind for the dashboard's tests.
