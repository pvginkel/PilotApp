# The items and the reader

The drawer at the right of the dashboard's main area ([`dashboard-screen.md`](dashboard-screen.md)):
the items behind a row, or behind all of a view, as a table, and in its place a conversation read
whole. Its code is `items-drawer.tsx` and `reader.tsx` with its neighbours in
`frontend/src/components/dashboard/`, the hooks they read through, and `items.ts` and `reader*.ts`
in `frontend/src/lib/dashboard/`, the parts with no DOM. The figures, the names and the events are
the engine's answers from Pilot's record ([`dashboard.md`](dashboard.md#the-answers)); a
conversation's texts are the collector's, read through the engine
([`dashboard.md`](dashboard.md#a-conversations-reading)).

## The drawer

It opens on a row's items from the row's `≡` or a press on a table's row, on all of them from the
All row, and from Items, the last icon of the card's head, on what it listed or read last. Items,
its cross and Esc close it, a popover open over it closing first ([`ui.md`](ui.md#the-keys)). What
it shows is the state's, `d`, `sel`, `ig`, `it` and `call`
([`dashboard.md`](dashboard.md#a-views-state)); each move in it takes the view's entry in place and
asks nothing but what it then shows (`use-drawer.ts`).

**Its width** is dragged at the divider at its left, a drag line as the side panel's is
(`DrawerDivider`, `useSideWidth`; [`ui.md`](ui.md#the-shared-pieces)). The browser keeps it as a
share of the window, half until dragged, one for every view tab (`drawerShare`). The drawer stands
at least 360 px wide and leaves at least 440 px to the main area wherever the page holds both.

**The rows stand still beside it.** While the drawer lists what was asked for by a row's `≡` or the
All row, and while a call that was pressed stays selected, the rows are held where they are as the
main area takes another width (`use-selected-row.ts`).

## The list

The items of the row, else of every row, in the view's time and scope (`GET /api/projects/ui/dashboard/items`).
Its head names the By with the row, or All, and an opened item; under it stand how many items there
are and the grain, every grain the catalogue has, the state's or the engine's own where none is
picked.

- **The columns** are the answer's (`itemColumns`): the parts an item lies in, a call's conversation
  where the calls listed lie in several; its figures, a call's tokens followed by their kinds; then
  its attributes. An item's name is the engine's, its time under it, to the second for a call or an
  event. What an item has none of is blank, a flag it does not have among them.
- **The order** is by time, the earliest first, until a heading sorts it, by name, time or a column.
  The sort is the page's alone, one for the lists of calls and one for every other, over every tab;
  a reload forgets it.
- **Cut at 2,000 items**, it says so: "The first 2,000 of 8,250 calls, in time order".
- **A press on an item** lists its calls, with a way back to the list where it stood. One on a
  conversation, or on a call, reads the conversation, at that call; such a row has the transcript's
  sign after its name, always shown. The row of no conversation lists the calls that lie in none,
  and a call that stands in for a Turn's leads nowhere.
- **The focus's ring** stands on an item that is the focus, and under the pointer on one a view can
  be opened on ([`dashboard-charts.md`](dashboard-charts.md#the-focus)).

## The reader

A conversation, every call of it over all time and with no chips, whatever view opened it. It opens
in the drawer from a conversation's or a call's row in the list, from a row by Call, from a Call's
dot in a series, which asks the engine for the dot's conversation first (`use-call-reads.ts`), and
from another conversation in the reader. A link whose state names one,
`d=items&it=conversation,<id>`, opens it too, at its `call` where it names one.

**The head** has the way back to the list, the conversation's name and the cross. Under it stand the
facts, how many calls, what they cost, when it ran and for how long, and its models; and on a
sub-agent's conversation "Started by" the one that started it, a press on which reads that one at
the call that did (D404). It stands however the sub-agent's conversation was opened. A sub-agent of
an older Claude Code, whose record names no call, leads to its main conversation at no call.

**The rail** at the left has a line a call: its time, dimmed where it is that of the line before;
what it did, its tools with what each was given, else its first words, and the labeller's class of
it until its texts have come; the signs of what went wrong; and its cost. A day is a head that stays
in sight while its calls scroll, and a wait of five minutes or more a line of its own. The up and
down keys select the call before and after, Home and End the first and the last. The rail follows
the conversation as that is scrolled, and gives way to it where the drawer is 460 px wide or less.

**A call** in the conversation stands under its bar, which stays in sight while the call is read:
its time, its model and effort, its Cost, Took, Waited, Context and Output, and under them what went
wrong, each event with its sign, its name and its detail, those that read alike once with their
count. A tool's error, which no event says, stands there too, on the call that asked for the tool.
*Took* and *Waited* never overlap ([`dashboard.md`](dashboard.md#the-answers)); a call with no
sending time has no *Took*.

### Its texts

Under a call's bar stands what came in since the call before, in time order, then what the call put
out; after the last call, what followed it (`reader-texts.ts`, `reader-texts.tsx`). A transcript's
text is data: HTML shows as its text, an image as its name or its type and size, a link of the web
opens in a new tab and any other is its words alone, so that nothing of a transcript is run or
fetched.

- **A message** stands in the chat's bubble, with who sent it over it where no person did (D403):
  "Pilot or a script", "The agent that started it", or "Sender not recorded" where neither the file
  nor a Turn of Pilot's says. Over a person's stands nothing. One a person sent in one of Pilot's
  chats is drawn as the chat draws theirs, their own words alone, without what Pilot sent ahead of
  them, their name and their avatar under it, on your own the avatar alone; one typed in Claude Code
  names nobody. A command in Claude Code's wrappers reads as it was typed.
- **A tool's result** stands on the call it came in with, the next one, under the tool and what its
  call was given, an error's marked in the danger colour.
- **What Claude Code added**, attachments, its own lines and its notices, is one muted line a call,
  "Harness: …", which opens. An interruption is a quiet line with the pause sign, and Claude Code's
  own words where a response would stand are told as its.
- **What a call put out**: its words as prose, its thinking muted, and a tool call one muted line,
  which opens to all it was given. On a call that started a sub-agent the line reads that
  conversation, and its chevron alone opens it.

**A long block folds** (`reader-fold.tsx`, `reader-folds.ts`): a result shows its first six lines,
thinking and an entry of the harness's three, a message eight, and fades out at its foot, with no
scrollbar. A text of few lines that wrap past that height at the drawer's width folds as well. It
opens in place from its title, its fade, or a message's own control, and folds again from the first
and the last. A result's title says how many lines it has where it shows fewer. The agent's words
stand whole. The browser's search opens a folded text that holds a hit, and so does the focus gone
to a link in one: what is past the first lines is `hidden="until-found"`, and lines cut off at the
fold's height open as the browser scrolls to them. What a person opened stands open on the way back
from the list and from another tab; a reload folds it.

### What it reads, and when

- **The calls** (`callsQuery`) and **the texts** (`use-reader-texts.ts`), keyed by the conversation
  alone. The batch of texts that holds the call opened at comes first, then the others, then the
  full texts of the blocks they cut, in one answer. The texts are drawn after the calls and their
  bars and give way to what the person does meanwhile, so that a long conversation never holds the
  page.
- **Past 2 million characters** a line under the head says how much there is, and each long block,
  the agent's words among them, asks for the rest of its text as it opens
  ([`dashboard.md`](dashboard.md#a-conversations-reading)).
- **Past 2,000 calls** the reader holds the first 2,000, and a line under the head says of how many.
- **A transcript gone** from the collector's home, or one the collector refuses, is said in words
  over the calls, which stand with their figures and their events. A call the transcript does not
  hold says so in its place.
- **Kept current** as every figure of the tab in view is
  ([`dashboard-screen.md`](dashboard-screen.md#kept-current)), the place read and the call selected
  left alone, and the texts asked again at every opening.

**The place read is held** (`use-reader-scroll.ts`): whatever comes above it, the texts of the calls
before it or a width that wraps them otherwise, what the person was reading stands where it stood,
the browser's own anchoring being off. What they press in sight is the place then, so that a block
opens under the pointer.

### One call selected

The state's `call`: selected on the rail, by its bar or by its row by Call, marked in all three, and
in place of the entry (`use-call-selection.ts`). The other two scroll to it at every press, the one
it was pressed in stands where it is, and nothing goes back to the top: the conversation to its bar,
the rail to its line, and the rows to its row, into the middle of the main area where it is out of
sight. A call the address names, by a link, a reload or a tab come back to, is marked on its row and
scrolls no rows. The mark goes as the drawer closes or lists again. A bar takes no key: the rail's
keys select.

## Testing them

`frontend/tests/dashboard/items.spec.ts`, `reader.spec.ts`, `reader-texts.spec.ts`,
`reader-folds.spec.ts`, `call-selected.spec.ts` and `selection.spec.ts` drive the page, the reader
through the page object's `reader` (`tests/support/page-objects/dashboard-reader.ts`). They hold
what opens the drawer and what each move in it asks, a conversation as the record and the collector
have it, that nothing of a transcript is run or fetched, what a tab come back to and a reload find,
the walk's event, and the reads that are refused. How the list and a conversation are drawn, how a
text folds and where the place read stands are the unit suite's ([`unit-tests.md`](unit-tests.md)),
beside the components, on the parts that draw what they are given, `ItemsBody` in `ItemsDrawer` and
`ReaderBody` in `Reader`; the rules are there too, beside their modules in `lib/dashboard/`.

The tally's conversations have the texts the specs read
([`collection.md`](collection.md#testing-it)). The worker's fake collector is driven by the
`collection` fixture: `gone(transcript)`, `refuse()`, taken back after the spec, and
`goesOn(transcript, characters)`, which makes a conversation longer than comes in one answer
([`dashboard.md`](dashboard.md#testing-it)). `dashboardBounds` cuts a batch of texts to a few calls,
and `holdAnswers` (`tests/support/network.ts`) holds the batches after the first on their way.
A reader measured by hand opens the scenario `long`, 1,136 calls, which no spec of the suite loads.
