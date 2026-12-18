# Environments: the picker and the Environments popup

A person reaches the fleet's environments in two places: the **environment picker**, which picks
where a chat runs, and the **Environments popup**, KubeCoder's VS Code environment list in Pilot,
for upkeep alone. Both show the fleet live, every environment of it, the operator's and the managed
ones alike, as KubeCoder's controller reports it, and act on it only through the controller. This
page is what the browser reads of the fleet, the routes behind both, the bare Chat page that holds
them, the picker and the popup. The start a pick and the popup's Start make, Pilot's start for a
person, is [`controller.md`](controller.md#the-start-for-a-person)'s, and the one question every
act that asks first takes is [`ui.md`](ui.md#the-one-question)'s.

## The fleet in the browser

`FleetView` (`backend/app/services/fleet_view.py`), the container's `fleet_view`, built at the
server's start, is a listener of the fleet consumer ([`controller.md`](controller.md#the-fleet-stream),
`FleetConsumer.subscribe`). It keeps each environment of a status Pilot knows in the browser's shape,
and tells every person's connections what changed: one `fleet_changed` for each list or frame that
changed what the browser reads, a frame that moves only KubeCoder's last use telling nothing. While
the stream is down it keeps the environments as Pilot last read them, and the next connect's list
replaces them, telling what changed meanwhile and what left. An environment carrying a value the
browser's shape does not know, an issue's severity, a setup's status or a mode, is left out and
logged, as the consumer leaves out a status it does not know. `tell_every_person`
(`backend/app/services/every_person.py`) sends to every person's connections, the people read on a
session of its own; the start's end uses it too, and a project's events, which go to every service
user's connections as well ([`timeline.md`](timeline.md#live)).

- `GET /api/environments` → `{read, environments}`: `read` false until Pilot's first read of the
  fleet since it started; each environment `env_id`, `name`, `repo` (`owner/Name`), `ref`,
  `profile`, `managed_by`, `status`, `mode`, `status_reason`, `issues` (`severity`, `title`,
  `detail`, `time`), `setup` (`overall`, `steps` of `command`, `status`, `output_tail`) or null,
  `ports` (`name`, `port`, `url`) and `services` (`name`, `exposed_ports` of `port`, `url`).
- `fleet_changed` → `{environments, left}`: the environments that came or changed, whole, and the
  ids of those that left.

`useFleet()` (`frontend/src/hooks/use-fleet.ts`) is the read, `undefined` until it lands, followed
on `fleet_changed` while a screen that shows it is mounted: the event is written over the cached
read, and one heard while a read is under way reads again, so that the read it lands on holds it.
The fleet is read again each time the stream comes up and as a screen that shows it mounts.
`frontend/src/lib/fleet.ts` holds what shows it: KubeCoder's order (`inOrder`, by the label, the
name or else the id, then by the id), `splitFleet` (yours, those no client manages, apart from the
managed ones, each in that order), `labelOf`, `matches` (the find text, trimmed and case-blind, in
the name or the id), `patchFleet`, `cwdLabel()` and `whereText()`.

## The routes

`backend/app/api/environments.py`; every route needs `editor`, as every route of the API does
([`sign-in.md`](sign-in.md)). None of them answers an error status for what the controller said:
the start, the folder read, an act and a read of the repositories each answer `200` with the
controller's word, so the query client's global handler toasts none, and the screen says each in
its own words. A request that fails is the global handler's toast.

| Route | Answers |
|---|---|
| `GET /api/environments` | the fleet, above |
| `POST /api/environments/<env_id>/start` | Pilot's start for a person: `{env_id, state, reason, status, title, detail}` (below) |
| `GET /api/environments/<env_id>/folders` | the folders a session there may launch in: `{folders, reason, detail}` (below) |
| `POST /api/environments/<env_id>/stop`, `/kill`, `/restart`, `/reset`, `/rename` `{name}`; `DELETE /api/environments/<env_id>` | the act passed to the controller: `{done, reason, detail}` |
| `POST /api/environments` `{repo}` | a create no client manages: `{env_id, reason, detail}`, `env_id` null where it was refused |
| `GET /api/environments/repositories?q=` | `{repositories, reason, detail}`: with no `q`, or an empty one, KubeCoder's recent ones, the latest first; with one, its search's for it, the best first; null with the read's failure |
| `GET /api/environments/<env_id>/warnings` | `{running, waiting, store}`, Pilot's warnings' facts (below) |

**The start.** `state` is `running` where the start has ended with the environment running, at
once for one found running; `failed` where it failed before KubeCoder accepted it, refused, deleted
or the controller not answering; `accepted` once KubeCoder has accepted it; or `waiting` where
KubeCoder has not within 10 s, while the room at the node's cap is made. The end of one `accepted`
or `waiting` comes only as the event `environment_start_ended`, the same shape with `state`
`running` or `failed`, to every person's connections, before the start's askers learn it: a page
listens for it before it posts, and matches on `env_id`. A start that settles in error after
KubeCoder accepted it is answered `accepted`, its failure the event's. A failure's `reason` is the
controller's ([`controller.md`](controller.md#the-start-for-a-person)), null where it gives none,
which the browser says as "Failed" alone; `status` is where a failed start left the environment;
`title` and `detail` are the controller's refusal, null where no refusal failed it.

**The folders.** `EnvironmentFolders` (`backend/app/services/environment_folders.py`) reads
KubeCoder's launch folders, which it answers only while the environment runs. KubeCoder gives a
folder under `/work` relative to it, and `/work/` is put before it, so that each is an absolute
path; they come in KubeCoder's order, the configured one put first where the read leaves it out, so
that a read finding none, or only it, gives one. A failed read is `folders` null, `reason` the
controller's title, "the controller does not answer", or null for "Failed" alone, and `detail` its
detail.

**The acts.** `EnvironmentActs` (`backend/app/services/environment_acts.py`), the container's
`environment_acts`, passes each act to the controller at a person's press, on any environment of
the fleet, and answers what it answered. Nothing is checked on the server before the call: a press
on an environment the fleet no longer holds, or on a verb its state no longer offers, is the
browser's to refuse with nothing sent (below). A refusal is `done` false, `reason` the controller's
title, "the controller does not answer", or null for "Failed" alone, and `detail` its detail;
Pilot's log writes it at info with the controller's whole answer ("Could not <verb> environment
<id> for a person: …"). A Restart waits for nothing (`schedule_restart`). A Delete the controller
answers with the environment already gone is done. No act makes room at the node's cap, stamps a
start for a person or touches Pilot's rows; the answers carry no environment, and the new state, a
reason or a rename's new name reach the browser on `fleet_changed`, as KubeCoder's next frame
reaches Pilot. Create makes an environment no client manages (`create_environment(repo,
managed=False)`), which arrives in the fleet the same way.

**The warnings' facts.** `EnvironmentWarnings` (`backend/app/services/environment_warnings.py`),
the container's `environment_warnings`, reads Pilot's record on the request's session as a question
opens, never from a cache. `running` holds the title of each work item, a job included, whose
Session is `running`, `starting` or `held` there; `waiting` each other one bound there between its
turns, by the pool's rule of what binds an environment ([`controller.md`](controller.md#the-pool):
stopped or failed and still open, owed its nudge, or with a document its run registered there still
open), a work item in one list at most, each list in the order the items were placed. `store` is
true for the store the record names, or the setting's while the record names none; the hand-made
store a create replaced is an ordinary environment. A chat answering there is in neither list.

## The bare Chat page

Chat's new-chat address, `#chat/new`, and every address under `#chat/`, shows a new chat's page,
reached by its address alone: the top bar has no Chat tab (D325). It holds the picker as a new chat
draws it, a New chat button that opens the picker as a modal, and KubeCoder's icon, which opens the
Environments popup. The Chat screen is a module of its own, `frontend/src/components/chats/chat-screen.tsx`,
which the shell loads as an address first names it and keeps, as it keeps the dashboard
([`ui.md`](ui.md)).

Its head, on the side's tint, is "New chat" over the line a pick puts under it, which keeps its
height while nothing is picked; at the head's right New chat, and 4 px from it KubeCoder's icon,
its activity-bar icon, pressed while the popup is open. Under it the column holds the picker's page
form, centred both ways, 90 % of the column's text width and 560 px high, until a pick takes it
away. A pick on either form puts what it chose on the line (D330): the environment and the folder in
their one form, the environment's name as the fleet has it now, so that a rename reaches it at once,
or Pilot's mark and "Pilot"; another pick is New chat's. The pick lives in the page alone: a reload,
and a window crossing a phone's width, which mounts the screen afresh, show nothing picked.

The one form (`EnvWhere` and `PilotWhere`, `frontend/src/components/environments/env-where.tsx`)
is the server icon and the environment's name, or its id in mono where it has none, then the folder
icon and the folder by the cwd rule, in the face and size of the line they stand in, with no `·`
between them, each part cut with an ellipsis where the line is short; Pilot's is its mark and
"Pilot", with no folder. The line's tooltip is the two as text (`whereText()`). **The cwd rule**
(`cwdLabel()`) is KubeCoder's display: a folder under `/work/` shows without it, `/work/PilotApp` as
`PilotApp`; any other path, `/work` itself included, in full.

On a phone the page is a view over the home: its entry lies on the home's, put under it where it
does not, its head a view's with the arrow back at its left and the pick's line under "New chat",
the page form across the view under the head. The picker's modal and the popup are each a view of
their own over it, an entry in the history (`envPicker` and `envPopup` on the entry's state), which
their arrow, Esc and Back take off; a window crossing a phone's width takes the entry off.

## The environment picker

`EnvPicker({form, pilot, onPick, onClose?, opener?, testId})`
(`frontend/src/components/environments/env-picker.tsx`) picks where a chat runs, in the session
log's frame (`PopSheet`, [`ui.md`](ui.md)), in two forms. The **modal** stands over the
conversation column, 420 by 440 px and centred in it, with no backdrop; its cross, Esc, a press
outside it and a press on New chat again close it, the focus back on New chat where it is lost
then, and so does the screen going out of sight; closed but by a pick it changes nothing. The **page form** is the same
frame standing on the page with no cross, closing on nothing. Each opens on your environments with
no text, and the page form stays as it was left. `pilot` is its switch for the Pilot row, New
chat's.

- **The head**: "Environment" on your environments and while text is typed; on the managed ones the
  arrow back and "Managed environments".
- **The find field**, "Find an environment", focused as the modal opens and on the page only on a
  press, matches the name and the id, case-blind, as you type, over both lists at once, yours first,
  then the managed ones under their heading; no match is one muted line.
- **Your environments**, those no client manages, under no heading, in KubeCoder's order; under the
  list, always in view while no text is typed, the row that swaps them for the managed ones, their
  count and a chevron. The store, `pilot-store`, is a managed one of Pilot's, among the managed ones.
- **A row** is the glyph (`EnvGlyph`, `env-glyph.tsx`: the env chip's server with a play at its
  lower right where the environment runs and a square where it does not, hollow and cut out of the
  server) and the name, or the id in mono, the id the tooltip of a named row. The rows follow the
  fleet while it shows, the highlight and the scroll kept.
- **"Chat with Pilot"**, with the Pilot row's switch, stands first over your environments and first
  in a search its words match, never on the managed ones; its pick is taken at once, `{pilot: true}`.
- **The keys**, the field's: ↓ and ↑ move a highlight over the Pilot row, the environments and the
  swap row; Enter picks the row highlighted, or swaps on the swap row; text typed highlights the
  first row; Esc in the modal closes it, and on the page clears the text, then goes back from the
  managed ones to yours.

On a phone the modal is a view of its own: the whole screen with no edge, shadow or cross, its head
a view's, the arrow back at its left going back a level and on your environments closing it, as Esc
does.

### The folder screen

A pick of an environment, running or not, is Pilot's start for a person
(`frontend/src/hooks/use-folder-pick.ts`), so every pick counts as its use
([`controller.md`](controller.md#the-start-for-a-person)). The folder screen opens at once in the
same frame: in its head the arrow back and the environment's name, or its id in mono, the id the
title's tooltip; KubeCoder's line, "Pick the folder to launch in", over two skeleton rows,
production's Skeleton, each a 16 px square and a bar 55 % or 40 % of the row, pulsing under reduced
motion too (D328), until the start and the folder read after it answer. The screen listens for the
start's end before it posts, keeps an end heard before an `accepted` or `waiting` answer, and asks
again as the stream comes up while it waits, which joins the start under way or answers the end it
missed. Once the environment runs its folders are read: several are a list, each folder icon and
its path in mono by the cwd rule, the full path its tooltip, a press picking the environment with
it; one is the pick, taken at once. ↓, ↑ and Enter work over the folders, the first highlighted once
they show where Enter picked the environment; Esc and the arrow go back to the list, which stands as
it was left. The start carries on when the screen is left, and a second pick of the same environment
joins it.

A failed start or read is one line in the destructive text with the alert icon, "Failed: <reason>",
the read's detail its tooltip, with no Retry: "Failed" alone where the controller gives no reason.
A start that left the environment `stopped`, one someone stopped meanwhile, takes the screen back
to the list.

**What a pick yields** (`Pick`): `{pilot: true}`, or `{env, folder}`, the environment as the fleet
had it at the pick and the folder as an absolute path.

## The Environments popup

`EnvPopup` (`frontend/src/components/environments/env-popup.tsx`) keeps parity with KubeCoder's VS
Code environment list (D300): its lists, its acts, their states and their confirmations are
KubeCoder's, and its words Pilot's where the two differ. It stands in the session log's frame over
the Chat screen, on the side's tint, 90 % of the screen's width up to 640 px, up to 560 px tall,
centred both ways; its cross, Esc, a press outside it, its icon again, the screen going out of sight
and the window crossing a phone's width close it, and it opens on the default list every time. On a
phone it is a screen of its own, the whole screen with no edge, shadow or cross, its head a view's
with the arrow back at its left.

- **The head**: "Environments" and the list's dimmed description; the eye, "Show hidden
  environments", or on the hidden list the arrow, "Back", one button that keeps the focus as it
  swaps; the +, "Create Environment", pressed while Create shows in the list's place; ?, "Open
  Help", KubeCoder's manual in a new tab; the cross.
- **Two lists, one at a time** (`environmentList()`, `frontend/src/lib/env-list.ts`), both in
  KubeCoder's order: the hidden list holds the environments that need nothing of a person, the
  cleanly stopped (stopped, in normal mode, with no issue) and the cleanly managed (managed by any
  client, in any state but error, in normal mode, with no issue), and the default list every other.
  The default list's description counts what it hides, "26 stopped · 20 managed", a stopped
  managed one counted once, as managed, a kind with none left out; the hidden list's reads "hidden".
  An empty default list is KubeCoder's "No environments are running.", with a link to the hidden
  list where that holds any; an empty hidden list shows nothing; neither shows before Pilot has read
  the fleet once. `pilot-store`, clean, stands on the hidden list with its "M".
- **A row**: one line, 28 px (40 px on a phone), the state's icon (`EnvStateIcon`, `env-icons.tsx`,
  KubeCoder's codicon coloured by the state), the name or the id in mono, and a managed one's "M",
  "Managed by <client>" its tooltip; then its buttons and its ⋯. No row is selected: a row never
  takes the focus and a click on it does nothing; it is tinted under the pointer and while its menu
  is open. Its tooltip is KubeCoder's hover in plain text, a line each (`environmentTooltip()`,
  `frontend/src/lib/env-row.ts`): the state word, the recovery mode and the controller's reason;
  the name, and the id where a name is set; the repository, the ref and the profile; the client that
  manages it; each issue; the setup; while it runs, its ports and its services' exposed ports. A
  phone shows no tooltip.

### The row's buttons and its menu

The buttons (`RowActs`, `env-acts.tsx`) are KubeCoder's lifecycle slot by state (`LIFECYCLE_SLOT`,
`frontend/src/lib/env-actions.ts`): running Stop; stopped Start; error Retry and Kill; provisioning,
starting and stopping Kill; deleting none. Each is its command's icon and title, named "<title>:
<name>" to a screen reader. They take no room until the row is under the pointer, one has the
keyboard's focus, its menu is open, a question stands on one or a press waits, and always show on a
phone. After them, off a phone, the ⋯, "More Actions…", where the state offers a verb in the menu.

- **Start and Retry** are Pilot's one start for a person (`frontend/src/hooks/use-env-starts.ts`).
  Until KubeCoder accepts it a stopped row's icon is a grey turning loader and Start is not offered,
  a mark the browser keeps outside the popup, so that it outlives a close; as KubeCoder's list marks
  Start alone, a Retry waiting keeps the error's icon and Retry offered. A start answered `waiting` keeps
  the mark until its end, and a stream that comes up again asks again for it. A start KubeCoder never
  took is a toast, "Could not start <name> — <cause>"; one that ends in error after it took it shows
  on its row. A Start of one of yours on the hidden list takes the view back to the default list
  once KubeCoder accepts it.
- **Stop** and **Kill** are presses that write ([`ui.md`](ui.md)). Kill asks first; Stop asks only
  under a warning of Pilot's (below), else stops. A button that had the keyboard's focus as it was
  pressed has it back once its press lands, and one the state takes away hands it to the row's first
  button, or to the popup.

**The menu** (`RowMenu`, `env-menu.tsx`) is KubeCoder's `CONTEXT_MENU` by state, the app's menu
(`MenuPop`, [`ui.md`](ui.md)) with the verbs as words: running Restart, Delete and Rename; stopped
Reset, Delete and Rename; error, provisioning and starting Delete and Rename; stopping Rename;
deleting Delete. One stands at a time, in the page's body: under the ⋯ at its right end, at the
pointer on a right-click on the row, under the row from its left on Shift+F10 or the menu key on one
of its buttons, and on a phone under the row at its right end on a tap on the row off its buttons;
kept 8 px inside the window, and over where it opened where the room under it is short. A press
outside it closes it and does what it does, but on a ⋯, on a phone's row, whose own click toggles,
and on a toast; Esc closes it, the focus back where it came from. It goes as its row leaves the list
shown or its state offers nothing there.

**The questions.** Kill, Restart, Reset and Delete ask first in the one question, in words: "<Verb>
<name>?" over Pilot's warnings and then KubeCoder's confirmation, verbatim (`CONFIRMATIONS`), the act
in the danger's colour; Stop under a warning asks "Stop <name>?" the same way. A menu's question
stands under the menu shrunk to its verb; Cancel or a press outside the question closes the menu
with it, and Esc drops the question alone. Landed, the question goes, and the menu with it, a Delete
with no toast; refused, a toast and the question stands.

**Pilot's warnings** (`warningLines()`, `frontend/src/lib/env-warnings.ts`) are read from the route
above as the button or the verb is pressed, in the same press, never cached; while they are read the
button or the verb is disabled, the spinner after a third of a second, and a failed read is a toast
and opens nothing. On Stop, Kill, Restart, Reset and Delete each work item running there is a line,
"<name> is running the work item “<title>”.", Stop adding "Stopping it breaks that run."; on Reset
and Delete each work item waiting there is a line, "<name> holds the work item “<title>”; its next
turn resumes there."; on the store each of the five adds "This is the environment Pilot's brain runs
in. While it is down, Pilot answers no chat and runs no work." The lines go in that order, before
KubeCoder's text.

**Create** (`CreateView`, `env-create.tsx`) stands in the list's place while the + is pressed:
"Create an environment" with the arrow back, the find field, "Pick a recent repository, or type to
search", focused as it opens, and the repositories (`frontend/src/hooks/use-repo-search.ts`): with
nothing typed KubeCoder's recent ones, read at once; typed, its search's for the text, trimmed, a
quarter of a second after the last key, the last answer standing while a read runs and one that later
typing overtook dropped. Where there are none, "No repository has been used yet — type to search."
or "No repository matches “<text>”."; a failed read, "Repositories could not be read — <cause>". ↓
and ↑ move a highlight round the ends, the first highlighted as an answer lands and as a key is
typed; Enter presses the one highlighted; Esc, the arrow and the + again go back. A press asks
"Create an environment for <repo>?", its head alone, Create in the primary: created, the view is
back on the default list, the new environment, yours and with no name, scrolled into view as
KubeCoder reports it; refused, a toast, "The environment was not created — <cause>", and the
question stands.

**Rename** (`RenameField`, `env-rename.tsx`) asks nothing: the menu's Rename puts the name's field
in the row in the name's place, filled with the current name and selected, KubeCoder's prompt under
it, the row's buttons and ⋯ gone while it stands. Enter, or leaving the field, renames as typed, even
unchanged; Esc does not; ended by a key, the focus goes to the row's ⋯. The rules are the
controller's: trimmed, at most 64 characters, an empty name showing the id again, one another
environment holds refused. The new name reaches the rows, the picker and the pick line as KubeCoder
reports it.

**Refusals and stale presses** (`frontend/src/hooks/use-env-acts.ts`). A press reads the fleet as
the browser holds it at that moment first: on an environment it no longer holds it toasts "<name>
is no longer in the fleet.", on a verb its state no longer offers "<name> is <state> now — <Verb> is
no longer offered on it.", and sends nothing. A refusal is a toast in KubeCoder's words, "Could not
<verb> <name> — <cause>", the cause "<title> — <detail>", the title alone where there is no detail,
"Failed" where there is no title. Stop, Kill, the menu's verbs and Create are the app's one press,
the warnings' read included, so no other press goes while one waits; Start and Retry post through
their own mark, and Rename's field has gone by the time it writes. A press on a toast is no press
outside the popup, the menu or any other `PopSheet`.

## Tests

The backend's are `backend/tests/api/test_environments.py`, and in `backend/tests/services/`
`test_fleet_view.py`, `environment_person_start/`, `test_environment_folders.py`,
`test_environment_acts.py` and `test_environment_warnings.py`. The browser's are in
`frontend/tests/chats/`: `picker.spec.ts`, `folders.spec.ts`, `popup.spec.ts`,
`popup-buttons.spec.ts`, `popup-menu.spec.ts`, `popup-warnings.spec.ts`, `popup-create.spec.ts` and
`popup-rename.spec.ts`. The fixture `chatScreen` (`frontend/tests/support/page-objects/chat-screen-page.ts`)
opens the page (`open()`) and reads `picker` and `modal`, each an `EnvPickerPage`, `envs`, KubeCoder's
icon, and `popup`, an `EnvPopupPage`. The `controller` fixture drives the fake's environments
([`controller.md`](controller.md#the-fake)): `addEnvironment`, `rename`, `settleStarts`, `setFolders`,
`addIssue`, `setMode`, `setReason`, `setupSteps`, `setPorts`, `repositories`, `recentRepositories`,
`githubUnreachable`, `notWhitelisted`, `holdSearch`, `noLimit`, and `restore()`, which releases what
a spec left held. A worker's fleet holds what its earlier specs left, so a spec names its
environments uniquely and reads their order among the rows. The folder screen emits test events
under `env-picker.folders`, `loading` at the pick and `ready` as it lands, its outcome `picked`,
`folders`, `failed` or `stopped`; Create's reads under `envs.create.repositories`; and each act its
form event, `envs.<verb>`.
