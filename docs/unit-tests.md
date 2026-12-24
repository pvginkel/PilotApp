# The frontend's unit tests

The frontend has two test suites. Playwright's drives the whole app against the backend it boots per
worker ([`ui.md`](ui.md#testing-it)). The unit suite, Vitest's, has no backend and fakes none: a
test calls a function with its arguments, or draws one component with props built by hand in the
test. Which suite a test belongs in is the change discipline's to say
([`change-discipline.md`](change-discipline.md#a-behaviour-is-proven-at-the-lowest-layer-that-can-show-it)).
This page is the unit suite as built: its two projects, what a component gets there and what it
never gets, how a test is written, and how the suite is run and its failures read.

Its settings are `frontend/vitest.config.ts`, and what its tests share stands in
`frontend/src/testing/`:

| File | Holds |
|---|---|
| `mount.tsx` | `mount()`, which draws a component as the app does, and `newToasts()` |
| `setup.browser.ts` | the page a browser test starts on, and what fails one |
| `held.ts` | `held()`, a promise the test settles |
| `clock.ts` | `advance()`, which moves the fake clock on |
| `commands.ts` | what a test asks of Playwright's page, the media among it |
| `touch.ts` | a finger's tap on the page |
| `colours.ts` | an element's colours as the browser computes them, and the contrast between them |
| `timeline.ts`, and a file for each other area | that area's data, invented, by builders, and what its components stand in |
| `listed-tests.ts` | the names a gate lists and runs again ([`slice-test-plan.md`](slice-test-plan.md#the-tests-that-went-red-run-again-alone)) |

`capabilities.browser.test.tsx` there is the suite's own proof: what a browser test can lean on,
each on a piece of the app, and what fails one.

## The two projects

| Project | Takes | Runs in | Is for |
|---|---|---|---|
| `unit` | `src/**/*.test.ts` | Node | logic, called with its arguments |
| `browser` | `src/**/*.browser.test.tsx` | headless Chromium, the build Playwright's suite runs on | a component, drawn with its props, or a hook in one |

**The file's name alone decides its project.** A `*.test.tsx` without the `.browser` is in neither:
no run executes it, and neither the run nor lint says so. The first run of a new file is therefore
read for its count of tests.

**A test file stands beside the module it tests** and takes its name, `src/lib/links.test.ts` beside
`links.ts`. It never stands under `src/routes/`, where the route generator takes every file for a
route, nor under `frontend/tests/`, which is Playwright's folder and whose tests Playwright would
collect.

**There is no jsdom.** The app's modules read `matchMedia` as they load, and its popovers and menus
stand where measured boxes put them. jsdom has neither, and a test over a stand-in for the platform
proves the stand-in. A test that needs a DOM runs in the real one.

Both projects read their clocks in Amsterdam's time zone, so that a time's text is the same on every
machine.

## What a component gets

`mount(ui, { at, link, toasts })` draws a component inside what the app puts around every one:

- **A router on memory history**, at the address `at`, `/` unless given. It knows every address, so
  a link has its `href`, and a press on one moves the router and loads nothing.
- **What links in text**, `link`: a `linker()` of the settings the test gives. Without it no text
  links.
- **The toasts**, `toasts`, each kind a call the test reads (`newToasts()`), as
  `toasts.showSuccess.mock.calls`.

The setup gives the page the app's stylesheet, theme and size as the shell starts them, and React's
strict mode, so a length, a font and a colour are the app's own. What a parent in the app hands down
by another context, the project shown or its Discuss, the test hands down by that context's
provider, around the component.

**A component is drawn in the markup its styles are keyed on.** The rules of a timeline's item hold
inside its `<article className="item open">` alone, and a head drawn outside it is laid out as no
person sees it.

`mount()` is awaited and answers with the screen, whose locators read as Playwright's do
(`getByRole`, `getByTestId`), with `css(selector)` beside them for what has no role, text or test
id. An assertion on one, `await expect.element(…)`, is tried again until it holds, for 5 s. A longer
wait is given to it, `expect.element(x, { timeout })`, since the matcher takes none.

## What no test gets

**A test has no query client, no API client and no stream**, and the app's own toast is out of its
reach too, since that one reads who is signed in. A component that reads or writes for itself so
does not draw: `No QueryClient set` is its error, and the component is split into a part that
fetches and a part that draws, and the test takes the second. Two guards hold the line:

- **Lint**, by a block of `frontend/eslint.app.config.js` over the test files and `src/testing/`. It
  refuses an import of the query client, of the API's client and hooks, of the providers that fetch
  and of a request interceptor, `vi.mock()`, `vi.doMock()` and `vi.stubGlobal()`, and anything put
  in the place of `fetch` or `EventSource`. The API's types may be imported: the data is typed by
  them.
- **The setup**, as a browser test runs. A request, a stream or an image of an address under `/api/`
  fails the test, and the error names the address. The suite's server answers there with a 501, and
  takes nothing of the app's own server's settings, whose proxy would hand the request to a dev
  stack that happens to run.

The setup also fails a browser test on anything written with `console.error`, React's warnings
included, on an error no one caught and on a refused promise no one caught. It lets none pass and
has no list of known ones. In Node, lint is the one guard.

**Neither guard is ever weakened**: not switched off for a file, and no address or message let
through. A comment that disables the lint rule needs the operator's approval, as a faked request in
a spec does. A guard in the way of a test says that the component is to be split, or that the test
is Playwright's.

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

## The clock

`vi.useFakeTimers()` stops the clock, or the parts of it that `toFake` names, and
`await advance(ms)` moves it and draws what that changed.
After a bare `vi.advanceTimersByTime()` React has not drawn yet, and an assertion that something is
not there yet passes though it is wrong. An `afterEach` puts the real clock back with
`vi.useRealTimers()`, so that a test that fails leaves no stopped clock to the next.

**Vitest moves a stopped clock on, too**, 50 ms at a time: all the while a locator's act, a click or
a hover, waits for the browser, which comes to some hundreds of milliseconds, and at each look of a
polled assertion that does not hold yet. Where the time is the test's subject, then, what happens
between two calls of `advance()` is read at once, by a locator's `query()` or `element()` and a
plain `expect()`, and a press is the element's own `click()` or a key, which move nothing.

## The window, the theme and the media

Every browser test starts on a window of 1280 by 720, in the light theme, its motion reduced as a
spec's is, with nothing in the browser's storage and the mouse off the page. A test sets what it
needs, and nothing has to be put back:

- **`page.viewport(390, 844)`** makes the page a phone's. The window is the screen as well, so the
  phone's layout and its size, 107 %, come with it, and a window under 600 px high reads as a
  phone's too. A figure read from a box is then the page's length times 32/30, as in a spec
  ([`ui.md`](ui.md#testing-it)).
- **`commands.emulateMedia({ colorScheme: 'dark' })`** sets the scheme the page reads. The theme
  follows a moment later, so a test waits for it before it reads a colour:
  `await expect.poll(() => document.documentElement.dataset.theme).toBe('dark')`.
- **`commands.emulateMedia({ reducedMotion: 'no-preference' })`** lets a transition run.

Several styles are compared as `getComputedStyle()` gives them. `toHaveStyle()` on more than one can
answer a plain mismatch with "could not be parsed by the browser", which sends the reader after a
typo that is not there.

## What lasts from one test to the next

- **A component stays drawn** after its test until the next one starts, when the setup takes it away
  and then clears the storage.
- **A module's own state lasts for the whole file**: an unsent text, a held press, what it read from
  the browser's storage as it loaded. Each test uses ids and keys of its own.
- **React gives each warning once a page**, and a file is a page. Of a file's tests that draw the
  same fault the first alone fails, so the file is run again once that one is mended.

## What stays Playwright's

Some things have no counterpart here, and a test of them is a spec:

- **A reload**, and so what a module reads as it loads. A test here can call the function that reads
  it, where the module exports it.
- **Back, Forward and a journey over screens.**
- **A touch screen.** The page has a mouse, and its media say so in a phone's window too. `touch.ts`
  sends a finger's tap through the browser's own input, for a test whose subject is the tap.
- **The page as it is served**: the service worker, a push, the SharedWorker, the production build.
- **The page objects** of `frontend/tests/support/`. A test here addresses one component by its
  roles, its texts and its test ids, not a page.

## Running it

```bash
kc project test --project frontend-unit                                            # whole, as a gate runs it
cexec modern-app sh -c 'cd frontend && pnpm test:unit --project unit'              # one project: unit, or browser
cexec modern-app sh -c 'cd frontend && pnpm test:unit src/lib/links.test.ts'       # one file
cexec modern-app sh -c 'cd frontend && pnpm test:unit src/testing/capabilities.browser.test.tsx -t "The clock > stands still"'   # one test
```

`-t` takes a pattern over a test's describes and its title, joined by ` > `. The `test` verb first
generates the API client, which git ignores and the components import; a direct run in a checkout
that has none needs `pnpm generate:api:build` before it.

**The suite takes no test suite lock**, though it runs on four workers: it starts no backend and no
database, so it starts at once, whatever else runs on the node. A gate runs it whole, whatever the
phase changed, since a selection would save seconds alone
([`slice-test-plan.md`](slice-test-plan.md#the-tests-a-phases-gate-runs)). In CI it is part of the
stage `Test frontend`, before Playwright, its report `frontend-unit.xml`
([`ui.md`](ui.md#testing-it)).

**No test is retried**, so one that fails at all is red. `test.fails` is not used: the summary then
counts an `expected fail`, a line the run loop's driver does not read as a count.

## Reading a failure

A failure prints the expected and the received value and the line of the source; in the browser, the
steps so far with their times too, and the page as the test failed, its roles and names as a tree
and then its HTML. What it leaves on disk is under `frontend/test-results/unit/`, which git ignores:

- **A screenshot**, in `attachments/failure-screenshots/<file>/`, its path in the output. A test the
  setup failed after its last line, on a `console.error` for one, has none.
- **Playwright's trace**, in `traces/`, where the run was given `--browser.trace=retain-on-failure`.
  Playwright's own command reads it, with no window:

  ```bash
  cexec modern-app sh -c 'cd frontend && pnpm playwright trace open test-results/unit/traces/<test>.trace.zip && pnpm playwright trace actions'
  ```

- **What a test shot itself** with `page.screenshot()`, in `screenshots/`.

A run of the unit suite clears none of it, so a file there may be an earlier run's: the output's
path is the one to trust. A Playwright run empties `frontend/test-results/`, this folder with it.
