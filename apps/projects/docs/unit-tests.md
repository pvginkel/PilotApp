# The frontend's unit tests

The frontend has two test suites. Playwright's drives the whole app against the backend it boots per
worker ([`ui.md`](ui.md#testing-it)). The unit suite, Vitest's, has no backend and fakes none: a
test calls a function with its arguments, or draws one component with props built by hand in the
test. Which suite a test belongs in is the change discipline's to say
([`change-discipline.md`](../../../docs/change-discipline.md#a-behaviour-is-proven-at-the-lowest-layer-that-can-show-it)).
This page is the unit suite as built: its projects, what a component gets there and what it
never gets, how a test is written, and how the suite is run and its failures read.

Its settings are `frontend/vitest.config.ts`. What a test needs as a tool, whatever app it is of, is the library
`pilot-ui`'s, each by its name, as `pilot-ui/testing/clock`: a stopped clock, a held promise, a finger's tap, the
boxes and the colours of what is drawn, what the page copies and [the
rest](../../../docs/pilot-ui.md#the-tools-of-a-unit-suite). What is about this app stands in
`frontend/src/testing/`:

| File | Holds |
|---|---|
| `mount.tsx` | `mount()`, which draws a component as the app does, and `newToasts()` |
| `setup.browser.ts` | the page a browser test starts on, with the app's stylesheet, theme and size, and what of the app is put back before each, beside what the library puts back (`startAfresh()`) and what fails a test (`failOnFaults()`); its own are `tester.html`, that page, and `empty-storage.ts`, which empties the browser's storage before a module of the app's reads it |
| `own.ts` | `own()`, a key or an id of the test's own |
| `size.ts` | `pickSize()`, the UI's size as the person picks it in the shell |
| `enter.ts` | `pickEnter()`, what Enter does in the chats, as the person picks it there |
| `in-view.tsx` | `SaysInView`, which says of where it is drawn whether that is in view |
| `prose.ts` | a size of the type scale, and a heading's own size and room: `scaleOf()`, `headingOf()` |
| `lines.ts` | `iconOf()`, a step line's icon against its words |
| `chips.ts` | `lift()`, a chip's words against its pill's middle |
| `autopilot-icon.ts` | `expectAutopilotIcon()`, that a mark is drawn as auto pilot's icon |
| `new-tabs.ts` | `newTabs()`, the links pressed that open a new tab, kept from opening it |
| `on-timeline.tsx` | `OnTimeline`, a project's timeline around the items drawn, its people and the address a press leads to; `InProject`, what the project's screens hand down alone |
| `writes.ts` | `writes()`, the writes of a timeline, each the test's own call or refused, and `unexpected()`, a write the test did not give |
| `item-box.tsx` | `boxOfItem()`, an open item on its timeline, whole, by its parts, and `blockIn()`, a block's |
| `feed.tsx` | `feedOf()`, a timeline's feed on a whole read, how far it stands from its end, and where a jump leaves an item and a block; `endFlash()`, a flash's end |
| `sheet.tsx` | `Opened`, the tab, or a phone's view, around what a test opens, `sheetOf()`, an item's document in it, and `documentOf()`, its read |
| `panel.tsx` | `Panel`, a block's open panel in its item |
| `chat.tsx` | `Transcript`, a chat's column pinned to its end, and `Box`, its composer |
| `project-chat.tsx` | `projectChat()`, a project's chat whole with its composer, by its parts, on the chats and the writes the test gives, and `chatOf()`, one of its chats with what its stream gave |
| `chats.tsx` | `WholeChatList`, Chat's list in the screen's frame, `OpenedChat`, a chat open beside it, and `chatOf()` and `transcriptOf()`, a chat of Chat's and its runs; `IN_CAMP` makes one an environment's |
| `env-picker.tsx` | `PagePicker` and `ModalPicker`, the environment picker in its two forms, and `pickerIn()`, either by its parts |
| `env-popup.tsx` | `envPopup()`, the Environments popup opened over its screen, by its parts, on the fleet and the calls the test gives; `EnvsOn` and `openedPopup()` for one that holds its starts itself, and `envActs()`, what its rows read and write |
| `item-line.tsx` | an item drawn on its timeline with the parts of its line, for the tests on both kinds of page |
| `project-list.tsx` | `WholeProjectList`, the project list with its tiles, `Tile`, one of them with its status icon, `Column`, the side column around either, and `projectTab()`, a project as the list has it |
| `project-head.tsx` | `WholeProjectHead` and `WholePhoneHead`, a project's head off a phone and on one, with its switch and its menu in place, on the writes the test gives |
| `documents-tab.tsx` | `documentsTab()`, the side panel's Documents tab by its parts, on the reads the test gives, `DocumentsOn`, its body alone, and `CAMP`, a timeline with files attached, each by `attached()` |
| `session-log.tsx` | `SessionLog`, a session's log in its overlay, `logOf()`, that log by its parts, and `sentTurns()`, what its turns were sent |
| `debrief.tsx` | `debriefOf()`, a work item's debrief or its full debrief in the overlay, by its parts, and the sections of one |
| `dash.tsx` | `InDash`, the dashboard's screen around a part of it, `Dash`, a view's own boxes there around a part of the view, `ViewOn`, a view drawn on a state and its answer, a series in its window, under its card's head where the test asks for it, and `HeadedView`, one that holds its state, its headings, its window and its head working |
| `scope.tsx` | `scopeOf()`, a view's scope whole, by its parts, on the values and the quick filters the test gives; `thresholdIn()`, a threshold's pane by its parts, and `nameFieldOf()`, a pane's field for a quick filter's name |
| `drawer.tsx` | `listOf()`, the dashboard's drawer open on its list, and `readerOf()`, on the conversation it reads, each by its parts, on the data the test gives; `useDrawerSlots()`, the drawer beside a view in its boxes, and `dragLine()`, its divider dragged |
| `chart-pointer.ts` | the mouse over a chart of the dashboard's: `placeOn()`, a place on a series' plot, `pointAt()`, `drag()`, `dragOn()` and `letGo()`; the pointer's panel as text, `tipHeads()` and `tipLines()`; and `changesOfCard()`, what the view's card changes but what is drawn by hand |
| `plot.ts` | a series' plot as it is painted: `panelOf()`, a panel by its parts, and the marks, the hues and the strengths of its paths, `drawn()`, `fills()`, `strengths()` |
| `tip-lines.ts` | `said()`, the lines of the pointer's panel as text, for the rules in Node that give them |
| `timeline.ts`, `document.ts`, `alert.ts`, `pilots-work.ts`, `things.ts`, `project.ts`, `draft.ts`, `plan.ts`, `people.ts`, `chat-lines.ts`, `dashboard.ts`, `dashboard-series.ts`, `items.ts`, `reader.ts`, `fleet.ts` | an area's data, invented, by builders: the timeline's items, a document and Pilot's alert on one, each with its parts, an action Pilot claimed and the work item that does it, what a link of Pilot's own names, a project's head and the work that runs in it, a draft's text and the writes of its asks, a plan's steps and notes, with the look of a step's sign, who is signed in, a chat's records by who sent them and in which turn, the dashboard's answers, its series and their events apart, each with the catalogue's words it is read with, the items of its drawer's list, a conversation's calls, its reading and its texts, and one whole, `SPICES`, the fleet's environments |
| `listed-tests.ts` | the names a gate lists and runs again ([`suites.md`](../../../docs/suites.md#the-tests-that-went-red-run-again-alone)) |

`capabilities.browser.test.tsx` and `capabilities.touch.test.tsx` there are the suite's own proof:
what a test on each kind of page can lean on, each on a piece of the app, and what fails one. What
holds on both stands in `every-page.tsx`.

## The projects

| Project | Takes | Runs in | Is for |
|---|---|---|---|
| `unit` | `src/**/*.test.ts` | Node | logic, called with its arguments |
| `browser` | `src/**/*.browser.test.tsx` | headless Chromium, the build Playwright's suite runs on, on a page with a mouse | a component, drawn with its props, or a hook in one |
| `touch` | `src/**/*.touch.test.tsx` | the same Chromium, on a page with a touch screen | what a component does under a finger, or with no hover |
| `tooling` | `tests/**/*.test.ts` | Node | the app's own lint rules, and Playwright's tooling: the test suite lock, the lists of reds, a gate's selection, a worker's servers |

`--project chromium` names the two of the browser together. They share a server and its bundled
packages, the setup and the guards.

**The file's name alone decides its project**, and no name leaves a file out: under `src/`, one with
`.browser` or `.touch` before its `.test` runs in the browser, a `.ts` too, and every other `.test`
or `.spec` runs in Node. A component's test whose name lacks the `.browser` therefore fails as it
loads, on `vitest/browser can be imported only inside the Browser Mode`.

**A test file stands beside the module it tests** and takes its name, `src/lib/links.test.ts` beside
`links.ts`. It never stands under `src/routes/`, where the route generator takes every file for a
route. That holds for the tooling too, `tests/support/listed-tests.test.ts` beside
`listed-tests.ts`: in that folder, Playwright's, a `.spec.ts` is Playwright's and a `.test.ts` this
suite's.

**A test of the tooling needs Node alone.** It calls the module, or runs it in a nested Playwright
suite of invented tests (`tests/support/nested-runs.ts`), and takes none of the settings of the run
around it, which `tests/support/tooling-setup.ts` drops. One that needs a database, a worker's
services or the run it stands in is a spec, in `tests/infrastructure/`.

**There is no jsdom.** The app's modules read `matchMedia` as they load, and its popovers and menus
stand where measured boxes put them. jsdom has neither, and a test over a stand-in for the platform
proves the stand-in. A test that needs a DOM runs in the real one.

The tests under `src/` read their clocks in Amsterdam's time zone, so that a time's text is the same
on every machine.

## What a component gets

`mount(ui, { at, link, toasts })` draws a component inside what the app puts around every one:

- **A router on memory history**, at the address `at`, `/` unless given. It knows every address, so
  a link has its `href`, and a press on one moves the router and loads nothing.
- **What links in text**, `link`: a `linker()` of the settings the test gives. Without it no text
  links.
- **The toasts**, `toasts`, each kind a call the test reads (`newToasts()`), as
  `toasts.showSuccess.mock.calls`.

The setup gives the page the app's stylesheet, its theme and its size, as `main.tsx` starts them but by no shell's word,
and React's strict mode, so a length, a font and a colour are the app's own. What a parent in the app hands down
by another context, the project shown or its Discuss, the test hands down by that context's
provider, around the component ([which ones](#what-a-component-may-be-handed)).

### What the shell gives

**A test has no shell** (D390): its page stands in a frame of Vitest's own, and `frame()` (`src/lib/frame.ts`), by which the
app has its connection, throws. So what a component or a hook needs of [the shell](ui.md#the-shell-around-the-app) it is
given as a value, a function or a `told()` of `pilot-core-frame`, as `useBeat()` is given whether the page is in view.
Neither a made-up connection nor a context that is there for tests stands in for it. What the two do together is a spec's
to show. Three things a person picks or sees there have a helper:

- **`pickSize(4)`** (`src/testing/size.ts`) is a size picked, from 0, 97 %, to 4, 110 %, and `null` for none;
- **`pickEnter({ chat: true })`** (`enter.ts`) is a pick for Enter, written as the shell's page writes it, so that the page
  hears of it;
- **`barAround()`** of `pilot-ui/testing/page-around` is a bar in the page around, with words, a button and a toast, for
  what [a press there](../../../docs/pilot-ui.md#the-page-around-a-frame) closes.

**A component is drawn in the markup its styles are keyed on.** The rules of a timeline's item hold
inside its `<article className="item open">` alone, and a head drawn outside it is laid out as no
person sees it.

`mount()` is awaited and answers with the screen, whose locators read as Playwright's do
(`getByRole`, `getByTestId`), with `css(selector)` beside them for what has no role, text or test
id. One thing differs: a string given to `getByText()`, or as a role's `name`, is the whole text in
its own case, where Playwright takes a part of it in any; `{ exact: false }` asks for that here. An
assertion on a locator, `await expect.element(…)`, is tried again until it holds, for 5 s. A longer
wait is given to it, `expect.element(x, { timeout })`, since the matcher takes none.

**A text is compared whole or searched, by two matchers.** `toHaveTextContent('…')` holds for the
whole text alone, and never for a regular expression. `toMatchTextContent()` takes a part of the text
or a regular expression.

**A second `mount()` in a test draws beside the first**, and both stay on the page. The test unmounts
the first, or draws the second in its place with `screen.rerender()`.

## What is there at once, and what comes

What React draws stands on the page once `mount()`, `screen.rerender()`, `advance()` or a press has
answered. What a frame, a transition, a size's observer or a scroll's event brings comes later, and
later still on a loaded node, so that a value read straight after the act is the one before it:

- **A value that comes is polled**, `await expect.poll(() => boxOf(row).top).toBe(0)`, and what else
  the test reads of that moment is read after it.
- **After a `scrollTo()` the test waits for the `scroll` event**, before it reads what follows the
  scroll and before it draws the page anew.
- **A scroll of the app's own has its event a frame later too**, as a chat's that keeps itself at its
  end. The place it leaves is polled, and before a press that the event may bear on the test waits
  for the next frame as well, `await new Promise((told) => requestAnimationFrame(told))`: a frame
  sends its scroll events before it calls its callbacks.
- **What must not be there yet is read at once**, by a locator's `query()` and a plain `expect()`,
  and over a [stopped clock](#the-clock) where a timer brings it: a polled assertion that something
  is absent holds at its first look, and says nothing of the next moment.
- **What stands for a moment only**, a copy's check or the scrollbar after a scroll, is looked at
  over a stopped clock too, since that moment may be over before the press has answered.

## What no test gets

**A test has no query client, no API client and no stream**, and the app's own toast is out of its
reach too, since [the shell](#what-the-shell-gives) draws that one. An empty query client counts as one (D389), so that
nobody has to judge a use of it and no later test fills it. A component with a hook that reads or
writes therefore does not draw, though the hook may do nothing before a press: `No QueryClient set`
is its error, and the component is first split into a part that fetches and a part that draws, and
the test takes the second. Two guards hold the line:

- **Lint**, by a block of `frontend/eslint.app.config.js` over the test files and `src/testing/`, with
  the library's list of stand-ins in it (`noStandIns` of `pilot-ui/testing/lint`). It refuses an
  import of the query client, of the API's client and hooks, of what follows the channels (`lib/channels`), of the
  providers that fetch and of a request interceptor, `vi.mock()`, `vi.doMock()` and `vi.stubGlobal()`, and anything put in the place
  of `fetch` or `EventSource`. The API's types may be imported: the data is typed by them.
- **The setup**, as a browser test runs, by the library's `failOnFaults()`. A request, a stream or an
  image of an address under `/api/` fails the test, and the error names the address. The suite's
  server answers there with a 501, and takes nothing of the app's own server's settings, whose proxy
  would hand the request to a dev stack that happens to run.

The setup also fails a browser test on anything written with `console.error`, React's warnings
included, on an error no one caught and on a refused promise no one caught. It lets none pass and
has no list of known ones. In Node, lint is the one guard.

**Neither guard is ever weakened**: not switched off for a file, and no address or message let
through. A comment that disables the lint rule needs the operator's approval, as a faked request in
a spec does. A guard in the way of a test says that the component is to be split, or that the test
is Playwright's.

## What a component may be handed

The part of a component that draws takes its data as props and its writes as callbacks. Beside those
a test may hand it a read and a context, each within a bound (D390):

- **A read, as a callback that is the component's own prop**, typed in the component's terms: what it
  asks and what it draws of the answer, not the request and its response, as `foldersOf(environment)`
  would be a picker's. The test answers it with data built by hand, and states what the component does
  with an answer, never what the server would answer.
- **A context the app has for reasons of its own**, which a parent there fills with what it already
  holds: the project shown, or what links in text. The test fills it as that parent does.

**A context made so that tests can fill it is not allowed**, one that answers a lookup by the server's
identity of a thing: a permalink's name, the record of an id. That is a query cache under another
name. Where a component's children fetch, the test takes the parts of the children that draw, and
that the whole comes together is a spec's to show.

## The data

Hand-built data is typed by the API's generated types, through the builders of `src/testing/`:
`item()`, `block()`, `work()` and their like each give the whole thing, with the test's own fields
over it. A schema that changed then fails the type check at the builder, which a cast on the data
would hide. The data is invented, as every fixture's here is.

A builder or a helper that one file needs stays in that file, and one that more need goes into
`src/testing/`, with its area's. A file or an export there that nothing imports fails lint.

## A write

A component's write is a callback, and the test gives it one whose promise it holds, so that the
page stands still on the write's way for as long as the test looks at it, as here with a `Rename`
invented for this page:

```tsx
test('a save on its way disables its button', async () => {
  const write = held();
  const onSave = vi.fn(() => write.promise);
  const screen = await mount(<Rename name="Camping" onSave={onSave} />);
  const save = screen.getByRole('button', { name: 'Save' });
  await save.click();
  await expect.element(save).toBeDisabled();
  write.resolve();
  await expect.element(save).toBeEnabled();
  expect(onSave.mock.calls).toEqual([['Camping']]);
});
```

`write.reject(new Error('…'))` in place of the resolve gives the refused look. Nothing is slowed,
and nothing waits on real time.

**A write still held at the test's end is let go there.** The app has [one press that writes at a
time](../../../docs/pilot-ui.md#the-press-that-writes), for the whole page, and a write left waiting would hold
the presses of the tests after it. A promise a test makes in another way it settles itself, in
`onTestFinished()`.

**A copy is read from its write**: `const copied = copies()` before the press, `await copied.text()`
or `await copied.html()` after it. The clipboard itself, `navigator.clipboard.readText()`, is one for
all the files of a run, and holds what the last of them copied.

## The clock

`stopClock()` stops the app's timers and its date, at the time it is given or at this moment, until
the test's end, and `await advance(ms)` moves them on and draws what that changed. `setDate()` sets
the date while no timer runs, as a phone's suspend does. Nothing else moves the clock: what the test
itself waits for, a press, a polled assertion, a frame, goes by the real time beside it. A threshold
is held from both sides:

```tsx
test('a press’s spinner shows at 333 ms, not before', async () => {
  stopClock();
  const screen = await mount(<BusyIcon busy>idle</BusyIcon>);
  await advance(332);
  expect(screen.css('.spinner').query()).toBeNull();
  await advance(1);
  await expect.element(screen.css('.spinner')).toBeVisible();
});
```

Such a test is [proven](#proving-a-test) with the source's delay doubled and with it halved, and goes
red at both.

**`vi.useFakeTimers()` is not used, and lint refuses it.** Vitest moves a clock of its own on by
itself, and has no setting against it: by 50 ms for every 50 that a click or a hover waits for the
browser, and by 50 at each look of a polled assertion that does not hold yet, so that a test passes a
threshold by looking at it. `stopClock()` stops one Vitest does not know, by `@sinonjs/fake-timers`,
the library Vitest's own is made of. The frames, `performance.now()` and the CSS transitions run on
under it. What measures by `performance.now()`, as the page's beat does the time since its person's
last input, is tested under `stopClock(at, { performance: true })`: that goes by the stopped clock
too, until the test's end, and `setDate()` leaves it where it stands.

## The window, the theme and the media

Every browser test starts on a window of 1280 by 720, in the light theme, its motion reduced as a
spec's is, with nothing in the browser's storage, the focus in the page and the mouse off it. A test
sets what it needs, and nothing has to be put back. What it set is the page's once the call is
awaited, and a component drawn after it stands in it:

- **`page.viewport(390, 844)`** makes the page a phone's. The window is the screen as well, so the phone's
  layout and its size, 107 %, come with it, and a window under 600 px high reads as a phone's too: the query for
  a phone (`usePhone()` of `pilot-ui`) follows it in each of its parts, the device's size among them. A figure
  read from a box is then the page's length times 32/30, as in a spec ([`ui.md`](ui.md#testing-it)).
- **`commands.desktopScreen()`**, of `vitest/browser` as every command here, puts the window, as it
  is, on a desktop's screen, 1920 by 1080, so that a small window there is no phone's by its device,
  until the next `page.viewport()`.
- **`commands.emulateMedia({ colorScheme: 'dark' })`** sets the scheme the page reads, and the theme
  with it.
- **`commands.emulateMedia({ reducedMotion: 'no-preference' })`** lets a transition run.
- **`await hidePage()`** hides the page whole, as a frame of it is with `display: none`, until
  `showPage()` or the test's end. A role is found on it by `includeHidden: true` alone, and what is to
  come meanwhile is drawn by `screen.rerender()`. A scroll made right before it has its event after
  the hiding. `<SaysInView />` (`src/testing/in-view.tsx`) says of where it is drawn whether that is in view, as all that
  goes by `useInView()` has it.
- **`commands.pressAt({ x, y })`** presses the mouse at a place in the window, whichever page stands there, the one around
  the test's own too, which no locator reaches.

**A touch screen is the page's, not a setting**: a test that needs one stands in a
`*.touch.test.tsx`. There the media read a finger for the pointer and no hover, at every size of the
window, and the mouse is there beside it, as in a spec on a phone. `tap()` and `pan()` are the
finger, sent through the browser's own input, and either is over once it has answered. A `tap()`
works on the other page too, whose media stay the mouse's.

One thing is not put back: what a test sets over the browser's own protocol, `cdp()`, lasts for the
other files on its worker too, and the test undoes it, in `onTestFinished()`.

Several styles are compared as `getComputedStyle()` gives them. `toHaveStyle()` on more than one can
answer a plain mismatch with "could not be parsed by the browser", which sends the reader after a
typo that is not there.

## What lasts from one test to the next

- **The setup puts back what it can**, in one place, the library's `startAfresh()`. Before each test
  it takes away what the last one drew, which stood until then, and restores the spies, what the app
  remembers of the browser, its storage, the clipboard's permission, the window, the media, the mouse,
  the focus and the selection. A stopped clock is started, and a held write let go, as its test ends.
- **Any other state of a module lasts for the whole file**: a choice not sent, a tab's scroll, what
  the module read as it loaded. Each test sets what it rests on at its own start, under keys and ids
  of its own, which `own('kept/D1')` gives: the same all through a run of the test, and another in
  the next. A gate that runs a red test again repeats it on the same page
  ([`suites.md`](../../../docs/suites.md#the-tests-that-went-red-run-again-alone)), and one that
  met its own leavings there would be red at each repeat.
- **React gives each warning once a page**, and a file is a page. Of a file's tests that draw the
  same fault the first alone fails, so the file is run again once that one is mended.

## What stays Playwright's

Some things have no counterpart here, and a test of them is a spec:

- **A reload**, and so what a module reads as it loads. A test here can call the function that reads
  it, where the module exports it.
- **Back, Forward and a journey over screens.**
- **The page as it is served**, in the shell's frame, and the production build. The service worker, a push's showing and
  the SharedWorker are [the shell's suite's](../../core/docs/shell-tests.md).
- **The page objects** of `frontend/tests/support/`. A test here addresses one component by its
  roles, its texts and its test ids, not a page.

## Running it

```bash
kc project test --project projects:frontend-unit                                   # whole, as a gate runs it
cexec modern-app sh -c 'cd apps/projects/frontend && pnpm test:unit --project unit'              # one project: unit, browser, touch or tooling
cexec modern-app sh -c 'cd apps/projects/frontend && pnpm test:unit src/lib/links.test.ts'       # one file
cexec modern-app sh -c 'cd apps/projects/frontend && pnpm test:unit src/testing/capabilities.browser.test.tsx -t "The pointer > a link underlines"'   # one test
```

`-t` takes a pattern over a test's describes and its title, joined by ` > `. The `test` verb first
generates the API client, which git ignores and the components import; a direct run in a checkout
that has none needs `pnpm generate:api:build` before it. `pnpm test:unit` brings a changed React library
in first; past that script, as `pnpm vitest run`, a run on an old copy of one stops and says so
([`pilot-ui.md`](../../../docs/pilot-ui.md#the-copy-in-an-app)).

**The suite takes no test suite lock**, though it runs on four workers: it starts no backend and no
database, so it starts at once, whatever else runs on the node. A gate runs it whole, whatever the
phase changed ([`suites.md`](../../../docs/suites.md#the-tests-a-gate-selects)): that takes about a minute and a
half on the four workers.

**In CI it is a stage and a Job of its own**, `Test frontend-unit`, whose Job starts once Playwright's
is over ([`deployment.md`](../../../docs/deployment.md#the-build)): `run-suite --suite frontend-unit` installs the
packages and the browser, generates the API client and runs the tests, its report `frontend-unit.xml`,
with no build of the app, no backend and no database. A test that needs one of those passes here, where the
checkout has them, and fails there.

**The browser has five minutes to start**, `START` in the config, where Vitest gives it one. On a
first run, as each of CI's is, the packages are bundled while the pages open, and on a loaded node
that one minute has been outlasted. A run past it ends red with no test run, on `Failed to connect to
the browser session`.

**No test is retried**, so one that fails at all is red. `test.fails` is not used: the summary then
counts an `expected fail`, a line the run loop's driver does not read as a count.

## Proving a test

A test is seen red before it is trusted: with what it holds broken in the source, it fails, and for
the reason it names. In a checkout that other sessions work in, that is done in a copy, which no
one else's run reads:

```bash
app=/work/PilotApp/apps/projects root=/work/scratch/unit-lab lab=/work/scratch/unit-lab/apps/projects
mkdir -p $lab/backend/tests/fixtures && git init -q $root && git -C $root commit -q --allow-empty -m lab
mkdir -p $root/.kubecoder && cp /work/PilotApp/.kubecoder/project.yaml $root/.kubecoder/
rsync -a --exclude /frontend/test-results $app/frontend $lab/
rsync -a $app/backend/openapi-cache $app/backend/dashboard-states $lab/backend/
rsync -a $app/backend/tests/fixtures/raw $lab/backend/tests/fixtures/
rsync -a --exclude node_modules --exclude test-results /work/PilotApp/libs/react $root/libs/
cat > $lab/frontend/lab.config.ts <<'END'
import { mergeConfig } from 'vitest/config';
import base from './vitest.config';

export default mergeConfig(base, { cacheDir: '.lab-cache', server: { fs: { strict: false } } });
END
cexec modern-app sh -c "cd $lab/frontend && pnpm vitest run --config lab.config.ts src/hooks/use-held.browser.test.tsx"
```

Its packages are the checkout's, copied with it, so that a library changed in the copy is installed
again there alone. It bundles them into a cache of its own and serves files from outside its folder. It
is laid out as the repository is, since some tests read the backend's files beside the frontend's, some
of the tooling's read `.kubecoder/project.yaml` at the root, and the Vite config reads the library in
`libs/react/` and asks git for a commit.

The copy is also where a test is tried on a slow page, by a line at the end of its setup's
`beforeEach`: `await cdp().send('Emulation.setCPUThrottlingRate', { rate: 8 })`.

## Reading a failure

A failure prints the expected and the received value and the line of the source; in the browser, the
steps so far with their times too, and the page as the test failed, its roles and names as a tree
and then its HTML. What it leaves on disk is under `frontend/test-results/unit/`, which git ignores:

- **A screenshot**, in `attachments/failure-screenshots/<file>/`, its path in the output. A test the
  setup failed after its last line, on a `console.error` for one, has none. The file has the test's
  full name, its describes and its title, which together stay under some 200 characters: over about
  230 the failure has a second error, `ENAMETOOLONG`, for the picture that could not be written.
- **Playwright's trace**, in `traces/`, where the run was given `--browser.trace=retain-on-failure`.
  Playwright's own command reads it, with no window:

  ```bash
  cexec modern-app sh -c 'cd apps/projects/frontend && pnpm playwright trace open test-results/unit/traces/<test>.trace.zip && pnpm playwright trace actions'
  ```

- **What a test shot itself** with `page.screenshot()`, in `screenshots/`.

A run of the unit suite clears none of it, so a file there may be an earlier run's: the output's
path is the one to trust. A Playwright run empties `frontend/test-results/`, this folder with it.
