# The suites

The build, the tests and the lint of every component: the gate, whose run it is in a slice, which
tests a gate selects, the halves CI runs, how a test is named, how a session runs a suite itself,
what a red one says, the lock the two large suites share, and what the backend's tests set up and
check at their end.

## The gate

The gate is three verbs, from the root of a repo, each where the repo declares them, and all three
must be green. They run from the root because `kc project` is cwd-bound:

```bash
kc project build
kc project test
kc project lint
```

It covers PilotApp, `../PilotDeploy`, whose `test` reads
`../PilotApp/docs/architecture/architecture.yaml` and so needs this checkout beside it, and a
registry repo a slice changed in `/work/scratch/` (ArgoCDDeploy, Architecture). A slice's run gates
`../PilotProjects`, `../AIWorkflow` and `../KubeCoderConfig` too where the slice reaches them, each
by the verbs its own `.kubecoder/project.yaml` declares.

**A component of an app's is `<app>:<component>`**, `<app>` its folder in `apps/` (D424): today's app has
`projects:backend`, `projects:frontend`, `projects:frontend-unit`, `projects:sidecar`, `projects:collector` and
`projects:codeproxy`, Core has `core:backend`, `core:frontend` and `core:frontend-unit`, and [the fleet's MCP
server](../apps/mcp/docs/server.md) is one component, `mcp:server`. **One with no colon in its name is the
repository's own**: `root`, its scripts, its settings and its pipeline; a library of the top-level `libs/` by
its name, `pilot-dsl`, `pilot-platform`, `pilot-scenario` and `pilot-ui`; and `moves`, [the moves of
data](data-moves.md) from one app to another. **A library in an app's `libs/` is `<app>-libs:<library>`**
(D470), a group beside the app, so that a gate on a change of it runs its own tests and none of the app's:
Core's client package is `core-libs:client` and [its library for an app in a
frame](../apps/core/docs/frame-library.md) `core-libs:frame`, today's app's client package
`projects-libs:client`, and Agents' React library `agents-libs:ui`. What it breaks in an app that uses it is
found by [the build](deployment.md#the-parts-a-build-runs). **`docs` before the colon is a group and no app**
(D440): `docs:core` is `apps/core/docs/`, `docs:mcp` is `apps/mcp/docs/`, `docs:projects` is
`apps/projects/docs/`, `docs:agents` is `apps/agents/docs/`, `docs:root` the repository's `docs/`, and an app's
new `docs/` folder comes with its `docs:<app>`. They have a lint and no test: the check of the links
(`scripts/check-doc-links.py`), over every page of the repository in each, since the pages link to each other
across the folders, the [look for a committed transcript](#the-roots-own-suite), and in `docs:root` also the
check of the [architecture model](deployment.md#the-architecture-model). `root` runs the first too, for
`CLAUDE.md` and `README.md`. `--project` takes one of these names and runs that component's verb alone. The
build's stages, its Jobs and the suites of `run-suite` have names of their own, with no colon: Core's suites are
`core-backend`, `core-frontend-unit` and `core-frontend` there, today's app's `backend`, `frontend-unit` and
`frontend`, the MCP server's `mcp-server`, Core's library's `pilot-core-frame`, Agents' library's
`pilot-agents-ui`, and those of `pilot-platform`, of `pilot-ui` and of `moves` are called as the components are.
`pilot-dsl` and `pilot-scenario`, as the client packages, are no suite of `run-suite`. On this page the backend,
the frontend and Playwright's suite are today's app's, but where Core's are named.

**In a slice's run the gate is the driver's** (D281), and no session runs a green row again to confirm it. When
it runs, and over what, is in the `dev` plugin's `docs/run-loop.md`. In full it runs once, the full test run
before the slice review reads the code. Every other run is on [a selection of the
tests](#the-tests-a-gate-selects), whose green is never taken for a full run's. The build of the push,
`PilotApp/Build-Main`, is the second run of whole suites, those of [each part that what changed asks
for](deployment.md#the-parts-a-build-runs). A session that reads a count reads it off the log of the driver's
run, which the row it is given names, so that a suite that collected nothing is not taken for a green one. A
test log ends on its suite's count: the backend's, the collector's, the root's, Core's backend's, the MCP
server's, the two client packages', the Python libraries' and the moves' `N passed in …`, Playwright's
`N skipped` and `N passed (…)`, Core's frontend's the second, the unit suites' of both frontends
([`unit-tests.md`](../apps/projects/docs/unit-tests.md)) and the three React libraries'
`Test Files  N passed (N)` and `Tests  N passed (N)`, its start and its duration after them, and the sidecar's
and the editors' proxy's a line per package, `ok`, or `?` for one with no tests, as each program's `cmd/` is. No
gate is known red, so a red is the work's own until a run on an earlier commit shows it older. A row that says
`nothing ran` found nothing to run and counts nothing.

**A targeted check runs on one process**: the backend with a plain `uv run pytest <tests>`, Playwright at
`--workers 1`, its config's own count, once `cexec go apps/projects/codeproxy/scripts/build.sh`, from the root,
has built the two programs its worker runs ([the commands](#the-shell-around-todays-page)). It takes no lock
and starts at once. A run expected to take more than about 5 minutes is no targeted check ([the
lock](#the-test-suite-lock)). The unit suites of both frontends and the three React libraries', which never take
the lock, are given the files, or one test ([`unit-tests.md`](../apps/projects/docs/unit-tests.md#running-it)).

## The root's own suite

**The tests of the repository's own scripts, settings and pipeline are a suite of the root's**
(D435), in `scripts/tests/`: those of the scripts in `scripts/`, of the commands in `.aiworkflowrc` and
`.kubecoder/project.yaml`, of what the `Jenkinsfile` runs and pins, and the look through the whole
tree for a committed transcript. It is the component `root`'s `test`, a plain pytest on one process,
on the dev group of the root's `pyproject.toml`. It needs no service, takes no lock and is over in
about two minutes:

```bash
kc project test --project root
cexec modern-app uv run pytest scripts/tests/test_build_parts.py   # a targeted check, from the root
```

It imports nothing from `apps/`, and no app's suite imports from it: where the two hold two sides of
one thing, as the names of [the backend's halves](#the-halves-ci-runs), each holds its own side. It
reads none of the driver's variables, so it runs whole at every gate it is in and lists no reds. The
build runs it in its own pod, in the stage `Test root`, where the root's part runs. The look for a
transcript, `scripts/tests/test_no_transcript_file.py`, has a stage of its own beside it, `Check for
transcripts`, in every build that does any work, since a change to an app alone can add one. The lint
of each docs folder's component runs it too, since [a push of docs
alone](deployment.md#a-push-of-docs-alone) builds nothing that would find one before it is public.

## Core's suites

**Core has three, and each runs whole on one process, in some minutes at most.** `core:backend`'s is a plain
pytest, on databases it makes on the environment's PostgreSQL, over in some two minutes. `core:frontend-unit`'s
is Vitest's, with no backend, over in about one, and `core:frontend`'s is Playwright on a build in test mode,
each worker with a backend of Core's of its own and a tiny app for [the shell's](../apps/core/docs/shell.md)
frames, over in some three. What the last two hold, what a spec has there and how somebody looks at the shell by
hand is on [a page of its own](../apps/core/docs/shell-tests.md).

```bash
kc project test --project core:backend
kc project test --project core:frontend-unit
kc project test --project core:frontend
cexec modern-app sh -c 'cd apps/core/backend && uv run pytest tests/test_database.py'                # a targeted check
cexec modern-app sh -c 'cd apps/core/frontend && pnpm test:unit src/lib/apps.test.ts'
cexec modern-app sh -c 'cd apps/core/frontend && pnpm playwright test tests/shell/frames.spec.ts'    # on the dev server
```

None takes the test suite lock, and none reads the driver's variables: at every gate they are in they run whole,
list no reds and rerun no listed test. A flaky test is not found out either, since none has the detect-flakes
mode. The build runs all three in one Job, in the stage `Test core`, where Playwright retries a red test twice.

## The MCP server's suite

**`mcp:server` has one suite, which runs whole on one process, in some two minutes**: a plain pytest that
runs a real Core and a real Projects, each in the environment that the setup of its backend makes, on
databases it makes on the environment's PostgreSQL ([its page](../apps/mcp/docs/server.md#testing-it)). A
change of either app can turn it red, and no gate runs it for one, so a plan that changes what the server
calls names the component too (D424). The build doesn't run it for a change of an app alone either, but it
does for one of an app's client package ([the parts](deployment.md#the-parts-a-build-runs)).

```bash
kc project test --project mcp:server
cexec modern-app sh -c 'cd apps/mcp/server && uv run pytest tests/tools/test_items.py'   # a targeted check
```

It doesn't take the test suite lock, reads none of the driver's variables and finds out no flaky test. The
build runs it in a Job, in the stage `Test mcp`.

## The client packages' suites

**Core's [client package](../apps/core/docs/client-package.md) and [today's
app's](../apps/projects/docs/client-package.md) have a suite of their own each**, `core-libs:client`'s and
`projects-libs:client`'s: a plain pytest on one process that needs no service and is over in seconds. It
has what the package does by itself. Its calls are tested in the suite of the backend that they lead to.
Neither takes the lock, reads the driver's variables or finds out a flaky test. The build runs them in its
own pod, in the stages `Test core-client` and `Test projects-client`.

## The suites of the libraries and the moves

**`pilot-dsl`, [the block DSL](../apps/projects/docs/block-dsl.md#the-package), and `pilot-scenario`,
[the invented fleet](../apps/projects/docs/collection.md#testing-it), have a suite that needs no
service**, a plain pytest each in `libs/python/<library>/tests/`. The build runs the two in its own pod,
in the stages `Test pilot-dsl` and `Test pilot-scenario`.

**Five more components have a suite that needs more than that pod has**, a PostgreSQL or a browser:

- **`pilot-platform`'s** is that of [the library of the events](events.md#testing-it), in
  `libs/python/pilot-platform/tests/`, a plain pytest on a PostgreSQL. It runs no app.
- **`pilot-ui`'s** is that of [the shared React parts](pilot-ui.md#its-suite), Vitest's, beside the
  code in `libs/react/pilot-ui/src/`: in Node, and in a headless Chromium. It needs no service, and
  runs no app.
- **`agents-libs:ui`'s** is that of [Agents' React
  library](../apps/agents/docs/pilot-agents-ui.md#its-suite), the usage ring's, in the same way.
- **`core-libs:frame`'s** is that of [Core's library for an app in a
  frame](../apps/core/docs/frame-library.md#its-suite), in the same way too. There is no shell in it.
- **`moves`'s** is that of [the moves of data](data-moves.md), in `moves/tests/`, a pytest on a
  PostgreSQL too. The tables it moves between are made by the migrations of both apps, each in the
  environment that the setup of its backend makes, so a change of either app's tables can turn it red.
  The build doesn't run it for a change of an app alone.

Each of the seven runs whole on one process and is over in less than a minute:

```bash
kc project test --project pilot-dsl
kc project test --project pilot-scenario
kc project test --project pilot-platform
kc project test --project pilot-ui
kc project test --project agents-libs:ui
kc project test --project core-libs:frame
kc project test --project moves
cexec modern-app sh -c 'cd libs/python/pilot-platform && uv run pytest tests/events/test_stream.py'   # a targeted check
cexec modern-app sh -c 'cd libs/react/pilot-ui && pnpm test:unit src/measure.browser.test.ts'
```

None takes the test suite lock, reads the driver's variables or finds out a flaky test. The last five have a Job
each in the build: in the stages `Test pilot-platform`, `Test pilot-ui` and `Test moves` of the root's part, in
`Test pilot-agents-ui` of the part of Agents' libraries, and in `Test pilot-core-frame` of that of Core's.

## The Core beside a suite

**Today's backend's suite and Playwright's run a real Core**, in its [test
mode](../apps/core/docs/sign-in.md#the-test-mode), since people sign in there: a test that needs another
app runs that app and no fake of it, and only what is outside Pilot is faked (D426). How a test signs
somebody in is in [`sign-in.md`](../apps/projects/docs/sign-in.md#testing-it).

- **It is a process in Core's own environment**, which `kc project setup` makes, of the component
  `core:backend`, and nothing of Core is imported. Without that environment, or on an old one, no Core
  comes up, and the error says how to make it. In CI `run-suite` installs it for either suite.
- **Each process of the backend's suite has one of its own**, from its first test that needs somebody
  signed in, which waits some seconds for it, and each Playwright worker one from its start
  (`backend/tests/support/core.py`, `frontend/tests/support/core.ts`). So no test meets what another
  process or worker has its Keycloak do. Each has a database of its own on the environment's PostgreSQL.
- **Today's backend signs in to it as itself**, by a client that each such Core's Keycloak is given
  as it starts. A worker's backend follows its Core from the start, as on a stage. Of the backend's
  suite most apps run nothing in the background and have no Core, so a test that is about [the
  following of Core](../apps/projects/docs/core.md#testing-it) starts that itself.
- **A backend test that changes Core's Users, stops Core, or has its Keycloak do other than answer,
  runs a Core of its own**, the fixture `own_core`: the process's Core keeps its Users from test to
  test. A spec uses its worker's, which the next spec has after it: the fixture `auth` has Keycloak
  back at the test's end, and whatever else a spec does to that Core it puts right itself.
- **What it writes** is in a failed spec's attachment `app-services.log`.

## The shell around today's page

**Playwright has today's app in the frame of [the shell](../apps/core/docs/shell.md), Core's page**, with the
real Core behind it, in the gate, in the build and in a targeted check (D426). Nothing stands in for it.

- **The shell comes from a build in every run**, also where the app itself is on its dev server, since a dev
  server of either page for each of four workers wouldn't fit in the container's memory. The run makes that
  build as it starts, in some five seconds, and behind the test suite lock where it takes that
  (`frontend/tests/support/shell.ts`). So a change of Core's page is in the next run, with nothing to build by
  hand. It takes what the setup of `core:frontend` installed, which `run-suite` does for itself in CI. One
  build takes the last one's place, so a second run in the same checkout waits for the first.
- **The address of a worker's pages is the shell's**, and its backend has that as Pilot's. The app's own
  server stands behind it, of its build or the dev one.
- **A spec's `page` is the app's** (`frontend/tests/support/framed-page.ts`). What looks into the page, a
  locator, a script or a wait on one, looks into the frame. The address, Back, the keys, the mouse, the window,
  the requests and the console are the tab's. Every page that a spec opens or waits for is the same, in any
  context.
- **`topPage(page)` is the same tab with the shell's page in it**, for what the shell draws, as the profile
  page, and for a page with no frame: an editor's, an attachment's, Keycloak's form.
- **The test events of the two are apart**: `waitTestEvent(page, …)` hears the app's, and with
  `topPage(page)` the shell's.
- **The address follows a move of the app's a message later.** `expect(page).toHaveURL()` waits by itself, and
  the page's own `goto()`, `reload()`, `goBack()` and `goForward()` come after what the app did. A spec that
  reads the address or the history itself waits for `shellHeard(page)` first, which `historyLength()`
  (`frontend/tests/support/history.ts`) does for it.
- **What the shell has around the app is the fixture `around`**, and whether the app's page hears its server `hearing`
  ([`ui.md`](../apps/projects/docs/ui.md#testing-it)).
- **The guard on the tests' calls** tells the two apart as well, by the frame that a request comes from
  (`frontend/tests/support/route-guard.ts`).

**A targeted check** is a plain run of the spec, once `cexec go apps/projects/codeproxy/scripts/build.sh` has
built the two programs of the workers'. The first line has the app on its dev server, and the second on a build
in test mode, as the gate has it, for several files:

```bash
cexec modern-app sh -c 'cd apps/projects/frontend && pnpm playwright test tests/shell/beat.spec.ts'
cexec modern-app sh -c 'cd apps/projects/frontend && VITE_TEST_MODE=true pnpm build-fast && PLAYWRIGHT_PREVIEW_MODE=true pnpm playwright test tests/chats'
```

**No gate runs these tests for a change of Core's page alone**, and neither does the build, since [a slice runs
the tests of the app that it changes](#the-tests-a-gate-selects). A plan that changes what today's app has of
the shell, as its frame, its address bar, its navigation or a word of
[`pilot-core-frame`](../apps/core/docs/frame-library.md), names the component `projects:frontend` with the
specs that go through it: `tests/shell/`, `tests/people/` and each folder's `@core` test.

## The tests a gate selects

**A phase's gate runs a selection of the backend's and Playwright's tests, and the whole suites run
once a slice in the environment**, at the full test run on the merged tree (D376): `[phase_gate]
selection` in `.aiworkflowrc` turns it on. However small it is, a selection runs on its whole
suite's workers, the backend's on eight processes and Playwright's at four workers, and so takes the
test suite lock and waits for it as a whole run does (D384). A red that no selection held shows
first at that run, after every phase has merged. The operator took that price, and reopens the
choice where more than one slice in three has such a red, which `.aiworkflowrc` says how to count.

The driver sets two variables on the `kc project test` of a phase's gate, each the path of a file:
`DEV_CHANGED_FILES`, the paths the phase changed, and `DEV_NAMED_TESTS`, the tests its code-writers named in
their verdicts, one a line. The backend's and the frontend's `test` verbs then run their selection in place of
the suite. The frontend's unit suite, the collector's, the sidecar's and the editors' proxy's run whole, and so
do [the root's own](#the-roots-own-suite), [Core's three](#cores-suites), [the MCP
server's](#the-mcp-servers-suite), [the client packages'](#the-client-packages-suites) and [the libraries' and
the moves'](#the-suites-of-the-libraries-and-the-moves). A gate on the repository's own files alone, as
`scripts/` or `.aiworkflowrc`, runs the root's suite and no other (D435), and one on a docs folder alone runs no
suite: the lint of its component is all it has (D440).

**What the changed paths select goes by the app they are in**, by its folder:

- **With one under `apps/projects/`**, whichever part of the app it is in, the backend and Playwright
  each select what is listed for them below, and by the changed files outside the app too. A change to
  `codeproxy/` alone selects no spec, but the core opens an editor through the proxy.
- **With none there**, both are empty: a change of another app's or of the repository's own files is
  none of today's app's. Core's is another app's, though these suites run a Core: a plan that wants
  them run on a change of Core's or of a library's names today's components too (D424). The build runs
  them for one of a library that today's app uses, Core's client package, one of the top-level
  `libs/` or `pilot-agents-ui`, and for no other of Core's ([the
  parts](deployment.md#the-parts-a-build-runs)). No change of a React library's selects a spec, so a
  phase that changes a part of one names the specs that draw that part, and one that changes
  `pilot-dsl` or `pilot-scenario` the backend's tests that rest on it.

The named tests are in a selection whatever changed. An empty one passes: the backend's at once, with
no lock, and Playwright's once it has made its build and taken the lock.

**The gates after the full test run select too** (`[doc_gate] selection`), by the same two
variables, `DEV_NAMED_TESTS` empty. A whole run follows them here only where a run takes in an
`origin` that moved, of [the groups that it touched](#what-a-merge-has-tested-again), and never in
the fixes pass. Else what they miss shows first in the push's build, and a red build deploys
nothing. A plain `kc project test` and [a full run by hand](#a-full-run-by-hand) run the whole
suites, and CI's build those of each part it runs.

**The backend's selection** for a change of the app's (`backend/tests/support/select_tests.py`) is:

- the changed test files and the named tests;
- the tests of each changed module, found by name: the folders of `backend/tests/` follow the
  packages of `backend/app/`, and there a test file is a module's where one's name begins with the
  other's, and all of a folder's are where the module's name begins with the folder's. So
  `app/services/job_service.py` has `tests/services/job/`. A module that no test is named after has
  the test files that import it, where they are ten at most. One that more import selects nothing by
  itself;
- all of the package's tests for a file of `backend/packages/<package>/`, `tests/collector/` for one
  of `collector/`, and `tests/migrations/` for one of `backend/alembic/`;
- for a changed file of another kind, the tests whose source names it, and those of a module that
  does; for a folder's `conftest.py`, the folder's tests. `backend/tests/conftest.py` selects
  nothing;
- a fixed set, `FIXED_SET` there: the tests of the models, the schemas, the migrations and the
  utilities, the files at the root of `backend/tests/`, and two that read the app's source. A new
  file at that root is in it, and one that is slow goes into `NOT_IN_FIXED_SET`.

**Playwright's selection** for a change of the app's (`frontend/tests/support/selected-tests.ts`), on
the verb's test-mode build, is the changed specs, the specs whose source names a changed file, those
that import a value from a changed module of `frontend/src/`, the named tests, and the core, the
tests tagged `@core`. Such an import is what a spec words a value by as the page does, as the dashboard's do a figure
(`figure()` of `lib/dashboard/figures.ts`); one of a type alone does not count. Any other changed
module, a page object, a fixture or a setting selects nothing, since most of the suite runs through
each: what tests a change of a screen's code at the gate is the core and the specs the phase changed
or named, beside the unit suite's whole run. The core is one test a spec, its main path, truly end
to end, and none that is slow or flakes; not every spec has one. A new folder of specs needs one:
`tests/support/selected-tests.test.ts` is red while a folder but `infrastructure` has none, and
where a spec has two.

A selection ends with what each part gave, a test that two parts give counted in both, and names
above it the changed test files and the named tests that the tree does not have, which are no error,
and in the backend each other changed file of `backend/` that selected nothing:

```
NOT FOUND tests/services/test_gone.py::test_one - a named test, not in this tree
NO TESTS apps/projects/backend/app/schemas/people.py - a changed file that selects none by itself
🎯 2391 of the backend's tests selected: changed test files 56, changed modules 158, other changed files 146, named tests 7, fixed set 2176.
```

## The halves CI runs

**The build runs the backend's suite in two halves side by side**, each in a Job with a database of
its own ([`deployment.md`](deployment.md#the-build)), by the option `--half 1/2` or `--half 2/2`
(`backend/tests/support/halves.py`). A test's half goes by its name alone, so each test is in exactly
one, a new one too, with no list to keep, and the halves take about as long as each other. A run
without the option, as `kc project test` makes it, is whole. One half as the build runs it, which
takes [the lock](#the-test-suite-lock):

```bash
cexec modern-app sh -c 'cd apps/projects/backend && uv run pytest -n 3 --half 2/2'
```

## A test's name

A test has one name in every list of tests. It begins with its test file's path from the root of the
repository, so it says its app and its suite, and one list can hold the tests of them all. The rest
is what the suite prints, less what moves from run to run:

- **The backend's** is pytest's node id behind `apps/projects/backend/`:
  `apps/projects/backend/tests/services/test_price_service.py::TestPriceAsFamily::test_only_the_models_named_are_given_one`,
  its parameters in brackets behind it, or
  `apps/projects/backend/packages/pilot-collection/tests/test_package.py::…` for a package's.
- **Playwright's** is the spec's path, every describe and the title, joined by ` › `:
  `apps/projects/frontend/tests/shell/beat.spec.ts › A page's beat › beats at once when the project
  it shows changes`. It has no project, line, column or tag.
- **The unit suite's** is the test file's path, every describe and the title, joined by ` > `:
  `apps/projects/frontend/src/lib/links.test.ts > Links in text > an environment name without a
  number links only as “the … environment”`.
- **The root's** is pytest's node id as the suite prints it:
  `scripts/tests/test_build_parts.py::TestNothingToJudge::test_no_difference_runs_everything`.

**A name for a gate**, one a code-writer gives in its verdict's `tests`, may leave out the app's
folder, up to and with `backend/` or `frontend/`: it is then the name as the suite prints it,
`tests/services/test_price_service.py::…`. With another app's folder it finds no test here, and with
a part of the folder, as `frontend/tests/…`, none anywhere. It may stop at the file, at a class or a
describe, or at a test without its parameters, and stands for every test under it. A folder is no
name, nor is a title without its path. Playwright's may also be a line that a run prints for the
test, an attempt's, its failure's heading or the summary's, or the one that `playwright test --list`
prints. A name that finds nothing is a `NOT FOUND` in the gate's log and turns nothing red, so a
wrong one is easily missed. Another suite's name, by its folder or its shape, is no `NOT FOUND`. A
unit test's, one of Core's, of the MCP server's or of a client package's and one of the repository's own
select nothing, since their suites run whole.

## The tests that went red, run again alone

Two more variables of the driver's, read by the same two verbs and by the unit suite's
(`frontend/src/testing/listed-tests.ts`), let it measure a red gate on the tests that failed, on the
tree that was red and on the commit before it, in place of two more full runs. The tests that a red
build of the push lists it measures the same way, where they are few enough to run here
([`slice-delivery.md`](slice-delivery.md#a-red-build)):

- **`DEV_FAILED_TESTS=<file>`**: a run that completes, a whole one or a selection, adds the name of
  each test that went red to the file, one that passed only on a rerun too. Where none did, it
  leaves the file there and adds nothing. A run that broke, by a test file that does not load, a
  failure of Playwright's global setup or a stop, writes nothing, since what it could list is less
  than what is red.
- **`DEV_RERUN_TESTS=<file>`**: the run executes the tests this file lists and no other, each five
  times on one process, and reruns none (D375), so that no red is hidden: a test that fails in any
  of the five keeps the run red and is listed. A name here is a test's whole name, its app's folder
  included. Each suite takes its own and passes over another suite's without a word. One that the
  tree does not have is skipped and named, `SKIPPED <name> - not in this tree`, and so is one that
  begins with neither an app's folder nor `scripts/tests/`, `SKIPPED <name> - under no suite's
  folder`. A run with nothing left to execute passes, so a green one is read by these lines and by
  its count.

A session tells a flaky test from a broken one the same way. The path is absolute, since each verb
runs in its component's folder:

```bash
mkdir -p tmp && echo 'apps/projects/backend/tests/services/test_price_service.py::TestPriceAsFamily::test_only_the_models_named_are_given_one' > tmp/red-tests
DEV_RERUN_TESTS="$PWD/tmp/red-tests" kc project test --project projects:backend   # projects:frontend for a spec's, which builds first, projects:frontend-unit for a unit test's
```

## What a merge has tested again

**After a merge, those of the slice's groups that it touched are tested again, whole, and no other**
(D503). A group is all the components with the same word before the colon in their names, and `root`
is that of those with no colon. A merge touches a group by a change of a file of its own, or of a
library that it uses. The driver goes by that when it makes the full test run again for `origin`'s
commits, and so does a session that [rebased a tree
itself](slice-delivery.md#where-the-session-delivers). The `dev` plugin's `docs/run-tail.md`, *Full
test run*, has the rule whole.

**A group that is left as it was is not green on the merged tree**, and the run names it as not
tested there. What the slice breaks only together with a merge that touched none of its groups shows
first in the push's build, which runs [the part](deployment.md#the-parts-a-build-runs) of each group
that the slice changed. A red build deploys nothing.

**Which libraries a group uses is what `scripts/group-libraries.py` prints**, the command that
`[apps] libraries` in `.aiworkflowrc` names. It reads them from the projects' own files, as the build
does, so no list of them is kept.

- **It has libraries alone** (D502), and no app that a suite only runs. So today's app is not tested
  again for a change of Core's backend, though its suites run a Core. For one of Core's client
  package it is, as is every group that uses that package.
- **An app's own library is in its list where the app uses it**, since the library is in a group
  beside the app's, as `core-libs` is beside `core`.
- **Where there is no answer, no group is spared, and no slice starts**: a run's preflight asks the
  command once. There is none where the command fails, which it does where a project names a path
  with no library at it, and none where git tracks no file of a folder in it.
  `scripts/tests/test_group_libraries.py` holds the answer to the groups, to git's files and to the
  lock files.

## A full run by hand

A session runs suites itself only on a tree the driver ran nothing against, such as one it rebased, and there
for [the groups that the rebase touched](#what-a-merge-has-tested-again): the build and lint verbs, and each
suite once, directly, at its verb's settings, its counts read from that run (D279). The backend runs on eight
processes, Playwright at four workers on the test-mode build
([`ui.md`](../apps/projects/docs/ui.md#testing-it)), once the editors' proxy and the fake editor that its
workers run are built, and the root's own suite, the libraries', the moves', Core's three, the MCP server's, the
two client packages', the frontend's unit suite, the collector, the sidecar and the editors' proxy as their
verbs run them. A `kc project` verb prints its output only on failure, so read its exit code directly and never
through a pipe; a direct run writes its output to a file under `tmp/` and has its exit code read beside it.
`TEST_SUITE_LOCK_WAIT=1` has the backend's and Playwright's wait for the test suite lock
([below](#the-test-suite-lock)), as their verbs do:

```bash
kc project build
kc project lint
mkdir -p tmp/suites
cexec modern-app uv run pytest > tmp/suites/root.log 2>&1; echo "exit $?"; tail -1 tmp/suites/root.log
cexec modern-app sh -c 'cd libs/python/pilot-dsl && uv run pytest' > tmp/suites/pilot-dsl.log 2>&1; echo "exit $?"; tail -1 tmp/suites/pilot-dsl.log
cexec modern-app sh -c 'cd libs/python/pilot-scenario && uv run pytest' > tmp/suites/pilot-scenario.log 2>&1; echo "exit $?"; tail -1 tmp/suites/pilot-scenario.log
cexec modern-app sh -c 'cd libs/python/pilot-platform && uv run pytest' > tmp/suites/pilot-platform.log 2>&1; echo "exit $?"; tail -1 tmp/suites/pilot-platform.log
cexec modern-app sh -c 'cd libs/react/pilot-ui && pnpm test:unit' > tmp/suites/pilot-ui.log 2>&1; echo "exit $?"; tail -5 tmp/suites/pilot-ui.log
cexec modern-app sh -c 'cd apps/agents/libs/ui && pnpm test:unit' > tmp/suites/pilot-agents-ui.log 2>&1; echo "exit $?"; tail -5 tmp/suites/pilot-agents-ui.log
cexec modern-app sh -c 'cd apps/core/libs/frame && pnpm test:unit' > tmp/suites/pilot-core-frame.log 2>&1; echo "exit $?"; tail -5 tmp/suites/pilot-core-frame.log
cexec modern-app sh -c 'cd moves && uv run pytest' > tmp/suites/moves.log 2>&1; echo "exit $?"; tail -1 tmp/suites/moves.log
cexec modern-app sh -c 'cd apps/core/backend && uv run pytest' > tmp/suites/core-backend.log 2>&1; echo "exit $?"; tail -1 tmp/suites/core-backend.log
cexec modern-app sh -c 'cd apps/core/frontend && pnpm generate:api:build && pnpm test:unit' > tmp/suites/core-frontend-unit.log 2>&1; echo "exit $?"; tail -5 tmp/suites/core-frontend-unit.log
cexec modern-app sh -c 'cd apps/core/frontend && VITE_TEST_MODE=true pnpm build-fast && PLAYWRIGHT_PREVIEW_MODE=true pnpm playwright test' > tmp/suites/core-frontend.log 2>&1; echo "exit $?"; tail -4 tmp/suites/core-frontend.log
cexec modern-app sh -c 'cd apps/mcp/server && uv run pytest' > tmp/suites/mcp-server.log 2>&1; echo "exit $?"; tail -1 tmp/suites/mcp-server.log
cexec modern-app sh -c 'cd apps/core/libs/client && uv run pytest' > tmp/suites/core-client.log 2>&1; echo "exit $?"; tail -1 tmp/suites/core-client.log
cexec modern-app sh -c 'cd apps/projects/libs/client && uv run pytest' > tmp/suites/projects-client.log 2>&1; echo "exit $?"; tail -1 tmp/suites/projects-client.log
TEST_SUITE_LOCK_WAIT=1 cexec modern-app sh -c 'cd apps/projects/backend && uv run pytest -n 8' > tmp/suites/backend.log 2>&1; echo "exit $?"; tail -1 tmp/suites/backend.log
cexec modern-app sh -c 'cd apps/projects/collector && uv run pytest' > tmp/suites/collector.log 2>&1; echo "exit $?"; tail -1 tmp/suites/collector.log
cexec go apps/projects/codeproxy/scripts/build.sh; echo "exit $?"
TEST_SUITE_LOCK_WAIT=1 cexec modern-app sh -c 'cd apps/projects/frontend && VITE_TEST_MODE=true pnpm build-fast && PLAYWRIGHT_PREVIEW_MODE=true pnpm playwright test --workers=4' > tmp/suites/frontend.log 2>&1; echo "exit $?"; tail -4 tmp/suites/frontend.log
cexec modern-app sh -c 'cd apps/projects/frontend && pnpm generate:api:build && pnpm test:unit' > tmp/suites/frontend-unit.log 2>&1; echo "exit $?"; tail -5 tmp/suites/frontend-unit.log
cexec go sh -c 'cd apps/projects/sidecar && go test -race ./...'; echo "exit $?"
cexec go sh -c 'cd apps/projects/codeproxy && go test -race ./...'; echo "exit $?"
```

## Flaky tests

The backend's suite and Playwright's run in the detect-flakes mode in every run made here, a targeted
one and a gate's selection included (F122.7): a failing test is rerun twice, and a test that passed
only on a rerun keeps the run red, so a flake is no green. The exception is [the run of a list of
tests alone](#the-tests-that-went-red-run-again-alone), which reruns none. The mode is on wherever the
test suite lock's file is ([below](#the-test-suite-lock)), a run that takes no lock included, so never
in CI, whose Playwright run retries twice and passes on a flake and whose backend run reruns nothing.
The unit suite, the root's, the MCP server's and the libraries' rerun nothing anywhere, so a test of
theirs that fails once is red. Past the cap of 10 failed tests a run, a failing test is not rerun
(`frontend/tests/support/detect-flakes.ts`, `backend/tests/support/detect_flakes.py`). A backend run
of a probe test, of a test made red on purpose, or one sorting reds already known passes `-p
no:rerunfailures`, so each red runs once. For one line per failure it adds `-o addopts="" -rfE
--tb=line --show-capture=no`, and on a run of the whole suite `-n 8`, with `TEST_SUITE_LOCK_WAIT=1`
before its `cexec`. Each of the two outputs names the flaky tests apart from the failed:

- **Playwright's summary** lists the tests that passed only on a rerun under `N flaky` and those
  that failed every attempt under `N failed`. After it, `🔁 The run is red: …` says that a test
  flaked, and `🔁 The cap of 10 failed tests a run was reached: …` names the tests past the cap,
  which failed once and were not rerun.
- **The backend's summary** has a `detect-flakes` section: each failed attempt of a flaky test, its
  traceback and what was captured, as pytest prints a failure and with `| ` before each line, then
  `FLAKY <test> - passed only on a rerun`, `FAILED <test> - failed every attempt` and `NOT RERUN
  <test> - failed once, past the cap`, then the same two lines. Its last line counts the reruns,
  `N rerun`, and counts a flaky test as passed: the exit code, 1, is what says the run is red.

## The test suite lock

**A run expected to take more than about 5 minutes goes behind the test suite lock** (D384), whatever
it runs: the lock is there to manage the load on the node, which a long run on one process adds to as
well. So a targeted check, on one process, is a short one, and a longer run is given its suite's
workers, on which it takes the lock: `-n 8` for the backend, `--workers=4` for Playwright.

A Playwright run on more than one worker, as `kc project test` runs the whole suite, takes the test
suite lock first: one run at a time across the project's environments, which share one node
(`frontend/tests/support/test-suite-lock.ts`); a run at `--workers 1`, the config's own count and
so a plain run of a targeted spec, takes none and starts at once (D321). A backend run on xdist's
workers, `-n 1` among them, takes the same lock before its workers start and holds it until it ends
(`backend/tests/support/suite_lock.py`, D152); a run on one process, a targeted `uv run pytest`,
takes none. The frontend's unit suite takes none either, though it runs on four workers: it starts
no backend and no database, and is over in about a minute and a half. So a `kc project test` takes
the lock twice, once for the backend's suite and once for Playwright's, whether it runs the whole
suites or a gate's selection of them, and so do the direct runs of
[a full run by hand](#a-full-run-by-hand). One that runs a list of tests alone takes none, since it
is on one process.

**A run that finds the lock held stops at once** (D365), having run nothing, and exits with 75: that
is no failure of the slice. Its one line, in the same words in the two suites that take it, says
which run holds the lock and for how long it has, that a targeted check on one process takes no
lock, and how a full gate waits:
`⛔ The test suite lock is held by the run in <environment>, for 6 min (pid 101 on <host>). …`.
A session that wants a few tests, some 5 minutes of them at most, runs those on one process, and
never waits.

**A gate asks to wait**, with `TEST_SUITE_LOCK_WAIT=1` before the `cexec` of its command, which
hands the variable on to the container. The `test` verbs of `.kubecoder/project.yaml` set it, so
`kc project test` waits, and the direct runs above do. The wait has no bound of its own, so a gate
can take its suite's time and another's: size the command's timeout for both, up to the Bash tool's
hour. A run that does not wait needs its own suite's time alone.

A run that waits says so after a second and then every 30 s, in the same words in either suite.
The line names the run that holds the lock then and for how long it has, says how long this run has
waited, and says that a targeted check on one process takes no lock:
`⏳ Waiting for the test suite lock, held by the run in <environment>, for 12 min (pid 101 on <host>). This run has waited 3 min 1 s. …`.
On taking the lock, each run says how long it waited, in the same words in either suite too and
`0 s` included, so that a run's time splits into the wait for the lock and the run:
`🔒 Holding the test suite lock after waiting 3 min 12 s (<file>)`.
`kc project test` prints nothing while it waits, nor when a timeout kills it; the newest
`/tmp/kc/project/test-*.log` has the waiting lines from the start.

## The backend's databases

A backend test process sets itself up once (D373; `backend/tests/conftest_infrastructure.py`): it
builds a template database with the revisions and `post_migration_hook`, puts Pilot's own row into
it, which on a stage comes from Core, makes its other databases as clones of it, and wires `app.api`
once. An app that a test builds binds the functions wired then to its own container, and the next
test has the session's app back. Which database a test is on is its fixture's to say:

- **`session`**, the default: the process's main database, in a transaction that is rolled back.
- **`committed_app`**, for a test whose commits another connection has to see: the one database the
  process keeps for such tests (`backend/tests/worker_database.py`), which each of them finds as a
  fresh clone of the template. After the test the database takes no new connection, those it has are
  ended, and it gets a new name, so that a thread the test left running reaches no later test's
  database. Then it is emptied and the template's rows are put back.
- **`cloned_app`**, for a test that reads a statement's plan: a clone no other test has written to,
  dropped afterwards. Beside other workers that costs a second or more, since a drop asks PostgreSQL
  for a checkpoint, so a test that only needs real commits is on `committed_app`.

`backend/tests/test_conftest_infrastructure.py` compares an emptied database with a fresh clone,
over every table and sequence, so a revision that adds one the emptying misses is red there. The
processes of a run share the sidecar's 50 connections: a test that connects anew in a loop, on many
threads, turns other processes' tests red with `too many clients`.

## What a test's teardown checks

A backend test errors at its teardown where a thread checked out a second connection of a pool
while it held one, the two checkouts' stacks parting in the app's code
(`backend/app/utils/pool_guard.py`). As many such threads at once as the pool holds wait on each
other until its timeout, which the Playwright suite shows only as random 10 s reds. The error names
the function that holds the one while it takes the other: its transaction ends before the other's
opens, or, where it cannot fill the pool, the function is exempt in the guard's module with its
reason. The guard sees the tests on `committed_app`, whose sessions are real; on `session`, every
caller shares the test's one connection. A Playwright test fails the same way, on a nesting
anywhere in its worker's backend, which runs the guard under `POOL_GUARD`: a request's included,
which the backend suite cannot see. The test's own or one a test before it left running, as the
stacks say.

A backend test errors at its teardown, too, where the app sent a statement over 2,000 characters
(`backend/app/utils/statement_cap.py`, D160). A statement is measured as SQLAlchemy compiled it,
before an expanding IN list's ids are filled in, and one sent as text, through `exec_driver_sql`, as
sent. One kept whole over 2,000 carries its own bound beside it in the code,
`.execution_options(max_statement_length=<bound>)`, as the holds query of what Pilot is working on
does ([`round-trip.md`](../apps/projects/docs/round-trip.md)), and fails only over that. The error gives the length, the
bound, where the statement was sent and its text. A statement is the app's where the innermost
frame of the backend's own code that sends it is in `app/` or `pilot_mcp/`: a test's own, a
migration test's read of the schema among them, is let be, and a test that has the app send one on
purpose drains it from the cap the `statement_cap` fixture hands it. A Playwright test fails the
same way on any statement of its worker's backend, which runs the cap under `STATEMENT_CAP`, the
`statementCap` fixture taking what it kept from `POST /api/projects/testing/statement-cap/take`.

**A test of today's app fails, too, where the app crosses [the line between Agents' side and the
rest](../apps/projects/docs/change-rules.md#agents-side-and-the-rest-import-nothing-of-each-other)**: where it
sends a statement with tables of both, or has touched both in one transaction
(`apps/projects/backend/app/utils/line_guard.py`). A backend test errors so at its teardown. On `session` the
guard looks at each statement alone, and on `committed_app` at the transactions as well, and a test's own
statements and a revision's are let be. In a Playwright backend, which runs it under `LINE_GUARD`, all of it is
the app's, and the `lineGuard` fixture takes what it kept from `POST
/api/projects/testing/line-guard/take`. The error names the function: the one that sends the statement, or the
last that has a hand in both of the transaction's.

**A test fails, too, on a request to an address that no route has**, since such a request answers `404`
as a thing that is gone does, and a test that expects a `404`, or looks at no answer, would go on
passing on an address that moved. A backend test errors at its teardown for one that the app took,
by the test client or over HTTP, the test's own or that of a thread a test before it left running
(`backend/tests/support/unrouted_requests.py`). A test that is about such an address takes the fixture
`unrouted_requests` and drains it, `drain()`, or, where the address only holds something that is no id
in an id's place, `expect_no_id("camp")`.

A Playwright test fails at its end for one that a page of its made, and for a request that is not the page's to
make. The app's own page makes those under the screen's address, `/api/projects/ui/`, and no other. The shell's
makes those of Core's screen, [the few that it has of today's
app](../apps/core/docs/shell.md#what-the-shell-has-of-todays-app), and those of the gold bar's button. The fixture
`routeGuard` (`frontend/tests/support/route-guard.ts`) holds each, the service worker's too, to its method and its
path in the committed descriptions, the API's own, `openapi-cache/openapi.json`, and that of Core's screen,
`apps/core/backend/openapi-cache/ui.json`. A spec whose page gets something that is no id in an id's place says so,
`routeGuard.givenForAnId('no-such-chat')`. The guard sees no request of the worker that has [the shell's
stream](../apps/core/docs/channels.md#the-shells-stream). A spec names an address of the API's by `apiPath()`,
`apiParts()` or `isRequestTo()` (`frontend/tests/support/api-routes.ts`), which throw where no route has it, so that
one that says a request was not made cannot pass on an address that is gone.

## A spec red only under load

A Playwright spec red only under load, green alone and on a quiet node, is traced with the
backend's request diagnostics, which the Playwright backends take from the runner's environment
(`frontend/tests/support/process/servers.ts` hands each backend `process.env`) and which are off
unless asked for. Run the spec, or the folder it fails in, with them on and the backend's log on
the console:

```bash
cexec modern-app sh -c 'cd apps/projects/frontend && DIAGNOSTICS_ENABLED=true PLAYWRIGHT_BACKEND_LOG_STREAM=true pnpm playwright test tests/<folder>/<spec>.spec.ts'
```

- **`DIAGNOSTICS_ENABLED=true`** turns on the request timing and query profiling
  (`backend/app/services/diagnostics_service.py`): a request over `DIAGNOSTICS_SLOW_REQUEST_THRESHOLD_MS`
  (default 500) logs `SLOW REQUEST <method> <path>: <total>ms total (<db>ms db, <python>ms python,
  <n> queries)` and its five slowest queries, and a query over `DIAGNOSTICS_SLOW_QUERY_THRESHOLD_MS`
  (default 100) logs `SLOW QUERY (<n>ms): <statement>`, all at WARNING. Lower the thresholds, for
  instance `DIAGNOSTICS_SLOW_QUERY_THRESHOLD_MS=20`, to see what a loaded node stretches without
  crossing the defaults; `DIAGNOSTICS_LOG_ALL_QUERIES=true` logs every query at DEBUG, a flood and a
  last resort.
- **`PLAYWRIGHT_BACKEND_LOG_STREAM=true`** streams each worker's backend output to the console, each
  line prefixed `[worker-<n> backend]`, from its start, where otherwise it reaches only the failed
  test's `backend.log` attachment (`preserveOutput: 'failures-only'` drops a passing test's). The
  suite runner sets it already, so CI's log carries the backend's lines; a run from a session sets
  it itself.

The load is the other half: the slow line appears where the node is loaded, so run it alongside the
suite or another environment's run, and read the line next to the failing test's name in the
console. The worker databases of a run are dropped when it ends.
