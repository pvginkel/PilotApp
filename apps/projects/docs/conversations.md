# The conversations

A conversation is a session outside Pilot talking to a project's brain through `pilot-projects`
([`mcp.md`](mcp.md#the-projects-surface)): a headless Claude Code session in the store
environment, as a project's chat is, which the caller's first message opens, briefed, and which
takes the caller's later messages one at a time. Several stand open on one project at once, beside
its chat and its jobs and never in their queue, from one calling session or from several. A
conversation is its calling environment's: no other environment's session reaches it. It closes by
its caller's end, after a quiet spell, and when its project finishes, reopens or is archived. The
project's people see it on the project's timeline, where it opened, and read its transcript at an
address of its own, where they may stop Pilot's answer but never write. This page is the
conversation as built: whose it is, its routes, the opening, a message, the reply, the interrupt
and the end, the close, the brief, the conversation on the timeline, its transcript and its Stop.
The surface's tools and the long poll that waits for a reply are [`mcp.md`](mcp.md)'s;
what a conversation shares with a chat, its start in the store, the handbook's notice, the
follow-up turn and the Stop, is [`chats.md`](chats.md)'s, which also renders it in `chat.md`; the
start, the send and the relay are [`sessions.md`](sessions.md)'s, and the table is
[`record.md`](record.md)'s. The store's frame for it is PilotProjects' chat skill, its section
`## A conversation`, and `rules/placement.md`'s `## Work born of a conversation`, which places the
work it asks for by repository, never in the caller's environment.

| Service | Does |
|---|---|
| `ConversationService` (`conversation_service.py`) | the opening, a message, the caller's interrupt and end, and a person's Stop |
| `ConversationCallService` (`conversation_call_service.py`) | a caller's request, whichever of the API's addresses it came to: who calls and from where, and then the service that does it |
| `ConversationReadService` (`conversation_read_service.py`) | whose a conversation is, the caller's list, the reply to the latest message, and one of a project's conversations as a person's Stop answers it |
| `conversation_timeline.py` | a project's conversations as its timeline draws them: each one's place, its title and whether Pilot answers in it |
| `ChatCloseService` (`chat_close_service.py`) | the close, a chat's and a conversation's ([`chats.md`](chats.md#the-close)) |
| `ConversationUse` (`conversation_use.py`) | a conversation's Session's use, what the shared steps ask of it ([`sessions.md`](sessions.md#a-sessions-use)): its project's box and row, its project and `chat.md` told what moved, a failed send among them, its close and the follow-up turn |
| `BriefService` (`brief_service.py`) | the brief, `BriefService.conversation` |
| `CallerEnvironmentService` (`caller_environment_service.py`) | the caller's environment, by its copy ([`controller.md`](controller.md#environments-on-demand)) |

All are in `backend/app/services/`.

## Whose it is

A Conversation is a Session of kind `conversation`, its row in `conversations`
([`record.md`](record.md)): its project, the Environment it was opened from and the name of the
session that opened it there, none where the call named none. Who opened it is its first Turn's
author, the service user the call came as. It answers to its opener alone
(`ConversationReadService.owned`, `opened`): a call about it from another service user or from
another environment, one that names no environment among them, is answered as for an id that never
was, `404` "Conversation <id> was not found", and a list holds none of it. The session's name is
kept and shown, never checked, so a later session of the same environment finds its predecessor's
conversations and talks on in them.

## The routes

The routes stand in two sets on the one service, `ConversationCallService`: these, which
`pilot-projects` calls, and those of [the external API](external-api.md#the-conversations), at
`/api/projects/pilot-conversations`, with shapes and a gate of their own, which [the fleet's MCP
server](../../mcp/docs/server.md) calls. Both come as the same service user, so a conversation
opened by one way goes on by the other, from the environment that opened it.

`backend/app/api/conversations.py`, behind the API's `editor` gate, is the service user's alone,
its second write beside starting a project ([`sign-in.md`](sign-in.md#the-service-user)): a person
is a `409`, "Cannot … because you do not call as a service user". Each reads where the call came
from in its two headers, `X-Pilot-Environment`, the environment's id, and `X-Pilot-Session`, the
session's name there, an empty one none, as `pilot-projects` forwards them
([`mcp.md`](mcp.md#the-projects-surface); `calling_session`, `backend/app/api/calling_session.py`,
reads them for both sets). A conversation is answered as `{id, project_id,
environment, session, opened_at, closed_at, close_cause, turns, in_flight}`: the caller's
environment's id and session's name, `opened_at` its Session's creation, `turns` the count of its
Turns, and `in_flight` whether one is in flight, when it takes no message.

| Route | Does |
|---|---|
| `POST /api/projects/conversations` `{address, words}` | opens one on the project at the address, `201` the conversation, its first turn in flight |
| `GET /api/projects/conversations[?address=]` | `{conversations}`: those the calling environment opened, open and closed, in the order they opened, of the one project an address names where it names one |
| `GET /api/projects/conversations/<id>` | the conversation |
| `POST /api/projects/conversations/<id>/messages` `{words}` | its next message, `201` `{conversation, seq, error}`, the Turn's number in it and the error of a send the controller failed |
| `GET /api/projects/conversations/<id>/response` | the reply to the latest message as it stands, `{turn, state, text}` (below) |
| `POST /api/projects/conversations/<id>/interrupt` | stops the turn in flight, the conversation kept |
| `POST /api/projects/conversations/<id>/end` | closes it, `ended` |

An opening is a `400` with no words, no address or no environment header, a `404` for no project
at the address, and a `409` for a draft ("its project is a draft"), an archived project ("its
project is archived"), while the store's update is unlifted ("Pilot is updating",
[`store-update.md`](store-update.md)), and with no controller configured or no store.
A list is a `400` for an empty address and a `404` for no project at it. A message is a `400`
with no words and a `409` for a closed conversation ("its conversation is closed"), an archived
project's, while the store's update is unlifted, and while a Turn of it is in flight ("a turn of
its conversation is in flight"). None of them waits: the reply's route answers at once, and the
wait for a turn's end is the MCP process's ([`mcp.md`](mcp.md#a-conversation)), or [the fleet's MCP
server's](../../mcp/docs/server.md#the-wait-for-a-reply).

## The opening

`ConversationService.open` refuses a draft, whose definition chat alone writes its `project.md`,
and an archived project; a finished project takes one, which reads only, as its chat does. It asks
Agents for the caller's environment before it takes any lock
(`CallerEnvironmentService.reported`), then, under the project's row locked as a change of its
standing locks it ([`projects.md`](projects.md)), makes the copy of the environment where Pilot has none
(`row`): by the answer, else named by its id, so that no opening is refused for
where it came from (D235); Agents' events keep it current as they do every copy
([`agents.md`](agents.md#the-copy-of-an-environment)). Then it writes a Session of kind `conversation`, in no
environment until its start takes the store, its `cwd` the store repo's root and its model and
effort `BRAIN_MODEL` and `BRAIN_REASONING_EFFORT`, as a chat's ([`chats.md`](chats.md)); the
Conversation; and Turn 1, the brief (below) followed by the words, its author the service user,
its `words` the words alone. The Session starts through the gate as a chat's does
(`SessionStartService.start_brain`): held while the store's update is unlifted and while the
controller is unreachable, never for the pause or a usage halt, taking no slot and waiting behind
no job. Its start, its box and its surface are a chat's: in the store, boxed to the project's
folder and handed `pilot-store`, a finished project's reading only with no surface
([`chats.md`](chats.md#the-start-in-the-store)). An opening records `send`, which moves `chat.md`,
and its Session's moves raise `ProjectChanged` ([`engine.md`](engine.md)).

## A message

`ConversationService.send` takes the caller's next message under the conversation's Session's lock,
after its project's row held shared: refused for a closed conversation, an archived project's, and
while a Turn of it is in flight, its start held or under way, a turn running, or a stopped one not
yet ended, read from the record with no controller call. Nothing is queued. The message is a Turn of
the conversation, its author the service user, the words verbatim, after the server's handbook
notice where the handbook changed since its previous Turn, as a chat's
([`chats.md`](chats.md#before-the-words)); a later message carries no heading, its author never
changing, and no list of what changed in the record. It goes through the relay's send, which creates
the controller session again where it is gone ([`sessions.md`](sessions.md)). A conversation whose
start failed, or was stopped before its brief went out, starts afresh with the next message,
briefed, in the same conversation. A send the controller failed is written and ended with its
`error`, which the route answers with its `201` and the `send` tool raises.

A turn that ends with a save of its own still held gets the server's follow-up turn, as a chat's
([`chats.md`](chats.md#the-follow-up-turn)): it has no author, and a message while it runs is
refused as one while any Turn is in flight. A turn that dies at the quota wall gets no nudge, as a
chat's does ([`usage.md`](usage.md)).

## The reply

`ConversationReadService.reply`, the `response` routes', reads Pilot's reply to the caller's
latest message as it stands, from that message's `send` record on, the server's follow-up turns
after it among them:

- `state` is `running` while a Turn is in flight or the last has not ended; else `error` where a
  Turn since the message has an `error` or its start failed, its `start-failed` record read since
  the message; `interrupted` where the last Turn ended on an interrupted result or on none,
  stopped unsent or its environment stopped under it; and `done` otherwise;
- `turn` is the caller's latest Turn's `seq`, the number the message's route answered; the `response`
  route above leaves it out on `running`, and the external API's has it there too;
- `text` is every main-thread text Pilot wrote since the message, in order, joined by
  `"\n\n---\n\n"`, KubeCoder's separator, an error's reason its last section, and none where
  there is none; on `running` it holds the texts so far.

A conversation whose turn has ended answers the same reply until the next message, and a closed
one its last.

## The interrupt and the end

**The interrupt** (`ConversationService.interrupt`) stops the Turn in flight by the service user,
as a person's Stop stops a chat's (`SessionStartService.stop_chat`, [`chats.md`](chats.md)), and
keeps the conversation open. After a running turn's interrupt a message is refused until the relay
has ended that turn, then goes to its thread; after one of a start held or under way, the next
message starts it afresh, briefed.

**The end** (`ConversationService.end`, `ChatCloseService.end`) stops a Turn in flight the same
way and closes the conversation, `ended`. It calls no controller: the Session stays `idle` or
`stopped`, and the worker reaps the idle controller session.

Neither refuses for what it finds: an interrupt with no Turn in flight, a closed conversation's
included, and the end of a closed conversation change nothing, as KubeCoder's interrupt of an idle
session and its end of one gone. Both lock the project's row shared, then the Session's, and
answer the conversation as it then stands.

## The close

A conversation closes once, `closed_at` and `close_cause_code` written together, and takes no
message after it:

- **`ended`**: its caller's end (above);
- **`timeout`**: the timer `chat-close` closes it as it closes a project chat, `CHAT_CLOSE_TIMEOUT`
  after its last turn ended with no Turn in flight, its controller session ended first and its
  Session `ended` ([`chats.md`](chats.md#the-close));
- **`finished`**, **`reopened`**, **`archived`**: Finish, Reopen and Archive close every open
  conversation of the project in the transition's transaction, after `stop_project` stopped its
  Sessions, which locks every open conversation's Session first, so that no message's send comes
  between ([`sessions.md`](sessions.md)). They call no controller, as for a chat.

Its close writes the chat's `server` record, `{"type": "closed", "cause": <cause>}`, and the end
of its stopped turn writes it where one is in flight, so that the record is the Session's last.
The close moves `chat.md` and raises `ProjectChanged`. The store's update stops a running or
starting conversation by Pilot and leaves it open, and holds a conversation's start until its lift,
as a chat's ([`store-update.md`](store-update.md)).

## The brief

The brief is Turn 1 of a conversation (`BriefService.conversation`), Markdown, a chat's brief under
a kind line of its own (`CONVERSATION_KIND_LINE`), which names its caller as `chat.md`'s heading
does (`caller_named` in `backend/app/engine/views.py`): the environment's name, then in brackets its
id and `, session <name>`, the latter left out where the call named none.

```
/chat

Pilot's brief · a conversation with a session in RecipeBox-2 (example-recipebox-1a2b3c, session ui-sweep-triage) · project "Soup club" · /work/Projects/soup-club · 2026-10-26T09:30:15Z
The project's link: https://pilot.example/projects/soup-club/

Auto pilot: off — the granted column asks for this session (rules/grants.md).

The message, from the session in RecipeBox-2:
How is the fix going?
```

In an open project it has the chat's switch, its unattended line while the project is unattended
and its pause line while it is paused; in a finished one, the chat's finish line in place of them ([`chats.md`](chats.md#the-brief)). Then
the project's state and the handbook whole, as the chat's brief carries them
([`chats.md`](chats.md#the-projects-state)), left out of the example above. It has no
earlier-chats line and no record of what changed since: a caller reads its own conversations
alone. The caller's words close it under `The message, from the session in <environment name>:`.

## On the timeline

A conversation stands on its project's timeline, where it opened, and is no item: the timeline's
read carries the project's conversations beside its items, never among them, open and closed and
whoever opened them, in the order they opened (`conversations`,
[`timeline.md`](timeline.md#reading-it)). So none is in `timeline.json` or `list_items`, and none
is an ask: none counts in the badge, in "N open above" or for a notification, and no person closes
one or undoes anything on it. Its Session Kind is on the timeline ([`record.md`](record.md)). The
timeline draws it as a box while it is open and a done line once closed, never a quiet one
([`timeline.md`](timeline.md#the-timeline)). `on_timeline`
(`backend/app/services/conversation_timeline.py`) reads each one's place and title at every read,
and stores neither:

- **Its place** is before the first item, in `seq` order, created later than its Session, else
  after the last item. An item created in the same instant stands above it, and conversations
  placed before the same item, or after the last, stand in the order they opened. Every item
  counts, Pilot's jobs and the archive question among them, and an item created later never moves
  it.
- **Its title** is Claude Code's session-title rule as KubeCoder copies it, read from its caller's
  messages, its Turns' `words`, and never from Pilot's brief, which no Turn's `words` holds. It is
  the newest message that resolves to a title: each newline made a space and the whole trimmed,
  cut where it runs past 200 UTF-16 code units, trimmed again and ended in "…". An empty message
  resolves to none, nor does one naming a slash command, `<command-name>…</command-name>` anywhere
  in it, nor one opening with an XML-like tag or with an interrupt marker, `[Request interrupted by
  user…]`. Where none resolves, the title is the first slash command a message names, else the
  caller's environment's name, followed by ` · <session>` where the call named one. It moves with
  each message: a message whose send the controller failed raises `ProjectChanged` for it
  (`RelayService`), as the moves of the conversation's Session's state, its opening and its close
  do.
- **Whether Pilot answers in it**, `answering`, is its Session `held`, `starting` or `running`,
  the states its Stop ends, and `answering_since` the start of the turn it answers, which the box's
  running time counts from.

## Its transcript

At `/projects/<project>/conversations/<conversation>`, under the project's address, by its id, the
project's route opens the conversation's transcript where a work item's session log opens
(`ConversationOverlay`, `frontend/src/components/overlay/conversation-overlay.tsx`;
[`work.md`](work.md#the-session-log)): off a phone in the session log's popover, over the tab the
project's tab line showed last, and on a phone as a view pushed over the tabs
([`projects-screen.md`](projects-screen.md#a-project-on-a-phone)). The box's title and the line's title and Open
go there, and on a phone a tap on the line ([`timeline.md`](timeline.md#the-timeline)). The external
API hands out the full address as the conversation's link (`conversation_link`,
`backend/app/engine/permalinks.py`), which is no [permalink](permalinks.md). It reads the
conversation from the timeline's read, so it moves as the timeline does, and an address that names
no conversation of the project, or a read that failed, reads "The conversation did not load."

- **Its head**: the conversation's icon and "Conversation", `Conversation <id>` its tooltip, over
  the caller's environment in a work item's env chip, going nowhere, at 600px and below its icon
  alone with its popover (`EnvironmentChip`, [`ui.md`](ui.md), D312), ` · <session>` where the
  call named one, and " · Open" or " · Closed"; while Pilot answers, Stop.
  It has no Discuss.
- **Its body** is the transcript as a chat's (`ChatSection`, [`chats.md`](chats.md#the-chat-tab)),
  streamed from its first record: the caller's messages on the right under the environment's name,
  Pilot's replies with their steps, the working cue and the phantom, and "Conversation closed ·
  <time>" where it closed. It stays at its end while it grows, until the reader scrolls away. It
  has no composer: no person writes into a conversation.

## Its Stop

**`POST /api/projects/ui/projects/<id>/conversations/<conversation id>/stop`**, no body, is a chat's Stop of
Pilot's answer in the conversation, by the signed-in person (`ConversationService.stop`, which
locks the project's row before `stop_chat` locks the Session's), and answers the conversation as
`{id, environment: {id, name}, session, opened_at, closed_at, close_cause, answering}`, `answering`
false (`ConversationReadService.one_of_project`); it is a `404` for an unknown id or another
project's, and a `409` for a caller who has not chosen a handle and where Pilot is not answering,
in the chat's Stop's words. It is in `backend/app/api/project_conversations.py`, behind the API's
`editor` gate. The box's Stop and the transcript's (`useConversationStop`,
`hooks/use-conversations.ts`) take it at once, with no question first, where a work item's Stop
asks ([`work.md`](work.md)), and its answer clears `answering` in the timeline as read, so that
neither shows Stop again before the event's read lands. A conversation's records are its Session's,
read by the session routes by its id and followed on its channel ([`sessions.md`](sessions.md#the-stream)).

## Testing it

The backend's tests are `tests/services/conversation_service/` (the opening, the caller's
row, several at once, the refusals, the later messages, the notice, the store's update, the
interrupt, the end, the transitions and a message meeting one, the transcript, a person's Stop),
`tests/services/test_conversation_read_service.py` (whose it is, the caller's list, one of the
project's, the reply), `tests/services/test_conversation_timeline.py` (the title's every step, the
place's edges, whether Pilot answers, the title's moves), `TestConversations` in
`timeline/test_timeline_service_work.py`, `TestConversation` in `brief/test_brief_service_definition_chat.py`,
`TestCloseConversations` in `test_chat_close_service.py`, its use's `test_conversation_use.py`,
`tests/api/conversations/`,
`tests/services/test_conversation_call_service.py`, the external API's in `tests/api/external/`
([`external-api.md`](external-api.md#testing-it)), `tests/api/test_project_conversations.py` (the
Stop), `tests/models/test_conversation.py` and the revisions' tests, `tests/migrations/test_0043_conversations.py` and
`test_0063_a_conversation_on_the_timeline.py`; the tools are in
`tests/pilot_mcp/` ([`mcp.md`](mcp.md#testing-it)). `tests/support/chats.py`'s
`open_conversation(opener=)` writes a conversation with its first Turn, and `close_conversation`
closes one.

The browser's specs are `frontend/tests/timeline/conversations.spec.ts`, a conversation as it
comes in, is stopped and closes, and on a phone opens its transcript, and
`frontend/tests/chat/conversation-transcript.spec.ts`, the transcript at its address, as it streams, is
stopped and closes, and where it does not load. The unit suite has what its
box and its line draw (`conversation-item.browser.test.tsx`), the environment's icon in the box on a
phone (`conversation.browser.test.tsx`) and a conversation's place among the timeline's rows
(`rows.test.ts`), all in `frontend/src/components/timeline/`, and in `src/components/overlay/` the
transcript's popover and its head (`conversation-overlay.browser.test.tsx`) and its view on a phone
(`conversation-overlay.touch.test.tsx`). The
`conversations` fixture (`frontend/tests/support/conversations.ts`) gives a spec a calling session:
`conversations.caller(<environment name>, <session>)`, a service user of its own on a connection of
its own, calling from an environment the record names, which opens a conversation as the surface
does (`start`), sends its next message (`send`) and ends it (`end`); the conversation's session
runs in the store's fake environment as a chat's does, and the spec plays its turns through
`controller` ([`chats.md`](chats.md#testing-it)). `idle` waits, as the signed-in person, until the
timeline's read says Pilot no longer answers in a conversation. The `timeline` page object reads
the box and the line (`conversation(id)`, [`timeline.md`](timeline.md#testing-it)), and the
`conversation` page object (`tests/support/page-objects/conversation-page.ts`) the transcript's
head and body; it opens the transcript at its address once its stream reads live (`open`) and
waits for a Stop's success (`stopped`).
