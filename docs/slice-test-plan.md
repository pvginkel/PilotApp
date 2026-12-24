# Slice testing strategy

How a slice is proven once its phases are merged. This is the doc `.aiworkflowrc` names as
`test_phase.strategy`: the run loop's test phase is "read this and execute it", and nothing else
names it. Read it top to bottom and do what it says.

## What this phase proves, and what it does not

**Pilot has two stages, and a push deploys to dev** ([`deployment.md`](deployment.md)). A push to
`main` runs the Jenkins job `PilotApp/Build-Main` (the suites, the sidecar's and the collector's
tests, the `pilot`, `pilot-ui`, `pilot-sync` and `pilot-collector` images, pushed as `dev-<n>`),
which, once all of it is green, pins `pilot`, `pilot-ui` and `pilot-collector` for both stages in
`pvginkel/PilotDeploy`'s `main`, from which Argo CD rolls the Application `pilot-dev`: the pod behind
`https://pilot-dev.home`, internal, whose sessions and environments are `kubecoder-dev`'s. A push of
docs or environment configuration alone builds and rolls nothing
([Following a build](slice-test-deployed.md#following-a-build)). Production, `pilot-prd` behind
`https://pilot.ginbov.nl`, which the operator and their wife use, follows PilotDeploy's `prd` branch,
which only `PilotApp/Promote-PRD` moves, and only the operator starts it. So this phase proves the slice **locally first** (the suites, then the dev
stack running here), pushes only what that proved, confirms the rollout on `pilot-dev`, and then
checks `pilot-dev` for what only a deployment can show.

Three things follow:

- **A check may write on dev, and signs in.** `pilot-dev` is the slices' own: no one's work is in
  its database or its fleet. A deployed check signs in through Keycloak's login page as the test
  account, a user of production's realm holding the dev client's `editor` role alone (step 4.6),
  and works the app through the API or the UI as a user does. What it writes is invented, as on the
  dev stack (§2), and stays in dev's database.
- **Nothing checks production.** The test phase never starts `PilotApp/Promote-PRD`, a slice's
  first promotion included: the promotion is the operator's, and the close-out names it as theirs
  ([the operator gate](#the-operator-gate)). Production is only read, to show that the pushes left
  it where it was (step 4.1).
- **The test phase holds the devlock** (D024). `.aiworkflowrc` names a lease, `slices/.devlock.lock`
  in the spec repo, the mount every environment of the project shares. The run loop's driver takes
  it before the test phase starts, keeps it across a findings re-loop, and lets it go once the phase
  is clean and every repo has reached `origin`; it takes it again for the doc phase's push alone.
  While one slice holds it, another slice's test phase waits, so two slices never push, roll and
  check `pilot-dev` at once; the waiting run's log names the holder, from the `dev-holder` note the
  driver writes beside the lease. Nothing in this doc takes or frees it.

What the checks cannot show from here is reported as *not verified*: production after a promotion,
its store included, and YouTrack's deliveries, which reach production alone. On the dev stage a
check delivers a card's change of state through the record's testing route
`POST /api/testing/tracker-events/youtrack` ([`waits.md`](waits.md)). The dev stage's store is wired, and a check that needs it works it
(step 4.7). The KubeCoder controller is wired: what Pilot does with it is proven on two
real turns against `kubecoder-dev` (§2, the fleet's live check), and `pilot-dev` shows that its
backend reaches that controller (step 4.3). A check that needs a work item on the dev stage places
one by repository through the record's testing route `POST /api/testing/projects/<id>/work`
([`projects.md`](projects.md)), whose start makes or takes an environment of Pilot's own on
`kubecoder-dev`, which needs that controller up; where it does not answer, the dev stage's gold bar
reads the controller unreachable, and what the check would prove is *not verified*.

## 0. Preconditions

The driver has ff-merged every code phase into the base branch of every repo the slice touched
(`state.json`'s `bases`). Confirm each code repo's tree is clean (`git status --short`) before
starting. The spec repo (`../PilotAppSpecs`) is in `bases` too but is not checked: the driver keeps
the slice's run files (`log.txt`, `state.json`, `run.lock`, `phases/`, `setup/`, `sweeps/`)
untracked there for the whole run. A dirty code tree here means an earlier phase left something
behind, and that is a finding, not something to tidy away.

Every verb below runs from the repo root, because `kc project` is cwd-bound.

## 1. The suites

The gate is three verbs, from the root of every repo the slice touched, each where it declares
them, and all three must be green:

```bash
kc project build
kc project test
kc project lint
```

**The driver's run is this phase's own** (D281). Just before each round of this phase the driver
runs the gate on the merged tree, every component's verbs one by one, and its dispatch names each
row GREEN or RED. Nothing here runs a green row again to confirm it. No gate is known red, so a RED
row is this slice's failure, a finding. The counts come from that run's logs, so that a suite that
collected nothing is not taken for a green one: one a row in the slice folder's `sweeps/r<N>/`,
`<Repo>_<component>_<verb>.log`, or, for a row the driver took from a phase's gate on the same tree,
the gate's log the row names (`phases/<P>/gate_r<N>.log`). In this repo such a row is a build's or a
lint's: a phase's gate runs [a selection of the tests](#the-tests-a-phases-gate-runs), whose green
stands for no later gate. A test log ends on its suite's count: the backend's and the collector's
`N passed in …`, Playwright's `N skipped` and `N passed (…)`, the frontend's unit suite's
([`unit-tests.md`](unit-tests.md)) `Test Files  N passed (N)` and `Tests  N passed (N)`, its start
and its duration after them, and the sidecar's a line per package, `ok`, or `?` for
`cmd/pilot-sync`, which has no tests. A row that says `nothing ran` found nothing
to run and counts nothing. A repo of the slice the dispatch names no row of has its verbs run here,
from its root.

**After a rebase** ([§3](slice-test-deployed.md#3-push-and-confirm-the-rollout), step 3) the tree is
one nothing has run against, and this phase runs the gate itself: the build and lint verbs, and each
suite once, directly, at its verb's settings, its counts read from that run (D279). The backend runs
on eight processes, Playwright at four workers on the test-mode build ([`ui.md`](ui.md#testing-it)),
the frontend's unit suite, the collector and the sidecar as their verbs run them. A `kc project`
verb prints its output only on failure, so read its exit code directly and never through a pipe; a
direct run writes its output to a file under `tmp/` and has its exit code read beside it.
`TEST_SUITE_LOCK_WAIT=1` has the backend's and Playwright's wait for the test suite lock (below), as
their verbs do:

```bash
kc project build
kc project lint
mkdir -p tmp/suites
TEST_SUITE_LOCK_WAIT=1 cexec modern-app sh -c 'cd backend && uv run pytest -n 8' > tmp/suites/backend.log 2>&1; echo "exit $?"; tail -1 tmp/suites/backend.log
cexec modern-app sh -c 'cd collector && uv run pytest' > tmp/suites/collector.log 2>&1; echo "exit $?"; tail -1 tmp/suites/collector.log
TEST_SUITE_LOCK_WAIT=1 cexec modern-app sh -c 'cd frontend && VITE_TEST_MODE=true pnpm build-fast && PLAYWRIGHT_PREVIEW_MODE=true pnpm playwright test --workers=4' > tmp/suites/frontend.log 2>&1; echo "exit $?"; tail -4 tmp/suites/frontend.log
cexec modern-app sh -c 'cd frontend && pnpm generate:api:build && pnpm test:unit' > tmp/suites/frontend-unit.log 2>&1; echo "exit $?"; tail -5 tmp/suites/frontend-unit.log
cexec go sh -c 'cd sidecar && go test -race ./...'; echo "exit $?"
```

The backend's suite and Playwright's run in the detect-flakes mode in every run a session makes, a
targeted one and a gate's selection included (F122.7): a failing test is rerun twice, and a test
that passed only on a rerun keeps the run red, so a flake is no green, and "All three must be green"
stands. The exception is
[the run of a list of tests alone](#the-tests-that-went-red-run-again-alone), which reruns none. The
mode is on wherever the test suite lock's file is (below), a run that takes no lock included, so
never in CI, whose Playwright run retries twice and passes on a flake and whose backend run reruns
nothing. The unit suite reruns nothing anywhere, so a test of it that fails once is red. Past the
cap of 10 failed tests a run, a failing test is not rerun
(`frontend/tests/support/detect-flakes.ts`, `backend/tests/support/detect_flakes.py`). A backend run
of a probe test, of a test made red on purpose, or one sorting reds already known passes
`-p no:rerunfailures`, so each red runs once. For one line per failure it adds
`-o addopts="" -rfE --tb=line --show-capture=no`, and on a run of the whole suite `-n 8`, with
`TEST_SUITE_LOCK_WAIT=1` before its `cexec`. Each of the two outputs names the flaky tests apart
from the failed:

- **Playwright's summary** lists the tests that passed only on a rerun under `N flaky` and those
  that failed every attempt under `N failed`. After it, `🔁 The run is red: …` says that a test
  flaked, and `🔁 The cap of 10 failed tests a run was reached: …` names the tests past the cap,
  which failed once and were not rerun.
- **The backend's summary** has a `detect-flakes` section: each failed attempt of a flaky test, its
  traceback and what was captured, as pytest prints a failure and with `| ` before each line, then
  `FLAKY <test> - passed only on a rerun`, `FAILED <test> - failed every attempt` and `NOT RERUN
  <test> - failed once, past the cap`, then the same two lines. Its last line counts the reruns,
  `N rerun`, and counts a flaky test as passed: the exit code, 1, is what says the run is red.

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
no backend and no database, and its load on the node is small. So a `kc project test` takes the lock
twice, once for the backend's suite and once for Playwright's, whether it runs the whole suites or a
gate's selection of them, and so do the direct runs after a rebase. One that runs a list of tests
alone takes none, since it is on one process.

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

The other repos the gate covers are `../PilotDeploy`, whose `test` reads
`../PilotApp/docs/architecture/architecture.yaml` and so needs this checkout beside it, and a
registry repo the slice changed in `/work/scratch/` (ArgoCDDeploy, Architecture).

### The tests a phase's gate runs

**A phase's gate runs a selection of the backend's and Playwright's tests, and the whole suites run
once a slice**, at the driver's run on the merged tree (D376): `[phase_gate] selection` in
`.aiworkflowrc` turns it on. However small it is, a selection runs on its whole suite's workers, the
backend's on eight processes and Playwright's at four workers, and so takes the test suite lock and
waits for it as a whole run does (D384). A red that no selection held shows first at
that run, after every phase has merged. The operator took that price, and reopens the choice where
more than one slice in three has such a red, which `.aiworkflowrc` says how to count.

The driver sets two variables on the `kc project test` of a phase's gate, each the path of a file:
`DEV_CHANGED_FILES`, the paths the phase changed, and `DEV_NAMED_TESTS`, the tests its code-writers
named in their verdicts, one a line. The backend's and the frontend's `test` verbs then run their
selection in place of the suite. The frontend's unit suite, the collector's and the sidecar's run
whole.

**The doc phase's gate runs a selection too** (`[doc_gate] selection`), by the same two variables:
`DEV_CHANGED_FILES` then holds what changed since that suite's last full green, and
`DEV_NAMED_TESTS` is empty. No whole run follows it here, so what it misses shows first in CI's
build. A plain `kc project test`, the direct runs after a rebase and CI's build run the whole suites.

**The backend's selection** (`backend/tests/support/select_tests.py`) is:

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
- a fixed set, `FIXED_SET` there: the tests of the models, the schemas, the migrations, the
  utilities, the block DSL and the repository's scripts, the files at the root of `backend/tests/`,
  and two that read the app's source. A new file at that root is in it, and one that is slow goes
  into `NOT_IN_FIXED_SET`.

**Playwright's selection** (`frontend/tests/support/selected-tests.ts`), on the verb's test-mode
build, is the changed specs, the specs whose source names a changed file, those that import a value
from a changed module of `frontend/src/`, the named tests, and the core, the tests tagged `@core`.
An import of a type alone does not count. Any other changed module, a page object, a fixture or a
setting selects nothing, since most of the suite runs through each: what tests a change of a
screen's code at the gate is the core and the specs the phase changed or named, beside the unit
suite's whole run. The core is one test a spec, its main path, truly end to end, and none that is
slow or flakes; not every spec has one. A new folder of specs needs one:
`tests/infrastructure/selected-tests.spec.ts` is red while a folder but `infrastructure` has none,
and where a spec has two.

A selection ends with what each part gave, a test that two parts give counted in both, and names
above it the changed test files and the named tests that the tree does not have, which are no error,
and in the backend each other changed file of `backend/` that selected nothing:

```
NOT FOUND tests/services/test_gone.py::test_one - a named test, not in this tree
NO TESTS backend/app/schemas/people.py - a changed file that selects none by itself
🎯 2391 of the backend's tests selected: changed test files 56, changed modules 158, other changed files 146, named tests 7, fixed set 2176.
```

### A test's name

A test has one name wherever tests are listed or named, the one its suite prints less what moves from
run to run:

- **The backend's** is pytest's node id from `backend/`:
  `tests/services/test_price_service.py::TestPriceAsFamily::test_only_the_models_named_are_given_one`,
  its parameters in brackets behind it, or `packages/pilot-dsl/tests/test_reader.py::…` for a
  package's.
- **Playwright's** is the spec's path from `frontend/`, every describe and the title, joined by ` › `:
  `tests/shell/beat.spec.ts › A page's beat › beats nothing at the handle step`. It has no project,
  line, column or tag.
- **The unit suite's** is the test file's path from `frontend/`, every describe and the title,
  joined by ` > `: `src/lib/links.test.ts > Links in text > an environment name without a number
  links only as “the … environment”`.

**A name for a gate**, one a code-writer gives in its verdict's `tests`, may stop at the file, at a
class or a describe, or at a test without its parameters, and stands for every test under it. A
folder is no name, nor is a title without its path. Playwright's may also be a line that a run
prints for the test, an attempt's, its failure's heading or the summary's, or the one that
`playwright test --list` prints. A name that finds nothing is a `NOT FOUND` in the gate's log and
turns nothing red, so a wrong one is easily missed. A unit test's name selects nothing and is no
`NOT FOUND`, since its suite runs whole.

### The tests that went red, run again alone

Two more variables of the driver's, read by the same two verbs and by the unit suite's
(`frontend/src/testing/listed-tests.ts`), let it measure a red gate on the tests that failed, on the
phase's tree and on the commit before it, in place of two more full runs:

- **`DEV_FAILED_TESTS=<file>`**: a run that completes, a whole one or a selection, adds the name of
  each test that went red to the file, one that passed only on a rerun too. Where none did, it
  leaves the file there and adds nothing. A run that broke, by a test file that does not load, a
  failure of Playwright's global setup or a stop, writes nothing, since what it could list is less
  than what is red.
- **`DEV_RERUN_TESTS=<file>`**: the run executes the tests this file lists and no other, each five
  times on one process, and reruns none (D375), so that no red is hidden: a test that fails in any
  of the five keeps the run red and is listed. A name here is a test's whole name. One that the tree
  does not have is skipped and named, `SKIPPED <name> - not in this tree`, and a run with nothing
  left to execute passes.

A session tells a flaky test from a broken one the same way. The path is absolute, since each verb
runs in its component's folder:

```bash
mkdir -p tmp && echo 'tests/services/test_price_service.py::TestPriceAsFamily::test_only_the_models_named_are_given_one' > tmp/red-tests
DEV_RERUN_TESTS="$PWD/tmp/red-tests" kc project test --project backend   # --project frontend for a spec's, which builds first, frontend-unit for a unit test's
```

### The tests' databases, guards and diagnostics

A backend test process sets itself up once (D373; `backend/tests/conftest_infrastructure.py`): it
builds a template database with the revisions and `post_migration_hook`, makes its other databases
as clones of it, and wires `app.api` once. An app that a test builds binds the functions wired then
to its own container, and the next test has the session's app back. Which database a test is on is
its fixture's to say:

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
does ([`round-trip.md`](round-trip.md)), and fails only over that. The error gives the length, the
bound, where the statement was sent and its text. A statement is the app's where the innermost
frame of the backend's own code that sends it is in `app/` or `pilot_mcp/`: a test's own, a
migration test's read of the schema among them, is let be, and a test that has the app send one on
purpose drains it from the cap the `statement_cap` fixture hands it. A Playwright test fails the
same way on any statement of its worker's backend, which runs the cap under `STATEMENT_CAP`, the
`statementCap` fixture taking what it kept from `POST /api/testing/statement-cap/take`.

A Playwright spec red only under load, green alone and on a quiet node, is traced with the
backend's request diagnostics, which the Playwright backends take from the runner's environment
(`frontend/tests/support/process/servers.ts` hands each backend `process.env`) and which are off
unless asked for. Run the spec, or the folder it fails in, with them on and the backend's log on
the console:

```bash
cexec modern-app sh -c 'cd frontend && DIAGNOSTICS_ENABLED=true PLAYWRIGHT_BACKEND_LOG_STREAM=true pnpm playwright test tests/<folder>/<spec>.spec.ts'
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

## 2. The local live check

The dev stack is the backend (Flask, debug mode) on 3501, which serves the SSE stream too, and the
Vite dev server on 3500, both in the `modern-app` tool container, against the `pilot` database on
the environment's PostgreSQL sidecar. `scripts/dev.py` starts both; it runs until stopped, so start
it in the background under a timeout:

```bash
timeout 900 scripts/dev.py > /tmp/pilot-dev.log 2>&1 &
```

Wait for the two ports with a socket connect, not with `curl` on the SSE stream: it never ends, and
a `curl` against it burns its whole timeout.

```bash
for i in $(seq 1 60); do
  python3 -c "import socket; [socket.create_connection(('localhost', p), 1).close() for p in (3500, 3501)]" 2>/dev/null && break
  sleep 1
done
```

Then the stack's own checks, each expected to answer `200`:

```bash
curl -s -m 10 http://localhost:3501/health/readyz      # "status": "ok": checks.database "ok"
curl -s -m 10 -o /dev/null -w '%{http_code}\n' http://localhost:3500/
curl -s -m 10 http://localhost:3500/api/auth/self      # through the Vite proxy; the dev stack runs without OIDC, as "Local Admin"
```

The frontend is also published at the `frontend` URL `kc env describe` lists
(`https://frontend.<environment id>.home`); a check that needs the page as a browser on another
machine sees it uses that URL.

Then the slice's own checks: every acceptance criterion in `verification.json` that the suites did
not settle and that the stack can show, exercised against it through the API, or through the UI
with Playwright. The data a check writes is invented and goes into this environment's own dev
database, which nothing else reads. A check that wants projects, items and a plan to work on loads
the dev seed first, an invented record ([`record.md`](record.md)); the command recreates the
database from the migrations:

```bash
cexec modern-app sh -c 'cd backend && uv run cli load-test-data --yes-i-am-sure'
```

**The sync's live proof** (D009). A slice that changes the sync, at either end
([`sync.md`](sync.md)), runs its script with the stack up, from the repo root:

```bash
scripts/sync-live-proof.py
```

It builds `pilot-sync` (`cexec go`), loads the dev seed and leaves it loaded, and puts the dev
backend in testing mode for the store: it appends `FLASK_ENV=testing`, a throwaway `SYNC_TOKEN` and
this environment's id as `STORE_ENVIRONMENT_ID` to `backend/.env`, which the backend restarts on.
It then runs the binary as a plain process on a temporary tree, behind a proxy it can cut, and
proves five things: a file edited in the tree reaches the record; a record edit rewrites the file
and is not sent back; the hooks' lock and release answer a clean save, reverted lines and a stray
file, each written inside a hold its release flushes; a
dropped connection reconciles; a `manifest` event reconciles. It prints `PASS <n>.` or `FAIL <n>.`
per step and `5 of 5 passed`, and exits 0 only then. On exit, SIGTERM included, it writes
`backend/.env` back byte for byte and waits for the backend to restart on it. A stack that is not
up fails it at once; a failed run keeps its `/tmp/pilot-sync-proof-*` directory, the binary's log
in it.

**The fleet's live check** (D019). A slice that changes how Pilot works the KubeCoder fleet (the
controller's client, the fleet stream, an environment's create, take, reset, start, stop or delete,
a session's start, send or relay: [`controller.md`](controller.md), [`sessions.md`](sessions.md))
proves it on two real turns against KubeCoder's dev stage, `https://kubecoder-dev.home`, with the
stack up; a check of the slice's own that needs the fleet rides on the same turns. The dev stage is
a KubeCoder instance of its own, not production. The check places two work items of
`pvginkel/KubeCoderTestRepo` by repository, one after the other, through the record's testing route:
for the first, Pilot creates an environment of its own there, a managed one of Pilot's bearer; the
second takes it once it is free and resets it; Pilot's timers then stop it and delete it. The
stopped `pvginkel/KubeCoderTestRepo` environments the controller lists are the operator's: Pilot
takes, resets and deletes only what it created, and the one act it may make on one of the operator's
is the stop that makes room where the node's cap refuses one of its starts
([`controller.md`](controller.md#room-made-at-the-nodes-cap)), which a node below its cap, the
check's precondition, keeps from happening. Its waits come to 56 minutes at most
(the create and the first turn 20, the reset and the second turn 20, the delete timer 10, the rest
6), so a slice that runs it starts the stack with `timeout 4500` rather than `timeout 900`. The node
admits `maxEnvironments` environments that are not exempt (2 on `kubecoder-dev`), and a create or a
reset beyond them is refused `409 admission-blocked`: Pilot then stops one idle environment and makes
it once more, and a second refusal, or nothing to stop, is F125's failed start. The check holds one
at a time, so it needs `runningEnvironments` below `maxEnvironments`. Without the token in this
environment, with the dev controller down, or with its node full, nothing below runs, and everything
it would prove is *not verified*:

```bash
[ -n "$PILOT_DEV_CONTROLLER_TOKEN" ] && echo "token present"
curl -s -m 10 -o /dev/null -w '%{http_code}\n' https://kubecoder-dev.home/readyz     # 200
curl -s -m 15 -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" https://kubecoder-dev.home/capacity |
  python3 -c 'import json, sys; c = json.load(sys.stdin); print(c["runningEnvironments"], "of", c["maxEnvironments"])'   # fewer than the cap
```

Every step keeps what the next one reads in `tmp/fleet/`, since a shell variable does not outlive
its command. A check cut short after step 2 ends with step 8, which deletes what the check created
and only that, before it runs again: step 1's seed recreates the database step 8 finds them in.

1. **The dev backend in testing mode, on the dev controller**, by the switch the sync's live proof
   makes (`scripts/sync-live-proof.py`), not a second one: settings appended to `backend/.env`,
   which the backend restarts on (`backend/scripts/dev-watch.sh`) and whose last line for a key wins
   (python-dotenv), and the file's original bytes written back in step 8, whatever happened before
   it. A step 1 run again before step 8 keeps the copy the first one saved, the only copy of the
   original, and step 8 clears `tmp/fleet/` once the original is back. `FLASK_ENV=testing` opens the
   testing routes. The token is `PILOT_DEV_CONTROLLER_TOKEN`, which this environment projects from
   its secret catalog (`.kubecoder/config.yaml`) and the backend never reads by that name: it goes
   into the file as `CONTROLLER_TOKEN` and is never printed; the backend's start logs its settings
   with the token as `***`. `ENVIRONMENT_STOP_AFTER_SECONDS=60` and
   `ENVIRONMENT_DELETE_AFTER_SECONDS=300` shorten the shutdown timer and the delete timer to fit the
   check; `ENVIRONMENT_IDLE_STOP_AFTER_SECONDS` stays unset, so the stack's idle stop is off (`The
   idle stop is off: …` in its log). A worker's turn end places a job in the store, which needs a
   store: `STORE_ENVIRONMENT_ID=fleet-check-store`, an id no environment of `kubecoder-dev` has, lets
   the job be placed, and its start then fails at the store's read, `not-found`, as the store's
   refresh does at the sweep's first round (`Upkeep rule store-refresh raised`); neither touches the
   fleet. With no store the job's placing refuses, and the worker's turn never ends. The store's
   update is no way to a store here: its create names the store `pilot-store`, which `pilot-dev`'s
   store holds on `kubecoder-dev`, a name the fleet holds once. `CONTROLLER_CA_FILE` stays unset: the `modern-app` container's `REQUESTS_CA_BUNDLE` is the
   system bundle, which holds the homelab root. The dev seed goes in first, for the person the
   check's projects are made by, and the operator's environments of the repository, those no client
   manages, are read with their name, status and `updatedAt` for step 7 to read again. `updatedAt`
   is the later of `createdAt` and its pod's start, so a stopped environment reads its `createdAt`:
   the comparison sees a rename, a delete or one left running, and a start or a reset followed by a
   stop shows in Pilot's log alone:

   ```bash
   cexec modern-app sh -c 'cd backend && uv run cli load-test-data --yes-i-am-sure'
   mkdir -p tmp/fleet && find tmp/fleet -type f ! -name env.orig ! -name no-env -delete
   if [ ! -e tmp/fleet/env.orig ] && [ ! -e tmp/fleet/no-env ]; then
     if [ -e backend/.env ]; then cp backend/.env tmp/fleet/env.orig; else touch tmp/fleet/no-env; fi
   fi
   DB=$(sed -n 's/^DATABASE_URL=postgresql+psycopg:/postgresql:/p' tmp/fleet/env.orig 2>/dev/null | tail -1)
   echo "${DB:-postgresql://postgres:postgres@localhost:5432/pilot}" > tmp/fleet/db
   curl -s -m 15 -G -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" https://kubecoder-dev.home/environments --data-urlencode repo=pvginkel/KubeCoderTestRepo |
     python3 -c 'import json, sys; sys.stdout.writelines(" ".join(str(e[k]) for k in ("envId", "name", "status", "updatedAt")) + "\n" for e in json.load(sys.stdin)["items"] if e["managedBy"] is None)' |
     sort | tee tmp/fleet/operators-before                                             # the operator's, about twelve
   { echo; echo FLASK_ENV=testing; echo CONTROLLER_URL=https://kubecoder-dev.home
     printf 'CONTROLLER_TOKEN=%s\n' "$PILOT_DEV_CONTROLLER_TOKEN"
     echo ENVIRONMENT_STOP_AFTER_SECONDS=60; echo ENVIRONMENT_DELETE_AFTER_SECONDS=300
     echo STORE_ENVIRONMENT_ID=fleet-check-store; } >> backend/.env
   SECONDS=0; until curl -s -m 5 http://localhost:3501/health/readyz | grep -q '"controller"' || [ $SECONDS -ge 90 ]; do sleep 1; done
   curl -s -m 10 http://localhost:3501/health/readyz                                   # checks.controller.status "ok"
   curl -s -m 10 http://localhost:3501/metrics | grep '^pilot_fleet_stream_connected'  # 1.0
   grep 'Fleet stream connected' logs/backend.log | tail -1                            # "<n> environments listed"
   ```

   The `controller` check appears once the backend has restarted with a controller; its `ok` is the
   controller's `/readyz`, which asks for no token. The connect line and the gauge at `1` are what
   show the token works: the fleet consumer's list of the controller's environments is
   authenticated.

2. **Two projects, and the first work item placed by repository.** The record's testing route
   `POST /api/testing/projects` makes two open projects of `ada`'s, each with a slug of its own,
   `project-<12 hex>`, the name its environment takes. The SSE stream is held first, as a browser
   holds it. The record's testing route `POST /api/testing/projects/<id>/work` places a work item in
   the first by repository, as the brain places one: its Work keeps `repo`, and its Session is
   `starting` with no Environment. Once the request commits, its start finds no free environment of
   Pilot's own made from the repository and creates one (`POST /environments`, `managed: true`,
   named the project's slug), commits its row, Pilot's own (`server_created_at`, `repo`), as the
   Session's Environment, and awaits its bring-up; then the headless create in `cwd`, then the
   brief as Turn 1. The route answers the work item's id, its Session's too; the subscribe follows
   its `201`:

   ```bash
   for n in 1 2; do
     curl -s -m 10 -X POST http://localhost:3501/api/testing/projects -H 'Content-Type: application/json' \
       -d '{"members": ["ada"]}' | sed -n 's/.*"id": *"\([^"]*\)".*/\1/p' > tmp/fleet/project-$n
     psql "$(cat tmp/fleet/db)" -Atc "select slug from projects where id = '$(cat tmp/fleet/project-$n)'" | tee tmp/fleet/slug-$n   # project-<12 hex>
   done
   timeout 1500 curl -sN 'http://localhost:3501/api/sse/stream?request_id=fleet-check' > tmp/fleet/sse &
   timeout 30 sh -c 'until grep -q "^event: ready" tmp/fleet/sse; do sleep 0.5; done'
   printf '{"repo": "pvginkel/KubeCoderTestRepo", "cwd": "/work/KubeCoderTestRepo", "title": "Fleet check", "brief": "%s"}' \
     "List the files at the root of this repository, then say in one sentence how many there are." > tmp/fleet/start.json
   curl -s -m 30 -w '\n%{http_code}\n' -X POST "http://localhost:3501/api/testing/projects/$(cat tmp/fleet/project-1)/work" \
     -H 'Content-Type: application/json' -d @tmp/fleet/start.json | tee tmp/fleet/started-1   # {"id": ...} 201
   sed -n 's/.*"id": *"\([^"]*\)".*/\1/p' tmp/fleet/started-1 > tmp/fleet/session-1
   curl -s -m 10 -o /dev/null -w '%{http_code}\n' -X POST "http://localhost:3501/api/sessions/$(cat tmp/fleet/session-1)/stream" \
     -H 'Content-Type: application/json' -d '{"request_id": "fleet-check", "view": "fleet-check"}'   # 204
   ```

   The environment is the Session's as soon as the create has answered, while it still provisions.
   Its row is Pilot's own, and the controller reports it named the first project's slug and managed
   by Pilot's client, its `managedBy`, under which its list, filtered, shows it:

   ```bash
   SID=$(cat tmp/fleet/session-1); SECONDS=0
   until psql "$(cat tmp/fleet/db)" -Atc "select environment_id from sessions where id = '$SID'" | grep -q . || [ $SECONDS -ge 120 ]; do sleep 1; done
   psql "$(cat tmp/fleet/db)" -Atc "select environment_id from sessions where id = '$SID'" | tee tmp/fleet/env-id
   ENV=$(cat tmp/fleet/env-id)
   grep "Created environment $ENV from pvginkel/KubeCoderTestRepo" logs/backend.log
   psql "$(cat tmp/fleet/db)" -Atc "select server_created_at is not null, repo, name from environments where id = '$ENV'"   # t|pvginkel/KubeCoderTestRepo|<slug-1>
   curl -s -m 15 -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV" |
     python3 -c 'import json, sys; e = json.load(sys.stdin); print(e["repo"], e["name"], e["status"], e["managedBy"]); open("tmp/fleet/client", "w").write(e["managedBy"] or "")'
   curl -s -m 15 -G -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" https://kubecoder-dev.home/environments \
     --data-urlencode "managedBy=$(cat tmp/fleet/client)" --data-urlencode repo=pvginkel/KubeCoderTestRepo |
     python3 -c 'import json, sys; print("listed under its client:", open("tmp/fleet/env-id").read().strip() in [e["envId"] for e in json.load(sys.stdin)["items"]])'
   ```

   The controller prints `pvginkel/KubeCoderTestRepo <slug-1> provisioning <client>` (or
   `starting`, or `running` once it is up), the client's name not `None`, and the list `True`. No
   Environment within the 2 minutes, or a Session `failed`, failed the check; its `server` records
   say why (step 5), a `409 admission-blocked` among them if the node filled meanwhile.

3. **The first turn, watched.** The current line, read once a second until the turn has ended. It
   runs as long as the environment's bring-up and the turn, up to 20 minutes, so it goes in the
   background:

   ```bash
   SID=$(cat tmp/fleet/session-1); SECONDS=0
   until psql "$(cat tmp/fleet/db)" -Atc "select state_code, current_line from sessions where id = '$SID'" | tee -a tmp/fleet/lines-1 |
     grep -Eq '^(idle|stopped|failed)\|' || [ $SECONDS -ge 1200 ]; do sleep 1; done
   uniq tmp/fleet/lines-1
   ```

   It moves through `starting` lines whose `text` is `Preparing <slug-1>…` (a `starting` line with
   nothing after the bar before it, while the create has not answered), then `Creating the
   session…`, then `running` with `thinking`, `working` (with the `step` of a tool call) and
   `writing`, and ends `idle|` with nothing after the bar: `current_line` null at the turn's end. A
   Session that ends `failed` failed the check; its `server` records say why (step 5).

4. **Free, then a second fresh start that takes it**, run as soon as step 3 has ended, before step
   5: the delete timer deletes the environment 300 s after it became free, and one deleted before
   the take, a `Deleted environment` line before `took environment`, is the check's own pace, not a
   finding: step 8, then the check again. The turn's end left no Session there `running`,
   `starting`, `held`, `stopped` or `failed`, nor a document its run registered still open, so the
   environment is free, and the delete timer's
   next tick (`SCHEDULER_TICK_SECONDS`, 10) clears its name at the controller and sets its
   `delete_due_at` (`Environment <id> is free: its name cleared, its delete due <iso>`). A file is
   then written on its checkout through the controller's file API, for the reset to clear, and a
   work item of the same repository placed in the second project:

   ```bash
   ENV=$(cat tmp/fleet/env-id); SECONDS=0
   until grep -q "Environment $ENV is free" logs/backend.log || [ $SECONDS -ge 60 ]; do sleep 1; done
   grep "Environment $ENV is free" logs/backend.log
   psql "$(cat tmp/fleet/db)" -Atc "select name = id, delete_due_at is not null, server_started_at is not null, last_state from environments where id = '$ENV'"   # t|t|t|running
   curl -s -m 15 -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV" |
     python3 -c 'import json, sys; print(json.load(sys.stdin)["name"])'                     # None
   printf 'Written before the reset.\n' | curl -s -m 15 -o /dev/null -w '%{http_code}\n' -X PUT --data-binary @- \
     -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV/file?path=/work/KubeCoderTestRepo/pilot-fleet-check.txt"   # 204
   curl -s -m 30 -w '\n%{http_code}\n' -X POST "http://localhost:3501/api/testing/projects/$(cat tmp/fleet/project-2)/work" \
     -H 'Content-Type: application/json' -d @tmp/fleet/start.json | tee tmp/fleet/started-2   # {"id": ...} 201
   sed -n 's/.*"id": *"\([^"]*\)".*/\1/p' tmp/fleet/started-2 > tmp/fleet/session-2
   ```

   The row reads the environment free and one a start takes: its name its id, its delete due, and
   `running` under Pilot's claim, or `t|t|f|stopping` or `t|t|f|stopped` once the shutdown timer has
   stopped it, 60 s after the turn's end; the controller's `name` is `None`. The second start takes
   it, the first of the repository's free ones in the take's order
   ([`controller.md`](controller.md#the-pool)), its claim and its delete cleared, renames it the
   second project's slug and writes `Preparing <slug-2>…`; then it stops it, unless it is stopped,
   waits for its settled `stopped`, resets it (`POST …/reset`) and awaits the bring-up the reset
   ends in, with no start after it:

   ```bash
   SID=$(cat tmp/fleet/session-2); ENV=$(cat tmp/fleet/env-id); SECONDS=0
   until psql "$(cat tmp/fleet/db)" -Atc "select current_line->>'text' from sessions where id = '$SID'" | grep -q '^Preparing' || [ $SECONDS -ge 120 ]; do sleep 1; done
   psql "$(cat tmp/fleet/db)" -Atc "select environment_id = '$ENV', current_line->>'text' from sessions where id = '$SID'"   # t|Preparing <slug-2>…
   grep "Session $SID took environment $ENV" logs/backend.log
   curl -s -m 15 -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV" |
     python3 -c 'import json, sys; e = json.load(sys.stdin); print(e["name"], e["status"])'   # <slug-2> and its status
   ```

   An `f` before the bar, a Session in another environment, is a second create where the take
   belonged, and fails the check.

5. **The first turn's records, read back and seen live.** The records route pages them from `seq`
   1; the SSE stream carried the ones written after the subscribe as `record` frames, and the main
   thread's block starts and text deltas as `partial` frames:

   ```bash
   curl -s -m 10 "http://localhost:3501/api/sessions/$(cat tmp/fleet/session-1)/records?limit=1000" > tmp/fleet/records.json
   python3 - <<'PY'
   import collections, json
   page = json.load(open("tmp/fleet/records.json"))
   records = {r["seq"]: r for r in page["records"]}
   print("records", len(records), "| numbered 1..n:", sorted(records) == list(range(1, len(records) + 1)), "| ended:", page["ended"])
   print("kinds", dict(collections.Counter(r["kind"] for r in records.values())))
   claude = [r for r in records.values() if r["kind"] == "claude"]
   print("raw offsets rising:", [r["raw_offset"] for r in claude] == sorted({r["raw_offset"] for r in claude}))
   print("stream_event lines stored:", sum(isinstance(r["payload"], dict) and r["payload"].get("type") == "stream_event" for r in claude))
   frames = [json.loads(line[6:]) for line in open("tmp/fleet/sse") if line.startswith("data: {")]
   frames = [f["payload"] for f in frames if f.get("type") == "session"]
   live = [f["data"] for f in frames if f["frame"] == "record"]
   seqs = [r["seq"] for r in live]
   print("live records", len(live), "| consecutive to the last:", bool(seqs) and seqs == list(range(seqs[0], max(records) + 1)))
   print("live as read back:", all((r["kind"], r.get("payload")) == (records[r["seq"]]["kind"], records[r["seq"]].get("payload")) for r in live))
   print("partials", sum(f["frame"] == "partial" for f in frames), "| end", sum(f["frame"] == "end" for f in frames))
   PY
   ```

   Every `True`, `ended` false; the kinds `server` (the start's phases), `claude` and one `result`,
   and no `send`, since the brief has no author; no `stream_event` line stored; partials above `0`;
   no `end`, since an `idle` Session's stream goes on.

6. **The second turn, watched, in a tree made anew.** Its current line, as step 3 reads the first's,
   up to 20 minutes for the stop, the reset's bring-up and the turn, in the background:

   ```bash
   SID=$(cat tmp/fleet/session-2); SECONDS=0
   until psql "$(cat tmp/fleet/db)" -Atc "select state_code, current_line from sessions where id = '$SID'" | tee -a tmp/fleet/lines-2 |
     grep -Eq '^(idle|stopped|failed)\|' || [ $SECONDS -ge 1200 ]; do sleep 1; done
   uniq tmp/fleet/lines-2
   ```

   It moves through `Preparing <slug-2>…`, then `Creating the session…`, then `running`, and ends
   `idle|`; a Session that ends `failed` failed the check, its `server` records saying why, a reset
   refused `409 admission-blocked` among them. The log shows the reset made, the database a single
   environment of Pilot's own, and the file step 4 wrote is gone, the checkout cloned again:

   ```bash
   ENV=$(cat tmp/fleet/env-id)
   grep "Reset environment $ENV" logs/backend.log
   psql "$(cat tmp/fleet/db)" -Atc 'select count(*) from environments where server_created_at is not null'   # 1
   curl -s -m 15 -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" \
     "https://kubecoder-dev.home/environments/$ENV/file?path=/work/KubeCoderTestRepo/pilot-fleet-check.txt"   # 404
   ```

7. **Pilot's timers stop the environment, then delete it.** The second turn's end arms the shutdown
   (`Armed the shutdown of environment <id>, due <iso>`), and the delete timer's next tick frees the
   environment again (`Environment <id> is free: …`). The first scheduler tick past the shutdown's
   due stops it (`Stopped environment <id>, due <iso>`), clearing `server_started_at` and
   `stop_due_at`; the first past the delete's due, 300 s after it became free, deletes it (`Deleted
   environment <id>, due <iso>`), its row kept with `last_state` `gone`, which the fleet stream's
   `gone` frame writes again after its `deleting`, and the controller then answers `404`:

   ```bash
   ENV=$(cat tmp/fleet/env-id); SECONDS=0
   until grep -q "Deleted environment $ENV" logs/backend.log || [ $SECONDS -ge 420 ]; do sleep 2; done
   grep -E "(Armed the shutdown of|Stopped|Deleted) environment $ENV|Environment $ENV is free" logs/backend.log
   SECONDS=0
   until [ "$(psql "$(cat tmp/fleet/db)" -Atc "select last_state from environments where id = '$ENV'")" = gone ] &&
     [ "$(curl -s -m 15 -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV")" = 404 ] ||
     [ $SECONDS -ge 120 ]; do sleep 2; done
   psql "$(cat tmp/fleet/db)" -Atc "select last_state, server_started_at, stop_due_at, delete_due_at from environments where id = '$ENV'"   # gone|||
   curl -s -m 15 -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV"   # 404
   ```

   The lines come in that order after the first turn's armed shutdown and free; a `Stopped
   environment` line between those and the take is the shutdown timer's stop of a free one, which
   the take allows. No `Stopped environment` line after the second turn, no `Deleted environment`
   line within the 7 minutes, or a row other than `gone`, fails this step, a finding.

   The operator's environments are read again as step 1 read them, and Pilot's log, which names
   each environment Pilot takes, creates, starts, resets, stops or deletes, searched for their ids:

   ```bash
   curl -s -m 15 -G -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" https://kubecoder-dev.home/environments --data-urlencode repo=pvginkel/KubeCoderTestRepo |
     python3 -c 'import json, sys; sys.stdout.writelines(" ".join(str(e[k]) for k in ("envId", "name", "status", "updatedAt")) + "\n" for e in json.load(sys.stdin)["items"] if e["managedBy"] is None)' |
     sort > tmp/fleet/operators-after
   python3 - <<'PY'
   before, after = (set(open(f"tmp/fleet/operators-{when}")) for when in ("before", "after"))
   log = open("logs/backend.log").read()
   ids = {line.split()[0] for line in before | after}
   print("operator's", len(before), "| changed:", sorted({line.split()[0] for line in before ^ after}))
   print("named in Pilot's log:", sorted(i for i in ids if i in log))
   PY
   ```

   Both lists `[]`. An id the log names fails the check, a finding: Pilot acted on an environment it
   did not create; but for one whose every line in `logs/backend.log` is the room made at the node's
   cap's (`Stopped environment <id> to make room at the node's cap, …`, `Environment <id> is passed
   over: …`), the stop F171.5 rules, which is no finding. One changed that the log does not name was
   changed by someone else, and is no finding: the operator; KubeCoder's own timers, whose pick takes
   only environments no client manages; or `pilot-dev`, whose idle stop stops an operator's
   environment that has stood unused for two hours, and whose own starts make room at the cap.

8. **The backend put back, and what the check created deleted**, whatever happened before:
   `backend/.env`'s original bytes written back and the backend restarted on them, which ends the
   SSE stream and leaves it no controller; then every environment of Pilot's own in the check's
   database (`server_created_at` set, with `tmp/fleet/db` there) that the controller still has and
   reports managed is deleted through it, as cleanup only, never as a step's pass: after a whole run
   it answers `404`. The operator's environments are in neither set, and nothing else is deleted.
   Then the token found in none of the logs and files the check wrote:

   ```bash
   if [ -e tmp/fleet/no-env ]; then rm -f backend/.env; else cp tmp/fleet/env.orig backend/.env && cmp backend/.env tmp/fleet/env.orig && echo "backend/.env restored"; fi
   SECONDS=0; until r=$(curl -s -m 5 http://localhost:3501/health/readyz) && [ -n "$r" ] && ! printf '%s' "$r" | grep -q '"controller"' || [ $SECONDS -ge 90 ]; do sleep 1; done
   echo "$r"                                                                                # no controller check
   psql "$(cat tmp/fleet/db)" -Atc 'select id from environments where server_created_at is not null' | while read -r ENV; do
     code=$(curl -s -m 15 -o tmp/fleet/left.json -w '%{http_code}' -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV")
     if [ "$code" = 200 ] && python3 -c 'import json, sys; sys.exit(not json.load(open("tmp/fleet/left.json"))["managedBy"])'; then
       curl -s -m 15 -o /dev/null -w "$ENV deleted: %{http_code}\n" -X DELETE -H "Authorization: Bearer $PILOT_DEV_CONTROLLER_TOKEN" "https://kubecoder-dev.home/environments/$ENV"
     else echo "$ENV: $code"; fi
   done                                                                                     # "<id>: 404" after a whole run, "<id> deleted: 202" after one cut short
   grep -cF -- "$PILOT_DEV_CONTROLLER_TOKEN" logs/backend.log /tmp/pilot-dev.log tmp/fleet/*   # 0 each
   { [ -e tmp/fleet/no-env ] && [ ! -e backend/.env ]; } || cmp -s backend/.env tmp/fleet/env.orig && rm -rf tmp/fleet && echo "tmp/fleet/ cleared"
   ```

**Stop the stack** from another shell, and confirm it is down:

```bash
scripts/dev.py stop          # prints "dev stack stopped"
python3 -c "import socket; print([p for p in (3500, 3501) if socket.socket().connect_ex(('localhost', p)) == 0])"   # []
cexec modern-app ps -eo pid,ppid,etime,args --no-headers   # read it: no honcho, flask or vite left
```

Never stop it by killing the background job or the `cexec` client: the services run in sessions of
their own in the tool container and keep their ports. Read the process table rather than grepping
it, since the pod is one PID namespace and a `grep` matches its own command line.

To leave the dev database empty for the next slice, recreate it from the migrations:

```bash
cexec modern-app sh -c 'cd backend && uv run cli upgrade-db --recreate --yes-i-am-sure'
```

## 3. Push, and confirm the rollout

Read §3 of [`slice-test-deployed.md`](slice-test-deployed.md#3-push-and-confirm-the-rollout) and execute it
at this point, then go on to §4.

## 4. The deployed checks

Read §4 of [`slice-test-deployed.md`](slice-test-deployed.md#4-the-deployed-checks) and execute it at this point, then
go on to §5.

## 5. Check off `verification.json`

Mark each acceptance criterion with the evidence that settled it: the command run and what it
returned, or the call made and what it answered. A criterion nothing in steps 1–4 exercised has not
passed by inspection. It is either an untested criterion (a finding) or a check this doc is missing.

## Findings

Blocking findings come back as appended phases. Findings below the bar go in the close-out report
for the operator to triage. A check that cannot run at all (no credential, a port already held, a
service unreachable) is reported as *not verified*, never as passed. The phase may end with a
criterion unproven if it says so. It may not end with one assumed.

## The operator gate

The operator's gate is the close-out report, after the run, and the promotion is theirs. A slice
whose push reached `pilot-dev` appends an `action` entry to its close-out that names the promotion
as the operator's: start `PilotApp/Promote-PRD` once dev holds what they want in production, the
PilotDeploy commit that carries the slice and the build `<n>` it pins named in it. Its Consequence:
production goes on running the release before it, and the slice's change is on dev alone. What
production then shows its users is the operator's to see; nothing here signs in to
`https://pilot.ginbov.nl`.

A slice whose change to PilotProjects needs the store reset ends its close-out with an `action`
entry that names the store's update ([`store-update.md`](store-update.md)) on production, which an
agent runs on the operator's standing word (D135, 2026-11-04):

```bash
# Before the promotion: the pod its roll replaces
cexec iac kubectl --context prd -n pilot-prd get pod -l app.kubernetes.io/name=pilot -o name
# After it: that pod gone, then the new one ready
cexec iac kubectl --context prd -n pilot-prd wait --for=delete pod/<old pod> --timeout=30m
cexec iac kubectl --context prd -n pilot-prd rollout status deployment/pilot --timeout=10m
# The update
cexec iac kubectl --kubeconfig ~/.kube/config-prd-write --context prd -n pilot-prd exec deploy/pilot -c backend -- python -m app.cli update-store
```

The first three lines are owed only where a promotion comes first, the pod's name read before it
([`store-update.md`](store-update.md#the-command)). The update holds the store's work, stops, resets
and starts production's store onto PilotProjects' `main`, which carries what the slice pushed,
retries the jobs it stopped and lifts the hold, printing each phase until the lift; while
production's record names no store, it is the switch instead, which creates production's
`pilot-store` ([`store-update.md`](store-update.md#the-switch)). The entry says
how: no PilotApp environment can `exec` into `pilot-prd`, and
PilotApp takes no `kubePrdWrite`, so the agent hands the command to a session in an Ansible
environment, which has production's write, and reads its output back. Where the promotion's action is due too, it comes
after that one, since production's store runs against production's build. Its Consequence:
production's store runs the brain's skills as before the slice.
