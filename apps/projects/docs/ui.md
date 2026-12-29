# The UI

The React app is the mockup converted ([`change-discipline.md`](../../../docs/change-discipline.md)). This page
is its frame as built: the shell every screen sits in, the tokens and the shared pieces, the keys,
what the browser remembers, links in text and the PWA. The screens have their own pages:
[`projects-screen.md`](projects-screen.md) for the project list and the head, [`timeline.md`](timeline.md) for a
project's timeline and its items, [`work.md`](work.md) for a work item's line and its session log,
[`documents.md`](documents.md) for a document's tab, the tab line and the side panel, and [`sign-in.md`](sign-in.md)
for the handle step and the profile page.

## Where things go

`frontend/index.html`, `nginx.conf`, `src/index.css`, `src/main.tsx` and `src/routes/__root.tsx`
are the template's (`CLAUDE.md` § Template ownership). The app's own:

- **A screen** is a route under the shell, `src/routes/_shell/<name>.tsx`; `/` is
  `_shell/index.tsx`.
- **The tokens and base styles** are `src/styles/app-theme.css`, which imports each component
  folder's stylesheet; a screen's own styles sit beside its components.
- **The shared pieces** are `src/components/shared/`, their styles in its `shared.css`.
- **The toast's look** is `src/styles/toast.ts`, over the template's toast.

## The shell

`src/routes/_shell.tsx` is a layout route that draws one of two frames, by `usePhone()`
(`src/hooks/use-phone.ts`). A phone is told by its screen: a window under 744px, or a screen under
600px either way, `(max-width: 743px), (max-device-width: 599px), (max-device-height: 599px)`, so
that a phone on its side stays one and a desktop window takes the phone's layout only below 744px.
That query is every phone rule's, the stylesheets' `@media` blocks, the `phone:` variant of a
utility (`app-theme.css`) and the browser bar's `theme-color`s (below), and off a phone is its
negation, `@media not (…)` or `off-phone:`, never a width of its own; `isPhone()` reads it outside a
component, and `onPhoneChange()` hears a window cross it. The breakpoints of the template's own
primitives are not the phone's. Off a phone, `DeskFrame` (`components/shell/desk-frame.tsx`): the
offer of the browser's notifications while it shows, the top bar, then, in `.app`'s grid, the side
column (`nav.tabs`, the project list) and the centre (`main.centre`) beside it, where the child
route shows; at the narrow width, a window from 744px and below 1200px on a screen that is no
phone's (`useNarrow()`, `src/hooks/use-narrow.ts`), the side column is the drawer over the centre
instead (below), the rest as on a wide window. On a phone, `PhoneFrame` (`phone-frame.tsx`): no top
bar and no drawer, the offer while it shows, the gold bar across the page's top, and under it the
centre, which holds the home at the bare address or a screen opened from it (below). A screen whose
phone use differs draws a phone component of its own under the same address, as a project's does
([`projects-screen.md`](projects-screen.md)). The shell reads the signed-in person through
`useSelf()`, at Core (`GET /api/core/ui/people/self`), and runs `useAppPage`, the page's beat, and
`useNotificationClosing`, its closing of the device's notifications
([`notifications.md`](notifications.md)); the phone's frame draws nothing until the person is read.
Until they have a handle, the handle step stands in place of the side column and the centre, under
the top bar, or on a phone under the home's head; a screen under the shell reads the person with
`usePerson()`, whose handle, name and avatar slot are never null.

Off a phone the app has three screens, each a tab of the top bar: Projects, the frame and its
routes; Chat, which the address's hash names, every address under `#chat/`
([`chat-screen.md`](chat-screen.md)); and the dashboard ([`dashboard-screen.md`](dashboard-screen.md)),
`#dash` and every address under `#dash/` (`src/lib/screens.ts`, `useScreens`). Under the offer and
the top bar they share one cell of `.screen-stack`'s grid: the one out of sight is `.away`, laid out
of the flow in the same box, its visibility off and `inert`, so that it keeps its place, its scroll
and its answers. Chat and the dashboard are no routes: `_shell.tsx` loads each one's module (`lazy`)
and draws it beside the frame the first time an address names it with the app open, Chat for a
person alone, and never takes it down; a window crossing a phone's width leaves both drawn as they
were, Chat taking the new width's layout. Each screen says under it
whether it is in view (`ScreenInView`, `useScreenInView()`), and what stands outside both, the top
bar and what the shell opens over everything, is in view always. Behind the dashboard the Projects
screen shows nothing to what reads "this page shows a project": the page's beat names no project
([`notifications.md`](notifications.md)), the keys pass over
what is open in it (below), and the chat behind marks no reply seen and takes no key that would move it off its end; its
events and reads go on; and so behind Chat. On a phone there is no dashboard: an address naming it has its hash taken off in
place, on Back into such an entry too, and the module is never loaded. Chat shows on a phone too,
a view over the home in the centre's place, the phone frame's gold bar and loading bar standing over
both in the screens' box, the centre `.away` and inert under it.

- **The top bar** (`components/shell/top-bar.tsx`), off a phone: at the narrow width the drawer's
  toggle first (below), while the Projects screen shows; the logo and the name; the screens' tabs,
  Projects, Chat and Dashboard (`screen-nav.tsx`), each an icon alone, white, 22px in a tab 40px wide
  (D347): the project glyph (`ProjectGlyph`, `project-glyph.tsx`, the Projects screen's mark, not
  `ProjectIcon`; with `plus`, New project's, a plus in its frame's lower right corner), message-square-text and chart-column, the name each tab's tooltip and accessible
  name, the open one's too. A white line under its icon marks the one showing, and the faint line a
  hovered one; Chat's dot stands on its icon's corner, white ringed in the bar's blue
  ([`chat-screen.md`](chat-screen.md#the-tab-and-its-dot)). Projects goes to the path at hand without
  its hash, Chat to it with `#chat/`, and Dashboard to it with the hash the dashboard was left on in
  this page, `#dash` before, each press on one not showing a new entry carrying none of the app's
  state; a press with a key held or the middle button is the browser's own. Then the gold bar's
  badges; where the bar is too short for the tabs and every badge, measured with the words, each
  badge shows its icon alone, its words in its tooltip and popover and to a screen reader
  (`useBadgesFirst`, `.gold-badges.icons`): the tabs, the brand and the usage ring never shrink. At
  the bar's right the usage ring (below) and the person's avatar, which opens the profile
  menu (`profile-menu.tsx`). No tab, no badge and no ring at the handle step. The menu holds the
  person's name, Theme (System, Light, Dark), Size,
  the UI's size ([below](#the-uis-size)), Profile once the handle is chosen, and Sign out, which for a person deletes this browser's push
  subscription first ([`notifications.md`](notifications.md)); at its foot the short hash of the
  commit the page is built from, in extra-small muted type (`shell.profile.version`). The app's
  Vite plugin `buildCommit()` (`frontend/vite-build-commit.ts`) embeds it as
  `import.meta.env.VITE_BUILD_COMMIT` as the dev server or the build starts: from `frontend/git-rev`,
  which the `Jenkinsfile` writes at checkout, as CI's trees hold no `.git`, else the work tree's
  `git rev-parse HEAD`; a build that can name neither fails ([`deployment.md`](../../../docs/deployment.md)). It keeps the template's `app-shell.topbar.user*` test
  ids, on a phone too, where it opens from the home's head, so the template's sign-in specs pass
  against it.
- **The gold bar** (`components/shell/gold-bar.tsx`) shows each condition that holds all work, and
  nothing while none does; a condition's badge or line stands while it holds and goes when it ends,
  and nothing dismisses it. Off a phone it is `GoldBadges`, a `role="status"` region in the top bar
  after Pilot's name: a badge per condition, left-aligned, on the buttons' corner radius
  (`--radius`), its words and the time it began, "Controller unreachable since 13:16", its full line
  its `title`. The week's usage halt's badge, which carries its overrule, is a button with a chevron
  and no `title`: it opens a popover (`Popover`, `.gold-pop`) that holds its line and the overrule's
  button, so that a stray click on the top bar spends no quota, and the overrule's click closes it.
  On a phone it is `GoldBar` instead, a `role="status"` region across the page's top, one line per
  condition in the bar's gold (`GoldStrip`, `.gold-strip`, D193): the condition's icon, its badge's words
  without the time, "Halted at the week’s limit", cut with an ellipsis where they do not fit, and a
  chevron at the line's end. Each line is a button whose tap opens a flyout (`Popover`, `.gold-pop`)
  under the bar's last line, every line still in sight, 8px in from the page's left and 380px wide
  at most: the condition's whole line, the time it began and what the halt does to running work in
  it, and for the week's halt the overrule's button, which closes the flyout as it is pressed. The
  overrule is in the flyout alone. One flyout stands at a time: a tap on another line, as any tap
  outside it, closes it and does nothing else, the next tap opening that line's own; Esc and the
  line's own tap close it too, and it goes with its condition. The offer of the browser's
  notifications (`notifications-offer.tsx`, [`notifications.md`](notifications.md)) is a gold line
  of its own, the gold bar's look, across the full width of the page's top on every browser: over
  the top bar off a phone, and over `GoldBar` on one. A time is the clock alone for today,
  and dated, "29 Oct, 13:16", for an earlier day, `useToday()` (`src/hooks/use-today.ts`) reading
  the day again each minute so that a page left open past midnight dates it within the minute.
  The conditions and their words (`conditionLine()`, `src/lib/utils/status-labels.ts`), in the
  server's order:
  - the controller unreachable ([`controller.md`](controller.md)), a server-off icon: "The
    controller has been unreachable since <time>. Nothing starts until it answers."
  - the store's update ([`store-update.md`](store-update.md)), a refresh icon, its badge "Pilot is
    updating": "Pilot is updating its store since <time>. No chat answers and no job of Pilot's
    starts until it is done; work items go on."
  - the week's usage halt ([`usage.md`](usage.md)), an octagon-pause icon, its badge "Halted at the
    week's limit": "Work items have been halted at the week's usage limit since <time>. 92% of the
    week's quota is used. …", its end what the halt does to running work, by the window's halt
    setting ([`usage.md`](usage.md); `haltDoes()`): under no new work "No work item starts until a
    reading puts it under the limit; chats and Pilot's own jobs go on.", under the cooperative stop
    "The running work items are asked to stop at their next step, and none starts until a reading
    puts it under the limit; …", and under the hard stop "Pilot has stopped every running work item,
    and none starts until …"; the share followed by ", as of <time>" while the reading is `stale`,
    the age a fresh reading does not have (`usage.md`). Its overrule's button says "Go on to 97%" for the
    allowance and "Run it out" at the second limit, its `title` what it does, "Work items go on
    until 97% of the week's quota is used." or "Work items go on until the week's quota runs
    out.", which the toast says once the overrule is made, from the answer's `kind` and `target`
    (`overruleWords()`). The toast follows the request, not the button, which the halt's lifting can
    take off the screen first; a refusal is the query client's toast.
  - the five-hour usage halt, an hourglass icon, its badge "Halted at the five-hour limit": the
    week's words for the five-hour window, "… of the five-hour window's quota is used …", with no
    overrule.

  **`GET /api/projects/ui/conditions`** answers `{conditions: [{code, since, share, taken_at, stale, setting,
  offer, target}]}`: `code` `outage`, `store_update`, `week_halt` or `five_hour_halt`, the outage first,
  then the store's update, then the week's halt, then the five-hour halt; `since` when it began, as
  this server met the controller, as the update was made, or as it received the readings; a halt's
  `share` of its window's quota, its reading's `taken_at`, whether it is `stale` and its `setting`,
  its window's halt setting, `no_new_work`, `cooperative_stop` or `hard_stop`, each null for the
  outage and the store's update; and the week's halt's `offer`, `allowance` or `run_out`, with the allowance's `target`, a
  fraction, null at the wall and for the other conditions, where the line shows no overrule. At
  each turn of a condition, and as a halt's figures move, the SSE event `conditions_changed`
  carries the same body to every person's connections.
  `useConditions()` (`src/hooks/use-conditions.ts`), read once in `_shell.tsx` for both the badges
  and the lines, reads it, writes each event over the read, and reads it again at every rise of the
  stream's `isConnected` (`useToldRead()`, `src/hooks/use-told-read.ts`). The overrule posts
  `POST /api/projects/ui/quota-overrules` `{kind: offer}` ([`usage.md`](usage.md)).
- **The usage ring** (`components/shell/usage-ring.tsx`, `shell.usage`) is the week's share of the
  subscription's quota ([`usage.md`](usage.md#the-weeks-usage)), right before the avatar: off a
  phone in the top bar, on every screen, and on a phone in the home's head alone. It is drawn for a
  person alone, so not over the handle step. It is a readout and never an alert: the halt is the
  gold bar's. It is white on the bar's blue in both themes, a soft amber from 75% and a soft red
  from 90%, by the share as it is and not as it rounds, its filled part outlined in its own colour,
  darker, with a notch in the bar's blue where the work next stops, none once running the quota out
  is given. It has no figure and no tooltip; its accessible name says the share, "The week's usage:
  62% of the quota", or "The week's usage: no figure to show" while there is none and the ring is
  empty.

  A press opens its popover (`Popover`, `.usage-pop`), on the plain popover surface, 360px wide, and
  on a phone across the page under the head, 8px in from each side and 420px at most. An open one
  follows the usage as it moves. It holds:
  - "The plan's limits", with ", as of 14:20" after it while the reading is stale: a line per limit,
    its name, its reset and its share over its bar, the bar in the ring's amber and red. The names
    are "Week, all models", "Week, <model>", "Five hours" and, for one the app has no words for, the
    usage endpoint's own, or "Another limit" where it gives none (`usageLimitName()`,
    `src/lib/utils/status-labels.ts`). A reset is to the nearest minute, "resets Thu 10:00" for a
    week from today on, and dated beyond that and once it has passed (`resetFormat()`). Before any
    figures it says "No figures to show yet".
  - "The week by product", where the endpoint lists some: a row each, its bar between the name and
    the share, always the primary.
  - "When the week reaches 90%" (`usage-ahead.tsx`), the share of the week's next halt, where
    something may be pre-approved for it ([`usage.md`](usage.md#ahead-of-its-halt)): two buttons,
    the allowance's and running the quota out, in the gold bar's words for them, "Go on to 95%" and
    "Run it out". The one given is drawn as given, `.btn-soft` with a check, and a press on it takes
    it back; a press on the other gives that one in its place. At the second limit "Run it out"
    stands alone, in its own half and place. The check, and the spinner of a press that waits, hang
    off the label, so that a press moves nothing. The press waits until the week's usage is read
    again, after a refusal too, so that the section then shows what is so (`useUsageAhead()`,
    `src/hooks/use-usage-ahead.ts`); one that lands shows no toast, and a refusal is the query
    client's.

  `useUsage()` (`src/hooks/use-usage.ts`) reads `GET /api/projects/ui/usage`. `useUsageTold()`, called in
  `_shell.tsx`, writes each `usage_changed` over the read, whichever screen shows, and reads it
  again at every rise of the stream's `isConnected`, so that a phone's ring stands at the new figure
  from the moment the home is back.
- **The drawer**, at the narrow width alone: the side column over the centre, under the top bar,
  at the lists' width, `--tabs` ([`chat-screen.md`](chat-screen.md#the-list)), on the project list's
  tint (`--side`) with no rule at its right edge and no divider. Its button, "Projects" (`DrawerToggle`, `components/shell/drawer.tsx`, test id
  `shell.drawer-toggle`), the top bar's first part, in the bar's white, opens and closes it, and
  carries the amber dot (below). Its
  scrim closes it, and so does any change of address, so that coming back finds it closed. Behind it, the
  scrim darkens the page, `--scrim`, 30% black in the light theme and 80% in the dark, its opacity
  the share of its way the drawer has come: the slide and the darkening follow one number,
  `@property --drawer`, over 160ms. Under reduced motion (`prefers-reduced-motion: reduce`) the
  drawer comes and goes at once. Closed, the drawer and the scrim are hidden once out of sight, so
  that they take no focus and no press.
- **The home**, on a phone, in the drawer's place (`PhoneHome`, `components/projects/phone-home.tsx`),
  at the bare address: under the gold bar its head (`HomeHead`, `components/shell/home-head.tsx`),
  the top bar's block of colour at a project head's height, Pilot's icon on its white tile and its
  name, white on the primary, the usage ring (above), and the avatar with the profile menu; under it
  the project list as
  the side column has it, on the page's colour ([`projects-screen.md`](projects-screen.md)), and at its foot the
  home's tab line, Projects and Chat ([`chat-screen.md`](chat-screen.md#on-a-phone)). Every other screen a
  phone shows lies over the home's entry in the browser's history (`hooks/use-phone-home.ts`), and
  the arrow to the home, "All projects" (`HomeButton`, test id `shell.home-button`), is the first
  part of a screen's head; on a screen with no head, the profile page, it stands alone at the
  top-left (`.home-bar`), where a head's stands, as a view's arrow back does
  ([`documents.md`](documents.md)).
- **The amber dot** on the way back to the list: on the arrow to the home and on the drawer's
  button, at its icon's corner (`.list-dot`, `shell.home-button.dot` and `shell.drawer-toggle.dot`),
  while any unarchived project's badge is tinted ([`projects-screen.md`](projects-screen.md#the-project-list)), in
  the badge's urgent colour, ringed in the top bar's blue there. It reads the list's own query,
  `GET /api/projects/ui/projects` (`useListTinted()`, `src/hooks/use-projects.ts`), from any screen; a badge
  that is a ring is not tinted, and brings none. It is drawn, not announced: the buttons keep their
  names. A view's arrow back, as the list's Finished and Archived views on a phone have, is no
  arrow to the home and carries none.
- **A dropped connection** (`ConnectionTint`, `components/shell/connection-tint.tsx`, drawn in
  `_shell.tsx` after both frames). While the browser's connection to Pilot's server is down or slow,
  the whole page, the top bar and the gold bar included, lies under the scrim, fading in as the
  drawer's darkening does, over a dialog and under a toast, and takes every press, an open dialog's
  or menu's outside-press close among them, which neither acts nor closes under it. A badge in its
  middle, the gold badge's shape in the page's colours, shows Lucide's loader turning in the primary
  before "Connecting…", or "Retrying…" once an attempt to open the stream has failed. Down is the
  live stream gone for more than 3 s since it stood, or not up 3 s after the launch, or the browser
  offline; slow is a request of the page's API clients under way for more than 8 s, its wait for the
  sign-in included ([`sign-in.md`](sign-in.md#the-page-and-its-sign-in); `src/lib/late-request.ts`),
  but the analysis dashboard's, under `/api/projects/ui/dashboard/`, whose reads run up to its
  engine's timeout by design ([`dashboard.md`](dashboard.md#the-bounds)). The tint lifts at once
  when the connection is back, and the stream's return reads everything again
  ([`timeline.md`](timeline.md)). The stream is opened again for as long as it takes, and a stream
  that died silently is found by its heartbeat ([`sign-in.md`](sign-in.md)). The gold bar is the
  server saying the controller is unreachable to a browser still connected, and under the tint it
  may be stale.
- **The browser's bar** takes the bottom tabs' tint (`--side`) on a phone (D194), one colour with a
  project's head and its tabs, from the page as it is served: the page head names three
  `theme-color`s by `media`, a phone's in the dark scheme, a phone's (the phone's query, above) and,
  with no `media`, the top bar's blue, `#568ed2`, and the browser takes the first that holds, so
  that off a phone the bar is the top bar's blue. The two phone colours are `--side` as each scheme
  computes it, `#111824` and `#f9fafb`. A theme chosen over the OS's gives both phone metas that
  theme's tint, set as the app starts and at the choice (`applyTheme()`, `src/lib/theme.ts`), which
  sets their `content` and never their `media`. On a phone a screen with no project's head, as the
  profile, stands on the page's colour under the tinted bar.
- **The phone's screen.** The app is as tall as the screen the browser shows: `h-window` on
  the app's frame (`WindowFrame`, `components/shell/window-frame.tsx`) and on the auth gate's screens,
  `100dvh` over the page's zoom ([below](#the-uis-size)), never `h-screen`, `100vh`, which a phone's
  Chrome measures with its URL bar hidden. The app scrolls inside itself, so the bar never hides,
  and `100vh` cut off its foot by the bar's height. The keyboard shrinks the app with it: the
  viewport's `interactive-widget=resizes-content` (`index.html`) has a phone's Chrome, from version
  108, resize the page to the room above the keyboard where it would pan it, so that the project's
  head and the chat's composer stay in view and the messages area between them gets shorter. Whether
  Firefox on Android honours it is not known. While the keyboard is up the tab line at the page's
  foot gives way, the page taking its room (`TabLine`, below): up is the window standing more than
  150px under the tallest it has stood at its width, with a text field focused as it dropped or
  since (`useKeyboardUp()`, `src/hooks/use-keyboard.ts`), and it stays up until the window grows
  back, so that a tap that takes the focus off the field lands on the page as it stood. Each width
  keeps its own tallest, so a phone turned is no keyboard.
- **Empty states** are `EmptyState`: "No projects yet" when there is no project.

## Tokens and the theme

`app-theme.css` holds the mockup's tokens, light and dark, as `:root[data-theme="light"]` and
`:root[data-theme="dark"]`. They are unlayered, so they win over the template's layered
`index.css`, its `prefers-color-scheme: dark` block included, and each sets every token
`index.css` sets, so a choice other than the system's leaves none of the template's showing.
Tailwind's `dark:` variant follows `data-theme` (`@custom-variant dark`).

The theme (`src/lib/theme.ts`) is System, Light or Dark, remembered in the browser. `startTheme()`
sets `data-theme` when the shell's module loads, before the first render, and while the choice is
System it follows the OS live. Before it runs, `index.css`'s own tokens show, with the same
background and text.

**The type scale** is the mockup's six sizes, in Tailwind's names, so that every `text-*` class,
the template's included, takes them: `--text-xs` to `--text-2xl` in `app-theme.css`'s `@theme`,
and a font size in the app's CSS is `var(--text-<step>)`. They are one scale on every screen, 12,
13.5, 15, 16, 17.5 and 20px, which a phone takes a step up through the page's zoom, 107% until the
person picks a size ([below](#the-uis-size)), its body reading 16px. The body
is base, its line 1.6. Which text takes which step is the mockup's, the chat's included, a step
above the chat mockup's own sizes on a phone (D177):

- **base**: the body, a done line, a document's prose, an answer, an option, a field, a button, a
  menu item, the chat, a dialog's text.
- **sm**: a work item's line, an item's and a block's head, a head's or status line, a section's
  label, a small button, a done line's answer and its time, a step's line, the working cue, a quote.
- **xs**: a timestamp elsewhere, a card id, a divider, a chip, Recommended, *In the chat*, a quiet
  line's icon, time and button.
- **lg**: an item's title, a project's name in the list and its head's title, an opened document's
  title, an empty state's and a dialog's title, a prose h3.
- **xl**: the profile's title, a prose h2.
- **2xl**: Pilot's name in the top bar and the phone home's head, a prose h1, and so a draft's title in
  its Draft tab.

Text sized to its shape keeps a size of its own: an avatar's letters, a count (11.5px in a tab, a
group or Finished's row, and in a tile's badge three quarters of the name's size); so does mono, `code` at 0.86em, `.mono` at
0.92em, `pre` at 13px and `kbd` at 11px. Tailwind's line heights, ratios, follow the step; a chat
class that replaced a `text-[Npx]`, which set no line, keeps the body's with it, as `text-sm/[1.6]`.

**The avatars.** The palette is `--avatar-1` to `--avatar-6`, each with its `-text`: the primary
tint, pink, green, amber, violet and teal. A person's avatar slot counts from 1 and slot *n* takes
colour (*n* − 1) modulo 6, plus 1; `src/components/shared/avatar.browser.test.tsx` measures every
pair at 4.5:1 or better in both themes. Pilot's avatar is outside the palette: its circle
`--avatar-pilot`, a grey, and its mark's lines the primary blue, `--avatar-pilot-text` (D118),
wherever it shows, the timeline, the session log, settled lines and the chat. In the light theme the
blue is the primary's strong shade, `--primary-strong`, at about 4.3:1 on the grey, where the
primary stands at 2.5:1, under the 3:1 WCAG asks of a graphic; the dark theme's primary stands at
3.1:1 (D179). The test pins the mark's colour in each theme and its contrast at 3:1 or better.
`Avatar` (`components/shared/avatar.tsx`) shows a person's initials with their full name as its
tooltip, or a user icon for a name without initials. It is 38px, `sm` 29px and `xs`, an answer's,
24px, its initials 14.5, 12 and 10.2px, and Pilot's mark 13/20 of the circle.

**The gold bar's** are `--gold`, `--gold-foreground` and `--gold-edge`, its surface, its text and
the rule under each line, light and dark; a badge redeclares the light theme's three on
`.gold-badge`, so that it is the one gold in both themes on the top bar's blue. The
strip over an opened document Pilot is working on takes the theme's three as the phone's gold line does,
its button the gold bar's ([`documents.md`](documents.md)).
`src/components/shell/gold-bar-look.browser.test.tsx` measures the bar's text at 4.5:1 or better and
its hue gold in each theme, and `src/components/overlay/pilot-strip.browser.test.tsx` the strip's.

**The dividers and the fields' edges** are `--border` and `--input`: in the dark theme 26 % and
36 % lightness, so that an unfocused field stands apart from a divider, and in the light theme
both 91 % (`src/styles/app-theme.browser.test.tsx`). A focused field's ring is the primary.

## The UI's size

The UI's size (`src/lib/zoom.ts`) is a zoom on the page: CSS `zoom` on `<html>`, and `--zoom`
beside it with the same value, so that every length follows it, text, icons, borders and heights
alike. It has five steps a thirtieth apart, 29/30 to 33/30 (`SIZES`), half a pixel each on the 15px
body: 97, 100, 103, 107 and 110%. Until the person picks one a browser stands at the second, 100%,
off a phone, and at the fourth, 107%, on one, and a window that crosses the phone's query takes the
other default; a step picked holds on both. The pick is the browser's, `size` in its state, the
step from 0 ([below](#what-the-browser-remembers)). `startSize()` sets it as the shell's module
loads, beside `startTheme()`, before the first render; `useSize()` gives the step the page stands at
and the pick of one, which zooms the page at once and fires no `resize`.

**Its slider** is Size in the profile menu, under Theme (`SizeSlider`, `profile-menu.tsx`,
`shell.profile.size`): a range between a small A and a large one, its thumb at the page's step, its
track filled in the primary up to the thumb's middle, named "Size" with the step's percentage as
its value's text. A tap on it and the arrow keys zoom the page at once; a drag moves the thumb alone
and zooms the page once let go, on the range's `change`, so that the page does not scale under the
pointer.

**Two units.** Under the zoom a viewport unit is zoomed as any length is, so a length of one divides
by `var(--zoom)`, `calc(100vw / var(--zoom) - 16px)`, and the app's frame is `h-window`
(`app-theme.css`, `calc(100dvh / var(--zoom))`). And the page measures in two units:
`getBoundingClientRect`, a pointer's `clientX` and `clientY`, `innerWidth` and `innerHeight`, and
the root's `clientWidth` and `clientHeight` are the window's pixels, zoomed; a CSS length,
`scrollTop`, `scrollHeight`, any other element's `client*` and `offset*`, and a ResizeObserver's
sizes are the page's own. A measure of the window's written back as a length or a scroll position
goes through `cssPx()`, to a thousandth of a pixel, or is compared at `pageZoom()`; among them the
drag lines, the side panel's room and the dashboard's drawer's, the one question's, the row menu's
and the popovers' places, the ETA figures' edges, the dashboard's panels, drop lines, pointer, brush
and selected row, the head's and the top bar's fits, the scrolls aimed at a box, and the wheel a
drawn bar forwards. The lists' widest, half the window, is read in the page's pixels at the step the
page stands at (`useListMost()`, `src/hooks/use-list-width.ts`).

## Motion

Under the reduced-motion setting (`prefers-reduced-motion: reduce`), which Remote Desktop reports,
what moves goes instant (D175), and what says that something runs keeps moving (D176). One
unlayered block of `app-theme.css` takes every transition to its end at once, the drawer's slide
and darkening among them, and stands the chat's fades, a streamed text's deltas
(`.delta-fresh`) among them, and the toast's slide-in on their last frame from the start: their
duration is 0 s and their forwards fill kept, so that no reply stays hidden, as `animation: none`
would leave it. An arrival's flash holds its ring for its 1.6 s with no fade, and a jump's for its 2 s, each
end still clearing it (`timeline.css` redefines `@keyframes fresh` and `@keyframes jump` under the
setting). A smooth scroll a
script asks for jumps (`smoothly()`, `src/lib/motion.ts`): the timeline's, the overlay's and the
clarification box's. The pulses, on a work item, Pilot's jobs and the project list's glyphs, the
dancing dots, which run by script (`el.animate(…)`) and no style rule reaches, a running step's
spinner, a busy button's and the dropped connection's, Tailwind's `animate-spin`, and the loading
bar's stretch keep moving: no rule names them. The dropped connection's tint comes at once, and a
drawn scrollbar's thumb widens with no transition.

**The loading bar** (`components/shell/loading-bar.tsx`, `shell.loading`) shows while the router
keeps a screen showing for what its successor reads ([`projects-screen.md`](projects-screen.md)), once the wait
has lasted 200 ms: a thin line at the top of what lies under the top bar, on a phone at the page's
top, a stretch of the primary running along its track.

## The shared pieces

In `src/components/shared/`:

- `Avatar({who, size?})`: a person `{name, initials, slot}`, or `'pilot'`; `size` is `sm` or `xs`.
- `PILOT_MARK` (`pilot-mark.ts`): the paths of Pilot's mark, which Pilot's avatar draws;
  `PilotIcon` (`pilot-icon.tsx`) draws it as an icon, a job's mark and the picker's Pilot row
  ([`environments.md`](environments.md)), and `AutopilotIcon` (`autopilot-icon.tsx`) as auto pilot's,
  a filled bolt cut out at its foot: the timeline's auto pilot mark ([`timeline.md`](timeline.md))
  and its row in a phone's project menu ([`projects-screen.md`](projects-screen.md#the-projects-menu)).
- `Menu` and `MenuItem`, and `Popover`: each closes on a press outside it and on Esc
  (`src/hooks/use-dismiss.ts`). The press that closes it does nothing else (D202): the click that ends it
  is taken before anything hears it, a button, a link or a tab under it alike, so that a press on
  another popover's or menu's button closes the open one and opens nothing, the next press opening
  it. The press still moves the keyboard focus, as a press on a field does. A press that ends in no
  click, the right button's or a touch that turns into a scroll, closes it too and leaves the next
  press of the pointer its own. Every user of the hook has the rule, a phone line's menu
  ([`timeline.md`](timeline.md)) and the phone's gold flyouts included; the popover frame
  (`PopSheet`, below), which has its own handler, closes and lets the press go on
  ([`work.md`](work.md)). The menu itself is `MenuPop` (`menu.tsx`), which `Menu` drops from its
  button: it takes the focus on its first item as it opens, ↓ and ↑ moving it over its items, and as
  it closes gives it back, where the focus is lost then, to what had it as it opened, so that Esc,
  or an item that opens a dialog, hands it back to the menu's button. The Environments popup's row
  menu is a `MenuPop` of its own, which a press outside closes and lets go on
  ([`environments.md`](environments.md)). Choosing a `MenuItem` closes the menu; a `MenuSwitch`, a
  row that turns something, of role `menuitemcheckbox` with its switch at the row's end, leaves it
  open unless its press calls `close`. A `Popover`,
  which stands in Esc's order at the plan's rank unless its `layer` names another, as the usage
  ring's does ([below](#the-keys)), closes
  on its button too, and its content may be a function of `close`, for an action in it that closes
  it. It drops from its button and runs to 12px short of the edge of what it is seen in, the nearest
  pane that scrolls it, else the window, scrolling past that; where, as it opens, it does not fit
  below and has more room above, it opens above its button. Where it would run past the window's
  right edge, as one dropped from a button at a line's end on a phone does, it moves left to 12px
  short of it, never past the window's left edge, and one that would start left of the window, as
  the plan's does under a narrow head, stands 12px inside it. `onOpened` is called with it once it has its
  height.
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
- `Dialog`, a modal dialog on Radix's (`@radix-ui/react-dialog`, not the template's wrapper) that a
  click beside it or Esc closes, Esc through `useEscape` (below) and never Radix's own. While it is
  open, Tab and Shift+Tab stay inside it and the page behind it is hidden from a screen reader. It
  takes the focus as it opens, to its `initialFocus` or else the first thing in it that takes the
  focus, and gives it back as it closes, to its `returnFocus` or else to what had it, if that is
  still there. `ConfirmDialog({title, lines, note?, act, pending, onConfirm, onCancel, returnFocus?,
  testId})` asks before an act: Cancel takes the focus first, so that Enter pressed again cancels,
  and while `pending`, nothing closes it. The project's menu has the focus given back to its button,
  since the item chosen is gone.
- `PopSheet({className, headClassName?, back?, titles, acts?, onClose?, opener?, testId})`
  (`pop-sheet.tsx`): the popover frame, the session log's, which whatever else stands over a screen
  as it does takes with its chrome unchanged, the environment picker and the Environments popup
  ([`environments.md`](environments.md)). It is a sheet on the side's tint, a 1 px edge, its radius
  and the large shadow, its head (`.pop-sheet > .pop-head`, padded 8 by 16 px, a rule under it)
  `back`, the arrow back, then `titles`, the title in the base size and semibold with a `.sub` line
  where its user wants one, then `acts`, then the cross; what it holds goes under the head, padded
  by its user. `className` holds its place and size, the frame setting no position. With `onClose`
  it is a dialog: its cross, "Close (Esc)", Esc at the `overlay` rank and a press outside it close
  it, the press doing what it does; a press on a toast is not outside it; it takes the focus as it
  opens, and again as what it shows changes where the focus is not in it, and gives it back as it
  closes, where the focus is lost then, to what had it. `opener(target)` names what opened it,
  whose press closes it, caught before that button's own handler hears it, a click with a modifier
  held passing through. Without `onClose` it stands on its page: no cross, no Esc, no press
  outside, no focus taken and no dialog role. Test ids `<testId>`, `<testId>.head` and
  `<testId>.close`.
- `EmptyState({icon, title, testId})`.
- `Time({at, format?})`: a time in the browser's time zone, with the full stamp as its tooltip: by
  `format`, the day and the month ("19 Oct", the default), `clock`, the hour and the minute
  ("14:05"), `dated`, the day, the month and the clock ("29 Oct, 14:05"), `weekday` ("Thu"),
  `weekclock`, the weekday and the clock ("Thu 10:00"), `weekdated`, the weekday, the day, the month
  and the clock ("Mon 23 Nov 02:07"), or `stamp`, the
  date and the time ("22 Oct 2026, 14:05"). The formats are `formatTime(at, format)`'s
  (`src/lib/utils/time-format.ts`), for a string such as a `title`, and `clockFormat(at, today)`
  picks `clock` for a time on the viewer's `today` and `dated` for another day's;
  `dividerFormat` picks `clock` or `weekdated` so, `rowFormat`, a chat row's, `clock` today,
  `weekday` within six days and `day` beyond, and `resetFormat`, a usage limit's reset's,
  `weekclock` from today to six days on, and `dated` beyond and for one that has passed. The record
  and
  the API hold times in UTC.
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
  `#dash/<state>` as a reply writes one: off a phone a link on the page it is read on, which opens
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
- `TabLine({label, tabs, shown, onTab, testId})` (`tab-line.tsx`): a tab line at the foot of a
  phone's page, each tab its icon over its name, the one showing in the primary's tint, its icon on
  a pill, a tab's dot and its count on the icon's corner; a use gives its tabs, each a key, a name,
  an icon, a dot and a count, the one showing and what a press does: a project's tabs
  ([`projects-screen.md`](projects-screen.md)) and the home's ([`chat-screen.md`](chat-screen.md#on-a-phone)).
  While a phone's keyboard is up the line is not drawn, the page taking its room
  ([above](#the-shell)).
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
- `BusyIcon({busy, starts?, children?})` (`busy-icon.tsx`), `StartsWork` (`job-glyph.tsx`),
  `ReadyBox({stuck?, className?, testId, children})` (`ready-box.tsx`, Create project's box, the
  ready box, [`timeline.md`](timeline.md), and a chat's gone environment's bar) and
  `ScrollBar({view, testId})` (`scroll-bar.tsx`): below.

**Buttons that write or start work.** A press that writes goes through `usePress()`'s `run`
(`src/hooks/use-press.ts`), the app's one press that writes: from the press until its write's
promise settles, the read of an `UNTIL_READ` write included, another press that writes does
nothing, wherever it is on the page, and `run` answers null. The button pressed is disabled from the
press, its hook's pending reading `press.held`, which renders on the click. Once its write has
waited a third of a second, its icon inside `BusyIcon` gives way to the spinner, Lucide's loader
turning, until the button's own wait ends, so that a quick write never shows one; a button with no
icon has the spinner alone at its start (`<BusyIcon busy={…} />`), a pre-approval's in its check's
place, a document's option row at its end, the row chosen and the others faded. Every button that
writes takes it, a question's act in its question, the button that asks keeping its own icon
([below](#the-one-question)), but the gold
bar's overrule, whose popover closes on the press, the auto pilot switch and the menu's Join and
Leave, which take the one press and no spinner;
the chat's Send and the profile's switches take neither. With the network down the query client
pauses a write, and its press holds until the connection is back. A button that starts Pilot's work
says so under the mouse: its icon gives way to Pilot's mark without the avatar's circle, Lucide's
play hollow at its foot, cut out of the mark, in the icon's colour, and comes back off it, the
spinner taking the mark's place once pressed. The icon goes inside `<BusyIcon busy={…} starts>`, or
`<StartsWork>` on a button with no `BusyIcon`, as the button's direct child; the swap is CSS alone
(`.starts-work`, `shared.css`), under `@media (hover: hover)`, so a phone shows the icon, and a
disabled button shows its icon. Marked by the server's reading, `close_starts_work`: a one-ask
item's Send, an action's Done, a document's *Send answers* and its dialog's Confirm, and a review's
Reviewed ([`timeline.md`](timeline.md)). Marked always: Resume on a work item, the act of the
question of Retry, on a work item and on a job, and of Create project, a wait's request, the auto
pilot dialog's Yes, the gold bar's overrule, with Lucide's play, and the ready box's Resume. Never
marked: the usage ring's pre-approvals, which let nothing go when pressed, Undo, Stop, Close, Stop
and take over, the run's Cancel and its *End that work*, Discuss,
the chat's Send, Read, an option, Yes or No, Archive or Keep, the status icon's pause and resume,
the project's menu, and the buttons of Retry and Create project that only ask.

**A pane's drawn scrollbar.** Every pane that scrolls a page's content hides the browser's bar
(`.scroll-view`, `scrollbar-width: none`) and draws its own (`ScrollBar`), built here with no scroll
library (D215), its sibling in a
positioned box that holds both, in a column a `.scroll-frame`, over its right edge, taking none of
its width, so nothing reflows as it shows: the timeline, the overlay's body (a document's tab, a
phone's view and the session log), the side panel's tabs and the chat's transcript, the desktop's
side column, the phone's home and its Finished and Archived views, the phone's plan page, the handle step and the
profile page, and every popover, which scrolls in its body (`.popover-body`). It is drawn while the
content overflows the pane, and shows under the mouse (a touch screen's lasting hover excepted),
with the keyboard's focus in its pane, while its thumb is dragged and for 800 ms after any scroll,
over the pins and the ready box and under a tab. Its thumb, 32px at least, widens from 6 to 10px
under the mouse. The thumb drags under the mouse or a pen, a press on the track pages towards
it by seven eighths of the view, and the wheel over the bar is sent on to the pane as the pane's own
`wheel`. A press on the bar sends the pane `BAR_PRESS` (`src/lib/scroll-bar.ts`), which lets go of
the chat's and the session log's end, and of the place the chat's *Load previous* or *In the chat*
keeps, as a press in the pane does. To a finger it only shows where the pane stands: after a touch,
and from the start where the primary pointer is coarse, every bar is out of the hit test
(`data-touch`, from `onTouch()`, `src/lib/scroll-bar.ts`, which hears each pointer before a bar
does), so that a finger on its strip, its thumb included, pans the pane, and a back swipe from the
window's edge neither pages nor drags; a move of the mouse or a pen gives it back, and a touch that
still lands on a bar is ignored. A code block, a tool call's detail, a menu and a text field keep
the browser's bar, and `src/index.css`'s thin bar stands for them.

`shared.css` has the mockup's buttons (`.btn` with `.btn-sm`, `.btn-icon`, `.btn-primary`,
`.btn-danger`, `.btn-soft`, `.btn-ghost`), the text field (`.field` in a `.field-row` with its
button beside it, level with its bottom edge), the find field (`.find`), `.chip`, `.popover`, the steps behind a button
(`.plan-ring`, `.plan-pop`, `.plan-step`), `.menu-pop`, `.dialog`,
`.empty-state`, `.mention`, `.prose` (its lists with their bullets and numbers, a task list's
checkboxes), `.link`, a button drawn as a link, as `Clamp`'s Show more and a confirmation's
Details are, which never underlines (D196): only a link that goes somewhere, an `<a>`, underlines under
the mouse (`a:hover` in `app-theme.css`); `.switch`, a button of role `switch` whose knob moves right while
it is `aria-checked`, the head's auto pilot switch and the profile's three switches, a menu's row
that is a switch (`.menu-switch`) taking its track and knob; `.icon-cap`, an
icon on its text's capitals in a flex row; `.starts-work`; `.scroll-view`, `.scroll-frame` and
`.scrollbar`; `.delta-fresh`; `.unread`, the chat's unread dot ([`chats.md`](chats.md)); and `@keyframes pulse`.

### The one question

An act that asks first in a popover asks in the app's one question (D326), `AskPop` with
`useAsk()` (`ask.tsx`, `src/hooks/use-ask.ts`): a running work item's Stop, a stopped one's Close
for good and a waiting run's Close on its done line ([`work.md`](work.md)); Stop and take over and
the run document's Cancel ([`documents.md`](documents.md)); Create project, and the status icon's
pause and resume ([`projects-screen.md`](projects-screen.md)); Retry on a failed or stopped job, on its item and
on the setup's tile ([`timeline.md`](timeline.md)); and the Environments popup's Kill, Restart,
Reset, Delete, Create and Stop under a warning ([`environments.md`](environments.md)). A modal
dialog (`ConfirmDialog`, above) stays where an act asks in one: Finish, Archive and the others of
[`projects-screen.md`](projects-screen.md), and the auto pilot's.

- **The trigger.** `const ask = useAsk()`; the button that asks takes `ref={anchor}`,
  `{...ask.trigger}` (its press opens the question, and drops it while it stands; `aria-haspopup`
  `dialog`) and `asking` while `ask.open`, which keeps its hover's look. A button inside a link,
  the status icon, takes the trigger's press in its own `onClick` and Enter and Space, stopping
  them, so that the link neither opens nor hears it. The question stands only under the button it
  was opened on: a button gone takes it with it, and a button drawn again as a new element asks
  anew.
- **The question**, `<AskPop ask label icon tone title head? lines? starts? pending onAct
  onPressAway? testId />`, stands in the page's body, under its button, centred on it and 9 px off
  it, kept 8 px inside the window and over the button where the room under it is short, a triangle
  on its edge pointing at the button's middle; it follows its button on every frame, and drops,
  moving no focus, once the button leaves the sight or the page. It holds the act and Cancel, the
  act's words in full (`title`) its tooltip; a question in words, the Environments popup's, puts
  `head` and the `lines` over the two, at most 400 px wide. The act (`label`, `icon`) is in the
  danger's colour where it stops work and leaves it stopped, the primary's where it starts or
  pauses work (`tone`), with Pilot's mark under the mouse where it starts Pilot's work (`starts`).
- **Its dismissal.** Cancel has the focus as it opens; Cancel, Esc, at the menu's rank, and a press
  anywhere outside it, its button's included, drop it, the focus back on its button. While it
  stands a clear layer lies over the page under it: a press there drops the question and reaches
  nothing else, the page does not scroll under the wheel or a swipe, and nothing under the pointer
  shows its hover. A press, a click or a key inside the question or on its layer stops at the
  page's body, so no ancestor of the button that asks hears it and no `document` listener either;
  `onPressAway` is told once a press, Cancel's or one outside it, has dropped it. The layer stands
  over the overlay, the panel, the top bar and the app's popovers, under a dialog and the dropped
  connection's tint.
- **The act** is a press that writes (above), `onAct(button)` given the act's button. While it is
  `pending`, Cancel is disabled and neither Cancel, Esc nor a press outside drops it, though its
  button gone or out of sight still does. Its landing is its caller's: an act that takes its button
  away takes the question with it, and where the button stays the caller calls `drop()`, the focus
  back on the button, or `close()`, moving none; a refused act leaves it standing, its act enabled
  again.

Test ids: `<testId>` the popover, a `dialog` named by `label`, `<testId>.yes`, `<testId>.cancel`
and `<testId>.layer`; specs reach them through `askOf(page, testId)`
(`frontend/tests/support/ask.ts`), which reads `head` and `lines` too, and
`src/components/shared/ask.browser.test.tsx` pins the question on the desktop and the phone.

## The keys

`src/lib/keys.ts`. Esc closes the top-most open thing, one per press. The layers' ranks, bottom to
top, are `console`; `drawer`, the dashboard's drawer; `usage`, the usage ring's popover, over the
two before it alone; `overlay`, the session log's popover off a phone and a view on one, the
environment picker's modal and the Environments popup, never a document's tab, which Esc does not
close ([`documents.md`](documents.md)); `plan`; `reference`, a reference's popover, which an Esc
hides while its link keeps the focus ([`permalinks.md`](permalinks.md#a-reference)); `menu`;
`dialog`; and `keys`; the one question shares the menu's rank. Within a rank, the thing opened last
is on top. An open thing registers with `useEscape(layer, open, close)`, stamped when `open` turns
true; one in the screen out of sight stays registered and is passed over until its screen shows, but
for a dialog and the keys list, which stand over whichever screen shows. `?` opens the keys list,
which names Ctrl+Enter, Esc and `?`. Neither key acts in a text field or with a modifier held; Esc
in a console's own field closes the console, and Ctrl+Enter sends a text field that has one Send
(`TextField`). A find field whose Esc clears it hears the key first (`escapeClears(text, clear)`):
while it has text, Esc clears it and goes no further; an empty field's Esc is a text field's, so
that the view it stands in stays open.

## What the browser remembers

`src/lib/browser-state.ts`, one localStorage entry, `pilot`: the theme, the UI's size, `size`, the
step picked from 0 or none ([above](#the-uis-size)), the current project (which the bare address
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
([`projects-screen.md`](projects-screen.md)). Nothing of it is on the server. A component reads it with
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

The template's toast, in the mockup's look (`src/styles/toast.ts`): a card at most 380px wide, an
error and a warning told apart by their border. A refused write's reason, the API's `error`, shows
as the query client's error toast. A toast's text is plain: the toast viewport sits above the
router, outside the links' provider.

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

## The PWA

The app's mark is the operator's control tower in three-quarter perspective, modelled in
`frontend/assets/icon/ATC-tower.blend` and rendered beside it by `render_both.py` (its `README.txt`
says how): `tower-blue-<size>.png`, the white tower on a rounded tile in the theme's blue, and
`tower-white-<size>.png`, the same tower in blues on a white tile (D020), each at 512, 384, 192 and
96px, and `tower-blue-512-maskable.png`, the blue tile full-bleed with the tower at 0.8 of its size.
The app takes the renders as they are: `vite-icons.ts`, a plugin of `loadAppPlugins()`, serves them
from the dev server and writes them to the build's root under the names the app asks for, so a new
render is in the next build with nothing copied: the favicon (`favicon.png`, the 384px blue one) and
the manifest's icons (`icon-192.png`, `icon-512.png` and the maskable `icon-512-maskable.png`) from
the blue renders, and the top bar's `logo.png`, the phone home's head's too, from the 96px white
one, three times the bar's 32px, the bar being the theme's blue itself (D020). Beside them stand
`public/`'s manifest (`manifest.json`), which names no `theme_color`, and service worker, `sw.js`;
the page head links the manifest, names the page "Pilot - AI powered work orchestration" (D205) and
sets the three `theme-color`s of the browser's bar (above), in the template-owned `index.html`.
`registerServiceWorker()` (`src/lib/service-worker.ts`) registers the worker when the shell's module
loads, on any page, before sign-in too, wherever the browser offers service workers (a secure
context). The worker shows the server's pushes and opens the app at a tap on one
([`notifications.md`](notifications.md)), and caches nothing. It answers a navigation the network
does not, with one line, "Pilot is unreachable. Try again when you are back on the network.", and an
attachment whose sign-in ran out ([`sign-in.md`](sign-in.md#the-page-and-its-sign-in)), but no other
request under `/api/`, and none under `/code/`, where an editor that cannot be reached shows the
browser's own error. The UI's nginx caches the build's hashed `/assets/` for a year and has the
browser revalidate the root's files — the icons, the logo, the manifest, the worker — on every load,
so a changed icon shows under its name. It hands every path under `/api/` to the backend, whatever
its extension, so the cache rule never answers one from the static root, the sync's
`/api/projects/sync/files/*.json` among them, and every path under `/code/` to the editors' proxy,
with none of the headers it puts on the app's own answers
([`codeproxy.md`](codeproxy.md#a-requests-way)). All of it is in the template-owned `nginx.conf`,
which `src/nginx.test.ts` pins.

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
`run-suite` the selection `--frontend-args` gives it, its report `frontend.xml`. Under that setting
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
4.9 GiB on it, at 7.3 on the dev servers. What the dev server alone shows, a direct run alone sees:
React's StrictMode is inert in the build, so its development warnings never reach a spec's console
check. One that needs the build, the SharedWorker's, is tagged `@preview` and skips on that server.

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
- `shell`: `open(path)` opens an address once the signed-in person is read; `goldBadges`,
  `goldBadge(code)` and `goldPopover` read the badges and the week's halt's popover, `goldBar` and
  `goldLine(code)` the phone's lines, `goldFlyout` a line's open flyout, `goldText(line)` a whole
  line's words without its button, in the popover or the flyout, and `goldOverrule(line)` its
  overrule's button; `drawerToggle` is the drawer's button at the narrow width and `scrim` its
  scrim; `projectsTab`, `chatTab`, `chatDot` and `dashboardTab` the top bar's tabs and Chat's dot;
  `home`, `homeHead`, `homeList` and `homeButton` the phone's home, its head, its list and the arrow
  to it, and `homeTabs`, `homeProjectsTab`, `homeChatTab` and `homeChatDot` the home's tab line, the
  one showing, since the home and Chat's list each draw one; `connection` and `connectionBadge` the
  dropped connection's tint and its badge; `offer` and `offerOn` are the notifications' offer and
  its Turn on, `loading` the loading bar, and `listening()` waits until the page hears its person's
  input, on which it beats. Every spec's page reduces motion
  (`tests/support/fixtures-infrastructure.ts`), so that the app's own rule makes its transitions and
  fades instant and its smooth scrolls jumps, the drawer opening at once; a flash still runs its
  time, two seconds at most, so a spec that looks at one holds it first
  ([`timeline.md`](timeline.md#testing-it)). The slide and the fades are the unit suite's, which lets
  a transition run ([`unit-tests.md`](unit-tests.md#the-window-the-theme-and-the-media)): the drawer's in
  `src/components/shell/desk-frame.browser.test.tsx`, a toast's in
  `src/components/primitives/toast.browser.test.tsx`, and that a phone's view is drawn at once in its
  place in `src/components/overlay/phone-view.browser.test.tsx`.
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
- `outage`: `drop()` has every attempt to open the page's stream answer `503`, and `silence()` has
  the streams that are open send nothing too, their heartbeat included, as a connection that died
  without saying so, through `POST /api/projects/testing/sse/outage` (`?silent=true`), which
  `DELETE /api/projects/testing/sse/outage` ends after the spec ([`sign-in.md`](sign-in.md));
  `tests/shell/connection.spec.ts` pins the tint's coming and going, its SharedWorker cases under
  the `@preview` tag, which run on the build alone, and
  `src/components/shell/connection-tint.browser.test.tsx` the tint over an open dialog or menu. It
  lives through none of the page's own waits: with `page.clock.install()` before the page is opened,
  `page.clock.runFor(4_000)` runs the page's timers of the next four seconds in turn, while the
  network goes on beside it. The SharedWorker keeps a clock of its own. A
  spec that holds a request for more than 8 s tints the page, and a press under the tint lands on
  it; one that holds a read of the dashboard as long leaves it untinted.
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
  position a scroll puts is asserted within 1px. A spec puts its pages at a step by keeping `size` in
  `localStorage`'s `pilot` before they load. `tests/shell/size.spec.ts` pins a picked step after a
  reload, `src/components/shell/size-slider.browser.test.tsx` the steps, the slider and the phone's
  default, and a component's own unit test the measure it writes back under the zoom, as
  `src/components/shared/list-divider-size.browser.test.tsx` does the lists' divider's.
- `DrawnBar` and `expectDrawnBar` (`tests/support/scroll-bar.ts`) read a pane's drawn scrollbar,
  `tests/shell/scrollbar.spec.ts` pinning that every pane has one, and
  `src/components/shared/scroll-bar.browser.test.tsx` what it does; a popover's scroll is read in
  its body, `<testId>.body`. The unit tests of the timeline's components
  (`src/components/timeline/`) pin a busy button, a notice's Read's among them, and
  `src/hooks/use-press.browser.test.tsx` that one press writes at a time.
  `src/components/timeline/starts-work.browser.test.tsx` pins the mark: a marked button holds two svgs, its icon and
  `.job-glyph`.
- `browserPush` gives the spec's browser its notifications permission and a subscription from the
  worker's fake push service, and reads the pushes it took; `device` hands a push to the page's
  service worker and reads what stands on the device ([`notifications.md`](notifications.md)).
- `links`: `set({ticket_url_template?, environment_link_base_url?})` sets the link settings for the
  spec, a setting left out unset, and unsets both after it, through `PUT /api/projects/testing/links`, which
  answers only in testing mode and refuses what the boot refuses; `environment(id, name)` puts an
  environment on the record through `POST /api/projects/testing/environments` ([`projects.md`](projects.md)).
- The page objects `handleStep`, `profile`, `projectList`, `projectHead`, `phoneTabs`, `timeline`,
  `overlay`, `sessionLog`, `docTabs`, `panel` and `chat`, and `projects`, `chats` and `waits`
  ([`projects.md`](projects.md), [`timeline.md`](timeline.md), [`work.md`](work.md),
  [`documents.md`](documents.md), [`chats.md`](chats.md), [`waits.md`](waits.md)).
