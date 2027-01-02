# The shell's tests

[The shell](shell.md) has two suites, both in `apps/core/frontend`: a unit suite with no backend, and Playwright's,
which runs the real shell with a real Core and a tiny app in its frames (D426). What the shell does with today's app
in the frame is [that app's suite](../../../docs/suites.md#the-shell-around-todays-page)'s, which has this shell.
Which of the two a test belongs in is the change discipline's to say
([`change-discipline.md`](../../../docs/change-discipline.md#a-behaviour-is-proven-at-the-lowest-layer-that-can-show-it)).
How long they take and when a gate runs them is in [`suites.md`](../../../docs/suites.md#cores-suites).

A path here that begins with `src/`, `tests/` or `scripts/` counts from `apps/core/frontend/`, and one that
begins with `backend/` from `apps/core/`.

## Looking at the shell

```bash
cexec modern-app sh -c 'cd apps/core/frontend && pnpm by-hand'
```

**One command starts the shell with a Core and the tiny app**, as a worker of the browser suite has them
(`tests/support/by-hand.ts`), on free ports and a database of its own, and says where the shell is. Whoever
fills in [the form of its sign-in](sign-in.md#the-test-mode) is who they say, and needs the role `editor`. It
stands until Ctrl+C, and leaves nothing behind. The shell with today's app in it is [the dev
stack's](../../../docs/slice-test-plan.md#the-dev-stack), where nobody signs in.

## The unit suite

```bash
kc project test --project core:frontend-unit
cexec modern-app sh -c 'cd apps/core/frontend && pnpm test:unit src/lib/apps.test.ts'   # a targeted check
```

It is Vitest's: `*.test.ts` in Node, and in headless Chromium `*.browser.test.tsx` on a page with a mouse and
`*.touch.test.tsx` on one with a touch screen, each beside the module that it tests. Under `tests/` a
`*.test.ts` is this suite's too, for the suites' own tools, and a `*.spec.ts` is Playwright's. It runs on one
worker and takes no lock.

**What no test gets and how one is written is as in [today's frontend's
suite](../../projects/docs/unit-tests.md).** Of its own it has:

- **A component is drawn by `render()` of `vitest-browser-react`.** Nothing that the tests draw needs a router
  or the toasts' context, so there is no `mount()`.
- **Its page** starts on a window of 1280 by 720, in the light theme and at no size picked, with nothing in the
  browser's storage (`src/testing/setup.browser.ts`). `src/testing/tester.html` has the head of `index.html`, in
  which the colours of a phone's browser bar stand. A module that keeps a state of its own over the tests puts
  it back there.
- **`src/testing/`** has `person()` and `newcomer()` (`people.ts`), the conditions of the gold bar
  (`conditions.ts`), and `AppPage`, a plain page in a frame for a test of what the shell does about one
  (`app-page.tsx`).
- **What the shell has of today's app** has its unit tests in `src/exceptions/`, beside it.
- **No test takes what fetches or has the stream.** Beside the query client, the API's client and the providers,
  lint refuses `src/lib/event-stream.ts`, `src/lib/stream/core-stream.ts` and the worker
  (`eslint.app.config.js`).

What the library for a frame does by itself is in [its own suite](frame-library.md#its-suite).

## The browser suite

```bash
kc project test --project core:frontend
cexec modern-app sh -c 'cd apps/core/frontend && pnpm playwright test tests/shell/frames.spec.ts'   # on the dev server
```

**Each worker has three processes of its own**: a Core with a database of its own, whose sign-in is on, a Vite
server with the shell, and the tiny app's program. The gate runs the suite on a production build in test mode,
and a targeted check on the dev server. On the build alone the page has its stream from [the worker that a
browser's tabs share](channels.md#the-shells-stream), and a test that needs that is skipped on the dev server.
`withoutSharedWorker()` (`tests/support/shared-worker.ts`) has the stream in the page on the build too.

**The page server is not in it.** The image that the suite runs in has no nginx, so Core's configuration of it
is held as text, by `tests/nginx.spec.ts`. In its place Vite passes the apps' pages, what they have [outside the
shell](shell.md#the-list-of-the-apps) and their APIs on to the tiny app's program, by `APPS_URL`
(`vite-proxy-extensions.ts`). The web sockets of the pages go along.

**A browser in its full build** is for what the headless one doesn't have: a push shows there, and a page is kept for
Back. Such a test asks for it by `test.use({ channel: 'chromium' })`, and the suites' install brings it.

### The tiny app

**One page is every app of the suite's list**, the harbour and the lighthouse of `tests/tiny-app/apps.json`, so
that there is more than one and each can go wrong by itself. In test mode that list stands in the place of [the
shell's own](shell.md#the-list-of-the-apps) (`vite-apps-list.ts`), and the Core of a worker is started
with it, by `TESTING_APPS_LIST` of `backend/scripts/testing-server.sh`. No setting of Core's own names another
list, and nothing of the tiny app is in a build outside test mode.

**A build in test mode with the shell's own list is for an app's suite**, which has that app in the real shell:
`pnpm build:own-apps` makes it, in `node_modules/.tmp/own-apps`, beside the `dist/` that this suite is served from. A
preview with `TEST_MODE_APPS=own` serves it, and `tests/infrastructure/own-apps.spec.ts` holds the two apart.

**The harbour has a backend**, the tiny app of [Core's own suite](channels.md#testing-it), which sends events,
badges and conditions as another app does. `backend/tests/support/tiny_site.py` runs it, serves both apps' page,
and is told by the specs how each answers: `well`, `not`, `late`, `halfway` where its page comes at once and
what that page loads is late, `unchecked` where it can't check a sign-in yet, `refusing` where it takes
nobody's, and `strangely` where its page speaks another version. The harbour also has a picture behind a sign-in,
`/api/harbour/ui/chart`, and a page outside the shell, `/radar/`. An old address of one of its charts,
`/harbour#chart/<name>`, is written anew by its page, as today's app does with its own.

**Nothing of today's app runs there**, so each of [the shell's calls to it](shell.md#what-the-shell-has-of-todays-app)
finds nothing. `apps.answers('projects', 'not')`, or `'late'`, has it away, for `tests/shell/no-projects.spec.ts`.
What the ring, the switch and this browser's notifications do with that app is shown by [its own
suite](../../../docs/suites.md#the-shell-around-todays-page).

### What a spec has

| Fixture | What it does |
|---|---|
| `people` | `signIn()` signs somebody new in who has a handle, `firstSignIn()` one who has none, and `signInRanOut()` has an access token run out |
| `shell` | `open(path)` opens the page and waits until the person is read; `hasReadWhatStands()` until the page has read the dots and the gold bar for the second time. And the parts of the shell |
| `apps` | the two frames, `harbour` and `lighthouse`, and the navigation. `areAt(app, href)` waits until the address bar, the frame that shows and the app agree. `answers()` says how an app answers, `release()` gives its page a newer version, and the harbour writes a line in a log (`write()`), has a message for somebody or weather for everybody, and rolls (`roll()`) |
| `outage` | `drop()` ends every page's stream and `silence()` has them say nothing more, until the spec's end at the latest |
| `pageServer` | `release()` has the page server name a newer version of the shell |
| `handleStep`, `profile` | the two pages of the shell's own |
| `device` | the page as its device: `controlled()` waits for the service worker, `worker()` gives it, in which a spec calls what it does at a tap, since no test can make one. `deliver(push)` hands it a push, and `notifications()` and `tags()` say what stands there. `hasSubscription(endpoint)` has the browser say that it has a push subscription, for no push service can be had headless |
| `auth` | the worker's Core and its Keycloak, `keycloakAway()` and `endSignIns()` among it. Away with `{ silent: true }`, Keycloak answers Core not at all |

`startSecondCore()` (`tests/support/second-core.ts`) gives a test a Core and a shell of its own beside the
worker's, with settings of its own, as `STAGE`.

**To mind:**

- **The sign-in is on**, so a spec signs somebody in before it opens the page.
- **The page reads the dots and the gold bar twice as it opens.** A spec that counts the page's calls, or has
  the sign-in run out under it, waits for `hasReadWhatStands()` first.
- **A headless browser never hides a page or puts it to sleep.** A spec stops the page's clock, moves its date
  and gives the browser's word itself. It stops the clock by `stopClock` (`tests/support/clock.ts`), which holds
  the date first: Playwright refuses to stop a clock at a date that the page is past by the time it hears of it.
  The worker that the tabs share has a clock of its own, which is waited for.
- **The stream is always open**, so `waitForLoadState('networkidle')` never comes.
- **A reload that is held back says why**, in the ui state `shell.reload`, whose `metadata` is `{ of, held }`:
  `of` the page or the app's name, `held` `words`, `saving` or `focus`.
- **A key sent right behind the closing of something of the shell's can come before the frame has the focus**,
  which the shell gives it a moment later. `harbourHasTheFocus` in `tests/shell/keys.spec.ts` waits for it, and
  `focusIsGiven` there for that moment alone, where [a part of the bar has it
  again](shell.md#the-focus-the-keys-and-the-presses).
