# Chat's screen

Chat is the screen of the chats on no project ([`standalone-chats.md`](standalone-chats.md) is
their server): a chat in an environment, where Claude answers, and a chat with Pilot, where Pilot
does. This page is the screen as built: its place in the shell, its tab and its dot, its addresses,
the list of chats and its width, a conversation, a new chat up to its first Send, a chat whose
environment is gone, what the browser keeps of it, Chat on a phone, and its tests. The shell and
the top bar are [`ui.md`](ui.md)'s, the picker and the Environments popup the screen opens
[`environments.md`](environments.md)'s, and the composer, the messages' forms and the seen rule it
shares with a project's chat [`chats.md`](chats.md)'s.

## The screen in the shell

`ChatScreen` (`frontend/src/components/chats/chat-screen.tsx`) is a module of its own, which the
shell loads as an address first names it and then never takes down (`_shell.tsx`,
[`ui.md`](ui.md#the-shell)). It is drawn for a person alone, beside the frame on both sides of a
phone's width, under the shell's `PersonProvider` and `LinksProvider`. Out of sight it lies under
the screen that shows, its visibility off and inert (`InView` false), never rebuilt, so that
coming back finds it as it was left: the chat open, the list's find text, its pages and its scroll,
and a new chat's pick, its model and effort and its typed text. The picker's modal, the gone
environment's picker and the Environments popup close as it goes out of sight. While it is out of
sight no chat is in view, so a reply that ends then is not seen. While Chat shows, the Projects
screen behind it shows no project to what reads "this page shows a project", as behind the
dashboard.

Off a phone the screen is the list at the left, its divider at the list's right edge, and the
conversation's column (`chats.conversation`): the chat its address names, or a new chat's page.

## The tab and its dot

Chat's tab in the top bar ([`ui.md`](ui.md#the-shell)) is message-square-text, "Chat" its tooltip,
and goes to `#chat/` at the app's path (`chatScreenHref`). Its dot, on the icon's corner, stands
while any chat holds a reply the signed-in person has not seen (`useChatTabDot`,
`frontend/src/hooks/use-chat-tab-dot.ts`): `GET /api/projects/ui/chat/unread`, read from the page's
load whether Chat has shown or not, so the same on every device of the person's and each person's
own. It is read again on `standalone_chat_changed` (a turn's end and a chat made, which every person
hears, and the person's own read mark, which their own connections hear), as the stream comes up,
and as the window regains the focus; meanwhile it stands as last read. A reply that ends in a chat
this page shows at its end is read for only once that chat's mark lands, or once it no longer
shows so, and so is what else moves the chat meanwhile, its title among it: a reply watched as it
lands puts no dot on the tab. No project's event moves it, and it moves no project's dot. On a
phone the same dot stands on the home's Chat tab (below). Core has a dot of its own by the same rule
([`core.md`](core.md#what-stands-now)), which this page doesn't read.

## The addresses

Chat's addresses are the app's path with a hash (`frontend/src/lib/screens.ts`): `#chat/new` a new
chat, `#chat/<id>` that chat (`chatHref`), and `#chat/` alone, where Chat's tab enters, off a phone
the chat last open in this browser, else a new chat, the entry replaced by that address, and on a
phone the list. A row's press, and New chat's pick where a chat was open, is a new entry; a new
chat's first Send replaces its entry with the chat's. The chat last open is a chat's id once its
read lands, and none once a new chat's page shows (`lastChat`, below). An address naming a chat
Pilot does not hold (its read a `404`) draws nothing, is forgotten as the chat last open, and reads
as `#chat/`, its entry replaced, with no message. The chat open stays while another screen's
address shows.

## The list

`ChatList` (`frontend/src/components/chats/chat-list.tsx`, `chats.list`) is off a phone at the
conversation's left on the side's tint, one pane in its drawn scrollbar. At its top, scrolling away
with the rows: the find field, "Find a chat" ([`ui.md`](ui.md#the-shared-pieces)), Esc clearing it; New chat (message-square-plus,
`chats.list.new`), which opens the picker's modal; and KubeCoder's icon (`chats.list.envs`), which
opens the Environments popup, pressed while it is open.

Its rows are the chats as `GET /api/projects/ui/chat` reads them (`useChatList`,
`frontend/src/hooks/use-chat-list.ts`), everyone's, by their last message, newest first, twenty to
a page, then the ghost button "<n> more", which reads the next twenty; with find text the server's
matches over every chat, paged the same way, a change of the text starting again at one page, the
rows of the text before standing until its first read lands, and "No chat matches “<text>”" where
it has none. Nothing stands in the rows' place while the first read is under way, and "The chats
did not load." while the latest read failed. The pages shown are read again together on
`standalone_chat_changed`, on `fleet_changed`, as the stream comes up and as the window regains
the focus; a chat read on two pages stands once, where it was read first.

**A row** (`chats.list.row`), the project tile's flat form, is a link to its chat's address; a
press with a key held or the middle button is the browser's own. Off a phone the open chat's row is
selected as the project on screen's tile is (`aria-current="page"`). Its first line: the status
mark (`ChatMark`, `chat-mark.tsx`), its box centred 21.5 px in, running the tile's filled dot in the
success colour, pulsing only while its party answers, stopped a muted square's outline, its tooltip
"Running" or "Stopped"; the title from 34 px in, on one line, cut with an ellipsis, the whole its
tooltip; the unread dot, "Unread reply"; and at the right the chat's people, 21 px avatars
overlapping in the order of their first message, each one's name its tooltip. Under the title,
muted, where the chat runs (`ChatWhere`, `chat-where.tsx`): the environment and the folder in their
one form ([`environments.md`](environments.md#the-environment-picker)), the environment named as
the fleet has it now, one the fleet no longer holds by the name the server last read for it, or
its id in mono; a chat with Pilot's Pilot's mark and "Pilot". At its right, under the people, the
time of its last message: the clock today, the weekday within six days, the day and the month
beyond, the full stamp its tooltip (`rowFormat`). The unread dot stands while the server says the
chat is unread for the person and this page does not show it at its end. Where a move of the rows
moves the open chat's row, the list scrolls as little as keeps it in view; a change of the find
text is no move.

**Its width.** The list's width is the one width of the project list and Chat's list off a phone
(`frontend/src/hooks/use-list-width.ts`): kept in the browser as `listWidth`, 300
px until set, drawn from 240 px to half the window, in the page's pixels at the UI's size
([`ui.md`](ui.md#the-uis-size)), a width held in for want of room staying kept
as it was. The frame puts it on the page as `--tabs` (`usePageListWidth`), which the side column, its drawer at the
narrow width and Chat's list read ([`projects-screen.md`](projects-screen.md#the-project-list)). Either list's
divider sets it, one piece (`ListDivider`, `shared/list-divider.tsx`, "The list’s width"), Chat's
at its list's right edge (`chats.list.divider`) and the project list's over the side column's
(`shell.side.divider`): a drag
line (`useDragLine`, [`ui.md`](ui.md#the-shared-pieces)) dragged, or moved 16 px a press by → and ←
while it has the focus, → widening it; while dragged it sets `--tabs` on the columns it stands
between alone, the page taking the width once the drag ends. A press that moved nothing keeps nothing.

## A conversation

`ChatConversation` (`frontend/src/components/chats/chat-conversation.tsx`) draws the chat at
`#chat/<id>`, from `GET /api/projects/ui/chat/<id>` (`useOpenChat`, `use-open-chat.ts`), read
again on the chat's `standalone_chat_changed`, on `fleet_changed`, as the stream comes up and as
the window regains the focus.

**Its head** (`chats.head`), on the side's tint: the title, semibold on one line in the list's title
size, the whole its tooltip, and under it, muted, the row's second line; no time, no status words,
no person and no button.

**Its messages** stand across a column of the timeline's width (`ChatColumn`, on `chats.chat`): the
chat's whole history from its first message, one transcript per run in their order, each run's
records drawn as a project chat's are (`ChatRecords`, [`chats.md`](chats.md#the-chat-tab)). The
transcript across runs (`useChatTranscript`, `frontend/src/lib/chat/transcript.ts`) is one view of
the chat's live frames and its records read by page across its runs
([`standalone-chats.md`](standalone-chats.md#the-transcript-and-live-frames)), read again from its
position on the chat's `made`, `turn_began`, `turn_ended` and `closed`; a frame of a run no read has
given is dropped, the read again bringing that run's records. Where a run closed, "Stopped · <time>",
and where the next resumed the conversation, "Resumed · <time>" under its first message, at the
run's `opened_at` (`RunDivider`, `session-separator.tsx`): the clock today, else the weekday, the
day, the month and the clock, "Mon 23 Nov 02:07" (`dividerFormat`). A failed start and a Stop before
come-up write no close's record, so draw no Stopped divider. The date dividers fall over the first
message and where the day turns, a run's carrying the day of the run before it, so that a resume on
the same day draws none. **Whose face answers**: Claude in a chat in an environment, its replies
closing on Claude's mark (`ClaudeMark`, `CLAUDE` in `party.ts`, its field "Message Claude" to a
screen reader), and Pilot in a chat with Pilot, on Pilot's avatar (`PILOT`, "Message Pilot"). Every
viewer streams it, another person's message and its reply coming to them as to the sender, and the
column sticks to its end while a reply grows. Until the chat and its transcript are first read
nothing stands in the column but this page's messages on their way, and "The chat did not load."
stands while the latest read of either failed.

**Seen.** Shown at its end, the page visible and Chat in view, the chat is marked seen whenever the
server says it unread (`PUT /api/projects/ui/chat/<id>/read`; `useChatSeen` and `useChatRowDot`,
`use-chat-acts.ts`), by the seen rule a project's chat shares (`useSeen`, `use-seen.ts`, keyed here
by the chat); the answer goes into the open chat and every list page, and the server tells the
person's other devices (`read`). A failed mark is made again once the chat shows at its end again.

**Its composer** (`ChatComposer`, `chat-composer.tsx`) lies over the column's foot once the chat is
read: the shared composer ([`chats.md`](chats.md#the-chat-tab)), its party the chat's, at its foot's
right the chat's own model and effort, fixed at its first Send, with no `…` menu. Its message goes
to the chat whoever started it, `POST /api/projects/ui/chat/<id>/messages`, a stopped chat's
resuming it. A message stands at the transcript's end from its Send, in the latest run while that is
open, else after the last run, until its record takes its place, and Send takes the column back to
its end. While the party answers Stop stands in Send's place in every viewer's composer, whoever
sent the message (`POST …/stop`); the field takes typing meanwhile. A refused send puts the words
back in the field, the refusal the query client's toast. The words and the messages on their way
are kept by the chat, under `chats/<chat id>` (`chatComposerKey`).

## A new chat

At `#chat/new` the column holds a new chat (`NewChat`, `frontend/src/components/chats/new-chat.tsx`),
nothing behind it on the server. Its head is "New chat" over the line a pick puts under it (D330),
which keeps its height while nothing is picked: the environment and the folder in their one form,
the environment's name as the fleet has it now, or Pilot's mark and "Pilot".

**The pick.** With nothing picked the column holds the picker's page form, centred both ways, 90 %
of the column's text width and 560 px high, and the composer at its foot stands disabled whole:
the field taking no text and no focus, its `…` menu and Send disabled, Send's tooltip "Pick an
environment first", the field named "Message Pilot". New chat, in the list's head, opens the picker
as a modal over the conversation's column, a chat open or not, its Pilot row first
([`environments.md`](environments.md#the-environment-picker)). A pick on either form puts what it
chose on the line; picked, the page form is gone, the composer enabled, its party Claude for an
environment and Pilot for Pilot, and the focus in its field. The modal's pick opens a new chat on
it, the text typed for a new chat before cleared, and a new `#chat/new` entry where a chat was open.
A pick the page form completes while the modal stands, its folders read, waits, asking no start:
the later act wins, so a pick in the modal replaces it, and the modal closed but by a pick lets it
land, its start asked then.

**The start.** An environment and a folder landing on the line, the one folder a read takes at
once among them, ask Pilot's start for a person of the environment, whatever its status (`POST
/api/projects/ui/environments/<env_id>/start`, [`controller.md`](controller.md#the-start-for-a-person)), so
that it comes up while the first message is written (D360). The start goes on in the background and
the new chat shows nothing of it (D361): nothing waits on its answer, a start that fails shows
nothing, and only a request that fails is the query client's toast. Nothing else is recorded at the
pick but the start's own stamp. The first Send's turn joins the start under way, or, the
environment stopped meanwhile or the start failed, starts it again, a failure then ending the turn
with its reason, the chat made and stopped
([`standalone-chats.md`](standalone-chats.md#chats-use)).

**The model and effort.** At the foot's left the `…` menu (`RunsOnMenu`, `runs-on-menu.tsx`, "The
chat’s menu"), from `GET /api/projects/ui/chat/offer`: *Model* (Sonnet, Opus, Fable) and *Effort*
(Low, Medium, High, Extra, Max), in the offer's order, a check on the one chosen, the server's
default while none is, and "Default" beside it. It opens upward over the chat, flush with the box's
left edge; a pick keeps it open, so that both can be set, and a press outside it or Esc closes it,
the focus back in the field. What is picked shows at the foot's right.

**The first Send** makes the chat on the pick, the model and the effort (`POST /api/projects/ui/chat`,
`useStartChat`): the message stands at once at the column's end, its words out of the field, which
takes the next meanwhile. Made, the chat's answer is the open chat's read, the message stands on
under the chat's key with what was typed since, and the pick and the model and effort are reset;
where the address still names a new chat, the entry is replaced by `#chat/<id>` and the chat's
composer takes the focus. A Send the server refuses takes the message away and puts its words back
in the field, what was typed since under them; nothing is made, and the pick stays. Until the first
Send the words are kept under `chats/new`.

## A chat whose environment is gone

A chat in an environment whose environment is gone, KubeCoder no longer having it, its row's
`environment.gone` (`goneEnvironment()`, `use-open-chat.ts`), keeps its transcript, its row and its
head naming the environment by its last name; a stopped environment is not gone, and a chat with
Pilot never is. Over its composer stands a bar (`GoneBar`, `gone-environment.tsx`, `chats.gone`) in a
draft's Create's form: the primary button "Pick an environment", with the server icon, and the line
"<name>, this chat's environment, is gone.". The composer is disabled whole meanwhile, as a new
chat's before its pick. The bar stands on `gone` alone, running or not.

The button opens the picker on the chat's repository's environments as the modal over the column,
its `repo` switch ([`environments.md`](environments.md#the-environment-picker)): yours of it and the
managed ones behind the swap row, no Pilot row and no folder screen, a pick the environment alone,
taken at once, whether it runs or not, with no start. One modal stands at a time, New chat's or
this one, which closes too as another chat opens and as the chat's environment is no longer gone.
A pick closes it and binds the chat, `PUT /api/projects/ui/chat/<id>/environment` (`useBindChat`),
to that environment in its own folder for everyone; the composer takes the focus once it is bound,
and the next message resumes the conversation there. The server refuses a pick while the chat's run
is still open, a toast. Where the chat's folder is missing in the environment picked, the next
message's turn fails with KubeCoder's reason and the server binds the chat back
([`standalone-chats.md`](standalone-chats.md#a-chats-environment)), its bar asking again.

## What the browser keeps

Three things of Chat's are the browser's, each device's own (D354): the chat last open, `lastChat`
in `pilot` ([`ui.md`](ui.md#what-the-browser-remembers)); the lists' width, `listWidth`; and each
chat's unsent text, and a new chat's, in `pilot.unsent` under `chats/<chat id>` and `chats/new`,
until the server takes the message. Everything else is on Pilot's server. A new chat's pick and its
model and effort live in the page alone until its first Send: a reload shows the picker with nothing
picked, the typed text kept, while a switch of screen and a window crossing a phone's width keep
them.

## On a phone

**The home's tab line** (`HomeTabs`, `frontend/src/components/shell/home-tabs.tsx`, `home.tabs`)
stands at the foot of the home and of Chat's list, a page of the home, in a project's tabs' form
(`TabLine`, [`ui.md`](ui.md#the-shared-pieces)): Projects, with the project glyph, and Chat, with
message-square-text and its dot. Chat sits over the home as a project's tabs over its Timeline:
Chat's tab on the home pushes `#chat/` over the home's entry (`overHome`), and Projects' tab on
Chat's list is Back to the home, or the home in the list's place where the list lies on no home's
entry. Code and the dashboard have no tab on a phone.

**The list** at `#chat/` is a page across the screen on the page's background, its head in the
home's form (`chats.list.head`), "Chat" with New chat and KubeCoder's icon, standing while the rows
scroll; a row shows two people at most, the first person's avatar and "+N" for the rest where more
are in the chat, their names its tooltip. No row is selected. A chat, a new chat, the picker and the
Environments popup are each a view over the list, an entry of its own over the list's (`overList`,
`envPicker` and `envPopup` on the entry's state), taking the whole screen with no tabs, which Back
takes off: a row's press pushes its chat's view, New chat the picker's view, KubeCoder's icon the
popup's screen, and the picker's pick puts the new chat's view in the picker's place. The list lies
under every view out of sight and inert, keeping its scroll.

**A view's head**: the arrow back at its left (`chats.back`), then, for a chat, its status mark and
its title on one line and under them, lined up with the title, its second line; a new chat's has no
mark, the pick's line under "New chat". The arrow, and Esc outside a text field, show the list:
Back where the view lies on the list's entry, else the list in the view's place. A new chat with
nothing picked has the page form across the view under the head. A chat whose environment is gone
has its bar over the composer at the view's foot, its button pushing the picker as a view of its own
over the chat's (`gonePicker`), under which the chat lies out of sight, keeping its scroll, and is
not seen; a close takes it off at once as the browser goes back, and a pick closes it and binds the
chat.

**The history.** A Chat entry on no home's or list's entry has the home's put under it, unless it is
an address typed into a page already open, whose entry holds no state: Back from it shows the page
that was open. A window that crosses a phone's width keeps the screen as it was left and takes
Chat's layout with it: leaving a phone's width takes the views of the pickers and the popup off,
and `#chat/` then opens a chat; coming to one closes the modals and the popup.

## Testing it

The browser's specs are `frontend/tests/chats/`: `tab.spec.ts` (the tab and its dot),
`addresses.spec.ts`, `found-as-left.spec.ts` (Chat left for another screen and come back to),
`list.spec.ts` (the pages, the server's find, the rows following live and a read that fails),
`list-width.spec.ts` (the one width the two lists share, kept in the browser), `conversation.spec.ts`
(a row that opens its chat, and the replies and the runs as they stream), `composer.spec.ts` (a
message sent, a Stop, and a chat seen on every device), `new-chat.spec.ts` (New chat over an open
chat, and the first Send, made, refused or its start failing), `gone.spec.ts` (the bar as the
environment goes, and the pick that binds the chat), `phone.spec.ts` (the history over the home's, the
list under its views and the dot), `phone-conversation.spec.ts` (the gone environment's picker as a view
over its chat's) and `crossing.spec.ts` (what is kept as the window crosses a phone's width), beside
the picker's and the popup's ([`environments.md`](environments.md#tests)).

What the screen draws of what it read, and what a press on it calls, is the unit tests', beside the
components in `frontend/src/components/chats/`:

- **The list**: its place, its head and its lines, a phone's too (`chat-list.browser.test.tsx`), a row
  (`chat-row.browser.test.tsx`), and the open chat's row kept in view
  (`chat-list-moved.browser.test.tsx`).
- **A conversation**: its head and its transcript across its runs
  (`chat-conversation.browser.test.tsx`), its composer (`chat-composer.browser.test.tsx`), a reply
  below where the reader scrolled and its mark as seen (`chat-seen.browser.test.tsx`), the head of its
  view on a phone (`chat-screen-head.browser.test.tsx`), and the bar and the picker where its
  environment is gone (`gone-environment.browser.test.tsx`; which chats have the bar in
  `src/hooks/use-open-chat.test.ts`).
- **A new chat**: its page and New chat's picker, how each opens and closes
  (`chat-screen-picker.browser.test.tsx`), the line a pick puts under "New chat" and the start it asks
  (`chat-screen-line.browser.test.tsx`), a pick that waits under the modal
  (`src/hooks/use-new-chat.browser.test.tsx`), and the `…` menu
  (`src/components/chat/runs-on-menu.browser.test.tsx`).
- **The Environments popup** over the screen, how it opens and closes
  (`chat-screen-popup.browser.test.tsx`), and the gone environment's picker as the window crosses a
  phone's width (`chat-screen-crossing.browser.test.tsx`).
- **The tabs**: Chat's dot in the top bar and the tab marked there
  (`src/components/shell/screen-nav.browser.test.tsx` and `screen-nav-shown.browser.test.tsx`), and the
  home's tab line (`home-tabs.browser.test.tsx` beside them), its dot in
  `src/components/shared/tab-line.browser.test.tsx`.

The divider itself, its bounds and its arrow keys are in
`src/components/shared/list-divider.browser.test.tsx`, and the composer's box and a message's words
kept until the server takes them in `src/components/chat/composer.browser.test.tsx`.

The fixture `chatScreen`
(`frontend/tests/support/page-objects/chat-screen-page.ts`) opens Chat (`open()`: off a phone by the
top bar's tab, on one by the home's Chat tab, landing on the list) and reads the head (`title`,
`line`, `mark`, `back`), `list`, a `ChatListPage` (`row(id)`, `ids()`, `part(id, …)`, `newChat`,
`envs`, `divider`, `more`), `chat`, a `ChatPage` on `chats.chat` with the composer and its `…` menu,
the gone bar (`gone`, `gonePick`, `goneLine`) and the pickers; `live(chatId)` waits on the column's
`chats.chat` ui_state, and `chat.acted('start' | 'send' | 'stop' | 'read' | 'bind')` on the
`chats.*` form events. The fixture `standaloneChats` (`frontend/tests/support/standalone-chats.ts`)
makes chats through Chat's own routes: `pilot()` and `inEnvironment()` answer the chat and its
session's name once it works, the new session whose first message ends with the chat's words, since
another chat's run may make one there meanwhile (`controller.prompts()`), `inEnvironment()` first putting the chat's folder on the fake
environment's tree, since the fake holds a folder only while a file is in it; `post()` makes one
and waits on nothing; `send()`, `close()`, `read()`, `get()` and `records()` do what they say.
Another person starts, messages and binds a chat through `OtherPerson`'s `startChat()`,
`sendChat()` and `bindChat()` (`frontend/tests/support/chats.ts`), and `controller.title()` sets
the title the fake reports at a turn's end. The backend's tests of the unread route are in
`backend/tests/api/standalone_chats/`.
