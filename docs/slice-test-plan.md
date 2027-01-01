# Slice testing strategy

How a slice is accepted once its code is on `pilot-dev`. This is the doc `.aiworkflowrc` names as
`test_phase.strategy`: the run loop's Acceptance is "read this and execute it", and nothing else
names it. Read it top to bottom and do what it says.

It holds what is the same for every app. What is one app's alone, its live checks above all, is on a
page in that app's own `docs/`, which binds as this one does: today's app's is
[`live-checks.md`](../apps/projects/docs/live-checks.md), and the steps below say when it is read.

## What Acceptance proves, and what it does not

**Pilot has two stages, and a push deploys to dev** ([`deployment.md`](deployment.md)). A push to
`main` runs the Jenkins job `PilotApp/Build-Main`: the suites and the images of [each app that
changed](deployment.md#the-parts-a-build-runs), and the root's suite where the root did. Once all of
it is green, it has every app's images at `dev-<n>`, `pilot`, `pilot-ui`, `pilot-sync`,
`pilot-collector`, `pilot-codeproxy`, `pilot-core`, `pilot-core-ui` and `pilot-tools`, and pins all of
them but `pilot-sync` for both stages in `pvginkel/PilotDeploy`'s `main`, from which Argo CD rolls the
Application `pilot-dev`: Core's pod, which `https://pilot-dev.home`, internal, leads to and whose
page server passes the site on, behind it Pilot's own, today's app's, whose sessions and
environments are `kubecoder-dev`'s, and the fleet's MCP server's, at `https://pilot-dev-tools.home`,
internal too. A push of docs or environment configuration alone builds and
rolls nothing ([Following a build](slice-delivery.md#following-a-build)). Production, `pilot-prd`
behind `https://pilot.ginbov.nl`, which the operator and their wife use, follows PilotDeploy's `prd`
branch, which only `PilotApp/Promote-PRD` moves, and only the operator starts it.

**The run loop's driver delivers the slice before this session starts**
([`slice-delivery.md`](slice-delivery.md)). This session neither pushes nor waits for a build, but
where [step 3](#3-the-push-where-this-session-delivers) has it deliver and for a push that [no
command followed](#0-preconditions). It proves what the suites and a green build cannot: that the
deployed stage runs what was pushed and works, and that each of the slice's acceptance criteria is
met.

Two things follow:

- **A check may write on dev, and signs in.** `pilot-dev` is the slices' own: no one's work is in
  its database or its fleet. A deployed check signs in through Keycloak's login page as the test
  account, a user of production's realm holding the dev client's `editor` role alone (step 4.6),
  and works the app through the API or the UI as a user does. What it writes is invented, as on the
  dev stack (§2), and stays in dev's database.
- **Nothing checks production.** Acceptance never starts `PilotApp/Promote-PRD`, a slice's
  first promotion included: the promotion is the operator's, and the close-out names it as theirs
  ([the operator gate](#the-operator-gate)). Production is only read, to show that the push left it
  where it was (step 4.1).

What the checks cannot show from here is reported as *not verified*: production after a promotion,
its store included, the status-matrix glue, which runs in production alone
([`deployment.md`](deployment.md#what-runs)), and YouTrack's deliveries, which reach production
alone.

How a check on the dev stage works what today's app has there, its store, the KubeCoder controller, a
work item and a tracker's card, is on [that app's
page](../apps/projects/docs/live-checks.md#on-the-dev-stage). Read it before [step 4](#4-the-deployed-checks)
where a criterion of the slice needs one of them.

## 0. Preconditions

The dispatch carries what the driver recorded of the delivery. Read it first. The exit of the command
that pushed is [the roll check's](slice-delivery.md#the-roll-check), whose table says which exits are
a finding.

**A rollout that failed, and a read that failed under the roll check, are looked into before anything
below**: the read by the times in the check's files, the rollout by [what the stage
runs](slice-test-deployed.md#after-a-rollout-that-failed). After a push that moved the site's name
to another Service, a failed read outside the gap is the front door's inside [one
window](slice-delivery.md#a-push-that-moves-a-sites-name), and a finding anywhere else.

**A push of which the dispatch says that no command follows it is followed here**, to the end of the
build it started. It is of a repo that `.aiworkflowrc`'s `[delivery]` has no entry for, as
Architecture, in a slice whose plan did not have it delivered by hand. [The
table](slice-delivery.md#following-a-build) names the job, if the repo has one, and `timeout 900
track_build.py <job> --hash <commit> --appear-timeout 120 --diagnose` follows it. A red build is a
finding.

Confirm that each code repo's tree is clean (`git status --short`). The spec repo
(`../PilotAppSpecs`) is not checked: the driver keeps the slice's run files (`log.txt`,
`state.json`, `run.lock`, `phases/`, `setup/`, `sweeps/`, `delivery/`) untracked there for the whole
run. A dirty code tree means an earlier step left something behind, and that is a finding, not
something to tidy away.

Every verb below runs from the repo root, because `kc project` is cwd-bound.

## 1. The suites

**The driver's runs are this session's evidence** (D281), and no suite is run again here. Three runs
hold it: the full test run the slice review started on, the gate before the push, and the push's own
build. A criterion a test settles is ruled on that test and on the run that held it, with the count
read off the run's log ([`suites.md`](suites.md#the-gate)). The dispatch names the full run's logs. The
gate's before the push are `delivery_gate_r<N>.log` in the slice folder, one a run, over every repo in
turn. A red that the driver let stand settles no criterion. A test this session wants to see for itself
runs alone, on one process.

**A group that a merge left as it was has the results of an earlier commit**, and the dispatch names
it as [not tested on the merged tree](suites.md#what-a-merge-has-tested-again). A criterion that one
of its tests settles is ruled on that run and on the push's build, which runs the group on the pushed
tree where the slice changed it.

## 2. The local live check

It runs where the slice calls for it, on the dev stack started here:

- the slice changes the sync
  ([its live proof](../apps/projects/docs/live-checks.md#the-syncs-live-proof));
- the slice changes how Pilot works the KubeCoder fleet
  ([the fleet's live check](../apps/projects/docs/live-checks.md#the-fleets-live-check));
- a criterion that the suites did not settle needs what `pilot-dev` cannot give a check, such as a
  record made from nothing or a setting of the backend's own.

The first two are today's app's live checks, on the app's own page. Where the slice calls for one, read
it there before the stack is started, since the fleet's needs the stack for longer than the start
below gives it. Execute it with the stack up, and come back here to
[stop the stack](#stopping-the-stack).

Any other slice goes on to step 3, and its criteria are settled on `pilot-dev`.

### The dev stack

The dev stack is Core's page, [the shell](../apps/core/docs/shell.md), with today's app in its frame, and
the backends of both, all in the `modern-app` tool container. **Everything is at one address,
`http://localhost:3520`**, and a page is opened there and nowhere else:

- the Vite dev server of Core's page on 3520. It passes `/api/core/` on to Core's backend, and today's page,
  its API and the editors, `/ui/projects/`, `/api/projects/` and `/code/`, to today's dev server. The page
  server of a stage is not in the stack;
- Core's backend on 3521, on the database `pilot_core` of the environment's PostgreSQL sidecar. It has the
  Users;
- today's backend (Flask, debug mode) on 3501, which serves the SSE stream too, on the database
  `pilot` there. It has Core's address and follows it, so its Users are copies of Core's. It has the one
  address as Pilot's, so a link on any other is none of Pilot's there;
- the Vite dev server of today's page on 3500, which passes `/api/` on to today's backend and `/code/` to
  the editors' proxy. Its page is for the frame alone: one opened there by itself goes on to
  `/projects/…` at that port, which is a `404`;
- the editors' proxy on 3504 and the fake editor on 3505
  ([`codeproxy.md`](../apps/projects/docs/codeproxy.md#the-fake-editor)).

A change of the code of either app shows in the open page at once.

**Nobody signs in there.** Sign-in is off in both backends, so that a browser, and a `curl` too, is
the local admin, "Local Admin", with no cookie. The way to the sign-in answers `400`. A check of the
sign-in itself is made on `pilot-dev`.

**The two databases are made anew together, while the stack is down.** Today's Users have to be
Core's by their ids, so one database made anew beside an old one doesn't fit it. And a backend that
runs goes on from the event it had before, and hears nothing of a Core that began again. Each
command recreates its database from the migrations and loads its app's dev seed, an invented record
([`record.md`](../apps/projects/docs/record.md)): Core's has the people, `ada` and `ben`, and
today's the projects, items and plans they work on:

```bash
for app in core projects; do cexec modern-app sh -c "cd apps/$app/backend && uv run cli load-test-data --yes-i-am-sure"; done
```

A check that needs a record made from nothing has both databases empty in the same way, by
`upgrade-db --recreate --yes-i-am-sure` in place of `load-test-data --yes-i-am-sure`.

`scripts/dev.py` builds the editors' proxy and the fake editor, whose failed build starts nothing,
and starts all six. It runs until stopped, so start it in the background under a timeout:

```bash
timeout 900 scripts/dev.py > /tmp/pilot-dev.log 2>&1 &
```

Wait for the six ports with a socket connect, not with `curl` on the SSE stream: it never ends, and
a `curl` against it burns its whole timeout.

```bash
for i in $(seq 1 60); do
  python3 -c "import socket; [socket.create_connection(('localhost', p), 1).close() for p in (3500, 3501, 3504, 3505, 3520, 3521)]" 2>/dev/null && break
  sleep 1
done
```

Then the stack's own checks, each expected to answer `200`:

```bash
curl -s -m 10 -w '%{http_code}\n' http://localhost:3501/health/readyz      # "status": "ok" and no "problems": checks.database "ok"; checks.core "disabled", the sign-in being off
curl -s -m 10 -w '%{http_code}\n' http://localhost:3521/health/readyz      # Core's: the same, with checks.keycloak "disabled"
curl -s -m 10 -o /dev/null -w '%{http_code}\n' http://localhost:3520/                  # the shell
curl -s -m 10 -o /dev/null -w '%{http_code}\n' http://localhost:3520/ui/projects/      # today's page, which the shell has in its frame
curl -s -m 10 -w '%{http_code}\n' http://localhost:3520/api/core/ui/auth/self          # Core's, through its page's dev server: "name": "Local Admin"
curl -s -m 10 -w '%{http_code}\n' http://localhost:3520/api/core/ui/people/self        # Core's too: "name": "Local Admin", and "handle": null until they choose one
curl -s -m 10 -w '%{http_code}\n' http://localhost:3520/api/projects/testing/people    # today's, through both dev servers: whom it has of Core's Users, "agent" and the seed's "ada" and "ben"
```

`core_event` among the `problems` of the first says that the two databases don't fit: stop the
stack, make both anew and start again.

The local admin is no User until they choose a handle. The page asks for it, and a check through the
API that needs a person chooses it first:

```bash
curl -s -m 10 -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{"handle": "local"}' http://localhost:3520/api/core/ui/people/self/handle   # 201
```

A check that opens an editor in the stack first sets up what [an editor needs
there](../apps/projects/docs/live-checks.md#an-editor-in-the-dev-stack).

The stack's address is also published at the `frontend` URL `kc env describe` lists
(`https://frontend.<environment id>.home`); a check that needs the page as a browser on another
machine sees it uses that URL. The port listed with it is 3520: an environment publishes the ports
that `.kubecoder/config.yaml` had as it last started, and where it lists another, the URL has no page.

Then the slice's own checks: every acceptance criterion in `verification.json` that needs the stack,
exercised against it through the API, or through the UI with Playwright. The data a check writes is
invented and goes into this environment's own two dev databases, which nothing else reads.

### Stopping the stack

Stop it from another shell, and confirm it is down:

```bash
scripts/dev.py stop          # prints "dev stack stopped"
python3 -c "import socket; print([p for p in (3500, 3501, 3504, 3505, 3520, 3521) if socket.socket().connect_ex(('localhost', p)) == 0])"   # []
cexec modern-app ps -eo pid,ppid,etime,args --no-headers   # read it: no honcho, watchmedo, uv run dev, vite, pilot-codeproxy or fake-editor left
```

Never stop it by killing the background job or the `cexec` client: the services run in sessions of
their own in the tool container and keep their ports. Read the process table rather than grepping
it, since the pod is one PID namespace and a `grep` matches its own command line.

To leave the dev databases empty for the next slice, recreate both from the migrations, once the
stack is down:

```bash
for app in core projects; do cexec modern-app sh -c "cd apps/$app/backend && uv run cli upgrade-db --recreate --yes-i-am-sure"; done
```

## 3. The push, where this session delivers

Skip this step, unless the dispatch says that this session pushes. Then read [Where the session
delivers](slice-delivery.md#where-the-session-delivers) and execute it here, pushing nothing over a
blocking finding of step 2, and go on to step 4.

## 4. The deployed checks

Read [`slice-test-deployed.md`](slice-test-deployed.md) and execute it at this point, then go on to
step 5. Where the stage is [held down for a move of
data](slice-test-deployed.md#a-stage-that-is-held-down), the session hands back `action` for the
move there, and the round behind it makes the checks.

## 5. Check off `verification.json`

Mark each acceptance criterion with the evidence that settled it: the command run and what it
returned, or the call made and what it answered. A criterion nothing in steps 1–4 exercised has not
passed by inspection. It is either an untested criterion (a finding) or a check this doc is missing.

A check that cannot run at all (no credential, a port already held, a service unreachable) is
reported as *not verified*, never as passed. A criterion that only such a check settles is not left
open for it, since the driver lets no slice land with one that nobody ruled on. The session hands
back `action` where a step of a person's makes the check run, and `blocked` where none does.

## The operator gate

The operator's gate is the close-out report, after the run, and the promotion is theirs. A slice
whose push reached `pilot-dev` appends an `action` entry to its close-out that names the promotion
as the operator's: start `PilotApp/Promote-PRD` once dev holds what they want in production, the
PilotDeploy commit that carries the slice and the build `<n>` it pins named in it. Its Consequence:
production goes on running the release before it, and the slice's change is on dev alone. What
production then shows its users is the operator's to see; nothing here signs in to
`https://pilot.ginbov.nl`.

**Where the close-out has an entry on the promotion already**, with the steps of the slice's own
that go with it, no second one is made. That entry is amended (`amend <id> --replace <old> <new>`)
with the commit and the build, at the line it keeps for them, and with whatever else it leaves open
for this session, such as how long the site was away for a move of data.

A slice whose change to PilotProjects needs the store reset ends its close-out with an `action`
entry that names the store's update ([`store-update.md`](../apps/projects/docs/store-update.md)) on production, which an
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
([`store-update.md`](../apps/projects/docs/store-update.md#the-command)). The update holds the store's work, stops, resets
and starts production's store onto PilotProjects' `main`, which carries what the slice pushed,
retries the jobs it stopped and lifts the hold, printing each phase until the lift; while
production's record names no store, it is the switch instead, which creates production's
`pilot-store` ([`store-update.md`](../apps/projects/docs/store-update.md#the-switch)). The entry says
how: no PilotApp environment can `exec` into `pilot-prd`, and
PilotApp takes no `kubePrdWrite`, so the agent hands the command to a session in an Ansible
environment, which has production's write, and reads its output back. Where the promotion's action is due too, it comes
after that one, since production's store runs against production's build. Its Consequence:
production's store runs the brain's skills as before the slice.
