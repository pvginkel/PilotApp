# pilot-ui, the shared React parts

What every app's screen needs, once: the colours and the type, the theme and the size of the UI, the question
whether this is a phone, the buttons, the text field, the menus, popovers, dialogs and toasts, a phone's tab
line, the avatar, a time as it is written, the order in which Esc closes them, the one press that writes at a
time, and the one piece that measures a box. It is the TypeScript library `pilot-ui`, in `libs/react/pilot-ui`.
It takes from no app and names none, so an app hands it whatever is its own, as where the choice of a theme is
kept. What today's app makes of it is in [`ui.md`](../apps/projects/docs/ui.md). A library of an app's own can
stand on it, as [that of Agents](../apps/agents/docs/pilot-agents-ui.md) with the usage ring.

The image of today's app's page is called `pilot-ui` too, `registry:5000/pilot-ui`
([`deployment.md`](deployment.md#the-build)). On this page the name is the library's, and a path that
begins with `src/` or `tests/` counts from its folder.

| An app imports | What is in it |
|---|---|
| `pilot-ui` | the parts, the names that `src/index.ts` gives out |
| `pilot-ui/styles.css` | their looks, the colours and the type: a sheet for each part, beside it in `src/` |
| `pilot-ui/lint` | what lint refuses in an app that measures a box |
| `pilot-ui/libraries` | what keeps a project off [an old copy](#the-copy-in-an-app) of the libraries that it takes |
| `pilot-ui/testing/<tool>` | [the tools of a unit suite](#the-tools-of-a-unit-suite) |

## Taking the library

A frontend names it with its path in its `package.json`, `"pilot-ui":
"file:../../../libs/react/pilot-ui"`, as [any
library](change-discipline.md#what-an-app-takes-from-outside-its-folder). It has no build of its own:
the app builds it in from its source. React and Tailwind are its peers, the app's own, so that a page
has one of each.

**The page gives it these:**

- **The stylesheet**, once, after Tailwind's and before the page's own. The parts' rules are in
  Tailwind's `components` layer, where the later of two rules of one weight wins, so that the page's
  win over them. The sheet names its own folder to Tailwind (`@source`): Tailwind looks for no class in
  an installed package unless it is told to, and says nothing of those it left out.
- **The theme**, `data-theme` on the root element, `light` or `dark`, before it draws anything, by
  `startTheme()` ([below](#the-theme-and-the-size)). The library has no colours for a page without one.
- **The size of the UI**, by `startSize()`, where the page has one.
- **What is in view**, where it keeps a screen drawn out of sight: `<InView value={…}>` around each
  ([below](#esc)).
- **Whether a toast may show an error's detail** ([below](#toasts)).

**A package that the library gains** goes into the `dependencies` of its `package.json`, and the locks
are written anew by `pnpm install --no-frozen-lockfile`, in the library's folder and in that of each
project that takes it, an app's frontend or [another library](#a-library-that-takes-this-one). pnpm is no
help where one is forgotten: `pnpm install --frozen-lockfile` ends green and leaves the package out. The
root's suite is red then, and gives the command (`scripts/tests/test_library_locks.py`). A peer goes into
the app's own `package.json` too.

**An app's image** copies the library's `package.json` and `src`, by a `COPY` in its `Dockerfile` and
their lines in the `Dockerfile.dockerignore` beside it. Another folder of the library's that an app is
to get needs its line in the library's `files` as well. The lines of the `.dockerignore` are easy to
forget: with an empty library in the image the install still ends green.

**Three things hold for the library's own code**, since an app takes its source as it stands:

- An import in it is relative. An alias would be the app's.
- A module of it asks for `window` as it is used, and never as it loads: a test in Node that takes one
  name of `pilot-ui` loads all of it (`src/index.test.ts`).
- What the settings of ESLint, Vite or Vitest take from it is JavaScript with a `.d.ts` beside it, as
  `src/testing/settings.js`, and so is `src/libraries.js`: they run in Node, which loads no TypeScript out
  of `node_modules`.

### The copy in an app

**A project has a copy of each library that it takes.** pnpm copies the library's `package.json` and its
`src`, without the tests, into the project's `node_modules`, and a later change of the library is in that
copy only after the next install. `pilot-ui/libraries` (`src/libraries.js`) sees to it for every library that
the project names by a path that begins with `file:`:

- **Each script of a project's `package.json` that builds, checks, tests or starts the dev server brings the
  libraries in first**, by a `pre` script that runs the project's own `libraries.ts`. That calls
  `bringLibraries()`, which installs again where a copy differs from its library. So `pnpm test:unit`,
  `pnpm playwright test`, `pnpm check`, `pnpm build`, `pnpm dev` and the `kc project` verbs need no install by
  hand. A dev server that runs has the change once it is started again.
- **`libraries.ts` is the project's, and short**, since the module is read from the copy that it replaces.
  Where that copy isn't there yet, can't be read or lacks the function, the file installs by itself. Nothing
  imports it, so a `tsconfig` names it for the type check.
- **What starts Vite past the scripts**, as `pnpm exec vitest`, stops where a copy is an old one and says what
  to run. That is the plugin `librariesAsTheyStand()`, which each project has among those of its Vite or its
  Vitest settings.
- **Vite never bundles a library ahead**, since that cache goes by the lock file, which a change of the library
  leaves as it is. The same plugin leaves them out. The packages that a library brings are bundled, each named
  as `pilot-ui > <package>`.

### A library that takes this one

A React library of an app's, as [`pilot-agents-ui`](../apps/agents/docs/pilot-agents-ui.md), takes this one
**as a peer, `"pilot-ui": "*"`, with the path to it in its `devDependencies`** for its own checks and tests. The
app that takes both names each by its path, and then has one React and one `pilot-ui`. As a plain dependency
`pilot-ui` would be one of the packages that the library brings, and Vite would bundle it ahead. The library has
a `libraries.ts` and the `pre` scripts as an app has, since its own tests would else go on with an old copy.

## The colours and the type

**The palette** (`src/palette.css`) is a block for each theme, `:root[data-theme="light"]` and
`:root[data-theme="dark"]`, and each sets every colour. The blocks are in no layer, so they win over
what a page sets in one. A colour is its three numbers, `hsl(var(--border))`, so that a rule can give it
an opacity, and `src/theme.css` has the names by which Tailwind's classes know them. Tailwind's `dark:`
follows `data-theme` and not the system.

- **The dividers and the fields' edges** are `--border` and `--input`: in the dark theme 26 % and 36 %
  lightness, so that an unfocused field stands apart from a divider, and in the light theme both 91 %.
- **The avatars'** are `--avatar-1` to `--avatar-6`, each with its `-text`
  ([below](#the-avatar-and-pilots-mark)).
- **The gold bar's** are `--gold`, `--gold-foreground` and `--gold-edge`: its surface, its text and the
  rule under each of its lines.

`src/palette.browser.test.tsx` holds the text to 4.5:1 or better, and `src/palette.test.ts` that neither
theme lacks a colour of the other's.

**The type scale** is six sizes in Tailwind's names, `--text-xs` to `--text-2xl`: 12, 13.5, 15, 16,
17.5 and 20 px. Every `text-*` class takes them, and a font size in a stylesheet is
`var(--text-<step>)`. The body is base, its line 1.6, and Tailwind's line heights, which are ratios,
follow the step. Text sized to its shape keeps a size of its own, as an avatar's letters do, and so
does mono: `code` at 0.86em, `.mono` at 0.92em, `pre` at 13 px and `kbd` at 11 px (`src/base.css`).

**A phone is told by its screen** in the variants `phone:` and `off-phone:`, the second the negation of the
first: a window under 744 px, or a screen under 600 px either way. A phone on its side so stays one. In code
`usePhone()` answers it, and `isPhone()` outside a component (`src/use-phone.ts`). As a window crosses over, all
that go by it hear of it in one go, so that no part of a page goes by the new width while what it stands in still
goes by the old one.

**A link**, an `<a>`, underlines under the mouse. `.link`, a button that reads as one, never does
(D196): only what goes somewhere underlines.

## The theme and the size

**A page hands in where the choice is kept, and the library sets it on the page and follows it.** Nobody applies
it by hand. A `Setting` has `read()` and `onChange(listener)`, and a `KeptSetting`, one that a person picks on
the page, `keep(value)` beside them (`src/setting.ts`). `onChange` may be called for other changes too, since
the library looks whether its own value is another one. `useSetting(setting)` gives a component the value and
the pick of another.

- **`startTheme(setting, colour?)`** sets `data-theme`, for `system`, `light` or `dark` (`THEMES`), and follows
  the system's live where that is the choice (`src/page-theme.ts`). `colour` is called with the theme as chosen,
  for what the page has beside the palette, as a phone's browser bar.
- **`startSize(setting)`** zooms the page to the step that the person picked, from 0 (`src/size.ts`). There are
  five, a thirtieth apart, 29/30 to 33/30 (`SIZES`): 97, 100, 103, 107 and 110%. With `null`, none picked, it is
  the second off a phone and the fourth on one, and a window that crosses over takes the other.
  `useSize(setting)` gives the step that the page stands at, and the pick.

Each runs once, before the first render. **A page that has a media query of its own makes it behind
`startSize()`**: a page tells of its queries in the order they were made, and a window that crosses both then
has its new size before anything is drawn anew.

## The page's zoom

`zoomPage(zoom)`, by which `startSize()` sets the size, puts `--zoom` on `<html>`, and the stylesheet zooms the
page by it (`src/zoom.css`), so that every length follows it, text, icons, borders and heights alike. **A page
with another page in it, which has a size of its own, takes the zoom off its root** in its stylesheet and puts
it on its own parts, as [the shell](../apps/core/docs/shell.md#the-theme-and-the-size) does.

**Under it the page measures in two units.** `getBoundingClientRect`, a pointer's `clientX` and
`clientY`, `innerWidth` and `innerHeight`, and the root's `clientWidth` and `clientHeight` are the
window's pixels, zoomed. A CSS length, `scrollTop`, `scrollHeight`, any other element's `client*` and
`offset*`, and an observer's sizes are the page's own. So:

- **A measure of the window's that is written back** as a length or a scroll position goes through
  `cssPx()`, to a thousandth of a pixel, or is compared at `pageZoom()`.
- **A length in a viewport unit**, which is zoomed as any length is, divides by the zoom:
  `calc(100vw / var(--zoom) - 16px)`.

## Motion

Under the reduced-motion setting (`prefers-reduced-motion: reduce`), which Remote Desktop reports,
what moves goes instant (D175), and what says that something runs keeps moving (D176). A block of
`src/motion.css` that is in no layer takes every transition to its end at once, a page's own among
them, and stands the two animations that the library has, `animate-fade-in` and a toast's slide-in, on
their last frame from the start: their duration is 0 s and the fade's forwards fill is kept, so that
what fades in doesn't stay hidden, as `animation: none` would leave it. No rule names a spinner, so it
goes on.

No style rule reaches a smooth scroll that a script asks for, so a script asks for it by `smoothly()`,
which is `instant` under the setting.

## Measuring a box

**What is hidden with `display: none`, a part of a page or the whole of it in a frame, has no size: it
is told and read as 0 by 0, and scrolled to 0.** Taken for a size, that undoes what was measured
before: a chart is taken down, a place that was kept is lost. So whatever can measure with nobody
acting, as an answer lands or a live update draws, measures by one piece (`src/measure.ts`), and lint
refuses a `ResizeObserver` beside it (`noOwnObservers` of `pilot-ui/lint`), in a test too:

- **`new SizeObserver(told)`** in place of `new ResizeObserver(told)`. It passes over an element
  without a size, and hands on everything else as the browser gives it: the first call too, and the
  one as an element is shown again, also at the size it had before. It keeps hold of what it watches, so
  that an element that leaves the page is told of too, which Chromium's own observer misses where it collects
  the element as garbage first. `told` gets beside the entries whether an element among them had no size
  until then, `new SizeObserver((entries, shown) => …)`. By its size alone, one that is shown again at
  another size reads as one that was resized in sight.
- **`hasSize(element)`**, for a measure that is taken as something else comes: a scroll's event, a
  mutation, a draw.
- **`onceSized(element, then)`** calls `then` at once where the element has a size, and else once it is
  shown, before that is painted. It calls it one time alone, and answers with what calls that off, which
  is what an effect returns.

An element is without a size where both sides of its border box are 0. One with a width and no height
has a size.

**What there is to know of it:**

- **Lines that are watched for the box they scroll in** go by that box's size,
  `observe(line, { judgedBy: box })`. The browser tells a line that goes out of sight alone, or out of
  the page, as 0 by 0 as well, and by its own size nobody would hear of it.
- **Whose size is asked for matters where a part of the page goes out of sight by itself**, as a rail
  that a narrow box leaves out. What waits for the page asks for the size of a box that only the
  hiding of the whole page leaves without one. A part's own 0 still counts for what goes by it, as a
  question that drops once its button is out of sight.
- **A scroll's event may come after the hiding**, and reads 0 then, though it was the person's. A
  handler that keeps a place notes it, and reads the place as the box is shown.
- **What goes to a place** notes itself as gone to in the call of `onceSized`, and not before it:
  without a box it scrolls nothing, and would never come back to it.
- **The later call of `onceSized` is an observer's.** What sets the size of an element that is watched
  does so in the next frame, or the browser reports `ResizeObserver loop completed with undelivered
  notifications` as an error of the page.
- **As a page is shown, its observers are told in the order they were made.** So what rests on what
  another one does is asked for after it.
- **An inline element is never told**, so for one without a size `onceSized` never calls.
- **What runs as a person acts**, by a press, the pointer, the wheel or a key, reads the box itself: the
  page is in sight then.

The library's own parts go by it. In a page that is hidden the scrollbar stands as it was, a popover
that is opened there is placed as the page is shown, and the question of an act stays under its
button.

## Esc

`src/escape.ts`. **Esc closes the top-most open thing, one per press.** A thing is in the order while
it is open, by `useEscape(layer, open, close)`, stamped when `open` turns true, and of one layer the
thing opened last is on top. The layers are numbers, bottom to top in `LAYERS`: `sheet`, [the popover
frame](#the-popover-frame); `popover`; `menu`, with which an act's question stands; and `dialog`. A
page puts its own parts at the numbers between.

- **Esc is the page's outside a text field alone**, and with no modifier held. `isPageKey()` says so of any key,
  of one in a frame's page too, whose fields it knows by that page's own types.
- **`useAnythingOpen()`** says whether anything is open that goes by `useEscape`, in view or not.
- **What is open in a screen out of view is passed over** until its screen shows, but for a dialog and
  what stands over one, which stand over the page whichever screen shows. A page says which is in view
  by `InView`, and `useInView()` reads it: true where nothing says otherwise.

## Menus and popovers

`Menu`, with `MenuItem` and `MenuSwitch` in it, and `Popover` drop from their button, and close on it,
on a press outside them and on Esc.

- **The press that closes one does nothing else** (D202): the click that ends it is taken before
  anything hears it, a button, a link or a tab under it alike, so that a press on another popover's
  button closes the open one and opens nothing, the next press opening it. It still moves the
  keyboard's focus, as a press on a field does. A press that ends in no click, the right button's or a
  touch that turns into a scroll, closes it too and leaves the next press its own. That is
  `useDismiss(layer, open, close)`, for whatever else is to close so.
- **A press in [the page around](#the-page-around-a-frame) closes it too**, and does there what it does.
- **A menu** takes the focus on its first item as it opens, ↓ and ↑ moving it over the items, and as
  it closes gives it back, where the focus is lost then, to what had it: Esc, or an item that opens a
  dialog, hands it back to the menu's button. Choosing a `MenuItem` closes the menu. A `MenuSwitch`, a
  row of role `menuitemcheckbox` with its switch at the row's end, leaves it open unless its press
  calls `close`. `MenuPop` is the menu itself, for a user that places it and closes it.
- **A popover** runs to 12 px short of the edge of what it is seen in, the nearest pane that scrolls
  it, else the window, and scrolls past that. Where, as it opens, it does not fit below and has more
  room above, it opens above its button. Where it would run past the window's right edge it moves left
  to 12 px short of it, never past the left one, and one that would start left of the window stands
  12 px inside it. Its content may be a function of `close`, for an action in it that
  closes it. `onOpened` is called with its scrolling body once it has its height. Given `open`, it is
  its caller's to open. It stands at the layer `popover` unless its `layer` names another.

## The popover frame

`PopSheet({className, headClassName?, back?, titles, acts?, last?, onClose?, opener?, showing?, testId})`,
for what stands over a whole screen: a sheet on the side's tint, a 1 px edge, its radius and the large
shadow, with a head over what it holds. The head has `back`, the arrow back, then `titles`, the title
in the base size and semibold with a `.sub` line where its user wants one, then `acts`, the cross and
`last`. `className` holds its place and its size, and its user pads what it holds.

- **With `onClose` it is a dialog**: its cross, "Close (Esc)", Esc and a press outside it close it,
  that press doing what it does, one in [the page around](#the-page-around-a-frame) too. A press on a toast is
  not outside it. It takes the focus as it opens,
  and again as `showing`, the key of what it shows, changes where the focus is not in it. As it closes
  it gives the focus back, where it is lost then, to what had it.
- **`opener(target)` names what opened it**, whose press closes it, caught before that button's own
  handler hears it. A click with a modifier held passes through.
- **Without `onClose` it stands on its page**: no cross, no Esc, no press outside, no focus taken and no
  dialog role.

Test ids: `<testId>`, `<testId>.head` and `<testId>.close`.

## Dialogs

`Dialog` is modal, on Radix's (`@radix-ui/react-dialog`). A click beside it or Esc closes it, Esc by
the order above and never by Radix's own. While it is open, Tab and Shift+Tab stay inside it, and the
page behind it is hidden from a screen reader. It takes the focus as it opens, to its `initialFocus`
or else the first thing in it that takes the focus, and gives it back as it closes, to its
`returnFocus` or else to what had it, if that is still there.

`ConfirmDialog({title, lines, note?, act, pending, onConfirm, onCancel, returnFocus?, testId})` asks
before an act. Cancel takes the focus first, so that Enter pressed again cancels, and while `pending`,
nothing closes it.

**In an app's frame it lies over the page around too**, where the page said so by
[`shareDialogs()`](#the-page-around-a-frame): that page is dimmed while the dialog is open, and a press there is one
beside it.

## The one question

An act that asks first in a popover asks in one question (D326), `AskPop` with `useAsk()`.

- **The trigger.** `const ask = useAsk()`; the button that asks takes `ref={ask.anchor}` and
  `{...ask.trigger}` (its press opens the question, and drops it while it stands; `aria-haspopup`
  `dialog`), and the class `asking` while `ask.open`, which keeps its hover's look. The question
  stands only under the button it was opened on: a button gone takes it with it, and a button drawn
  again as a new element asks anew.
- **The question**,
  `<AskPop ask label icon tone title head? lines? starts? pending onAct onPressAway? testId />`,
  stands in the page's body, under its button, centred on it and 9 px off it, kept 8 px inside the
  window and over the button where the room under it is short, a triangle on its edge pointing at the
  button's middle. It follows its button on every frame, and drops, moving no focus, once the button
  leaves the sight or the page. It holds the act and Cancel, the act's words in full (`title`) its
  tooltip. A question in words puts `head` and the `lines` over the two, at most 400 px wide. The act
  (`label`, `icon`) is in the danger's colour where it stops work and leaves it stopped, the primary's
  where it starts or pauses work (`tone`), with Pilot's mark under the mouse where it starts Pilot's
  work (`starts`).
- **Its dismissal.** Cancel has the focus as it opens. Cancel, Esc and a press anywhere outside it,
  its button's included, drop it, the focus back on its button. While it stands a clear layer lies
  over the page under it: a press there drops the question and reaches nothing else, the page does not
  scroll under the wheel or a swipe, and nothing under the pointer shows its hover. A press, a click
  or a key inside the question or on its layer stops at the page's body, so no ancestor of the button
  that asks hears it. The layer doesn't reach [the page around](#the-page-around-a-frame), where a press drops the
  question as well and does what it does. `onPressAway` is told once a press, Cancel's or one outside it, has
  dropped it.
  The layer lies over the page's bars and popovers, and under a dialog.
- **The act** is `onAct(button)`, given the act's button. While it is `pending`, Cancel is disabled
  and neither Cancel, Esc nor a press outside drops it, though its button gone or out of sight still
  does. What its landing does is its caller's: an act that takes its button away takes the question
  with it, and where the button stays the caller calls `drop()`, the focus back on the button, or
  `close()`, moving none.

Test ids: `<testId>` the popover, a `dialog` named by `label`, `<testId>.yes`, `<testId>.cancel`,
`<testId>.layer`, and in words `<testId>.head` and `<testId>.line`.

## The page around a frame

An app's page stands in [the shell's frame](../apps/core/docs/shell.md#the-frames), and what is open in it goes by
the page around as well (`src/page-around.ts`). A page in no frame has none, and nothing of this does anything there.

- **A press there is one outside whatever is open here**: a menu, a popover, a question and a sheet close at it, all
  that are open at once. Nothing here can take that press, so it does there what it does. One on a toast there closes
  nothing, and neither does going to another program.
- **The library listens for the press in the page around**, while something is open and no longer, by
  `onPressAround(close)`, which is for whatever else is to close so. That this page lost the focus doesn't say enough:
  a press on a toast, another program and the keyboard's way out of the page all take it too.
- **`shareDialogs(tell)` has each `Dialog` tell the page around that it is open.** `tell(pressedBeside)` is called as one
  opens and answers with its end, and `pressedBeside` is called at a press there, as
  [`dialogOpen()`](../apps/core/docs/frame-library.md#the-shells-page) of the shell's library has it. It runs once,
  before the first render.

## Buttons

There is no button component: a button has the class `btn`, a size, `btn-sm` or `btn-icon`, and a
look, `btn-primary`, `btn-soft`, `btn-ghost` or `btn-danger` (`src/button.css`). `.icon` centres an
icon on the capitals of its text, and `.icon-cap` does so in a flex row. `.switch` is a button of role
`switch` whose knob moves right while it is `aria-checked`.

- **One whose press waits** has its icon inside `BusyIcon({busy, starts?, children?})`. Once `busy`
  has held for a third of a second the icon gives way to the spinner, Lucide's loader turning, until
  it ends, so that a quick write never shows one. With no icon, `<BusyIcon busy={…} />`, the spinner
  stands alone.
- **One that starts Pilot's work** says so under the mouse: its icon gives way to Pilot's mark without
  the avatar's circle, Lucide's play hollow at its foot, cut out of the mark, in the icon's colour,
  and comes back off it. The icon goes inside `<BusyIcon busy={…} starts>`, or inside `<StartsWork>`
  on a button with no `BusyIcon`, as the button's direct child. The swap is CSS alone, under
  `@media (hover: hover)`, so a phone shows the icon, and so does a button that takes no press.
  `CutGlyph` draws any other mark cut so.

### The press that writes

**One press that writes is under way at a time in a page**, by `usePress()` (`src/use-press.ts`).
`run(write, key?)` runs the write and answers its promise. Until that settles another `run`, wherever it is on
the page, does nothing and answers null. `held` is the key under which the component's own press waits, by which
its button is disabled, and null while none does.

**`sharePresses({ elsewhere, tell })` makes one of the presses of several pages** that a person has before them,
as [the shell and the apps in its frames](../apps/core/docs/shell.md#the-focus-the-keys-and-the-presses):
`elsewhere()` says whether one is under way in another page, and `tell()` is told as one of this page's begins
and ends. It runs once, before the first render.

## The text field and the tab line

**`field` is the look of a text field**, one line of 38 px at rest, and `field-row` that of the line that it
shares with its button (`src/field.css`). What makes a field grow with its text is the page's.

### The tab line

`TabLine({label, tabs, shown, onTab, keyboardUp, testId})` is the line at the foot of a phone's page, each tab
its icon over its name, the one that shows in the primary's tint, its icon on a pill. What the tabs are and what
a press does is the page's.

- **A tab's `dot` is the words that a screen reader has after the tab's name**, as "a reply unread", and without
  them there is no dot. Its `count` stands on the icon's corner too, none at 0.
- **The line isn't drawn while `keyboardUp`**, and its page takes the room. Whether a phone's keyboard is up,
  the page has to say: the library doesn't look. An app in a frame [hears it of the
  shell](../apps/core/docs/frame-library.md#what-the-app-has).
- **The dot and the count are the classes `unread` and `ptab-count`** (`src/marks.css`), for whatever else has
  one.

## The avatar and Pilot's mark

`Avatar({who, size?})` is a person `{name, initials, slot}`, or `'pilot'`: a circle of 38 px, `sm` 29
px and `xs` 24 px, for one in a line of text, its initials 14.5, 12 and 10.2 px. A person's shows
their initials with their full name as its tooltip, or a user icon for a name without initials.

- **A person's colour** goes by their slot, which counts from 1: slot *n* takes colour (*n* − 1)
  modulo 6, plus 1, of the primary's tint, pink, green, amber, violet and teal.
  `src/avatar.browser.test.tsx` measures every pair at 4.5:1 or better in both themes.
- **Pilot's is outside the palette**: its circle `--avatar-pilot`, a grey, and its mark's lines the
  primary blue, `--avatar-pilot-text` (D118), 13/20 of the circle. In the light theme the blue is the
  primary's strong shade, `--primary-strong`, at about 4.3:1 on the grey, where the primary stands at
  2.5:1, under the 3:1 WCAG asks of a graphic. The dark theme's primary stands at 3.1:1 (D179). The
  test pins the mark's colour in each theme and its contrast at 3:1 or better.

`PILOT_MARK` is the paths of the mark, for an app that draws it otherwise, and `PLAY` those of Lucide's
play.

## A pane's drawn scrollbar

A pane that scrolls hides the browser's bar (`.scroll-view`) and draws its own,
`ScrollBar({view, testId})`, built here with no scroll library (D215). The bar is the pane's sibling
in a positioned box that holds both, in a column a `.scroll-frame`, over the pane's right edge, and
takes none of its width, so nothing reflows as it shows. `Popover` has one of its own.

- **It is drawn while the content overflows the pane**, and shows under the mouse (a touch screen's
  lasting hover excepted), with the keyboard's focus in its pane, while its thumb is dragged and for
  800 ms after any scroll. Its thumb, 32 px at least, widens from 6 to 10 px under the mouse.
- **The thumb drags** under the mouse or a pen, a press on the track pages towards it by seven eighths
  of the view, and the wheel over the bar is sent on to the pane as the pane's own `wheel`.
- **A press on it sends the pane the event `BAR_PRESS`**, since it is no press in the pane: a pane that
  follows its end lets go of it by that.
- **To a finger it only shows where the pane stands.** After a touch, and from the start where the
  primary pointer is coarse, every bar is out of the hit test (`data-touch`), so that a finger on its
  strip, its thumb included, pans the pane, and a back swipe from the window's edge neither pages nor
  drags. A move of the mouse or a pen gives it back, and a touch that still lands on a bar is ignored.

## Toasts

`ToastComponent` is a toast, on Radix's (`@radix-ui/react-toast`), and `ToastStack` the place they
stand in, at the window's foot on the right: a card at most 380 px wide, an error and a warning told
apart by their border. It has an icon for its type, its words, the action it may have and a cross.
Which toasts there are, and when each goes, is the page's. Where `exposeInternals` says that it may
show an error's detail, a toast with `diagnostics` has a button in the icon's place that copies them.
The library asks nobody for that, and is told.

## A time

A time is written in the browser's time zone, and an API holds it in UTC. `Time({at, format?})` draws it with the
full stamp as its tooltip, and `formatTime(at, format)` gives the text alone, for a `title` or a sentence:

| `format` | As in |
|---|---|
| `day`, the default | 19 Oct |
| `clock` | 14:05 |
| `dated` | 29 Oct, 14:05 |
| `weekday` | Thu |
| `weekclock` | Thu 10:00 |
| `weekdated` | Mon 23 Nov 02:07 |
| `stamp` | 22 Oct 2026, 14:05 |

`useToday()` is the viewer's day, read again each minute, so that a page left open past midnight has the new one
within the minute. What picks a format takes it: `clockFormat(at, today)` gives `clock` for a time of today and
`dated` for another day's, and `resetFormat(at, today)`, for when a limit resets, `weekclock` from today to six
days on, and `dated` beyond and for one that has passed. `daysBefore(at, today)` counts the days between.

## Its suite

```bash
kc project test --project pilot-ui
cexec modern-app sh -c 'cd libs/react/pilot-ui && pnpm test:unit src/measure.browser.test.ts'   # a targeted check
```

It is Vitest's: `*.test.ts` in Node, and in headless Chromium `*.browser.test.tsx` on a page with a
mouse and `*.touch.test.tsx` on one with a touch screen, each beside the module that it tests. How a
test is written is the same as in [today's frontend's unit
suite](../apps/projects/docs/unit-tests.md), but that it draws by `render()` of
`vitest-browser-react`, having no router, and that its page takes its theme from the system: dark is
`commands.emulateMedia({ colorScheme: 'dark' })`. Its clocks are read in Amsterdam's time zone, as the app's
are, so that a time's text is the same on every machine. A Tailwind class that only a test has is named in
`tests/page.css`, since nothing draws it otherwise.

**It runs whole, on one worker and with no lock, and has to stay green on one core**, since [the
build](deployment.md#the-build) gives it one. So a test has 120 s there and a polled look 30 s, where
the app's has 5: a look that fails takes that long.

A change of a part shows in the apps too, and [no gate of the library's alone runs
theirs](suites.md#the-tests-a-gate-selects).

### The tools of a unit suite

What the tests of any unit suite need stands once, in `src/testing/`, and an app's suite takes it by
`pilot-ui/testing/<tool>`:

| Tool | Holds |
|---|---|
| `boxes` | where elements stand and how far a box is scrolled: `boxOf()`, a box as plain figures, `underMiddle()`, `scrolled()`; `fromTheWindow()`, whether a frame fills the window; and `textsOf()` |
| `clipboard` | `copies()`, what the page copies from there on |
| `clock` | `stopClock()`, `advance()` and `setDate()`, the one way a test stops the time |
| `colours` | an element's colours as the browser computes them, and a colour of the stylesheet's in the same words: `coloursOf()`, `computedColour()`, `cssColour()` |
| `faults` | `failOnFaults()`, by which a suite's setup has a test fail on a request of a backend's, on `console.error` and on an error no one caught |
| `held` | `held()`, a promise the test settles |
| `hiding` | `hidePage()` and `showPage()`, the page hidden whole, as a frame is with `display: none`, and shown again; each answers once the page has been told of it |
| `page` | `startAfresh()`, by which a suite's setup puts back, before each test, what the one before it can have left |
| `page-around` | `barAround()`, a bar in the page that Vitest's own frame stands in, with words, a button and a toast: `press(words)` presses the mouse on a part of it, and `pressed` is what heard a press there |
| `touch` | a finger's `tap()` and `pan()` on the page, and `tapOn()`, a tap on an element |
| `settings` | for the settings of Vitest: `commands`, what a test asks of Playwright's page, `emulateMedia()`, `desktopScreen()`, a small window on a desktop's screen, `refuseClipboard()`, for a copy the browser refuses, and `pressAt()`, a press at a place in the window, whichever page stands there, among them; and `noTimersModule`, what the clock's library needs of the build |
| `lint` | `noStandIns`, what lint refuses in a unit test: a module replaced, a stand-in for the backend, and Vitest's own clock |
