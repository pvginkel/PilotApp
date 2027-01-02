# The UI

The React app is the mockup converted ([`change-discipline.md`](../../../docs/change-discipline.md)). This page
is what every screen of it shares: [the shell of Pilot around it](#the-shell-around-the-app), [the
layout](#the-layout) every screen sits in, [what the page hears](#what-the-page-hears) of its server, the tokens and
the shared pieces, the keys, what the browser remembers and links in text. The screens have their own pages:
[`projects-screen.md`](projects-screen.md) for the project list and the head, [`timeline.md`](timeline.md) for a
project's timeline and its items, [`work.md`](work.md) for a work item's line and its session log,
[`documents.md`](documents.md) for a document's tab, the tab line and the side panel,
[`chat-screen.md`](chat-screen.md) for Chat and [`dashboard-screen.md`](dashboard-screen.md) for the dashboard.

## Where things go

`frontend/index.html`, `nginx.conf`, `src/index.css`, `src/main.tsx` and `src/routes/__root.tsx`
are the template's (`CLAUDE.md` § Template ownership). The app's own:

- **A screen** is a route in the layout, `src/routes/_shell/<name>.tsx`; `/` is
  `_shell/index.tsx`.
- **What every app's screen needs** is the library `pilot-ui`'s ([`pilot-ui.md`](../../../docs/pilot-ui.md)),
  imported by that name: the colours and the type, the theme and the size of the UI, `usePhone()`, the buttons,
  `usePress()`, the text field's look, `Menu`, `Popover`, `PopSheet`, `Dialog`, `AskPop`, `Avatar`,
  `Time`, `ScrollBar`, `TabLine`, Esc's order, `cssPx()`, and what measures a box.
- **What the page has of the shell** comes by the library `pilot-core-frame`
  ([`frame-library.md`](../../core/docs/frame-library.md)), which `src/main.tsx` connects.
- **The app's styles** are `src/styles/app-theme.css`, which imports the stylesheet of `pilot-ui` first
  and each component folder's own after it, and has the lengths of the app's layout; a screen's own
  styles sit beside its components.
- **The app's own shared pieces** are `src/components/shared/`, their styles in its `shared.css`.

## The shell around the app

**The page stands in a frame of [the shell](../../core/docs/shell.md), Core's page, as the app Projects**, and draws
nothing of what Pilot's screens have in common. The bar with the navigation, the gold bar, the usage ring, the
avatar's menu, the handle step, the profile page, the sign-in, the toasts, the list of keys and the tint of a
connection that is down are the shell's.

`src/main.tsx` connects to it before anything is drawn and hands the connection in once. `frame()`
(`src/lib/frame.ts`) has it from then on. In a unit test nobody hands one in, and [a part is given what it needs of
it](unit-tests.md#what-the-shell-gives).

**The page is at an address of its own, `/ui/projects/`**, with the build's hashed files in `_assets` under it, a name
that no project's address can have. [`nginx.conf`](../../../docs/deployment.md#the-sites-door) answers with it there
and nowhere else, which `src/nginx.test.ts` pins. Opened there by itself, in a tab, it leads to the same address under
the shell.

**The theme, the size and the title.** The shell's word sets the theme and the size on the page before anybody sees it
and at each change, by `pilot-ui`'s `startTheme()` and `startSize()`. The tab's title is that of `index.html`, "Pilot -
AI powered work orchestration" (D205).

**What a person could notice of the frame is accepted** (D511): a dialog stands in the middle of the app and so some 28
pixels lower than in the middle of the window; on a phone the loading bar runs under the gold bar's lines; one Esc
closes one thing of the app's and leaves a toast standing; the shell loads before the app does; and nothing covers an
open page while this app's server alone is away.

### The addresses

**Each screen has an address of its own in the bar.** Inside the page every address is the path of the Projects screen,
with what lies over that behind a `#`, so that the router never takes the Projects screen down. `appHistory()`
(`src/lib/app-history.ts`) turns the one into the other between the app's router and the shell's history, and
`src/lib/screens.ts` has both forms:

| In the address bar | In the page | What it is |
|---|---|---|
| `/projects` | `/` | the home |
| `/projects/<project>/…` | the same | a project and what is open in it |
| `/projects/chat`, `/projects/chat/<id>` | `<path>#chat/`, `<path>#chat/<id>` | [Chat](chat-screen.md#the-addresses), with `new` a new chat |
| `/projects/dashboard`, `/projects/dashboard#<tab>/<state>` | `<path>#dash`, `<path>#dash/<tab>/<state>` | [the dashboard](dashboard-screen.md#the-address-and-its-history) |

- **The path behind Chat or the dashboard isn't in the bar.** The browser's entry keeps it, as `behind`, which the app
  never sees. Where an entry has none, as one that a link led to, it is the last that the page had, and the home's in a
  page that was just loaded, off a phone so the project that the browser remembers.
- **The form in the page is the one that Pilot's links had once, and is read from outside too.** An old address, opened
  or typed, as `/#chat/<id>` or `/projects/<project>#dash/<state>`, gives way to the new one in its place before the
  router hears of it. Behind a project's the project's own is written first, so that the navigation's entry of Projects
  leads to that project.
- **Everything under `/projects/chat` and `/projects/dashboard` is theirs**, and so no project has `chat` or
  `dashboard` as its address ([`projects.md`](projects.md)).
- **How somebody came to an entry** is in the history that the router has: `typed` and `reloaded` in its state, and
  `loadedAt()`, the index of the entry at which the page was loaded.

**A press on an entry of the navigation leads where the app says** (`src/hooks/use-entry-presses.ts`), which the shell
[asks it for](../../core/docs/shell-address.md#a-press-on-an-entry): to the screen as the person left it, one entry more
in the browser's history. For Projects that is the path at hand, for Chat the chat last open, and for the dashboard the
tab and the view that it was left on. On a phone Chat is its list, which lies over the home, and Projects is the way back
from it. A press with a key held, or with the middle button, is the browser's own, by the shell's rule.

### On a phone

**The shell shows its bar and its navigation where the app asks for them** (`useShellParts()`,
`src/hooks/use-shell-parts.ts`): the bar with Pilot's name and the avatar over the home alone, and the navigation at the
foot of the home and of Chat's list. A project, an open chat and every view over them have neither. It goes by the
address alone, in view or not.

**Whether a phone's keyboard is up is the shell's word** (`useKeyboardUp()`, `src/hooks/use-keyboard.ts`), since the
window that [shrinks for it](../../core/docs/shell.md#a-phones-keyboard) is the shell's. A project's tab line gives way
to it, and the page takes its room, so that the project's head and the chat's composer stay in view.

### Whether the page is in view

**A frame that the shell hides, as behind the profile page, shows nothing to anybody**, though the browser calls it
visible still. So both words count:

- `useFrameShown()` (`src/hooks/use-frame-shown.ts`) is the shell's, and goes into each screen's `InView`
  ([below](#the-layout)). A reply that comes meanwhile stays unread, no key acts, what is open over Chat closes, and the
  drawer does too.
- `PAGE_IN_VIEW` (`src/lib/page-in-view.ts`) is the shell's and the browser's together, by which the page's beat and the
  closing of a device's notifications go ([`notifications.md`](notifications.md)), and the dashboard's reads
  ([`dashboard-screen.md`](dashboard-screen.md)).

Nothing else of the page changes, so that it is found again as it was left ([below](#in-a-page-that-is-hidden)).

### Saving and a newer version

`startSaving()` (`src/lib/saving.ts`) tells the shell whether a write of the page's is under way, which holds back [a
reload](../../core/docs/shell.md#reloads-and-versions), and `watchVersion()` (`src/lib/own-version.ts`) asks for one as
there is a newer build of this app
([`deployment.md`](../../../docs/deployment.md#an-open-page-on-a-new-version)).

## The layout

`src/routes/_shell.tsx` is a layout route that draws one of two frames, by `usePhone()` of
[`pilot-ui`](../../../docs/pilot-ui.md#the-colours-and-the-type). A phone is told by its screen: a window under
744px, or a screen under 600px either way,
`(max-width: 743px), (max-device-width: 599px), (max-device-height: 599px)`, so that a phone on its side stays
one and a desktop window takes the phone's layout only below 744px. That query is every phone rule's, the
stylesheets' `@media` blocks and the library's `phone:` variant of a utility, and off a phone is its negation,
`@media not (…)` or `off-phone:`, never a width of its own; `isPhone()` reads it outside a component. The
shell's frame is as wide as the window, so both pages go by it alike. The breakpoints of the template's own
primitives are not the phone's.
Off a phone, `DeskFrame` (`components/shell/desk-frame.tsx`): in `.app`'s grid the side column (`nav.tabs`, the
project list) and the centre (`main.centre`) beside it, where the child route shows; at the narrow width, a window
from 744px and below 1200px on a screen that is no phone's (`useNarrow()`, `src/hooks/use-narrow.ts`), the side
column is the drawer over the centre instead (below), the rest as on a wide window. On a phone, `PhoneFrame`
(`phone-frame.tsx`): no drawer, and the centre alone, which holds the home at the bare address or a screen opened
from it (below). A screen whose phone use differs draws a phone component of its own under the same address, as a
project's does ([`projects-screen.md`](projects-screen.md)). The layout has the signed-in person of the shell
(`useToldPerson()`, `src/hooks/use-person.ts`), at each change of them too, asks nobody for them, and runs
`useAppPage`, the page's beat, and `useNotificationClosing`, its closing of the device's notifications
([`notifications.md`](notifications.md)). A screen in it reads the person with `usePerson()`, whose handle, name and
avatar slot are never null: the shell opens no app before [the handle is
chosen](../../core/docs/shell.md#the-bar).

Off a phone the app has three screens: Projects, the frame and its routes; Chat
([`chat-screen.md`](chat-screen.md)); and the dashboard ([`dashboard-screen.md`](dashboard-screen.md)), each [by its
address](#the-addresses) (`useScreens`). They share one cell of `.screen-stack`'s grid: the one out of sight is
`.away`, laid out of the flow in the same box, its visibility off and `inert`, so that it keeps its place, its scroll
and its answers. Chat and the dashboard are no routes: `_shell.tsx` loads each one's module (`lazy`) and draws it
beside the frame the first time an address names it with the app open, and never takes it
down; a window crossing a phone's width leaves both drawn as they were, Chat taking the new width's
layout. Each screen says under it whether it is in view (`InView` of `pilot-ui`, read by
`useInView()`): it shows, and the shell [shows the page's frame](#whether-the-page-is-in-view). Behind the dashboard the
Projects screen shows nothing to what reads "this page shows a project": the page's beat names no project
([`notifications.md`](notifications.md)), the keys pass over what is open in it (below), and the chat behind marks no
reply seen and takes no key that would move it off its end; its events and reads go on; and so behind Chat. On a phone
there is no dashboard: an address naming it gives way to the path behind it in place, on Back into such an entry too,
and the module is never loaded. Chat shows on a phone too, a view over the home in the centre's place, the phone
frame's loading bar standing over both, the centre `.away` and inert under it.

- **The drawer**, at the narrow width alone: the side column over the centre, at the lists' width, `--tabs`
  ([`chat-screen.md`](chat-screen.md#the-list)), on the project list's tint (`--side`) with no rule at its right edge
  and no divider. Its button, "Projects" (`DrawerToggle`, `components/shell/drawer.tsx`, test id
  `shell.drawer-toggle`), stands at the start of a project's head, which leaves it the room, and alone in the same
  place on a screen with no head (D420), opens it, and carries the amber dot (below). It is the frame's, one for every
  screen, and the drawer slides over it. The drawer's
  scrim closes it, and so does any change of address, and the shell's hiding of the frame, so that coming back finds it
  closed. Behind it, the
  scrim darkens the page, `--scrim`, 30% black in the light theme and 80% in the dark, its opacity
  the share of its way the drawer has come: the slide and the darkening follow one number,
  `@property --drawer`, over 160ms. Under reduced motion (`prefers-reduced-motion: reduce`) the
  drawer comes and goes at once. Closed, the drawer and the scrim are hidden once out of sight, so
  that they take no focus and no press.
- **The home**, on a phone, in the drawer's place (`PhoneHome`, `components/projects/phone-home.tsx`),
  at the bare address: the project list as the side column has it, on the page's colour
  ([`projects-screen.md`](projects-screen.md)), between [the shell's bar and its navigation](#on-a-phone). Every other
  screen a phone shows lies over the home's entry in the browser's history (`hooks/use-phone-home.ts`), and
  the arrow to the home, "All projects" (`HomeButton`, test id `shell.home-button`), is the first
  part of a screen's head.
- **The amber dot** on the way back to the list: on the arrow to the home and on the drawer's
  button, at its icon's corner (`.list-dot`, `shell.home-button.dot` and `shell.drawer-toggle.dot`),
  while any unarchived project's badge is tinted ([`projects-screen.md`](projects-screen.md#the-project-list)), in
  the badge's urgent colour. It reads the list's own query,
  `GET /api/projects/ui/projects` (`useListTinted()`, `src/hooks/use-projects.ts`), from any screen; a badge
  that is a ring is not tinted, and brings none. It is drawn, not announced: the buttons keep their
  names. A view's arrow back, as the list's Finished and Archived views on a phone have, is no
  arrow to the home and carries none, and neither does [the shell's on the profile
  page](../../core/docs/shell.md#the-profile-page).
- **The page fills its frame.** The app is as tall as its window, `h-window` on the app's frame (`WindowFrame`,
  `components/shell/window-frame.tsx`), `100dvh` over the page's zoom ([below](#the-uis-size)), and scrolls inside
  itself, so that a phone's browser never hides its bar.
- **Empty states** are `EmptyState`: "No projects yet" when there is no project.

## What the page hears

**The page has no stream of its own.** What its server tells at once comes by [Core's
channels](core.md#its-events-on-cores-channels), over the one stream of the shell's page, and **each part of the page
follows the channels of what it shows, for as long as it shows it** (`follow()`, `src/lib/channels.ts`; the names are in
`src/lib/channel-names.ts`). Nothing waits for the stream: a part reads what it shows as it opens, and `follow()` tells
it when to read again (`src/lib/following.ts`):

- **once more as Core has the channels**, since what changed between its first read and that moment is in no event;
- **each time the stream is back** after a break, whose events are lost. Core ends every page's stream as this app's
  backend opens [its web socket](core.md#its-events-on-cores-channels), and the stream is back before that backend can
  be reached. So the page waits until its server answers, which it asks after 1, 2, 4 and then every 5 seconds by one
  small read, `GET /api/projects/ui/conditions`. All that follow wait for that one answer.

**An event names what changed, and the page reads it again**, but where it has what moved in it, as [a work item's
status](work.md#live). A session and a chat [go on from their last record](sessions.md#the-stream), and a [count of the
dashboard's](dashboard.md#the-two-counts) is asked for once its channel is heard, and asked again after a break. An
event that a write of this page's own brought names the page as its `sender`, and is passed over.

**While the connection to Pilot is down or slow the whole page lies under [the shell's
tint](../../core/docs/shell.md#a-connection-that-is-down-or-slow)**, which takes every press. The app tells it of each
call that waits for longer than eight seconds, its wait for the sign-in included, but not of the analysis dashboard's,
under `/api/projects/ui/dashboard/`, whose reads run up to its engine's timeout by design (`tellsSpeed()`,
`src/lib/call-speed.ts`; [`dashboard.md`](dashboard.md#the-bounds)). The gold bar is the server saying that the
controller is unreachable to a browser that is still connected, and under the tint it may be stale.

**Where this app's server alone is away, nothing covers an open page** (D511). A press then fails with its message, and
the page reads everything again once the server is back. A page that is opening has the shell say that Projects doesn't
answer.

## Tokens and the theme

The colours, light and dark, and the type scale are `pilot-ui`'s
([`pilot-ui.md`](../../../docs/pilot-ui.md#the-colours-and-the-type)), by the page's `data-theme`.
They are unlayered, so they win over the template's layered `index.css`, its
`prefers-color-scheme: dark` block included, and each theme sets every colour `index.css` sets, so a
choice other than the system's leaves none of the template's showing.

The theme is picked [in the shell](../../core/docs/shell.md#the-theme-and-the-size), which tells the page whether it is
to be drawn light or dark, [before the first render](#the-shell-around-the-app) and at each change. Before that
`index.css`'s own tokens hold, with the same background and text, in a page that nobody sees yet.

**The type scale** is one on every screen, which a phone takes a step up through the page's zoom, 107%
until the person picks a size ([below](#the-uis-size)), its body reading 16px. Which text takes which
step is the mockup's, the chat's included, a step above the chat mockup's own sizes on a phone (D177):

- **base**: the body, a done line, a document's prose, an answer, an option, a field, a button, a
  menu item, the chat, a dialog's text.
- **sm**: a work item's line, an item's and a block's head, a head's or status line, a section's
  label, a small button, a done line's answer and its time, a step's line, the working cue, a quote.
- **xs**: a timestamp elsewhere, a card id, a divider, a chip, Recommended, *In the chat*, a quiet
  line's icon, time and button.
- **lg**: an item's title, a project's name in the list and its head's title, an opened document's
  title, an empty state's and a dialog's title, a prose h3.
- **xl**: a prose h2.
- **2xl**: a prose h1, and so a draft's title in its Draft tab.

A count, sized to its shape, keeps a size of its own: 11.5px in a tab, a group or Finished's row, and
in a tile's badge three quarters of the name's size. The chat's classes name the body's line beside
a step, as `text-sm/[1.6]`.

**The gold bar's** three colours, `--gold`, `--gold-foreground` and `--gold-edge`, are the strip's over an opened
document that Pilot is working on, its button the gold bar's ([`documents.md`](documents.md)).
`src/components/overlay/pilot-strip.browser.test.tsx` measures its text at 4.5:1 or better and its hue gold in each
theme.

## The UI's size

The UI's size is [`pilot-ui`'s](../../../docs/pilot-ui.md#the-theme-and-the-size), the page's zoom in five
steps, 97, 100, 103, 107 and 110%, half a pixel each on the 15px body. Until the person picks one a browser
stands at the second, 100%, off a phone, and at the fourth, 107%, on one; a step picked holds on both. It is picked in
[the menu of the shell's avatar](../../core/docs/shell.md#the-bar), and the page is told the step, `null` for none, as
it is told the theme. A pick zooms the page at once and fires no `resize`.

**Two units.** The app's frame is `h-window` (`app-theme.css`, `calc(100dvh / var(--zoom))`), a viewport
unit being zoomed as any length is. A measure in the window's pixels that is written back as a length or
a scroll position goes through `cssPx()`, or is compared at `pageZoom()`: among them the drag lines, the
side panel's room and the dashboard's drawer's, the row menu's place, the ETA figures' edges, the
dashboard's panels, drop lines, pointer, brush and selected row, the head's fit, and
the scrolls aimed at a box. The lists' widest, half the window, is read in the page's pixels at the step
the page stands at, which the page's root says (`useListMost()`, `src/hooks/use-list-width.ts`).

## Motion

What the reduced-motion setting makes instant, and what goes on under it, is
[`pilot-ui`'s](../../../docs/pilot-ui.md#motion) (D175, D176): every transition is at its end at once,
the drawer's slide and darkening among them, and the chat's fades
stand on their last frame from the start. `app-theme.css` has a streamed text's deltas
(`.delta-fresh`) stand so too. An arrival's flash holds its ring for its 1.6 s with no fade, and a
jump's for its 2 s, each end still clearing it (`timeline.css` redefines `@keyframes fresh` and
`@keyframes jump` under the setting). A smooth scroll a script asks for jumps (`smoothly()`): the
timeline's, the overlay's and the clarification box's. The pulses, on a work item, Pilot's jobs and
the project list's glyphs, the dancing dots, which run by script (`el.animate(…)`) and no style rule
reaches, a running step's spinner, a busy button's, and the loading bar's stretch keep moving: no rule names
them.

**The loading bar** (`components/shell/loading-bar.tsx`, `shell.loading`) shows while the router
keeps a screen showing for what its successor reads ([`projects-screen.md`](projects-screen.md)), once the wait
has lasted 200 ms: a thin line at the top of the app, and so under the shell's bar and, on a phone, under the gold bar's
lines, a stretch of the primary running along its track.

## In a page that is hidden

What measures a box in the app does so by [`pilot-ui`'s
piece](../../../docs/pilot-ui.md#measuring-a-box), wherever it can run with nobody acting, since a
page hidden whole with `display: none`, as [the shell hides an app's
frame](../../core/docs/shell.md#the-frames), has no size and is scrolled to 0. Lint refuses
a `ResizeObserver` in `src/` (`eslint.app.config.js`), but in the template's `segmented-tabs`, which
nothing draws. So the page, shown again, is as it was left, or as what came meanwhile makes it:

- **What was measured stands**, and is measured anew as the page is shown: the charts, the drawer's
  width, the folded texts, a text field's height and the heads.
- **A place that is kept stays**: the timeline's end or where its reader stood, the chat's end and its
  kept line, an opened document's scroll, the side panel's, the dashboard's boxes and its reader. A scroll whose event
  came only after the hiding is noted, and read as the page is shown, ahead of what holds the box.
- **What was being read stands where it stood**, also where something above it grew or shrank meanwhile, or the window
  got narrower, as the browser sees to in a page that is in sight: in a timeline away from its end, in an opened document
  and every other body of the overlay, and in the side panel's Draft and Documents tabs. `readPlace()`
  (`src/components/overlay/read-place.ts`) notes the first line in sight as the box scrolls and as its size changes, and
  puts it back as the page is shown. A box at its very top holds nothing. The lists go back to where they were scrolled,
  and hold no line.
- **What goes to a place waits**, and goes there once, as the page is shown: a link's landing in the
  timeline, an opened document and its box of questions, the draft, the plan and its notes, a message
  in a project's chat, the open chat's row, and the open tab in the line of a project's documents and
  in the dashboard's. It goes to the last place asked for, and not at all where that was let go of. A
  landing in a box that may hold text fields goes by `goOnceSized()`
  (`src/components/overlay/scroll-to.ts`). It waits until the box has a width, which a timeline that was drawn
  while the page was hidden gets only once the side panel beside it has taken its own. And it makes the scroll once more
  in the next frame, when a field drawn meanwhile has its text's height, but not where the box went to another place
  since, so that the last link followed wins. The plan's popover and its notes' give their body to a
  landing by `usePopoverBody()` (`src/hooks/use-popover-body.ts`).
- **The focus that a screen has from the start waits** in a page that opens out of view, where [nothing can take
  it](../../core/docs/frame-library.md#connecting): a new project's field and an open document's tab have it as the page
  is first shown (`giveFocus()`, `src/lib/first-focus.ts`).
- **A scroll that the browser works out by itself is lost** in a page that is hidden, `scrollIntoView()`,
  as that to the row of a new environment: it reads no size, and nothing makes it again.

`tests/shell/hidden-frame.spec.ts` has all of this in the real frame.

In `timeline.tsx` the effect that goes to an address stands after the one that makes the timeline's
observer, and has to: as the page is shown, the observer made first is told first, and pins the
timeline to its end. The unit tests hide the page by
[`hidePage()`](../../../docs/pilot-ui.md#the-tools-of-a-unit-suite).

## The shared pieces

Beside [`pilot-ui`'s](../../../docs/pilot-ui.md), in `src/components/shared/`:

- `PilotIcon` (`pilot-icon.tsx`), Pilot's mark (`PILOT_MARK`) as an icon, a job's mark and the
  picker's Pilot row ([`environments.md`](environments.md)), and `AutopilotIcon`
  (`autopilot-icon.tsx`), it as auto pilot's, a filled bolt cut out at its foot: the timeline's auto
  pilot mark ([`timeline.md`](timeline.md)) and its row in a phone's project menu
  ([`projects-screen.md`](projects-screen.md#the-projects-menu)).
- `StepsButton({steps, name, anchorClassName, testId, popoverTestId})` (`steps-button.tsx`): a list
  of steps behind a button, the plan's step button and a work item's progress button alike
  ([`projects-screen.md`](projects-screen.md), [`progress-and-debrief.md`](progress-and-debrief.md#its-progress)), each step `{id, title, mark, notes?, why?, link?}`, its
  mark `done`, `now` or `pending` (`planStepMark()` and `progressStepMark()`,
  `src/lib/utils/status-labels.ts`). The button is the donut of the steps done, in progress and the
  rest, counts and not places, and the step reading (`stepReading()`), its name giving way down to
  about three letters in a tight row, ", …" kept, its ticket ids plain text; its popover, named
  `name`, lists the steps in
  order under `<name> · N of M done`, a step's why under its title where it has one, on a line of
  its own, a size down and muted, each step's ring in the primary colour, filled by its mark, a step
  not started's empty; the button shows no why. A step in progress is drawn alike in both popovers
  and on the phone's Plan tab, by one rule (`.plan-step.now`, `shared.css`): its ring half-filled,
  its title in the text's colour, not bold, on no tint. The popover's width and its steps' spacing
  are its anchor's to say: the plan's 400px and 5px above and below a step, a run's progress 320px
  and 4px (D391). `notes`, which the plan's steps alone have, is a step's open notes with whether
  they show and the press that turns it: the step's whole row is then their button
  ([`projects-screen.md`](projects-screen.md#the-head)). Opened (D201), the
  list scrolls its first step `now`, or with none its first `pending`, to the middle of the box it
  scrolls in (`showCurrentStep()`), once, after the popover has its height; the browser's own clamp
  keeps a step near an end of the list at that end, and a list with neither stays at its top. The
  phone's Plan tab places its list the same way.
- `EtaBadge({estimate, title?, testId})` (`eta-badge.tsx`): the badge of the time a running work
  item still takes, after a project's name and after a running work item's time (D248;
  [`projects-screen.md`](projects-screen.md), [`progress-and-debrief.md`](progress-and-debrief.md#the-time-it-still-takes)), from the estimate
  as the server gives it, the page computing none of it: Lucide's clock and the time left, "25 min",
  "1 h", "3 h", with no tilde (D249), on `--primary-muted` in `--primary-muted-foreground`, 22px high, its
  corners 6px, its text semibold in the size of what it stands in (`estimateBadge()`,
  `src/lib/utils/status-labels.ts`). Longer than usual it is the alert (D250): red, on
  `--destructive` at 12% (24% in the dark) in `--destructive-text`, with Lucide's clock-alert and
  an em dash, "—", where the time stood, or the time left on a step the workflow marked, or the
  icon alone. A badge with a row of the figures to show, and every alert, is a button that opens
  its figures ([`progress-and-debrief.md`](progress-and-debrief.md#its-figures)) under it on hover off a phone and on a press,
  closed by a press elsewhere, which does nothing else, Esc or the badge; it is named by the time
  left where it shows one, "10 min left", then on the alert by its sentence
  (`estimateAlertSentence()`), an outrun badge by its sentence alone. A badge at rest with no row
  is words alone, named "25 min left" to a screen reader, with no hover and no press. The figures
  are the alert's sentence, or with none `title` in semibold; then the table, *So far*, *Normal*
  and *Slow* in muted heads over the running step's row, *This step*, or where several running steps
  have a row, each named by its label, and *The run*, its times
  right-aligned and whole, a row's name wrapping where the page is too narrow; then each step's
  line, muted (`estimateRedLine()`). The pop is as wide as its table, which the sentence, the title
  and the lines wrap within, up to the page's width less 16px, or 300px with no table; off a phone
  it drops from the badge's left, moved left as far as it must go to stay 8px inside what clips it,
  the timeline or the page, measured as the pointer enters and on the press. `title` is the work
  item the figures name, in a project's head; without it the sentence opens "It".
- `CopyButton({content, title, noun, icon?, label?, role?, className?, testId})` (`copy-button.tsx`,
  D199) on `useCopy` (`src/hooks/use-copy.ts`): every copy in the app, a ghost icon button that
  copies `content`, text as written or a thing's link and name, `title` its tooltip and its name;
  once the browser has it, the check in `--success` in its icon's place for 1.5 s and a toast,
  "<Noun> copied", one copy toast at a time; refused, an error toast, "The browser refused to copy
  the <noun>", and no check ([`permalinks.md`](permalinks.md#the-link-icon-and-every-copy)). With
  `label` it is a menu's row. Its state is in `data-copy-state`. An action's head, an opened
  document's head, a reply in the chat, a code block in prose and the dashboard's card carry one
  ([`timeline.md`](timeline.md), [`documents.md`](documents.md), [`chats.md`](chats.md)), and the
  link icon is one (`LinkButton`, `link-button.tsx`), which copies a thing's full link.
- `Reference` (`reference.tsx`), a link of Pilot's own drawn as the thing's name, with its popover
  off a phone, and `ThingIcon` (`thing-icon.tsx`), a thing's icon by its kind: Markdown's links and
  `LinkedText` draw every link of Pilot's own through it ([`permalinks.md`](permalinks.md#a-reference)).
- `EmptyState({icon, title, testId})`.
- A time's words are `pilot-ui`'s ([`pilot-ui.md`](../../../docs/pilot-ui.md#a-time)): `Time`,
  `formatTime()`, and `clockFormat()`, by which a time of today shows its clock alone. What the app alone
  says of a time is in `src/lib/utils/time-format.ts`: `rowFormat`, a chat row's, `clock` today, `weekday`
  within six days and `day` beyond; `dividerFormat`, a chat's divider's, `clock` or `weekdated`; `took`,
  how long something took; and `dueWords`, how long until a due time. The record and the API hold times in
  UTC.
- `EnvironmentChip({name, testId})` (`environment-chip.tsx`): the env chip, a work item's on the
  timeline and its session log's head, and a conversation's on its box and its transcript's head
  (D168, D320, D312; [`work.md`](work.md), [`conversations.md`](conversations.md)): the environment's name in the mono
  face, going nowhere, its full name its tooltip; at 600px and below its server icon alone, a button
  named after the environment, whose tap opens a `Popover` under it with the full name, dropped from
  the icon's left edge, wrapped short of the screen's and moved left where it would still run past
  it, as after the session log head's title (`shared.css`). Its popover and its icon
  take `testId` with `.popover` and `.icon`. A work item's head on the timeline draws none at 600px
  and below ([`work.md`](work.md)).
- `LinkedText`: below.
- `Markdown({text, className?, deltas?, documentLink?, chat?, typed?})`: GFM (react-markdown with
  remark-gfm) inside `.prose`, only a double `~` striking text out, a single one drawn as written
  (`singleTilde: false`, here, in `HeadingWords`, in the dashboard's reader and in `quotes.ts`'s
  parser alike: `markdown-syntax.ts` holds the syntax they share), its text linked as the record's
  words are except in code and inside a link, every link opening in a new tab but a dashboard's,
  `#dash/<state>` as a reply writes one: off a phone a link, drawn with [the dashboard's own
  address](#the-addresses), which opens
  the dashboard over the page in a view tab of its own or the one showing that state, a press with a
  key held the browser's own; on a phone its words alone. Given `documentLink`, as the Draft tab
  gives it ([`documents.md`](documents.md)), it draws every link through that component and links
  nothing else; given `materialLink`, as the project document, the handbook and the journal give it,
  it draws a link to a path in the project's `attachments/` through that component, and every other
  link as without it. A link of Pilot's own is a `Reference`, its words the thing's name, at 80
  characters with its icon where `chat` says the text is a chat message's, at 40 elsewhere;
  `[D2](#D2)` is the block of the document the text is in (`ProseOfContext`, `prose-of.ts`). With
  `typed`, a person's chat message, a single line break stays a break and HTML shows as typed, a
  block of it a paragraph (`remarkTyped`). A quote tag ([`chats.md`](chats.md) has its forms) is a
  chip (`QuoteChip`) that goes to what it quotes, from any screen under a project's address
  (`useOpenQuote`): an item to its address, a block to its own, which opens its document where it is
  a card, a draft's ask, `project.md/<local id>`, to the ask in the Draft tab, past Create to the
  project document, the handbook, the journal and the project document to their addresses, and an
  attachment to its address, under its item's where it hangs on one, found in the timeline's read by
  its batch and its filename, a folder's keeping its slashes; a path naming no attachment there goes
  nowhere. Where no project is shown, as in Chat's chats and on the dashboard, the tag is its icon
  and its label, and goes nowhere. Inside a code span or fence, or raw HTML, as the text's own
  Markdown parse reads it, or behind a backslash escape, the tag shows as written (`quotesToLinks`,
  `lib/chat/quotes.ts`). With `deltas`, a streamed text's, its new text fades in (`.delta-fresh`);
  the chat's view code draws its text through it ([`work.md`](work.md)). A code block (`CodeBlock`,
  a `pre` inside `div.code-block`) has a copy button at its top right, "Copy the code", which copies
  its source without the newline that ends it: off a phone with a mouse it shows under the mouse or
  with the keyboard's focus, on a phone always, the code keeping 36px clear of it. It is every prose
  surface's, a document's, an action's, a chat's reply, the project document, the handbook and the
  journal, and not a tool call's detail or a text attachment's. A prose heading is bold and sized by
  the type scale (above), h1 2xl, h2 xl, h3 lg and h4 to h6 the body's size, with its space above,
  1.4em for h1 and h2 and 1.2em for the rest, wherever it falls: a heading that opens a later prose
  part keeps it, after a part, a block, an item's ask or a reply's steps, and only a text's first
  part starts flush. A writer's reply to a clarification takes the same headings.
  `HeadingWords({text})` is a heading's inline Markdown alone, for inside a button: emphasis, code
  and links as the heading shows them, each link nested as `LinkedText`'s are.
- `Clamp({lines, children, testId})`: a text cut after its first `lines` lines, Show more over the
  end of the last, and once opened Show less after its last word; the one pressed hands the focus
  to the other, and a text that fits shows whole, with neither. The session log's sent message is
  its one user ([`work.md`](work.md)).
- `TextField`: the text field every answer and every message to Pilot is typed into, a `textarea`
  one line at rest that grows with its text to eight lines, or its `lines`, the chat's five, and
  then scrolls, its window whole lines: its room above and below is a clear border outside what it
  scrolls, its frame its outline. It sizes itself again in the next frame as its width changes, as
  when the window turns or the panel opens beside it. `survivesReload` marks a field whose words
  stand in it again after a reload (`data-survives-reload`), which a new version's reload does not
  wait on ([`deployment.md`](../../../docs/deployment.md)); `readOnly` holds it, keeping the focus, while what it sends is on its way. Enter
  breaks the line; Ctrl+Enter, Cmd+Enter on a Mac, calls its `onSend` where the field has one Send,
  and Esc its `onEscape` where something holds it. While it has the focus, its parent, the row
  holding what sends it, is kept in view.
- The tab line at the foot of a project on a phone is [`pilot-ui`'s
  `TabLine`](../../../docs/pilot-ui.md#the-tab-line) ([`projects-screen.md`](projects-screen.md)), which is told
  whether the keyboard is up by `useKeyboardUp()` ([above](#on-a-phone)).
- **A drag line** (`.drag-line` in `shared.css`, `useDragLine`, `src/hooks/use-drag-line.ts`): the
  divider over the edge of what it sizes, a `separator`, which, dragged or moved 16px a press by the
  arrow keys while it has the focus, sets that width between its bounds; its use gives the width
  kept, the bounds, which side of the line stands what it sizes and how a width is kept, and draws
  the line with its own name and test id. A width outside the bounds is held in to them as it is
  drawn and stays kept as it was, and a press that moved nothing keeps nothing. The side panel's
  divider ([`documents.md`](documents.md)), the dashboard's drawer's
  ([`dashboard-reader.md`](dashboard-reader.md#the-drawer)), both on `useSideWidth`
  (`src/hooks/use-side-width.ts`), a pane at a box's right with its least and what it leaves beside
  it, and the lists' are its uses: `ListDivider` (`list-divider.tsx`), one piece drawn at the
  project list's right edge and at Chat's list's ([`projects-screen.md`](projects-screen.md#the-project-list),
  [`chat-screen.md`](chat-screen.md#the-list)).
- `FindField({value, onChange, placeholder, label?, onKeyDown?, testId, ref?})` (`find-field.tsx`):
  the find field, one line, the search icon inside its left edge, its look `.find` in `shared.css`,
  named by its placeholder unless `label` names it. Every list that filters as it is typed draws it:
  Chat's list ([`chat-screen.md`](chat-screen.md#the-list)), the environment picker and the
  Environments popup's Create ([`environments.md`](environments.md)), the project list's head and
  its Finished and Archived views ([`projects-screen.md`](projects-screen.md#the-project-list)), and the side
  panel's Documents tab ([`documents.md`](documents.md#the-documents-tab)). Each use keeps its own
  filtering and its own keys; a field whose Esc clears it takes `escapeClears(text, clear)`
  ([below](#the-keys)).
- `ReadyBox({stuck?, className?, testId, children})` (`ready-box.tsx`): Create project's box, the ready
  box ([`timeline.md`](timeline.md)) and a chat's gone environment's bar.

**Buttons that write or start work.** A press that writes goes through the `run` of `pilot-ui`'s
[`usePress()`](../../../docs/pilot-ui.md#the-press-that-writes), the page's one press that writes: from the
press until its write's promise settles, the read of an `UNTIL_READ` write included, another press that writes
does nothing, wherever it is on the page, and `run` answers null. The button pressed is disabled from the press,
its hook's pending reading `press.held`, which renders on the click. Once its write has waited a third of a
second, its icon gives way to the spinner (`BusyIcon`, [`pilot-ui.md`](../../../docs/pilot-ui.md#buttons)),
until the button's own wait ends; a button with no icon has the spinner alone at its start, a pre-approval's in
its check's place, a document's option row at its end, the row chosen and the others faded. Every button that
writes takes it, a question's act in its question, the button that asks keeping its own icon
([below](#the-one-question)), but the auto pilot switch and the menu's Join and Leave, which take the one press and no
spinner; the chat's Send takes neither. The one press is one over the app and the shell together
([`shell.md`](../../core/docs/shell.md#the-focus-the-keys-and-the-presses)). With the network down the query client pauses a write, and its press holds until the
connection is back. A button that starts Pilot's work says so under the mouse by Pilot's mark in its icon's
place (`starts` of `BusyIcon`, or `StartsWork`), the spinner taking the mark's place once pressed. Marked by the
server's reading, `close_starts_work`: a one-ask item's Send, an action's Done, a document's *Send answers* and
its dialog's Confirm, and a review's Reviewed ([`timeline.md`](timeline.md)). Marked always: Resume on a work
item, the act of the question of Retry, on a work item and on a job, and of Create project, a wait's request,
the auto pilot dialog's Yes, and the ready box's Resume. Never marked: Undo, Stop, Close, Stop and take
over, the run's Cancel and its *End that work*, Discuss, the chat's Send, Read, an option, Yes or No, Archive or
Keep, the status icon's pause and resume, the project's menu, and the buttons of Retry and Create project that
only ask.

**A pane's drawn scrollbar.** Every pane that scrolls a page's content draws [`pilot-ui`'s
bar](../../../docs/pilot-ui.md#a-panes-drawn-scrollbar) in place of the browser's: the timeline, the
overlay's body (a document's tab, a phone's view and the session log), the side panel's tabs and the
chat's transcript, the desktop's side column, the phone's home and its Finished and Archived views,
the phone's plan page, and every popover, which scrolls in its
body (`.popover-body`). It stands over the pins and the ready box and under a tab. A press on it lets
go of the chat's and the session log's end, and of the place the chat's *Load previous* or *In the
chat* keeps, as a press in the pane does. A code block, a tool call's detail, a menu and a text field
keep the browser's bar, and `src/index.css`'s thin bar stands for them.

`shared.css` has the find field (`.find`), `.chip`, the steps behind a button (`.plan-ring`, `.plan-pop`,
`.plan-step`), `.empty-state`, `.mention`, `.prose` (its lists with their bullets and numbers, a task list's
checkboxes), `.delta-fresh` and `@keyframes live-pulse`. The buttons, the text field (`.field` in a `.field-row`
with its button beside it, level with its bottom edge), `.unread`, the chat's unread dot
([`chats.md`](chats.md)), a tab's count (`.ptab-count`), `.link`, by which `Clamp`'s Show more and a
confirmation's Details are drawn, and `.switch`, the head's auto pilot switch, are the library's.

### The one question

An act that asks first in a popover asks in [`pilot-ui`'s one
question](../../../docs/pilot-ui.md#the-one-question), `AskPop` with `useAsk()` (D326): a running work
item's Stop, a stopped one's Close for good and a waiting run's Close on its done line
([`work.md`](work.md)); Stop and take over and the run document's Cancel
([`documents.md`](documents.md)); Create project, and the status icon's pause and resume
([`projects-screen.md`](projects-screen.md)); Retry on a failed or stopped job, on its item and on the
setup's tile ([`timeline.md`](timeline.md)); and the Environments popup's Kill, Restart, Reset,
Delete, Create and Stop under a warning ([`environments.md`](environments.md)), its questions alone in
words.

**A modal dialog dims all of Pilot** (D505). It stays where an act asks in one (`ConfirmDialog`, `Dialog`): Finish,
Reopen, Archive, Bring back and Take over of [a project's menu](projects-screen.md#the-projects-menu), auto pilot's, *Send
with the recommendations?* on a document ([`timeline.md`](timeline.md)), and the dashboard's Remove view, Remove ratio and
Remove quick filter. Each says to the shell that it is open, by `pilot-ui`'s
[`shareDialogs()`](../../../docs/pilot-ui.md#the-page-around-a-frame), so that the shell's own page is as dark as the
app's, and a press there is one beside the dialog: it closes it, auto pilot's with No.

A button inside a link, the status icon, takes the trigger's press in its own `onClick` and Enter and
Space, stopping them, so that the link neither opens nor hears it. The act is a press that writes
(above), and a refused one leaves the question standing, its act enabled again. The question's layer
lies over the overlay, the panel and the app's popovers. A press on the shell's bar drops it too, and [does there what it
does](../../../docs/pilot-ui.md#the-page-around-a-frame). Specs reach the question through `askOf(page, testId)`
(`frontend/tests/support/ask.ts`), which reads `head` and `lines` too.

## The keys

Esc closes the top-most open thing, one per press, in [`pilot-ui`'s
order](../../../docs/pilot-ui.md#esc). The app's own parts stand in it at `APP_LAYERS`
(`src/lib/keys.ts`), so that the order is, bottom to top: `console`; `drawer`, the dashboard's drawer;
the library's `sheet`, the session
log's popover off a phone and a view on one, the environment picker's modal and the Environments
popup, never a document's tab, which Esc does not close ([`documents.md`](documents.md)); its
`popover`; `reference`, a reference's popover, which an Esc hides while its link keeps the focus
([`permalinks.md`](permalinks.md#a-reference)); its `menu`, with the one question; and its `dialog`.
What is open in the screen out of sight is passed over until its screen shows,
but for a dialog, which stands over whichever screen shows.

**An Esc that closes nothing here is [the shell's](../../core/docs/shell.md#the-focus-the-keys-and-the-presses)**, which
closes what is open on its own page with it, as the usage ring's popover. So one that closes something of the app's closes
nothing of the shell's, a toast neither. `?`, which opens the list of keys, is the shell's too, from the app as from its own page.

Esc acts neither in a text field nor with a modifier held; in a console's own field it closes the console. Ctrl+Enter,
Cmd+Enter on a Mac, sends a text field that has one Send (`TextField`), and in a chat [Enter can do so in its
place](chats.md#the-chat-tab). A find field whose Esc clears it hears the key first
(`escapeClears(text, clear)`): while it has text, Esc clears it and goes no further; an empty field's
Esc is a text field's, so that the view it stands in stays open.

## What the browser remembers

`src/lib/browser-state.ts`, one localStorage entry, `pilot`: the current project (which the bare address
opens off a phone), the chevron of *Other projects*, the chat last open in Chat, `lastChat`, which
`#chat/` opens off a phone, and the lists' one width, `listWidth`, in pixels
([`chat-screen.md`](chat-screen.md#what-the-browser-keeps)), and, off a phone
([`documents.md`](documents.md)): each project's side panel's tab, `panels`, `{tab}` by the
project's id, `chat`, `draft` or `documents`, once the person set it, a kept tab the panel no longer
has read as `chat`; the panel's two widths, `panelWidths`, `{project, draft}`, every project's in
pixels and every draft's as a share of the window; and each project's tab line, `lines`, `{tabs,
seen}` by the project's id, its tabs in the order they opened, each by its path within the project,
and their keys in the order they showed, while it has a tab open. A phone neither reads nor writes
the panel's or the line's: its tab and its views are the history entry's
([`projects-screen.md`](projects-screen.md)). Nothing of it is on the server. The theme, the UI's size and this browser's
notifications are in [an entry of the shell's](../../core/docs/shell.md#what-the-browser-keeps-for-the-shell), and so is
[what Enter does in a chat](../../core/docs/shell.md#what-enter-does-in-a-chat), which the app reads there. A component reads it with
`useBrowserState()` and changes it with `rememberInBrowser(change)`, a panel's tab with
`rememberPanel(projectId, panel)`, a width with `rememberPanelWidth(kind, width)` and a line with
`rememberLine(projectId, line)`, each keeping what another tab of the browser keeps for the rest.
The dashboard's view tabs are `viewTabs`, `{tabs, seen}`, written by `rememberViewTabs`
([`dashboard-screen.md`](dashboard-screen.md#the-view-tabs)), and its drawer's one width is
`drawerShare`, a share of the window ([`dashboard-reader.md`](dashboard-reader.md#the-drawer)).

The unsent text of every answer's field and of the chat's composer is a second entry,
`pilot.unsent`, by field: `<item>/<block>/answer`, `/paste`, `/other`, `/no` and `/note`, a one-ask
decision's or question's note, which its Send carries, and a one-ask
item's choice before its Send, `<item>/<block>/choice`, `{answer, typing}`, the option chosen and
whether its field is open, whose words are then the choice ([`timeline.md`](timeline.md)), a draft's ask's under `<project>/project.md/<block>` the same way
([`documents.md`](documents.md)), `chat/<project>` ([`chats.md`](chats.md)), and a chat of
Chat's `chats/<chat id>`, a new chat's `chats/new` ([`chat-screen.md`](chat-screen.md)).
`useUnsentText(field, initial)` (`src/hooks/use-unsent-text.ts`) reads it when the field opens, so a
field opened again, after a reload or in another tab, starts from what was left in it, and writes it
on every keystroke over what the storage holds; every field showing under one key at once, as a
block drawn on the timeline and in its tab, shows what is typed in any of them.
`putUnsentText(field, text)` puts words in a field from outside, in every one showing and in the
browser, as typing them there would, as taking Pilot's note does ([`timeline.md`](timeline.md#pilots-note-on-an-ask)). The choices are read
once at the page's load (`useChoice`), so another tab's choice shows after a reload, and a done
item's is dropped. An emptied field's entry is deleted, and so is a
sent one's once the record holds it; a refused send keeps it. Words that leave a field on their
send, as the chat's composer's do (`leave()`), stay in its entry, before what is typed after them,
until the server takes them (`taken()`), so that a reload meanwhile finds them in the field; refused
(`refused()`), they stand in the field again, what was typed since under them.

## Toasts

The shell [draws the app's toasts](../../core/docs/shell.md#what-an-app-has-of-the-shells-page), over its own page and
the app's, also while the app is out of view, and says how long each stands. A part of the page raises one by
`useToast()` (`src/lib/toasts.ts`): `showSuccess(words, name?)`, `showError(words, name?)` and `showException(words,
error)`, whose detail can be copied from the toast where the stage lets a page show such. With a `name` a toast takes the
place of the app's last one of that name, as one copy's does. A refused write's reason, the API's `error`, shows as the
query client's error toast. A toast's text is plain.

## Links in text

Ticket ids, repos and environments link wherever the record's words show, buttons included.

**The settings.** `TICKET_ID_PATTERN` (by default `[A-Z][A-Z0-9_]*-[1-9][0-9]*`, matched whole),
`TICKET_URL_TEMPLATE` (a ticket's address, `{id}` where the id goes) and
`ENVIRONMENT_LINK_BASE_URL` (KubeCoder's address), in `backend/app/app_config.py`. An empty one is
unset, and unset leaves its text unlinked. A template without `{id}`, or a base that is not an
http(s) address, stops the app at boot; a base's trailing slash is dropped. Each deployed stage's
values are in PilotDeploy ([`deployment.md`](../../../docs/deployment.md)), and both keep the default pattern
(D017): a list of the tracker's keys would have to follow its projects by hand, so a word shaped
like an id, `SHA-256`, links too. **`GET /api/projects/ui/links`** answers them with the
record's environments: `{ticket_id_pattern, ticket_url_template, environment_link_base_url,
environments: [{id, name}]}`, the environments by name, then id.

**What links** (`src/lib/links.ts`), the first match winning, in this order:

1. A ticket id, by `\b(?:<pattern>)\b`, while the URL template is set: to the template with `{id}`
   replaced, titled "Open <id> in the tracker".
2. `pvginkel/<name>`, always: to `https://github.com/pvginkel/<name>`, titled "Open <repo> on
   GitHub".
3. While the base is set, an environment: an id of KubeCoder's form (`pvginkel-<…>-<six hex
   digits>`), or the name of one of the record's environments, anywhere when the name ends in
   `-<digits>` and otherwise only before " environment" or " environments", the longest name
   first where two match at one place (`Lab-1-2` over `Lab-1`). It links to
   `<base>/environments/<id>/ssh/open`, which opens the environment in VS Code, titled "Open
   <environment> in VS Code".

The pattern is compiled as a JavaScript `RegExp` as well, so a pattern only Python reads breaks the
text under the shell.

**`<LinkedText text={…} />`** renders the record's words under the shell's `LinksProvider`, which
reads `GET /api/projects/ui/links` once; until it answers, text shows unlinked. A link of Pilot's own in them,
found as the server finds one, is drawn first, as a `Reference`, the thing's icon and name
([`permalinks.md`](permalinks.md#a-reference)). A link is an `<a
class="mention">` that opens in a new tab, in the colour of the text around it and underlined under
the mouse. With `nested`, for text inside a link or a button, where a link cannot nest, each link
is a `span role="link"` that opens on a click or on Enter and keeps the link or button around it
from acting. With `tickets={false}` a ticket id is plain text, repos and environments linking as
ever: a project's tab and a step button's name, where a tap meant for what is around it would open
the tracker (D182, [`projects-screen.md`](projects-screen.md)).

A work item's env chip, on the timeline and its session log's head, and a conversation's link
nowhere (`EnvironmentChip`, above; D168, D320, D312): an environment's name links only where it
stands in text.

## The page server

The UI's nginx ([`nginx.conf`](../../../docs/deployment.md#the-sites-door), the template's, pinned by
`src/nginx.test.ts`) has the page at `/ui/projects` and every address under it, and a `404` for any other but these. It
caches the hashed files of `_assets` for a year and has the browser ask for the page itself and for its `version.json`
at every load. It hands every path under `/api/` to the backend, whatever its extension, the sync's
`/api/projects/sync/files/*.json` among them, and every path under `/code/` to the editors' proxy, with none of the
headers it puts on the app's own answers ([`codeproxy.md`](codeproxy.md#a-requests-way)). The manifest, the icons, the
service worker and the colours of a phone's browser bar are [the
shell's](../../core/docs/shell.md#the-installed-app-and-the-service-worker).

## Testing it

The frontend has two suites. A component's looks and states, and the logic under it, are the unit
suite's, which has no backend ([`unit-tests.md`](unit-tests.md)). The test of either stands beside
the component or the module, under its name, and is looked for there: a page here names the specs of
its subject, and of its unit tests only some. What only the whole app shows is the Playwright suite's,
which this section is on, each of its tests under a tag that names why it is there
([`change-discipline.md`](../../../docs/change-discipline.md#a-behaviour-is-proven-at-the-lowest-layer-that-can-show-it)).
`run-suite`, CI's entry point, has them as two suites too, each a Job of its own in CI
([`deployment.md`](../../../docs/deployment.md#the-build)): `frontend-unit`, the unit tests, and `frontend`,
Playwright's.

A whole run of the Playwright suite is on one production build in test mode (D278). The frontend
test verb builds it with `VITE_TEST_MODE=true pnpm build-fast`, the lint verb running the check
`pnpm build` adds, and `run-suite` with `VITE_TEST_MODE=true pnpm build`, its check included; then
each runs the suite once on it under `PLAYWRIGHT_PREVIEW_MODE=true`, the whole suite, or for
`run-suite` the selection `--frontend-args` gives it, its report `frontend.xml`. [The
shell](../../../docs/suites.md#the-shell-around-todays-page), in whose frame every page of a spec has the app, each run
builds by itself. Under that setting
each worker's frontend is `vite preview` on `dist/` (`frontend/scripts/testing-server.sh`), which
refuses a `dist/` without the Playwright bridges that `VITE_TEST_MODE` puts into the bundle; the
image's own build stays plain. The build and the run are one statement of the verb, so that a failed
build runs no test on the `dist/` an earlier build left. The statement before it builds the editors'
proxy and the fake editor, which every worker runs beside its backend and its frontend
(`startAppServices()`, [`codeproxy.md`](codeproxy.md#testing-it)), as it does a
[Core](sign-in.md#testing-it); a run that finds a program missing ends before its first test. A
phase's gate, and every gate after the full test run, has it run a selection of the suite on the
same build, at as many workers: the tests a phase named and, where the work changed a file of the
app's, the specs it changed, those that read a changed file and the core, the tests tagged `@core`,
one a spec at most and at least one in every folder of screens
([`suites.md`](../../../docs/suites.md#the-tests-a-gate-selects)). A direct `pnpm playwright test`,
as on one spec, stays on the Vite dev server and builds nothing, the two programs included: `cexec
go apps/projects/codeproxy/scripts/build.sh`, from the root, comes before the first such run and
after a change to `codeproxy/`. The build is the lighter load: at four workers a run peaks at 4.8 to
4.9 GiB on it. What the dev server alone shows, a direct run alone sees:
React's StrictMode is inert in the build, so its development warnings never reach a spec's console
check.

The Playwright suite's fixtures (`frontend/tests/support/fixtures.ts`):

- `people` makes everybody at the worker's Core, whose Users the worker's backend has all taken
  before the first test. `signIn({name?, handle?, subject?})` signs in a person with a handle, the
  same `subject` signing the same person in again, and makes their first call to the backend, by
  which it has them; `firstSignIn({name?, subject?})` one at their first sign-in, `null` for a token
  with no name; `other(handle, name?)` returns once the backend has them by Core's event;
  `serviceUser(handle, name, subject)` makes a service user; `self()` reads the signed-in person at
  Core, `joinsCalls()` their switch for joining at the backend; `withoutRole({name?, subject?})`
  swaps the page's session for one without the `editor` role once the page's fetches have landed
  ([`sign-in.md`](sign-in.md)).
- `shell` is the layout: `open(path)` opens an address, and `listening()` waits until the page that was loaded hears its
  person's input, on which it beats, for a spec that opens it another way. `drawerToggle` is the drawer's button at the
  narrow width and `scrim` its scrim, `home`, `homeList` and `homeButton` the phone's home, its list and the arrow to it,
  and `loading` the loading bar. Every spec's page reduces motion
  (`tests/support/fixtures-infrastructure.ts`), so
  that the app's own rule makes its transitions and fades instant and its smooth scrolls jumps, the
  drawer opening at once; a flash still runs its time, two seconds at most, so a spec that looks at
  one holds it first ([`timeline.md`](timeline.md#testing-it)). The slide and the fades are the unit
  suite's, which lets a transition run
  ([`unit-tests.md`](unit-tests.md#the-window-the-theme-and-the-media)): the drawer's in
  `src/components/shell/desk-frame.browser.test.tsx`, and that a phone's view is drawn at once in its
  place in `src/components/overlay/phone-view.browser.test.tsx`.
- `around` is what the shell has around the app, on its own page (`AroundPage`): the entries of the navigation with
  Chat's dot, `projectsEntry`, `chatEntry`, `chatDot` and `dashboardEntry` off a phone and `projectsTab`, `chatTab` and
  `chatTabDot` on one; the gold bar, `goldBadge(code)` and `goldPopover`, and a phone's `goldLine(code)` and
  `goldFlyout`, with `goldText(line)` and `goldOverrule(line)`; the offer, the avatar's menu, the list of keys, `toasts`,
  the tint, `connection` and `connectionBadge`; and `dimmed`, what dims that page under a dialog of the app's. The
  fixtures `usage` and `profile` are on that page too, and `topPage(page)` is the page itself.
- `usage` is the usage ring and its popover: `ring`, `filled()`, how much of it is filled as it is
  drawn, and `notchAt()`, where its notch stands, both in per cent; `limit(index)` and
  `product(index)` a line's parts; and the pre-approvals' section, its heading and its buttons.
- `controller` drives the worker's fake controller, and `conditions` reads what the gold bar and the
  usage ring read ([`work.md`](work.md), [`usage.md`](usage.md#testing-it)).
- `editors` puts environments on the worker's fake controller whose VS Code is the worker's fake
  editor: `running()` one whose editor runs and `none()` one whose does not, each
  `{id, name, path}`; `arrivals(editor)` the requests that reached its gate; and the fake page's
  parts, `environment`, `socket`, `message`, `send` and `echoes`
  ([`codeproxy.md`](codeproxy.md#the-fake-editor)).
- `hearing` says whether the page hears its server now, by the channels that its parts follow. `live(...channels)` returns
  once it misses no event of any, `settled(...channels)` once it has also read again for that, and `lost()` once it knows
  that it hears nothing. Each part reads what it shows once more as its channels are there, so a spec that counts what
  the page reads waits for `settled()` first. `hearCore(page)` (`tests/support/core-events.ts`) waits for an event that
  the shell's page has heard, where nothing in sight shows it.
- `outage.drop()` takes the stream of Pilot's page down, for every page of the worker at once, by [Core's testing
  route](../../core/docs/sign-in.md#the-test-mode), until the spec's end at the latest. `noServer(page, path)`
  (`tests/support/network.ts`) has the app's server away for that page alone. `tests/shell/connection.spec.ts` has both:
  what lies over the page, and what it reads on the return. The stream itself, its worker and the tint's own coming and
  going are [the shell's suite's](../../core/docs/shell-tests.md). A spec that holds a request for more than 8 s tints the
  page, and a press under the tint lands on it; one that holds a read of the dashboard as long leaves it untinted.
- `pageServer.release()` has the app's page server name [a newer version of the
  page](../../../docs/deployment.md#an-open-page-on-a-new-version), for `tests/shell/new-version.spec.ts`.
- `auth` works the worker's Core and that Core's Keycloak ([`sign-in.md`](sign-in.md#testing-it)).
- `routeGuard` stands over every test and fails one whose page asked the API at an address that [no
  route has, or that is not the page's](../../../docs/suites.md#what-a-tests-teardown-checks).
- **A phone in a spec** is its window: headless Chromium's device media features read the screen
  Playwright emulates, which the runner sets to the window, `page.setViewportSize` included, so a
  window under 600px high reads as a phone's, a phone on its side with no option of its own.
  `setDesktopViewport(page, size)` (`tests/support/screen.ts`) sets a window on a desktop's screen,
  1920 by 1080, for a desktop step under 600px high; it sizes the window on its own screen first, so
  a frame between may draw the phone's layout, and a page that a phone's layout would take down is
  sized before it is opened. A phone spec stands at 107%, the phone's default size: a figure read
  from a box, a pointer or the root's client size is the page's length times `PHONE_ZOOM`, and a
  position a scroll puts is asserted within 1px. A spec picks another step as a person does, by the
  slider of the shell's menu, `around.size`. `tests/shell/in-the-frame.spec.ts` pins that the app has the theme and
  the size that are picked in the shell, from before it is seen, and a component's own unit test the measure it writes
  back under the zoom, as `src/components/shared/list-divider-size.browser.test.tsx` does the lists' divider's.
- `DrawnBar` and `expectDrawnBar` (`tests/support/scroll-bar.ts`) read a pane's drawn scrollbar,
  `tests/shell/scrollbar.spec.ts` pinning that every pane has one; a popover's scroll is read in its body,
  `<testId>.body`. The unit tests of the timeline's components (`src/components/timeline/`) pin a busy button, a
  notice's Read's among them, and `pilot-ui`'s `use-press.browser.test.tsx` that one press writes at a time.
  `src/components/timeline/starts-work.browser.test.tsx` pins the mark: a marked button holds two svgs, its icon
  and `.job-glyph`.
- `browserPush` gives the spec's browser its notifications permission and a subscription from the
  worker's fake push service, and reads the pushes it took; `device` hands a push to the page's
  service worker and reads what stands on the device ([`notifications.md`](notifications.md)).
- `links`: `set({ticket_url_template?, environment_link_base_url?})` sets the link settings for the
  spec, a setting left out unset, and unsets both after it, through `PUT /api/projects/testing/links`, which
  answers only in testing mode and refuses what the boot refuses; `environment(id, name)` puts an
  environment on the record through `POST /api/projects/testing/environments` ([`projects.md`](projects.md)).
- The page objects `projectList`, `projectHead`, `phoneTabs`, `timeline`,
  `overlay`, `sessionLog`, `docTabs`, `panel` and `chat`, and `projects`, `chats` and `waits`
  ([`projects.md`](projects.md), [`timeline.md`](timeline.md), [`work.md`](work.md),
  [`documents.md`](documents.md), [`chats.md`](chats.md), [`waits.md`](waits.md)).
