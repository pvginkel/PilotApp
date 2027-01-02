# The Projects screen

The projects as a signed-in person sees them: the project list, a project's head, Create project, a
project on a phone and the project's menu. The components are `frontend/src/components/projects/`,
the API they read and write is [`projects.md`](projects.md)'s, but for the read of the time a
project's work still takes (below), and the frame the screens sit in is [`ui.md`](ui.md). The
timeline under a project's head, and its items, are [`timeline.md`](timeline.md)'s; a document's tab in its
place, the tab line under the head and the side panel beside them, with the project's handbook,
journal and project document, are [`documents.md`](documents.md)'s. On a phone a project's screen
is its own: the head in one line, the tabs at the bottom and the views pushed over them (below).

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
nothing behind. Its first message is the draft's start (`useStartProject`, `POST /api/projects/ui/projects`,
[`projects.md`](projects.md#changing-them)), so that a message the server refuses makes nothing, its words back in the field. Sent, it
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
  ring is not tinted, so it brings no amber dot ([`ui.md`](ui.md#the-layout)). A fold's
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

A project has its own address, `/projects/<address>`: its slug once Create project has given it one, a draft's
`draft-<number>` (D173). An address names its one project for good: a slug is set once, a draft's number is never
handed out again, and no slug starts `draft-` or reads as an id. Its id opens it too, and so does a created
project's `draft-<number>`, a link copied while it was a draft; there the project's own address takes their place in
the entry once its head is read, the rest of the path and the entry's state kept, on the same screen.
`/projects/draft-new` is New project's, naming no project. The project's route resolves the address to the project's
id (`useProjectIdAt`, `hooks/use-project-address.ts`): an id as it stands, else from the project lists' reads, else
`GET /api/projects/ui/projects/lookup` ([`projects.md`](projects.md#reading-them)), read once; each resolution is
kept for the page's life. The API and what the browser keeps name the project by that id, every link by the address
(`useShownProject()`). The bare address is a phone's home (below); off a phone it opens the project the browser
remembers while that project is in the list, else the list's first in the order shown; with no project the centre
reads "No projects yet" and the address stays the bare one, [`/projects` in the address bar](ui.md#the-addresses).
Under it are an item's address and a block's ([`timeline.md`](timeline.md)), a plan task's and a plan note's
(below), and a document's, an attachment's, the handbook's, the journal's and the project document's
([`documents.md`](documents.md)), at which the project's tab is current too: each a thing's link, which lands
through one landing, the bar then holding the thing's full link ([`permalinks.md`](permalinks.md#the-landing)). Off
a phone the project's row in the list brings back the document's tab the project was left on, but for the row of the
project on screen, which shows its timeline in the browser's entry's place, as every move within a project does,
from a document's tab and from an item's address alike, so that Back leaves the project (D217); any other arrival at
the project's own address, a fresh page's included, shows its timeline (D151). A tab of the line and a phone's view
are kept by their path within the project, `documents/<id>`, their address built from the one the project is at
(`pathWithin`, `addressUnder`, `lib/project-paths.ts`), so that a tab opened while drafting shows at the slug after
Create and a reload with no lookup; a line or a view a browser kept by its address still opens. The project's screen
is drawn afresh on each project, so whatever it opened (the plan, the notes, the menu, a dialog, the session log's
popover) is closed on the next one, while its tab line and its side panel's tab come back as that project left them,
and a phone shows its Timeline (below); the narrow width's drawer closes on any change of address
([`ui.md`](ui.md)).

**A switch never blanks the screen** (`readFirst`, `lib/screen-reads.ts`): the project's route
reads the project's head and its timeline, or a draft's chats, before the router swaps it in, and
until they are in the router keeps the screen showing, another project's or the new
project's chat, the loading bar telling of a wait past 200 ms ([`ui.md`](ui.md)). Its address
moves at once. An address gone to while another's reads are under way replaces it, the first never
shown. A project's tab preloads its route on hover or touch (`preload="intent"`), so that its reads
may be in by the click. What the cache holds stands, the screen reading it again. The page's first
screen waits for none. A route's read that fails is not tried again (`retry: false`): the screen is
swapped in at once and reads it itself, under the query client's retries, and shows the error once
they give up.

The list and the head are read again when the window regains focus, after each of the page's own
writes, which invalidate every query but the dashboard's figures, on the server's `project_changed` event but the one such a
write committed, and [as the page begins to hear that and each time the stream is back](ui.md#what-the-page-hears).

## The head

`project-head.tsx` draws the head off a phone in two rows, 10px above and below its tallest part,
its name at `--text-lg` as a phone's is: the name, its chip and the ticket and the
repo, then the auto pilot switch; below them the unattended icon while it shows, the step button, the
members, the plan's notes button and the project's menu. The two rows share one line. At the narrow width [the button of
the project list](ui.md#the-layout) stands at its start, and its parts begin 60px in (D420). Nothing in it opens or closes the side panel,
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

Each item of `running_work` carries its own badge in words as `eta` (`EtaSchema`), for the projects
surface's `get_project` and `read_work`, which hand back what the app shows and no more
([`data-tools.md`](data-tools.md#the-digest)): `line`, written once in this app (`WorkEstimate.line`,
`backend/app/services/step_estimate.py`) and made again in the same words by [the fleet's MCP
server](../../mcp/docs/server.md#how-a-work-item-stands) of the external API's figures, the time left as a
screen reader names the badge, "25 min left", or "1 h left" from the hour on; on the alert "It runs longer
than such work usually takes: it may be stuck.", and on a step its run marks as in trouble, outrun or not,
"Its run marks this step as in trouble: it may be stuck.", either sentence after "25 min left. " where the
badge keeps the time; and `kind`, the running step's kind as its run published it, the first of several.
None of the badge's figures on hover or press goes with it.

**`GET /api/projects/ui/projects/<id>/estimates`** answers `{estimate, work_items: [{id, estimate}]}`, the time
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
transition ([`projects.md`](projects.md#changing-them)) and stays pending until the page's queries are read again, a press meanwhile
doing nothing. The head then reads the open project's, the route draws the timeline in the
definition chat's place, and the address moves to the project's slug, its `draft-<number>` still
opening it. A refusal the head cannot give, no controller or no store,
comes back as the request's error, the query client's toast.

## A project on a phone

**The home** (`PhoneHome`, `components/projects/phone-home.tsx`) is the bare address on a phone:
between [the shell's bar and its navigation](ui.md#on-a-phone) the project list as the side
column has it, the find field and New project at its head and Finished and Archived at its foot,
*Other projects* closed until opened and no row marked as on screen. Chat of the navigation opens Chat's list
over the home ([`chat-screen.md`](chat-screen.md#on-a-phone)). A row opens its project's Timeline over the home, never the tab it was left on. The
home's entry lies under every other screen a phone shows (`use-phone-home.ts`): what opens from the
home says so in its entry's state (`overHome`, `OVER_HOME`), and a screen's first entry that does
not — its address reached cold, a notification's link among them, a link from another project, a
window narrowed to a phone's width — has the home's entry put under it. Back from a project's
Timeline, and the head's arrow from any tab of a project's, a draft's or a new project's, show the home, never the project before; a draft made from a new project keeps
its place over the home. A reload keeps where you were. Finished and Archived, from their rows at the
list's foot, are each a view of their own over the home, without the shell's bar and navigation, an entry of its own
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

On a phone an open project's menu starts with auto pilot (`AutopilotRow`, `autopilot.tsx`): its mark,
"Auto pilot" and its switch at the row's end (`MenuSwitch`,
[`pilot-ui.md`](../../../docs/pilot-ui.md#menus-and-popovers)). A press turns it, as the head's switch
does off a phone, and the menu stays open; where turning it on asks first (above), the menu closes
under the dialog, and the focus goes back to the menu's button as the dialog closes. A draft's, a
finished and an archived project's menu has no such row.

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

The testing endpoints, the `projects` fixture that wraps them and the page objects that drive the
screens are [`projects.md`](projects.md#testing-it)'s.

The browser suites are `frontend/tests/projects/`. They hold what the screens show of the record and
write to it, what comes live, an address and the way back: the list as the server fills it, its
chevron kept and the bare address in `project-list.spec.ts`, Finished's and Archived's views in
`list-views.spec.ts`, the status and the pause in `project-status.spec.ts`, the badge's count, and its
ring as an item is folded, in `badge.spec.ts`; in `project-head/`, the head read again and the auto
pilot switch with its refusals (`project-head.spec.ts`), a phone's head (`tight-head.spec.ts`), and
the plan's steps left open (`plan-steps.spec.ts`); what the switch's Yes answers in
`autopilot.spec.ts`, its row in a phone's menu in `phone-autopilot.spec.ts`, and what each act of
the menu writes, Take the project over's among them, in `project-menu.spec.ts`;
New project in `new-project.spec.ts`, Create project, the setup's Retry and the pause at Create in
`create-project.spec.ts`; the addresses in `project-address.spec.ts`, where a link lands in
`landing.spec.ts` ([`permalinks.md`](permalinks.md#testing-it)), a switch that keeps the screen in
`tests/shell/screen-switch.spec.ts`; and a phone's tabs in `phone-tabs.spec.ts`, its views and Back in
`phone-views.spec.ts`, and its home in `phone-home.spec.ts`, where the bare address is the home
(`shell.home`, `shell.homeList`, the arrow `shell.homeButton`), `projectList.tab()` reading the home's
list where no side column shows, and a project's address reached by `page.goto` has the home under it,
so that Back from its Timeline is the home.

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
