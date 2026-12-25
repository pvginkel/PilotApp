# Change discipline

The rules every code change in this repo obeys. This is the doc `.aiworkflowrc` names as
`design_philosophy`: it is handed to every `code-writer`, `code-reviewer`, `plan-writer` and
`plan-reviewer` the pipeline dispatches, and it is what a reviewer cites when sending work back.

The design is not here. It is the design record in the spec repo, `../PilotAppSpecs/design/`, which
is private; start at its README. As the code that builds it lands, the design as built goes into
topic docs beside this one.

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
`pvginkel/PilotProjects`. The server's own jobs are deterministic: the record, ingest and
projection, the turn and response streams, the usage limits, push checks, the resume recipe, the
block DSL's parser and renderer, starting environments on demand, and the waits — matching a
tracker's posted card transitions, the timer, the batching — which the server fires and only the
brain judges. A change that moves judgment into the server is the wrong change, however convenient.

## PostgreSQL is the one record

Everything Pilot owns, the content of every document included, lives in PostgreSQL. The store
environment's tree of Markdown and JSON files is a projection of the record, kept live in both
directions by the sync sidecar, and is disposable: deleting it must cost a re-materialisation and
nothing else. No data lives in Git, and no state that matters lives only in a process's memory. The
engine (parsing, ownership, splicing, the projection, the sidecar protocol) is a module of the
server, not a separate app; of it only the sidecar is Go.

Ids are minted by the server: an item's and an attachment's are GUIDs, and a block's is composed
from its item's id and its local id, a draft's from its file's path, `project.md`, which has no
item. Every surface addresses by them.

## The surfaces are contracts

Pilot's MCP tools, the sidecar protocol, the collector's protocol and its reading, the REST
endpoints and the block DSL's package, `pilot-dsl`, are what other code is written against: the
brain's skills and scripts in `pvginkel/PilotProjects`, the sessions Pilot injects its tools into,
the Go sidecar, the collector and the UI. A
running session keeps the tool definitions it loaded when it started. So a change to any of them is
deliberate:

- A test pins each surface, so a change to it is a visible diff in the slice that makes it, never a
  side effect.
- A slice that changes a surface says so in its close-out report, because what depends on it lives
  in another repo and has to follow.

Behind the surfaces, internal interfaces change cleanly: change the code and fix the callers, with
no shim, adapter or compatibility parameter.

## The template is generated code

The root, `backend/` and `frontend/` are generated from ModernAppTemplate; `CLAUDE.md` says which
files are the template's and where app code goes instead. App behaviour never goes into a
template-owned file. Template-owned code is improved, though, and in this repo (D018): what the
template gets wrong, or does less well than the work needs, is changed here, with no need to stay
backwards compatible, in its own commit that says so, so that a `copier update` merges it
knowingly, and an agent merges it into ModernAppTemplate. The template family itself is not edited
from here.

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

`kc project test` is hermetic. It reaches no KubeCoder controller, no push service, no collector,
no Claude session, no YouTrack and no GitHub: the server's jobs are tested against a fake
controller, a fake sidecar and a fake push service, a conversation's reading against a fake
collector, the editors' proxy against a fake editor, the block DSL as a pure library, and the UI
through the Playwright suite against the backend it boots per worker. It is green from any
environment with no credentials. Checks that need the real fleet belong to the slice's Acceptance
([`slice-test-plan.md`](slice-test-plan.md)), not to the suite.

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
([`collection.md`](collection.md#testing-it)).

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
