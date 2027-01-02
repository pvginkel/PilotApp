# Change discipline

The rules every code change in this repo obeys. This is the doc `.aiworkflowrc` names as
`design_philosophy`: it is handed to every `code-writer`, `code-reviewer`, `plan-writer` and
`plan-reviewer` the pipeline dispatches, and it is what a reviewer cites when sending work back.

The design is not here. It is the design record in the spec repo, `../PilotAppSpecs/design/`, which
is private; start at its README. As the code that builds it lands, the design as built goes into
topic docs, an app's in its own `docs/`, `apps/core/docs/` for Core, `apps/mcp/docs/` for the fleet's
MCP server and `apps/projects/docs/` for today's app, and those on the whole repository beside this
one.

**These rules are every app's. An app has rules of its own beside them, on a page of its own, and
they bind as these do.** Today's app's are in
[`change-rules.md`](../apps/projects/docs/change-rules.md): the jobs its server has, its projection,
its engine and its ids, where a route of its API stands, its surfaces and who is written against
them, and that the dashboard's code and the main app's import nothing of each other, nor Agents'
side of it and the rest. Whoever plans, writes or reviews a change under `apps/projects/` reads that
page with this one.

## The design record is binding

- **`features.md` is the version-1 scope**, on the pages of `features/` that it indexes. Once the
  operator signs it off, version 1 is built from that list without coming back for scope. A feature
  that is not on it, or one it lists under *Decided out*, is not built, and neither is the
  groundwork for one because it looked cheap while passing: it is a question for the operator.
- **A planning ruling that splits a feature names each part where it went.** A ruling that gives
  part of a feature, `F<n>'s <aspect>`, to another slice adds that part to the other row's Features
  cell in `implementation-plan.md` §3 in the same commit as the ruling, the feature ledger's rows
  moving with it (the plan's §6). The plan review lists every feature a ruling split and checks
  each cell: a part missing from the other row's cell leaves the feature under this slice alone,
  where the ledger and its check read it as built whole.
- **The rulings are decisions, not suggestions**: `understanding.md` §2, `feed-model.md`,
  `tech-design-options.md` §7 and `ui-conventions.md` with the pages of `ui-conventions/` that it
  indexes; the rows of the spec repo's `decisions.md`, which win where they disagree with those. A
  plan or an implementation that disagrees with one is wrong, however convenient.
- **Its technical choices are suggestions, not rulings** (D018). How the design record and the
  mockup build a feature, a transport, a library, a component's shape or a split between
  processes, is weighed on its merits at planning and implementation, and changed where another
  design is better. What binds is the scope and the rulings above; a reviewer sends a departure
  from a technical choice back on its merits, never for departing.
- **An open item is the operator's to rule.** `understanding.md` §5 is the one open list. A slice
  that meets one of its items stops and asks; it does not settle the question in code.

## The mockup is the screens

The React app is the mockup in `../PilotAppSpecs/design/mockup/`, converted: its layout, its
controls and its styling carry over as they are, and the pages of `ui-conventions/`, which
`ui-conventions.md` indexes, hold the rulings on what shows and what a control does. No styling rule
is written down anywhere else; where the mockup and a habit of this template disagree, the mockup
wins. Where the mockup and the design record disagree, the record wins: the mockup is the older of
the two. How the mockup's code builds a screen is a technical choice, a suggestion like the design's
(D018).

## The server decides when; the brain decides what

The judgment, which is how to route a finding, what counts as impact and where work runs, is the
brain's: a headless Claude Code session in the store environment, whose skills live in
`pvginkel/PilotProjects`. A server's own jobs are deterministic: today's app's are listed in
[`change-rules.md`](../apps/projects/docs/change-rules.md#the-servers-own-jobs). A change that moves
judgment into a server is the wrong change, however convenient.

## PostgreSQL is the one record

Everything Pilot owns, the content of every document included, lives in PostgreSQL. No data lives in
Git, and no state that matters lives only in a process's memory. Today's app has rules of its own on
the record's projection in the store environment, on the engine that keeps it and on the record's ids
([`change-rules.md`](../apps/projects/docs/change-rules.md#the-projection-the-engine-and-the-ids)).

**Each app has a database of its own, and none reads another's.** It gets another app's data by a call,
or keeps a copy that follows that app's [events](events.md) where it would have to ask again and again
(D466). Data that changes owner goes over once on each stage, by [a script that is no
app's](data-moves.md), while neither app runs (D499).

## The surfaces are contracts

An app's surfaces are what other code is written against: today's app's, and who is written against
them, are in [`change-rules.md`](../apps/projects/docs/change-rules.md#the-surfaces). So a change to
any of them is deliberate:

- A test pins each surface, so a change to it is a visible diff in the slice that makes it, never a
  side effect.
- A slice that changes a surface says so in its close-out report, because what depends on it lives
  in another repo and has to follow.

Behind the surfaces, internal interfaces change cleanly: change the code and fix the callers, with
no shim, adapter or compatibility parameter.

## What an app takes from outside its folder

**An app takes libraries from outside its own folder, and nothing else.** A library is a project,
with a `pyproject.toml` or a `package.json`, in the top-level `libs/` or in the `libs/` of an app,
`apps/<app>/libs/`. Whatever else is in an app's folder is that app's alone, a package under its
`backend/` too.

- **Which libraries it may take:** those of the top-level `libs/`,
  [`pilot-dsl`](../apps/projects/docs/block-dsl.md#the-package), [`pilot-platform`](events.md),
  [`pilot-scenario`](../apps/projects/docs/collection.md#testing-it) and [`pilot-ui`](pilot-ui.md), its own, as
  Core's page takes [`pilot-core-frame`](../apps/core/docs/frame-library.md), and those of the apps that it
  depends on by its line in `apps/dependencies.toml`, as today's app takes Core's client package and that same library
  for its frame. Each app has a line there, and no app depends on
  itself through others. A library is held to its own folder in the same way, and a top-level one takes from no
  app.
- **How it takes one:** by the library's name, never by a path into its folder, and only where the
  project that imports it names it, with the path to it, in its own `pyproject.toml` or
  `package.json`. The build reads there which apps to test when a library changes
  ([`deployment.md`](deployment.md#the-parts-a-build-runs)), so a use that no file names would leave
  an app untested.
- **What an image copies** is from the app's folder and the libraries that the app uses, since a
  change anywhere else has no build make the image again.

`kc project lint` holds it (`scripts/check-app-imports.py`), that of each component of an app's on
its own folder and the root's on the whole repository. It reads Python, TypeScript, stylesheets and
pages, the settings where an alias or a search path is set, symbolic links and Dockerfiles, and its
head lists what it refuses, such as Python that changes its search path or loads code by a path. A
file that a program opens is no import, so a test may read one of another folder, no shell script is
read, and no docs folder.

**An exception is one folder that takes one library more**, by a line in the table `[exceptions]` of
`apps/dependencies.toml`. There is one: `apps/core/frontend/src/exceptions/`, the one place in Core's
page with [code that knows of another app](../apps/core/docs/shell.md#what-the-shell-has-of-todays-app), takes
`pilot-agents-ui`, [Agents' React library](../apps/agents/docs/pilot-agents-ui.md). The lint
refuses that library anywhere else in Core, and any other app's library in that folder. Core still
counts as an app that depends on no other, so Agents may come to depend on it.

Within today's app two parts that are to become apps are kept apart from the rest too, each by a
rule of its own: [the
dashboard](../apps/projects/docs/change-rules.md#the-dashboard-and-the-main-app-import-nothing-of-each-other)
and [Agents'
side](../apps/projects/docs/change-rules.md#agents-side-and-the-rest-import-nothing-of-each-other),
with its tables in a schema of their own.

## The template is generated code

An app's `backend/` and `frontend/` are generated from ModernAppTemplate; `CLAUDE.md` says which
files are the template's and where app code goes instead. App behaviour never goes into a
template-owned file. Template-owned code is improved, though, and in this repo (D018): what the
template gets wrong, or does less well than the work needs, is changed here, with no need to stay
backwards compatible, in its own commit that says so, so that a `copier update` merges it
knowingly, and an agent merges it into ModernAppTemplate. The template family itself is not edited
from here.

The root follows no template (D425). Its files, the `Jenkinsfile`, the dev stack and the test runner
among them, are PilotApp's own and are changed as any other.

## No tombstones

Delete replaced code completely: no "moved to X" comments, forwarding stubs, deprecated aliases,
commented-out blocks or helpers kept in case they come back. The same holds for prose: when a
convention changes, rewrite the doc rather than appending a note that the old rule no longer holds.

## Validate at the boundary, nowhere else

No `try`/`except` that swallows an error, no silent fallback, no retry without an observed failure
to point at, no cache without a measured cost, and no guard for a condition the types already rule
out. A read whose server time, measured, is over about 500 ms is cached server-side: in the
process, keyed by its project and dropped on its `project_changed`, on disk only where several
worker processes must share it, never in Redis (D161). No cache holds what Pilot is working on, so
no read that carries it is cached whole (D162).

The boundaries are where checking is the feature: tool and endpoint input, a document the brain or a
worker session wrote (the block DSL and its front matter, the ownership of an `answer:` line), and
what the sidecar reports. An error in what an agent wrote is reported back to the agents writing
that project, so it is fixed; an input validated at the boundary is not checked again further in.

## Testability is critical

Every change ships with a test. A feature without one is incomplete, and "verified by hand" is no
substitute: the point of a test is that it runs again next time.

`kc project test` is hermetic. It reaches no KubeCoder controller, no push service, no collector, no Claude
session, no YouTrack and no GitHub: the server's jobs are tested against a fake controller, a fake sidecar and a
fake push service, a conversation's reading against a fake collector, the editors' proxy against a fake editor,
the block DSL as a pure library, and today's app's UI in two suites, its logic and its components in the
frontend's unit suite ([`unit-tests.md`](../apps/projects/docs/unit-tests.md)), with no backend and none faked,
and what only the whole app shows in the Playwright suite, against the backend it boots per worker. Core's page,
[the shell](../apps/core/docs/shell-tests.md), has two suites of the same kind. Another app of Pilot's is never
faked: both suites of today's app that need somebody signed in run [a real
Core](suites.md#the-core-beside-a-suite), and only its Keycloak is a fake (D426), and the fleet's MCP server's
suite runs [both apps](../apps/mcp/docs/server.md#testing-it) that it calls. It is green from any environment
with no credentials. Checks that need the real fleet belong to the slice's Acceptance
([`slice-test-plan.md`](slice-test-plan.md)), not to the suite.

## A behaviour is proven at the lowest layer that can show it

The subject of a test's assertion decides its layer, not the feature it belongs to and not how its
data is easiest to make (D388):

| The subject | The layer |
|---|---|
| A value computed from arguments: a format, a parse, a sort, a state machine, an address's codec | a unit test in Node, beside the module |
| What a component draws or does with the data it is given: its text, structure, states, geometry, colours, keys, the callback it calls | a unit test in the browser, beside the component |
| What only the real stack shows | a Playwright spec |
| What the API answers | the backend's pytest suite |

A spec pays for a backend, a database and a whole page to show what the unit suite shows in a
fraction of a second, and pays it again at every run.

- **A Playwright test has a reason, and it is one of eight, which its tag names** (D408):

  | The reason | The tag |
  |---|---|
  | a round trip to the server: what it then holds, answers or refuses | `@wire` |
  | a live update, one that nobody on this page made | `@live` |
  | a journey over screens or through the browser's history, a link's landing with it | `@flow` |
  | sign-in and roles | `@auth` |
  | state that survives a reload | `@persist` |
  | the platform: the service worker, a push, the page as it is served | `@platform` |
  | the query cache against the real API | `@cache` |
  | the production build | `@build` |

  **A test that none of them fits is a unit test.** Each has one, on the test itself and beside
  `@core` or `@preview` where it has that too: `test('…', { tag: ['@core', '@wire'] }, async …)`.
  Where two fit, it is the one without which the test would be a unit test. The lint of each app's
  frontend refuses a test with no reason, with two or with a tag it does not know
  (`eslint.app.config.js`). A ninth tag, `@harness`, is for the suite's own tests, which need the
  run's database, backend, fixtures or browser and prove nothing of the app: lint takes it in
  `tests/infrastructure/` alone, and in today's app in `tests/work/harness.spec.ts` too.
- **Every feature keeps one Playwright test that proves its wiring**: that the component's data
  comes from the API that feeds it, that a press reaches the server, and that the page shows the
  answer. What the component then draws, for each shape of its data, is the unit tests'. A spec that
  seeds five shapes of data to show five states of one component is five unit tests and one spec.
- **No layer mocks the backend.** A unit test never has a query client, an empty one included
  (D389), an API client, a replaced `fetch` or `EventSource`, a mocked module, a request interceptor
  or a recorded answer: a test fed so proves the answers its author imagined, and stays green when
  the server's change. Nor is a context made for tests to fill, in place of a read (D390). Lint and a
  guard at run time fail one that tries ([`unit-tests.md`](../apps/projects/docs/unit-tests.md#what-no-test-gets)). The
  guards are never weakened and never switched off for a file, and a comment that disables the lint
  rule needs the operator's approval, as a faked request in a spec does.
- **A component that cannot be mounted without the backend is split, not fed.** The part that
  fetches stays, a thin container; the part that draws takes data and callbacks, a read among them
  where it is the component's own ([`unit-tests.md`](../apps/projects/docs/unit-tests.md#what-a-component-may-be-handed)),
  and the test takes that part. Where the split is more than the change at hand can carry, the
  behaviour is proven in Playwright, under the tag of the reason that comes nearest, and the split is
  carded: the test is not bent to do without it.
- **Hand-built data is typed by the API's generated types**, through the shared builders, so that a
  changed schema fails the type check. A test states what the component does with an answer, never
  what the server would answer, which is pytest's. A library takes nothing out of an app, so its tests
  go by types of its own, which the type check of the app that takes it holds to the API
  ([`pilot-agents-ui.md`](../apps/agents/docs/pilot-agents-ui.md#taking-it-and-changing-it)).
- **A write is a callback whose promise the test holds.** The pending look is asserted while the
  promise is open, the done or the refused look once the test has settled it. No network is slowed,
  and nothing waits on real time, which a fake clock moves: a test that waits is slow every time,
  and red on a loaded node.
- **The platform has no stand-in.** A component's test runs in the real browser, with no jsdom, no
  stubbed `matchMedia` and no faked layout, since what it asserts is what the browser makes of the
  component.
- **A change moves what it touches.** Where a change reaches a component whose behaviour Playwright
  proves by variation, the variations move down in the same change, if the component takes props or
  the seam is small, since no later change has a reason to come back for them.
- **The smoke tag, `@core`, goes on a test that is truly end to end**, one a spec, because every
  gate on a change of the app's runs those tests to show that the parts still meet
  ([`suites.md`](suites.md#the-tests-a-gate-selects)).

A reviewer reports a Playwright test whose subject a unit test could prove, as a finding like any
other, and a unit test that has a backend under any name.

## What a plan owes the delivery

The run loop's driver pushes what a slice committed, one repo after another by their paths, and
follows each build to its end ([`slice-delivery.md`](slice-delivery.md)). Where that is not right
for a slice, only its plan can say so, under `## Push order`, and nothing refuses a plan that leaves
it out. So the plan-writer holds every repo the phases target against these rules, and the plan
review does it again:

- **PilotDeploy goes first in a slice that changes both PilotApp and PilotDeploy**, and the plan
  always names the order: `- ../PilotDeploy`, then `- root`. By their paths PilotApp would go first,
  and its build fails on a key that the chart on `origin` lacks. The image goes first only where the
  chart needs the new image: `- root`, then `- ../PilotDeploy`.
- **A slice that reaches a repo with no entry in the table is delivered by hand**: `- by hand —
  <why>`, beside the order. The table is `.aiworkflowrc`'s `[delivery]`, with PilotApp's commands
  and an entry for PilotDeploy, PilotProjects, AIWorkflow and KubeCoderConfig. Every other repo has
  none, Architecture and ArgoCDDeploy among them: the driver scans a push there, but no command of this
  project follows what it starts. A push to those two needs the operator's ruling in the plan too,
  since they are the estate's.
- **A stage's first deploy is delivered by hand**, in its own order
  ([`slice-delivery.md`](slice-delivery.md#a-stages-first-deploy)).
- **A registry entry goes out only once what it names exists**, a producer's green build or a
  stage's branch and images ([`slice-delivery.md`](slice-delivery.md#the-order-of-the-pushes)).

## Public code, private specs

This repo is public; the spec repo is not. No secret or token, and no excerpt of a real project,
chat, transcript or decision document, goes into a commit here: the mockup replays real projects,
and its data stays in the spec repo. Test fixtures and examples are invented, and no transcript's
file is committed: a test's transcript is generated as the suite runs
([`collection.md`](../apps/projects/docs/collection.md#testing-it)).

PilotApp is not alone in it. PilotProjects, AIWorkflow and Architecture are public too (`gh repo view
pvginkel/<repo> --json visibility` answers for any other), and the rule holds in each. No secret goes
into a private repository either, PilotDeploy among them.

**The slice review reads the whole diff under this rule**, in every public repository the slice
touched: code, tests, fixtures, comments and docs in the diff files, and two things that a push
publishes and the diff files do not carry, over the range of each of their sections and from the
root of its repo:

```bash
git log <range> --not --remotes=origin          # the messages of the commits
/work/PilotApp/scripts/history-only.py <range>  # each line that one commit adds and a later one takes out again
```

Both leave out what `origin` has already. The section of a phase that merged `origin` starts at a
tree, which has no history. Its range here is `<base>..<head>`, `<base>` from its note: "git's own
merge of `<base>` and `<origin's>`".

**Whoever commits after that review reads each commit, its message too, under this rule before
making it**: the wrap-up, a test-fixer, the doc phase, Acceptance and the fixes pass. Nobody reads it
for that afterwards: the run loop's driver makes the push, behind a scan that knows the patterns of
credentials and cannot know an excerpt
([`slice-delivery.md`](slice-delivery.md#before-the-push)).

A breach is:

- a secret, a token or a literal key: a client secret, a generated value, or a fallback for one in
  the code;
- either of the test account's credentials;
- an excerpt of a real project, chat, transcript or decision document: a real item's title or text,
  a person's words, a real project's figures given as an example. Where a text may be real, look it
  up in the spec repo and in the slice's folder before ruling on it.

**A breach makes the review `critical`**, never `issues` and never an advisory finding. A later
commit takes the text out of the tree and leaves it in the history the push publishes, so no fix
phase settles it: the commits that carry it have to change before anything is pushed. That is the
operator's to decide, and the run's stop offers it, `Take it out`. The finding names the file and the
commit, and quotes no secret.
