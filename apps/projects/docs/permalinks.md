# Permalinks

Every thing of Pilot's has a link, its permalink: a project, an item, a block, a plan task, a plan
note, the project's own documents and an attachment. A link names its thing by ids an agent reads
without opening anything, and words a person reads; the app draws it as the thing's name, every
copy of one hands out the full link, Discuss and a paste put it in the composer, Pilot's tools take
it, and the brain writes it wherever it names a thing.

## The link

A link is the stage's address, the setting `BASEURL` (`backend/app/config.py`), then
`/projects/`, the project's folder, then the thing's path in that folder as the store's tree has
it ([`projection.md`](projection.md)), `.md` dropped, each id followed by a hyphen and the slug of
the thing's title (`backend/app/engine/permalinks.py`):

| Path after `/projects/<folder>/` | Names |
|---|---|
| none, `/projects/<folder>` | the project |
| `items/<number>-<slug>`, `inbox/<number>-<slug>` | an item, by its document's file; an item with no document by the file `items/` would give it |
| `items/<number>-<slug>/blocks/<local id>-<slug>` | a block of an item's document, `inbox/…` alike |
| `project/blocks/<local id>-<slug>` | an ask of the draft, a block of `project.md` |
| `project`, `handbook`, `journal` | the project's own documents ([`documents.md`](documents.md)) |
| `plan/<task id>-<slug>` | a plan task |
| `plan/notes/<note id>-<slug>` | a plan note, a task's or the plan's own |
| `attachments/<batch>/<filename>` | an attachment, a folder's filename keeping its slashes |

The folder is the project's slug, or `draft-<number>` while it is a draft, and a draft's folder
goes on naming the project once Create project gives it its slug; the project's id names it too.
An item's slug is its file's; a block's, a task's and a note's is cut at a hyphen to at most 40
characters (`LINK_SLUG_LENGTH`), a block's taken from its section's heading, else its document's
title. Each segment is percent-encoded.

**The ids decide, never the words** (`keys`): the longest part of a segment before a hyphen that
names a row is the id, and the words after it are a reading aid. `items/<number>` names the item of
that number whichever folder its file is in. So a link stays good when the thing's title changes,
and the short form, the project's link and the path with its ids alone (`…/items/271`,
`…/items/271/blocks/D2`, `…/plan/t5`, `…/plan/notes/n64`, `…/handbook`), names the same thing as
the full one. The brain writes the short form, from the project's link its brief gives
([`chats.md`](chats.md#the-brief)), and writes no name beside it, since the app draws the name
(D338, PilotProjects' `CLAUDE.md`); the server and the app hand out the full one, current as the
thing is read.

**An id never names a second thing.** A note's id is never issued again once struck, and a save
bringing a note back under it is refused; a task's number is never issued again once removed,
`pilot.py` numbering a new task past the highest the plan has held
([`projection.md`](projection.md#planjson)). A removed task, a struck note and an ask the draft
dropped are *gone*: their link still names them, as gone. A block of an item's document is never
dropped, so a block id its document does not hold names nothing.

Read too, as aliases, are the addresses by id the app used before links: `items/<item id>`,
`documents/<item id>`, `attachments/<attachment id>`, `items/<item id>/attachments/<attachment id>`
and `documents/<item id>/attachments/<attachment id>`, `project-document` for `project`, and the
project's id as its folder. The address of a document's box of Pilot's questions to its writer,
`documents/<item id>/clarification`, is read as its document's. In a document's text `[D2](#D2)`
is the block `D2` of the document the text is in, which the app makes that document's link and
`/blocks/D2`; the server reads no fragment.

A link is Pilot's own where its scheme, host and path are the stage's (`on_stage`; in the app, the
page's origin, `isOwn` in `frontend/src/lib/permalinks.ts`); any other, another site's or another
stage's, is an ordinary link. So is one to [Chat or the dashboard](ui.md#the-addresses), which names no project though it
begins with `/projects/`. A link is found in text up to a space, a bracket or a quote, the stop
of the sentence it ends left off, the server and the app alike. A card, a commit, a slice number
and a run's own ids have no link and stay as written.

## Reading a link

**`POST /api/projects/ui/permalinks/read`** `{links}` answers what each link names, as the record stands, in
the order asked (`backend/app/api/permalinks.py`, `PermalinkService.named`): a read, though a
`POST`, since a text's links are too many for a query string, open to an editor, who reads every
project. Each kind of thing is read in one query for every link of the read, and nothing is stored:
a link's slug, name and words are read from the rows, and no text a link stands in is rewritten.
Each answer is `{link, own, project, thing}`:

- `own`, whether the link is on the stage;
- `project`, the project its folder names, `{id, address, name, link}`, null where none;
- `thing`, what its path names there, null where it names nothing: `kind` (`project`, `item`,
  `block`, `task`, `note`, `document` or `attachment`), `link` (its full, current link), `name`
  (the words a link to it is drawn as, uncut), `title` and `excerpt` (its popover's: its first 43
  words of its own text as plain text, null where it has none), `gone`, and what its icon and its
  landing read, `item` `{id, seq, kind, icon_kind}`, `block` `{id, kind, confirmation}`, `task`
  `{id, status}`, `note` `{id, step}`, `role` (the project document's, or `draft` for an ask of the
  draft), `attachment` `{id, content_type, size}`.

An item's `icon_kind` is the kind its icon is drawn by, as the timeline draws it: a document's is
its most common ask's in its published text, `decision`, `question` or `action`, a tie going in
that order and a confirmation counted as the decision it is, and `document` where the text holds
none; any other item's is its own `kind`, a registered document's `review`.

An item's name is its title, a registered document's file name before it has one, else its kind's
name. A block's name is its section's heading, else `<document title> · <local id>`, and its words
its section's text, else its proposal. A task's name is its title and its words its open notes',
each its summary then its content; a note's name is its summary and its words its content. The
draft is titled by its project's name, "New project" before the draft names it, and the handbook
and the journal by their text's title, else "Handbook" and "Journal". An attachment's name is its
title, and a text one's words are read from its first 8 KB.

Every timeline item, block, attachment, project document, plan task and plan note the API answers
carries its full `link` (a handbook's or a journal's block none), which a copy hands out
([below](#the-link-icon-and-every-copy)).

**Where the server writes and reads links.** Every brief's frame carries the project's link, or on
no project the stage's address ([`chats.md`](chats.md#the-brief)), and a work item's trailer the
project's link ([`mcp.md`](mcp.md)). A push's title and text write each link as its thing's name
([`notifications.md`](notifications.md#an-items-notification)). A chat message's quote is the
first link in its words to an item or a block of its project ([`chats.md`](chats.md#a-message)).
`pilot-projects`' tools take a link wherever they take a project, and `read_file` reads the file
that holds what one names ([`mcp.md`](mcp.md)). The [external API](external-api.md) takes one wherever
it takes a project, a work item or a file, and gives the full one of each project, item, open document
and ask that it names.

## The landing

An address under a project's that names a thing lands through one landing
(`frontend/src/hooks/use-landing.ts`), whichever way it came: a press on a link in the page, a
notification's tap, the bar, a link opened from outside. Its routes are those of the table above,
under `frontend/src/routes/_shell/projects/$address/`, with `attachments/$` a splat for a folder's
filename, and the addresses by id beside them. A link's path is read by the read above in its
route's loader, so a move in the page waits for it; an address by id lands at once, its read
telling only the link. A project's change marks its landing reads stale without reading the one
shown, and the next move to the address reads it again; focus and reconnect read none.

- An item lands on the timeline at the item, a block at the block, an attachment opens it, an ask
  of the draft opens the Draft tab at it (past Create, the project document), the project's own
  documents open their tabs ([`timeline.md`](timeline.md#addresses),
  [`documents.md`](documents.md#addresses)).
- A plan task opens the plan's popover at its row, the Plan tab on a phone; a note of a step opens
  it under its step, that step's notes shown; the plan's own note opens the head's notes. The row or
  note is put at the middle of its list and flashed (`use-plan-place.ts`).
- What is gone opens the plan, or for a dropped ask the draft, and a toast in the destructive
  colour says so; a link that names nothing toasts by its route's kind, a task's or a note's
  opening the plan too, and an item's address by id the timeline cannot draw toasts from the
  timeline. One such toast shows at a time, and the bar keeps the address as it stands:

  | Named | The toast |
  |---|---|
  | an item | "That item is not on the project’s timeline" |
  | a block | "That block is no longer in its document" |
  | a task | "That task is no longer in the plan" |
  | a note | "That note is gone: it was struck from the plan" |
  | an attachment | "That attachment is not in the project" |
  | a project document | "That document is not in the project" |

Once landed, the address bar holds the thing's full, current link (`useLinkInBar`), the entry
replaced and its state kept, and follows nothing done after. While an item's document shows, in
its tab or on a phone in its view, the bar holds the item's link, at the document's address by id
and at its box's once the document is read and the box gone to, and the entry says the document
shows there: Back and Forward find it so, but a reload of that entry, or the link opened anew,
lands on the timeline at the item, the document's tab kept in the tab line; an attachment opened
from its document keeps its address by id (D344, [`documents.md`](documents.md#addresses)). On a
phone a link followed inside the project goes back to the Timeline's entry and takes its place,
and lands once it has, and only an address reached cold has the home put under it
([`projects-screen.md`](projects-screen.md)).

**A press lands again.** A press on a reference, on a quote, or on a link to the work item that does
something, a claimed action's, the Pilots button and the Pilot strip's, marks the history entry it
goes to with its press, a mark later than every press before it, a reloaded page's included
(`pressed()`, `frontend/src/hooks/use-reached.ts`). Each landing keeps what it last went to and the
latest press it went at (`useReached`), and goes again where the address names another thing or at a
later press: a second press on the same link lands again, the timeline at the item, the plan at its
row, the toast that a thing is gone, an ask of the draft and a block of an open document alike. The
bar's rewrite carries the entry's mark, and Back and Forward bring no later one, so neither lands
again; nor does a way in that marks none, which lands again only once the address has named another
thing.

What a landing goes to, an item, the opening, a block, the writer's box, a chat message, a plan
row or a note, flashes with the jump's flash, a 2px ring in `--jump-ring` held for a quarter of
2 s, then fading (`@keyframes jump`, the class `flash`), where an arrival keeps its own
([`ui.md`](ui.md)).

## A reference

A link of Pilot's own in the page's text is a reference (`Reference`,
`frontend/src/components/shared/reference.tsx`), in both of the app's text paths, Markdown's links
and the plain text of `LinkedText` ([`ui.md`](ui.md)). What it names comes from `usePermalink`
(`frontend/src/hooks/use-permalink.ts`): every link asked in one moment is read in one read, each
kept under its link, and a project's change reads again those whose project it names.

- **Its words.** Where its words are the link itself, an id alone, or the thing's own path after
  its project's folder in a form the table above gives, short or with slugs, the ids deciding
  (`wordsAreLink`, `frontend/src/lib/permalinks.ts`), it is drawn as the thing's name, gone or not,
  cut by the app at 80 characters, never by the browser, its trailing space and punctuation dropped
  before the "…"; words of its own, another thing's path among them, are kept. A link to nothing
  keeps its words. Still being read, it stays as written, and in a streamed reply a link the text
  still ends on shows as text until it is whole.
- **Its look.** A thing that is there is drawn in the link colour, underlined under the mouse, its
  icon (`ThingIcon`) before the words, an item's by the read's `icon_kind`. A link to what is gone,
  a removed task, a struck note or an ask the draft dropped, and one that names nothing at a
  thing's address, by link or by id, or at no address of the app's, is a broken link: in
  `--destructive-text`, the theme's destructive red, Lucide's `Link2Off` in the icon's place, a gone
  thing by its name (D346), a link to nothing by its words. Any other address of the app's, a
  session's log, its debrief or a conversation, stays as written. The icon, 0.8em, stands between
  two word joiners (`.ref-lead`, `frontend/src/components/shared/shared.css`), so that it is never
  parted from its words' start nor from a mark written against the link's start, a "(" among them,
  while the words wrap as the text around them does.
- **A press** goes to the thing in the page, through the landing: on the desktop in the entry's
  place where the tab line moves so and the link stays in the project shown, else in an entry of
  its own; a broken link's goes to its address as written. A press with a key held or the middle
  button is the browser's own, and any other link opens in a new tab. Inside a link or a button it
  is a span that goes there on a click or on Enter; where a ticket id is plain text, a project's
  tab and a steps button's name, it is the name alone, a gone thing's too, with no icon and no red.
- **Its popover**, off a phone, under the mouse or with the keyboard's focus, is 416px wide: the
  thing's icon, its title in three lines at most, and under them its excerpt, or for an attachment
  with none its content type and size; a thing of another project than the one shown has that
  project's name over them. It stands under the link's last line, or over its first where the room
  under it is short, kept inside the window, its left edge at the left of the link's longest line,
  its only one where it does not wrap (D345). One shows at a time, and the pointer leaving, a
  blur, a press and a scroll take it away; Esc hides it before what lies under it, the link keeping
  the focus, until the link is hovered or focused anew ([`ui.md`](ui.md#the-keys)). What is gone,
  names nothing or is still being read has none. On a phone a tap goes straight to the thing.

A link whose path holds an escape that does not decode is no link of Pilot's own, and opens in a
new tab as any other.

## The link icon and every copy

The link icon, Lucide's link, stands immediately left of every Discuss, the two a pair
(`DiscussPair`, `frontend/src/components/chat/discuss-button.tsx`; `LinkButton`): on an item's
head, a done line, the line of an item Pilot works on, a block's head, a settled section's line, a
document's head, the project's documents' heads, an attachment's view, a phone's session log view,
a plan task's row and a plan note. A press copies the thing's full link. Off a phone the pair shows
on the thing's hover or keyboard focus, in an overlay's head always; on a phone always, but on a
done line, whose menu has *Copy link* before Discuss ([`timeline.md`](timeline.md)).

Every copy in the app is one `CopyButton` (`frontend/src/components/shared/copy-button.tsx`) on
`useCopy` (`frontend/src/hooks/use-copy.ts`): once the browser has it, a check in `--success` in
the icon's place for 1.5 s and a toast, "Link copied", "Code copied", "Reply copied", "Action’s
text copied", "Document’s text copied" or "Rows copied"; a copy the browser refuses, an error
toast, "The browser refused to copy the <noun>", and no check. One copy toast shows at a time. A
link goes on the clipboard as plain text and, as HTML, under the thing's name, so that a card or a
document takes the name as a link and a terminal the link. A reply's copy gives each link of
Pilot's own in it as its thing's full link.

Discuss puts the thing's link in the composer, and a paste of a link does too, each as a chip
([`chats.md`](chats.md#the-chat-tab)).

## Testing it

The link and its reading are pinned in `backend/tests/engine/test_permalinks.py`,
`tests/services/test_permalink_service.py` and `tests/api/test_permalinks.py`; the tools' links in
`tests/pilot_mcp/server/test_server.py` (`test_every_tool_that_takes_a_project_takes_a_link`) and
`tests/pilot_mcp/tools/`, `read_file`'s in `tests/services/tree_read_service/`; the
briefs' line in `tests/services/brief/`; a push's names in
`tests/services/test_standing_notification_service.py`; a message's quote in
`tests/services/chat_service/test_chat_service_quote.py`.

The browser suites are `frontend/tests/projects/landing.spec.ts` (every way in, the plan's landings, a
removed task and an address no item has, a press again), `tests/work/clarification.spec.ts` (the box's
address in the bar), `tests/timeline/references.spec.ts` (which texts draw a reference, and what the
server's read names in it), `copy.spec.ts` (a document's copy, and the link icon's beside it),
`tests/chat/discuss.spec.ts` (a thing's link from Discuss or a paste to the message sent) and
`tests/chat/chat-tab/chat-tab.spec.ts` (a reply's copy). The unit suite holds which words of a link
stand for its thing's name (`frontend/src/lib/permalinks.test.ts`), a text's links as the full ones a
copy hands out (`permalinks-full.browser.test.ts` beside it), the composer's chips and what a paste
makes of its links (`src/components/chat/chat-field.browser.test.tsx`), where an
address of what is gone lands and what its toast says (`src/hooks/use-landing.test.ts`), a step's note
gone to among steps that stand open (`src/components/projects/plan-note-landing.browser.test.tsx`), a
reference's look, its wrap, its popover, its Esc and a phone's tap
(`src/components/shared/reference.browser.test.tsx` and `reference.touch.test.tsx`), where the link
icon stands beside Discuss (`src/components/timeline/link-pair.browser.test.tsx`), the link
icon's copies and its check (`src/components/shared/link-button.browser.test.tsx`) and the jump's
flash (`src/components/timeline/item.browser.test.tsx`).

Each Playwright backend's `BASEURL` is its frontend's origin, so that the links a spec reads are on
the page's stage. `projects.linkAt(address)` (`tests/support/projects.ts`) reads the full link of what
an address names, as a spec pins the bar. The `linkReads` fixture holds every read of links on the
worker's backend, through `PUT /api/projects/testing/permalink-reads`, until `linkReads.hold(false)` or the
spec's end, for a spec that sees the page before a read answers; `projects.savePlan` saves
`plan.json` again through `POST /api/projects/testing/projects/<id>/plan/saves`.
