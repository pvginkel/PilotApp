# PilotApp

The application behind **Pilot**, the project manager: it owns multi-step work front to end across
the KubeCoder fleet, and the operator decides and does only what their hands must. One append-only
timeline per managed project shows its work, its decision documents and their asks; a side chat
talks to Pilot's brain, a headless Claude Code session in a store environment.

Every green build of `main`, but one of docs or environment configuration alone, deploys itself to
the dev stage at `https://pilot-dev.home`, and production at `https://pilot.ginbov.nl` runs what the
operator promotes from there ([`docs/deployment.md`](docs/deployment.md)). Version 1 is built from
the design record in `../PilotAppSpecs/design/` (start at its README), along the steps of its
`implementation-plan.md`. Its `features.md` is the version-1 scope, on the pages of `features/` that
it indexes, and [`docs/change-discipline.md`](docs/change-discipline.md) says how the record binds a
change. A decision it leaves open is the operator's to rule, not something to settle in code. Delivery is
tracked per feature in the record's `feature-ledger.md`, and that is not optional: every slice's doc
phase ticks it ([`docs/slice-doc-plan.md`](docs/slice-doc-plan.md) §6), and an edit to it, to
`features.md` or its pages, or to the plan's §3 ends with `design/tools/check_ledger.py` green.
Between a slice's doc phase and its landing, which moves its folder to `slices/completed/`, a bare
run reports the rows that phase ticked as errors. A session editing the record then runs the check
before it commits, with `--against-head`, which reports only the errors its own edit adds; the doc
phase runs it with `--shipping NNN`, which counts slice NNN as shipped.

## Once in each checkout: after the move to `apps/projects/`

On 2026-12-27 the five folders `backend/`, `frontend/`, `sidecar/`, `collector/` and `codeproxy/`
moved from the root to `apps/projects/`. In a checkout from before, a pull leaves the old folders
with what git ignores in them: `backend/.env`, which only a hand can bring over, and what setup makes
again. **Where one of the five still stands at the root, do this before anything else:**

1. `git status --short`. A line that is not `?? ` and one of the five is work that is not committed:
   stop, and leave it to its owner.
2. Look for such work inside the five, where their own ignore rules, which moved along, hide the rest:

   ```bash
   (cd apps/projects && git ls-files | grep '\.gitignore$' | while read -r f; do
     d=../../$(dirname "$f"); [ ! -d "$d" ] || cp "$f" "$d/"; done)
   git status --short -uall | grep -v '\.gitignore$'
   ```

   It prints nothing. A file it names is work that is not committed: stop here too.
3. Bring the settings over, delete what is left, and set up again:

   ```bash
   scripts/dev.py stop
   for f in backend/.env* frontend/.env*; do [ ! -f "$f" ] || mv "$f" "apps/projects/$f"; done
   rm -rf backend frontend sidecar collector codeproxy
   kc project setup
   ```

The databases stay as they are. This section goes once no environment has the old folders.

## Repo structure

- **Root** — `scripts/` with its tests in `scripts/tests/`, the root's own suite;
  `libs/python/`, the libraries `pilot-platform`, the apps' events, `pilot-dsl`, the block DSL, which
  PilotProjects pins from git ([`apps/projects/docs/block-dsl.md`](apps/projects/docs/block-dsl.md)), and
  `pilot-scenario`, the invented scenarios and their builder
  ([`apps/projects/docs/collection.md`](apps/projects/docs/collection.md)); `libs/react/pilot-ui/`, the
  React parts that every app's screen needs; `moves/`, the moves of data from one app to another; the
  `run-suite` orchestrator (`tools/suite_runner/`, CI's entry point to the apps' suites and the
  libraries'); the `Procfile.dev` dev stack and its `scripts/dev.py` launcher; the `Jenkinsfile`; and
  the `Jenkinsfile.architecture` that publishes the hand-authored model in `docs/architecture/`.
- **`apps/core/`** — Core, the app that Pilot's other apps stand on: its `frontend/`, the shell, the page
  that Pilot's address leads to and that shows each app in a frame, and whose nginx passes each app's page
  and API on to it; its `backend/`, on a database of its
  own, which has the Users and signs them in; `libs/client/`, its client package (Python), which the
  other apps take by path; `libs/frame/`, its library for an app's page in the shell's frame (TypeScript);
  and its docs, in `docs/`. A path into it is written from the root.
- **`apps/mcp/`** — the fleet's MCP server, `server/` (Python, uv), the image `pilot-tools`: a small
  service on no template, with no database and no page, whose tools call today's app; and its docs, in
  `docs/`.
- **`apps/projects/`** — today's app, in the five folders below; its client package (Python), in
  `apps/projects/libs/client/`, which its backend and the MCP server take by path; and its docs, in
  `apps/projects/docs/`; `docs/` has those on the whole repository. A path in either, or further down
  this file, that begins with one of the five, as `backend/app/`, counts from here. A command has the
  path from the root. In a file under `apps/projects/`, `docs/ui.md` counts from here too, and a doc of
  the root is named as the root's: "the root's `docs/suites.md`".
- **`apps/agents/`** — Agents, of which there is its React library alone, `pilot-agents-ui` in `libs/ui/`,
  the usage ring that Core's frontend takes by path; and its docs, in `docs/`. Its backend is built inside
  today's app first, as `apps/projects/backend/app/agents/`, which [nothing else there imports but by its
  calls](apps/projects/docs/change-rules.md#agents-side-and-the-rest-import-nothing-of-each-other).
- **`backend/`** — the Flask API (Python, uv), on PostgreSQL; `pilot_mcp/`, Pilot's MCP server,
  the image's second entry point (`python -m pilot_mcp`); and `packages/pilot-collection/`, the
  publication's, the inventory's and the reading's shapes, a package that the backend and the
  collector take by path.
- **`collector/`** — the collector (Python, uv), app-owned, the image `pilot-collector`: it walks a
  fleet's home, publishes its transcripts to the backend and serves their readings
  ([`apps/projects/docs/collector.md`](apps/projects/docs/collector.md)); its walk's proof against the backend runs in the
  backend's suite, `backend/tests/collector/`.
- **`frontend/`** — the React + Vite SPA (TypeScript, pnpm) with TanStack Router/Query, an
  OpenAPI-generated client, and two test suites: a Vitest unit suite beside the source, with no
  backend and none faked, and a Playwright E2E suite that boots the backend and a Core per worker, the app
  in the frame of the real shell.
- **`sidecar/`** — `pilot-sync`, the store environment's sync sidecar (Go), app-owned.
- **`codeproxy/`** — the editors' proxy (Go), app-owned, the image `pilot-codeproxy`, and the fake
  editor the dev stack and the browser suite run it on.

Everything builds through `kc project build|test|lint|setup`, run **from the repo root** — those
verbs are cwd-bound. The toolchain lives in the `modern-app` sidecar, so ad-hoc `uv`/`pnpm` commands
need `cexec modern-app`, and `go` ones `cexec go`. The root, `moves/`, `backend/`, `collector/`, Core's
backend, the fleet's MCP server, the libraries of `libs/python/` and the two client packages are uv
projects, each with its own `uv.lock`, and every lock is committed, because CI and the images sync
`--locked`; a lock names the dependencies of what its project takes by path too, so one that a library,
a client package or the collector gains is locked in that of each project that takes it as well, and one
that a React library gains in the `pnpm-lock.yaml` of each project that takes it.
`scripts/dev.py` starts the dev stack, Core and today's app in its frame, all at `http://localhost:3520`, and
`scripts/dev.py stop` stops it from another shell. After a backend API change, `scripts/regenerate-openapi.py --frontend`,
with `--app core` for Core's, refreshes the OpenAPI cache, the backend's two files in
`backend/openapi-cache/`, and the client, which is made from `openapi.json` through the symlink
`frontend/openapi-cache`; Core has two such files too ([`apps/core/docs/api.md`](apps/core/docs/api.md)), and its
frontend the part of today's that [the shell calls](apps/core/docs/shell.md#what-the-shell-has-of-todays-app), which
today's script writes. A backend test fails while a committed one is
stale. `cexec modern-app python3 scripts/check_updates.py` reports the dependencies with a newer
release, major, minor and patch, in every component it finds.

Other repos the work touches, checked out beside this one:

- **`../PilotAppSpecs`**: the spec repo, private: the design record, the decision index
  (`decisions.md`) and the slices. A separate git
  repo and a working tree shared by parallel sessions: commit there separately, and stage files by
  name, never `git add -A`.
- **`../PilotDeploy`**: the deploy chart and its per-stage values.
- **`../PilotProjects`**: the store environment's repo: the brain's map, skills and scripts, and no
  data.
- **`../AIWorkflow`**: the `dev` plugin marketplace, the AI workflow Pilot drives, re-envisioned
  for Pilot running it by the plan's stage 5 and on its `main` since 0.10. A change there
  keeps that repo's own `CLAUDE.md`: a plugin version and a changelog entry with every change, and
  a running loop takes it only once pushed and the plugin updated. Its spec repo is `../AIWorkflowSpecs`, a shared tree as this one's is.
- **`../KubeCoderConfig`**: the `kubecoder` plugin marketplace, the host conventions the `dev`
  plugin's skills load; every change bumps its plugin version.

## Template ownership

The root follows no template (D425): its files, the `Jenkinsfile`, the dev stack and the test runner
among them, are PilotApp's own and are changed as any other.

An app's `backend/` and `frontend/` are each generated from a ModernAppTemplate Copier template
(`.copier-answers.yml` in each). Their files are either **template-owned** (overwritten by
`copier update`) or **app-owned** (generated once, never overwritten). Never modify a
template-owned file to add app behaviour; use the extension points instead:

| Need | Put it in |
|------|-----------|
| New API endpoints | `apps/projects/backend/app/api/`, registered in `register_blueprints()` in `apps/projects/backend/app/startup.py`, on the blueprint of [who calls it](apps/projects/docs/change-rules.md#the-apis-addresses) |
| New services | `apps/projects/backend/app/services/`, wired in `apps/projects/backend/app/services/container.py` |
| New screens | a route under `apps/projects/frontend/src/routes/_shell/`, of the parts and the colours of `pilot-ui` ([`docs/pilot-ui.md`](docs/pilot-ui.md)) and the app's own ([`apps/projects/docs/ui.md`](apps/projects/docs/ui.md)) |
| Side effects after a request's commit | `after_commit()` from `apps/projects/backend/app/utils/after_commit.py` |
| CLI commands, post-migration logic | `apps/projects/backend/app/startup.py` |
| Listeners on the app's engine | `configure_engine()` in `apps/projects/backend/app/startup.py` |
| Test fixtures | `apps/projects/backend/tests/conftest.py`, `apps/projects/frontend/tests/support/fixtures.ts`; the unit suite's support, `apps/projects/frontend/src/testing/` |
| Sidecars CI must wait for | `apps/projects/backend/scripts/wait-for-services.py` (the suite runner calls it) |
| Vite plugins | `loadAppPlugins()` in `apps/projects/frontend/vite-plugin-extensions.ts` |
| Settings of the Playwright backends | `loadAppBackendEnv()` in `apps/projects/frontend/tests/support/backend-env-extensions.ts` |
| Services each Playwright worker runs | `startAppServices()` in `apps/projects/frontend/tests/support/app-services-extensions.ts` |
| Steps of the Playwright run's setup, and the seed databases of those services | `loadAppGlobalSetup()` and `loadAppSeeds()` in `apps/projects/frontend/tests/support/global-setup-extensions.ts` |

Core has the same places under `apps/core/`, and its screens' routes stand directly in `src/routes/`.
The MCP server is on no template.

Template-owned code is improved in this repo, not in the template repos (D018): where the template
gets something wrong, or does less well than the work needs, the file is changed here, with no need
to stay backwards compatible, in a commit of its own that says why. Nothing tracks those edits, in
this file or any other (D283). The sync with ModernAppTemplate has an agent read every
template-owned file against the template at the version `.copier-answers.yml` names, and `git log`
and `git diff` on the file give the why; that is also how a `copier update` that conflicts on one
is resolved.

## Architecture model

PilotApp is a producer in the estate's federated architecture model. Its model is hand-authored in
`docs/architecture/*.yaml`. `Jenkinsfile.architecture`, the job `AaC/PilotApp`, validates it
against the architecture service on every push and archives it for AaC/Architecture to collect;
the lint of `docs:root` validates it too (`arch-validate`, in the `aac-tools` sidecar).

The model is kept current centrally, not from here: the central architecture update in
`pvginkel/Architecture` (`tooling/fleet.py update`) reads the commits since the model last changed
and commits what they change in it. Nothing needs to run here after a change.

`Jenkinsfile.architecture` is PilotApp's own, as every file of the root is.

## Working rules

**Commit straight to `main`, small and often**, in this repo and the spec repo alike.

**This repo is public; the spec repo is private.** No secret or token, and no excerpt of a real
project, chat or decision document, goes into a commit here. Test fixtures are invented. The slice
review reads the diff under this rule ([`docs/change-discipline.md`](docs/change-discipline.md#public-code-private-specs)).

**The frontend has no formatter, and Prettier is never run there.** It has no Prettier config:
`pnpm check` (eslint, tsc and knip), run through `kc project lint`, judges its style, and code is
formatted by hand in the style of the code beside it. Neither `prettier --write` nor
`prettier --check` is run: the first rewrites whole files to Prettier's defaults (double quotes,
80 columns), and the second's warnings are no lint failure, since files untouched at HEAD fail it.

**A targeted check runs on one worker**: the backend without `-n`, Playwright at `--workers 1`, its
config's own count. It takes no test suite lock and starts at once. A run expected to take more than
about 5 minutes is no targeted check and goes behind the lock, on its suite's workers: `-n 8`,
`--workers=4`. A run on more than one worker takes the lock, and where another run holds it, exits
with 75 having run nothing, unless `TEST_SUITE_LOCK_WAIT=1` stands before its `cexec`, as in a gate
([`docs/suites.md`](docs/suites.md#the-test-suite-lock)). The frontend's unit suite takes no lock,
whole or in part: its targeted check is one file or one test
([`apps/projects/docs/unit-tests.md`](apps/projects/docs/unit-tests.md)).

**A change to the plan starts as a proposal**, for as long as version 1 is built. The plan is the
design record in `../PilotAppSpecs/design/`, the implementation plan included, and it is not
updated ad hoc: the change is first written up as a proposal in `design/proposals/`, and
`implementation-plan.md` is updated to say when, at the latest, the proposal is handled — before
the step that would otherwise read the old plan. Handling a proposal means, in order: a pass
under the `kubecoder:data-modelling` skill, if it touches the data model; an arch design
(`/dev:arch-design`), if it raises an architectural question; then absorbing it into the plan,
the feature ledger with it. Once absorbed, the proposal is deleted, and the plan's line naming it
goes with it.

**A correction is not a change to the plan** (D015). An edit after which no later slice would be
built or planned differently — a wrong citation, a stale cross-reference, a typo, a passage that
describes a part already built otherwise than it was built — is made in the design record directly,
committed with a message that says what it corrects, with no proposal and no row. A plain error
anyone corrects; a passage the build departed from without a ruling is corrected on the operator's
word, which a close-out report asks for. A standing page states its rule and never a live
snapshot — a count of what is open, "none since <date>" — and a clause of that kind, met anywhere
in the record, is dropped as a correction, never refreshed. In doubt, it is a proposal.

**Every other decision is a row in the spec repo's `decisions.md`**, whose head has the rules: a
ruling made inside a slice's triage, planning or run (the slice's doc phase lands it), one on an
item of `understanding.md` §5, one taken in a session of its own.

**A second use of a subsystem gets its own seam.** When new work needs what an existing subsystem
does, but for data of its own (the sync for a second tree, the engine for other tables), the
subsystem is refactored so that each use plugs into it as a module of its own. That refactoring is
always preferred. The new work is never lodged inside the first use's code, tables or folders just
so the subsystem stays untouched, and never reaches the subsystem through a shim such as a symlink,
a folder inside the first use's tree or a special case for one path. A design that weighs the two
prices the refactoring, recommends it and puts the choice to the operator as an ask. It never
settles the choice among its own choices. The rule outranks precedent. A precedent cited for a
shortcut must match it in kind, not only in mechanism. Even one that matches does not justify it:
a shortcut already in the code is bad design, not a precedent, and is itself something to refactor.

## The dev pipeline

Code changes go through the `dev` plugin's slice workflow. A slice is filed by `/dev:triage`, the
operator's own chat skill, or in Pilot by a project's definition chat; its planning,
`/dev:plan-slice`, and its run, `/dev:run-slice`, are stages Pilot runs as work items, each putting
its asks to the operator as documents in the app (the plugin's `docs/pilot.md`). The project's half
of that contract is `.aiworkflowrc` and `.kubecoder/project.yaml`; nothing the pipeline reads by
machine belongs in this file. A finding against the workflow itself — a loop's read-back, a
document the plugin writes, a skill's wording — is a card in `AIWF`, the workflow's own project,
never a P card or a Pilot slice, and is worked from a session started in `../AIWorkflow`.

Issue tracking follows the host convention: this project is **`PilotApp`** on the tracker, key
**`P`**.

## Key documentation

- [`docs/change-discipline.md`](docs/change-discipline.md): the rules every change obeys, which
  layer a test belongs in and what an app may take from another among them.
- [`apps/projects/docs/change-rules.md`](apps/projects/docs/change-rules.md): the app's own rules for a change beside those: its server's jobs, its projection, engine and ids, its API's addresses, its surfaces, and the dashboard and Agents' side kept apart.
- [`apps/projects/docs/unit-tests.md`](apps/projects/docs/unit-tests.md): the frontend's unit suite and how a test is written for it.
- [`docs/suites.md`](docs/suites.md): the gate and the suites: what a phase's gate runs, how a test is named, a run by hand, the lock, flaky tests.
- [`docs/slice-delivery.md`](docs/slice-delivery.md): how a slice is pushed, its build and its rollout on `pilot-dev`.
- [`docs/slice-test-plan.md`](docs/slice-test-plan.md): how a delivered slice is accepted.
- [`docs/slice-test-deployed.md`](docs/slice-test-deployed.md): the checks on `pilot-dev`.
- [`apps/projects/docs/live-checks.md`](apps/projects/docs/live-checks.md): the app's live checks in a slice's acceptance, the sync's and the fleet's.
- [`docs/slice-doc-plan.md`](docs/slice-doc-plan.md): which doc surfaces a shipped slice updates.
- [`docs/deployment.md`](docs/deployment.md): the dev and prd stages and how a change reaches each.
- [`docs/data-moves.md`](docs/data-moves.md): how data goes over from one app to another on a stage, and what to do where a database was set back.
- [`docs/events.md`](docs/events.md): `pilot-platform`: how an app tells of a change, how another follows it, and when an event goes.
- [`docs/pilot-ui.md`](docs/pilot-ui.md): `pilot-ui`, the shared React parts: how a project takes them and stays off an old copy, the colours and type, the theme and the size, menus, dialogs, toasts, a phone's tab line, a time, Esc, the one press that writes, and what measures a box.
- [`docs/health.md`](docs/health.md): a backend's checks and problems, and for how long it had no trouble.
- [`apps/core/docs/api.md`](apps/core/docs/api.md): Core's API: its addresses, who may call a route and its two descriptions.
- [`apps/core/docs/sign-in.md`](apps/core/docs/sign-in.md): the sign-in, which is Core's: Keycloak, the renewal, an app's own token and the test mode.
- [`apps/core/docs/people.md`](apps/core/docs/people.md): the Users, who are Core's: a person's calls, the service user, the dev seed.
- [`apps/core/docs/events.md`](apps/core/docs/events.md): Core's events, and what each app tells Core of how it is.
- [`apps/core/docs/channels.md`](apps/core/docs/channels.md): the channels, by which an app's backend tells the open pages at once of a change.
- [`apps/core/docs/what-stands.md`](apps/core/docs/what-stands.md): the badges and the conditions, which the apps send Core as whole lists.
- [`apps/core/docs/client-package.md`](apps/core/docs/client-package.md): Core's client package, by which another app checks a sign-in, calls Core and sends to the pages.
- [`apps/core/docs/shell.md`](apps/core/docs/shell.md): the shell, Core's page: the list of the apps, their frames, what it has of today's app, the bars, the profile page, the focus, the service worker and the reloads.
- [`apps/core/docs/shell-address.md`](apps/core/docs/shell-address.md): the address bar and the browser's history under the shell, and a press on an entry of the navigation.
- [`apps/core/docs/frame-library.md`](apps/core/docs/frame-library.md): `pilot-core-frame`, what an app's page does to stand in the shell's frame, and what the two say to each other.
- [`apps/core/docs/shell-tests.md`](apps/core/docs/shell-tests.md): the shell's two suites, the tiny app in its frames, and the shell started by hand.
- [`apps/agents/docs/pilot-agents-ui.md`](apps/agents/docs/pilot-agents-ui.md): Agents' React library: the usage ring and what a page hands it.
- [`apps/mcp/docs/server.md`](apps/mcp/docs/server.md): the fleet's MCP server: its tools, how one calls today's app, what an agent is told where that goes wrong, its wait for Pilot, its suite.
- [`apps/projects/docs/external-api.md`](apps/projects/docs/external-api.md): the app's external API: what the other apps and the tools call as a service, who gets in, and how a work item stands now.
- [`apps/projects/docs/client-package.md`](apps/projects/docs/client-package.md): the app's client package, by which they make those calls.
- [`apps/projects/docs/core.md`](apps/projects/docs/core.md): Core as today's app uses it: its copy of the Users, and what it sends there, its events on their channels, its badge and the conditions of the gold bar.
- [`apps/projects/docs/sign-in.md`](apps/projects/docs/sign-in.md): who can use Pilot, what today's app checks, and the stream for other programs.
- [`apps/projects/docs/ui.md`](apps/projects/docs/ui.md): what the page has of the shell around it, its addresses, its layout, how it hears its server, size, keys, a page that is hidden, and the app's shared pieces.
- [`apps/projects/docs/projects.md`](apps/projects/docs/projects.md): the projects' API: their reads, transitions and members, and the record's testing endpoints.
- [`apps/projects/docs/projects-screen.md`](apps/projects/docs/projects-screen.md): the Projects screen: the project list, a project's head, Create project, a project on a phone and the menu.
- [`apps/projects/docs/timeline.md`](apps/projects/docs/timeline.md): a project's timeline.
- [`apps/projects/docs/documents.md`](apps/projects/docs/documents.md): a project's documents, its tabs and the side panel.
- [`apps/projects/docs/permalinks.md`](apps/projects/docs/permalinks.md): a thing's link, its landing and the link drawn as the thing's name.
- [`apps/projects/docs/record.md`](apps/projects/docs/record.md): the record's schema and the dev seed.
- [`apps/projects/docs/block-dsl.md`](apps/projects/docs/block-dsl.md): the block DSL.
- [`apps/projects/docs/projection.md`](apps/projects/docs/projection.md): the store's tree and its files.
- [`apps/projects/docs/engine.md`](apps/projects/docs/engine.md): the engine between the record and the store's tree.
- [`apps/projects/docs/sync.md`](apps/projects/docs/sync.md): the sync protocol and `pilot-sync`, the store's sidecar.
- [`apps/projects/docs/collection.md`](apps/projects/docs/collection.md): the transcripts a collector publishes.
- [`apps/projects/docs/collector.md`](apps/projects/docs/collector.md): the collector.
- [`apps/projects/docs/codeproxy.md`](apps/projects/docs/codeproxy.md): the editors' proxy, each environment's VS Code under Pilot's origin.
- [`apps/projects/docs/jobs.md`](apps/projects/docs/jobs.md): the supervisor of the server's long-lived jobs.
- [`apps/projects/docs/controller.md`](apps/projects/docs/controller.md): the KubeCoder controller's client and its fake.
- [`apps/projects/docs/agents.md`](apps/projects/docs/agents.md): Agents' side of the app: its calls, its events and the app's copy of an environment.
- [`apps/projects/docs/leases.md`](apps/projects/docs/leases.md): the leases, which keep an environment for what needs it, and a start by its lease.
- [`apps/projects/docs/environments.md`](apps/projects/docs/environments.md): the environment picker and the Environments popup.
- [`apps/projects/docs/sessions.md`](apps/projects/docs/sessions.md): the sessions Pilot runs and the gate they pass.
- [`apps/projects/docs/work.md`](apps/projects/docs/work.md): the work items and Pilot's own work.
- [`apps/projects/docs/progress-and-debrief.md`](apps/projects/docs/progress-and-debrief.md): a work item's progress, the time it still takes, its debrief
  and the debrief's notice.
- [`apps/projects/docs/mcp.md`](apps/projects/docs/mcp.md): Pilot's MCP server and its projects surface.
- [`apps/projects/docs/round-trip.md`](apps/projects/docs/round-trip.md): a registered document's round trip.
- [`apps/projects/docs/chats.md`](apps/projects/docs/chats.md): a project's chat and a draft's definition chat.
- [`apps/projects/docs/standalone-chats.md`](apps/projects/docs/standalone-chats.md): Chat's chats on no project, in an environment or with Pilot.
- [`apps/projects/docs/chat-screen.md`](apps/projects/docs/chat-screen.md): Chat's screen: its tab, its list, a conversation, a new chat and the phone.
- [`apps/projects/docs/conversations.md`](apps/projects/docs/conversations.md): a conversation with Pilot from outside it.
- [`apps/projects/docs/notifications.md`](apps/projects/docs/notifications.md): the notifications through web push.
- [`apps/projects/docs/usage.md`](apps/projects/docs/usage.md): the usage limits and each turn's tokens and cost.
- [`apps/projects/docs/store-update.md`](apps/projects/docs/store-update.md): the store's update.
- [`apps/projects/docs/dashboard.md`](apps/projects/docs/dashboard.md): the dashboard's query engine.
- [`apps/projects/docs/dashboard-screen.md`](apps/projects/docs/dashboard-screen.md): the dashboard screen, its tabs, its scope and its card's head.
- [`apps/projects/docs/dashboard-charts.md`](apps/projects/docs/dashboard-charts.md): the dashboard's charts: rows, a table, a series, the pointer, the window.
- [`apps/projects/docs/dashboard-reader.md`](apps/projects/docs/dashboard-reader.md): the dashboard's drawer: the items behind a row and the reader.
- [`apps/projects/docs/data-tools.md`](apps/projects/docs/data-tools.md): the data tools' answers: a view in words, the master data, things found, the digest.
- [`apps/projects/docs/waits.md`](apps/projects/docs/waits.md): the brain's card and timed waits.
