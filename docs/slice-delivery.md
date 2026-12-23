# Slice delivery: the push, the build and the rollout

How what a slice's run committed reaches `origin` and `pilot-dev`. The run loop's driver does it,
with no session: once the slice is reviewed, wrapped up and documented, the driver gates the tree,
runs this project's checks, takes `origin` in and the devlock, pushes once and follows the build and
the rollout to their end. A short session, Acceptance, then rules the criteria on what was delivered
([`slice-test-plan.md`](slice-test-plan.md)).

The commands are this project's own. `.aiworkflowrc`'s `[delivery]` table names them for each repo
the driver delivers, and each script's own text says what it does and what its exits mean:

| Command | PilotApp | PilotDeploy | PilotProjects, AIWorkflow |
|---------|----------|-------------|---------------------------|
| `scripts/scan-credentials.py`, [before the push](#before-the-push) | yes | yes | yes |
| `scripts/production-record.py`, [before the push](#before-the-push) | yes | yes | no |
| `scripts/push-delivery.py`, [the push](#the-roll-check) | yes | yes | no, a plain `git push` |
| `scripts/follow-delivery.py`, [after it](#following-a-build) | yes | yes | no, it starts no build |

The driver runs each from the root of the repo it pushes and hands it the push in the environment,
the range, the commit and a folder of its own for its files. What a command prints is in the slice
folder, `delivery/r<N>/<Repo>_<command>.log`, `<N>` the round of delivery and `<command>`
`before-1`, `before-2`, `push` or `follow`, and its folder is beside that, named the same. Each runs
by hand too, as [where the session delivers](#where-the-session-delivers). The driver ends a command
after three hours; the `timeout` before each in the table ends it well before that.

This page says what the commands do, the order the pushes hold, which a slice's plan follows, and
what a session does in the few cases where it delivers in the driver's place.

## Before the push

The driver does four things, in this order, and pushes nothing while one of them holds it. It goes
over them again before each repo's push and does again what changed since: a build it followed can
have committed in the next repo.

1. **The gate.** Build and lint of every repo of the run, and the tests over what was written since
   the full test run that the slice review started on ([`suites.md`](suites.md#the-gate)). A tree
   whose gate is red is not pushed.
2. **This project's checks**, each over the range about to be pushed. One that fails holds the push,
   and the run stops and asks the operator, since the driver takes no commit out of merged history.
   - **The scan for credentials**, `scripts/scan-credentials.py`, in PilotApp, PilotDeploy,
     PilotProjects and AIWorkflow, which are the public repos of the environment and the one private
     one a delivery reaches. It reads all that the push adds, as `git log -p` shows it, the commit
     messages and the paths included, and a line that a later commit of the range takes out again.
     It looks for the patterns of tokens and keys, for a generated value written as a literal, and
     for the values of this environment's own secrets, the two credentials of the test account among
     them. It names where a hit is and never prints what it found. A hit that is no secret, a test's
     invented key say, is entered with its reason in the script's `ACCEPTED`. What has no pattern,
     an excerpt of a real project, chat or decision document, is the slice review's to find
     ([`change-discipline.md`](change-discipline.md#public-code-private-specs)).
   - **Production as it stands**, `scripts/production-record.py`, before a push of PilotApp or
     PilotDeploy. Production's pod and its images are recorded in the file `production` in the
     command's folder, for Acceptance, which compares them once the stage has rolled
     ([`slice-test-deployed.md`](slice-test-deployed.md), step 1).
3. **`origin`.** Where another slice or a build's pin commit moved it, the driver takes it in and
   runs the full test run again in the repos it came into. It leaves a repo to the session where the
   rebase conflicts, and PilotApp too where both `origin` and the slice add migrations.
4. **The devlock** (D024). `.aiworkflowrc` names a lease, `slices/.devlock.lock` in the spec repo,
   the mount every environment of the project shares. The driver takes it before the first push and
   keeps it until Acceptance is over, so two slices never push, roll and check `pilot-dev` at once.
   It lets it go while the run writes, as for the phase a finding of Acceptance's becomes, and takes
   it again for the next push. A run that waits for it names the holder in its log, from the
   `dev-holder` note the driver writes beside the lease. No session takes or frees it.

## The order of the pushes

The driver pushes one repo at a time and follows each to its end before the next. `plan.md` names
the order where the slice needs one, under `## Push order`, and says there where the slice is
delivered by hand; with neither, the repos go in the order of their paths, PilotApp before
PilotDeploy. A repo under the plan's `## Push holds` is not pushed.

- **PilotDeploy goes first in a slice that changes both**, so its plan always names the order. A
  build of PilotApp pins its images in PilotDeploy (`cicd.writeVersionPins`): it edits
  `images.pilot`, `images.pilotUI` and `images.collector` in `config/dev/values.yaml` and
  `config/prd/values.yaml` in place, in one commit, and fails on a file or key that PilotDeploy's
  `origin/main` does not already hold. A key the slice adds there has to be on `origin` before that
  build, and so does what the new image needs of the chart. Where neither side needs the other it
  still goes first, because every green build that did not [skip its work](#following-a-build)
  commits its pins to PilotDeploy's `main`, which the driver then has to take in and test again
  before it can push there.
- **The image first, where the chart needs the new image**: the order is `- root`, then
  `- ../PilotDeploy`. The driver follows PilotApp's build to its end and takes in the pin commit it
  made before it pushes the chart.
- **A slice that reaches a repo with no entry in the table is delivered by hand**, since the driver
  would push it with no scan and follow nothing. ArgoCDDeploy and Architecture, which is public, are
  such: no environment of the project declares them, and preflight fails every run on an entry whose
  clone is not there. They are the estate's, and a push there needs the operator's ruling in the
  plan too.
- **A registry entry only once what it names exists.** A producer's entry in Architecture's
  `pipeline-producers.yaml` waits until its `AaC/<Repo>` job has a green build: a registered
  producer with no artifact fails `AaC/Architecture`'s collector. A stage of Pilot's in
  ArgoCDDeploy's `releases/values.yaml` waits until the PilotDeploy branch it follows is on `origin`
  and its values pin images the registry holds (`:0`, the seed, names none): the Application syncs
  as soon as it exists, and one whose branch is not on `origin` cannot resolve its revision.
- **[A stage's first deploy](#a-stages-first-deploy)** has a fixed order and is delivered by hand.
- **The plan's `## Ordering constraints`**, where they say more.

Nothing here pushes PilotDeploy's `prd`, which is the promotion job's, but for its creation
([a stage's first deploy](#a-stages-first-deploy), step 2).

## Following a build

Each push starts its repo's jobs, and each is followed to its end:

| Push to | Starts |
|---------|--------|
| PilotApp | `PilotApp/Build-Main` (`Jenkinsfile`: the suites, the sidecar's and the collector's tests, four images pushed as `dev-<n>`, their `dev-latest` moved and the pin commit of three for both stages made once all of it is green) and `AaC/PilotApp` (`Jenkinsfile.architecture`: validates and archives `docs/architecture/*.yaml`) |
| PilotDeploy's `main`, the build's pin commits included | `AaC/PilotDeployDev` (`Jenkinsfile.architecture-dev`: generates and publishes the `pilot-dev-deploy` model, the dev stage's), and `pilot-dev` rolls it |
| PilotDeploy's `prd`, which a promotion moves | `AaC/PilotDeploy` (generates and publishes the `pilot-deploy` model, production's) |
| Architecture | `AaC/Architecture` |
| ArgoCDDeploy | `AaC/ArgoCDDeploy` |
| PilotProjects, AIWorkflow | nothing |

**A PilotApp push of docs alone builds nothing.** Where only docs or environment configuration
changed since the last green build (`docs/`, the root's Markdown, `.kubecoder/`, `.vscode/`, the
workspace file and `.aiworkflowrc`: `scripts/skip-build.py`), `PilotApp/Build-Main` runs no test,
builds no image, moves no `dev-latest`, writes no pin and ends green. Its description opens with
`Skipped:` and names that green build. Nothing rolls, so `pilot-dev` stays as it was and no
[deployed check](slice-test-deployed.md) is owed. The build judges everything since the last green
one, not the push alone, so such a push after a red or a superseded build runs everything, and so
does a build a person starts; its console says why. Either way the push is made and followed as any
other.

`PilotApp/Promote-PRD` has no trigger, and nothing here starts it.

`AaC/Architecture` also runs after every green `AaC/PilotApp`, `AaC/PilotDeploy` and
`AaC/PilotDeployDev` build (an upstream trigger, after a 90 s quiet period). `track_build.py` does
not wait for it: it follows an `AaC/*` build to that build's own result alone.

**`scripts/follow-delivery.py` follows a push to its end**, with the fleet's `track_build.py`:

- **PilotApp's**: `PilotApp/Build-Main` of the pushed commit, and once it is green its pin commit
  into Argo CD; then `AaC/PilotApp`. `track_build.py` reads the pin line from the console
  (`pvginkel/PilotDeploy <sha> pins config/dev/values.yaml, config/prd/values.yaml.`) and waits
  until every Application that follows the commit has rolled it: one whose source tracks
  PilotDeploy's `main` and whose values files name a pinned file, which is `pilot-dev` alone, since
  `pilot-prd` tracks `prd`. A build that skipped its work prints no pin line, and the wait ends with
  it. The pin commit starts `AaC/PilotDeployDev` alone, which is not followed.
- **PilotDeploy's**: every commit of the pushed range into `pilot-dev`, the newest first, since
  `track_build.py --deploy` goes by one commit's own diff and a commit of docs may stand on one of
  the chart's; then `AaC/PilotDeployDev`.

It needs `JENKINS_TOKEN`, which this environment projects, and the clone of `../PilotDeploy`, which
it fetches. A build and its roll have 80 minutes, above everything the wait can take: the 120 s the
build may take to appear, the build itself, the 120 s Argo CD may take to see the pin commit and the
ten-minute roll deadline after that, 74 minutes in all, so that a slow build or roll ends in
`track_build.py`'s own exit with its diagnosis. The build is counted at the `Jenkinsfile`'s own cap,
`timeout(time: 60, unit: 'MINUTES')`, past which Jenkins aborts it, rather than at what builds take,
which follows the load on their nodes: the Playwright suite's every test runs about twice as long
when its Job's node is busy. A change to that cap changes the script's `BUILD_WAIT`, the roll
check's window (below) and the two `timeout`s in `.aiworkflowrc` with it.

**Its exit is how the push ended.** `track_build.py`'s, whose summary and diagnosis are in the
command's output, come down to four:

| The command | `track_build.py` | What it is for the slice |
|-------------|------------------|--------------------------|
| `0`, delivered | `0`: every build is green and `pilot-dev` rolled the commit, or nothing had to roll | The deployed checks are next. The roll check ended before the follow began, which it does once the site has been back for 15 s. A build that skipped its work, which the output says, owes no deployed check. |
| | `8`: the stage rolled the commit and is unhealthy by a CronJob's run from before the sync alone | As `0`. The push did not cause it; Acceptance reports it to the operator. |
| `1`, the build is red | `1`: a build failed or was aborted, and nothing was followed into Argo CD | [A red build](#a-red-build). |
| `2`, the rollout failed | `5`: the sync failed, an error condition, or the Application settled `Degraded` or `Missing` | A finding, the first fact of Acceptance's dispatch. The diagnosis written into the command's folder names the failing resources and holds the PreSync hook's log. |
| | `6`: the Application had not rolled the commit ten minutes after Argo CD saw it | As for `5`, its diagnosis beside it. |
| | `7`: Argo CD never saw the commit (a lost webhook), or the sync is not automated | As for `5`. This kubeconfig cannot sync or refresh an Application, and waiting longer does not help. |
| `3`, it could not tell | `3`: Jenkins or Kubernetes auth, a build that never appeared, a failed fetch, a repo and branch no Application follows | The driver runs it once more, then stops the run. The cause is put right and the run resumed; the build is not run again. |
| | `4`: no clone of the deploy repo a build pushed to | As for `3`. This environment declares PilotDeploy, so it is an environment's fault. |
| | any other, or no end in its time | As for `3`. |

Where the first of a repo's jobs is green, the second's red or silence is the command's exit.

### A red build

**A red build that somebody built again is over.** The command passes a red build over for a green
one that came after it and carries the commit: the same commit built again, by Rebuild or by Build
Now, or a later push's. Run again on the same commit it follows that one into Argo CD, which is how
a run that stopped on a red build goes on.

**The failing tests are listed by name**, in the file `DEV_FAILED_TESTS` names, as
[`suites.md`](suites.md#a-tests-name) has them: the command reads them from the reports the
backend's and Playwright's suites give Jenkins. The driver runs them in the environment, on the
slice's tree and on the commit before it
([`suites.md`](suites.md#the-tests-that-went-red-run-again-alone)), and settles the red as it
settles one of the full test run's. A test that Playwright's retries in CI passed is not red there,
and is in no list.

**The list is all that is red, or there is none**, since the driver takes a part for the whole.
There is none where a stage beside the two suites is red (the sidecar's tests, the collector's, an
image), where a red suite reported no failed test, as one that ran out of its time does, and where
`AaC/PilotApp` is red too. The output says why, and the test-fixer goes by it and by the logs in the
command's folder: the build's console, and each red suite's own output, which the console does not
have.

## The roll check

**Every roll of a running pod is watched from before its push until the new pod serves the site.**
`pilot-dev` rolls under the strategy `Recreate`, as production does: the old pod is gone before the
new one starts, so every roll has a gap in which the site answers nothing, from when the old pod
stops serving until the new one is ready ([`deployment.md`](deployment.md#the-roll)). Measured, it
lasted 27 s and 70 s on `pilot-dev` and 57 s on production. Each of the old pod's containers goes on
serving for 15 s after its termination starts, then the backend drains: its `preStop` calls
`/health/drain` and waits for it 40 s at most, and the drain stops the backend's long-lived jobs
(the fleet stream, the relays, the timers) within `GRACEFUL_SHUTDOWN_TIMEOUT`, 20 s. Nothing drains
to completion: a relay cut mid-turn is resumed by the new pod. The termination grace is 70 s (15 +
40 + 15), so the old pod is gone within 70 s. This environment reads the prd cluster, where both
stages run, but cannot roll anything there (its kubeconfig is read-only outside `development`), so
the check rides the roll a push causes: a PilotApp push, whose build pins new images unless it skips
its work, and a push to PilotDeploy's `main` that changes dev's pod template
(`chart/templates/deployment.yaml`, or a value of `config/dev/values.yaml` it reads).

**`scripts/push-delivery.py` makes the push**, of the commit the driver gated and scanned and of no
later one, and decides whether it has a roll check:

- A PilotApp push has one. Its build may still roll nothing, which ends the check.
- A PilotDeploy push has one where it rolls the pod: the command renders the chart for the dev
  stage, as Argo CD does, at the pushed commit and at the one `pilot-dev` last synced, and compares
  the pod the Deployment `pilot` gets. Nothing else there replaces it: no reloader restarts it for a
  changed Secret, and `pilot-collector` is a Deployment of its own. A push that leaves the pod alone
  is a plain `git push`.
- It waits for a roll under way first, eleven minutes at most, until one ready pod stands. A stage
  that has no pod at all by then has nothing to watch, and the push, which may be the one that mends
  it, goes out plainly.

The check itself is `scripts/roll-check.py`, which makes the push once it is measuring. Its exit is
the command's, and Acceptance's to rule on; whether the push went out the driver asks `origin`.

It lists `pilot-dev`'s pods first, up to three tries of 10 s each, and writes the one pod that runs
before the push to `tmp/roll/old`. It stops at once, the push not run, unless the listing names
exactly one pod: none means the listing failed, a roll is between its two pods, or `pilot-dev` is
not deployed yet (a first deploy has no roll check); two, a roll already under way. It then probes
the site every half second, with reads that write nothing, and runs the push only once both URLs
have answered, so the roll is measured from its start; a push that fails ends the check. It lists
the pods every 5 s, and ends on its own once a listing had the new pod ready and the site has been
back for 15 s, which it still reads. Where the site does not come back, it ends ten minutes after
the gap opened, as long as `track_build.py` gives Argo CD for the whole roll. It never goes on for
longer than 80 minutes after the push (`--timeout`): the build's wait above, 74 minutes at its
longest and with the whole roll in it, up to the new pod's readiness, and those 15 s after it. A
PilotDeploy push has no build before its roll, and 15 minutes. The `timeout` in `.aiworkflowrc` sits
above the longest wait for a roll under way and the window together, so that a roll that outlives
the window ends in the check's own exit and its tally rather than in `timeout`'s `124`. It ends
early, too, as soon as the build its push started has ended and rolls nothing: other than green, or
green with no pin line in its console, as one that skipped its work ends; a roll that has started by
then is still watched to its end. Where the push moved this checkout's `origin/main`, the check
follows that commit's `PilotApp/Build-Main` build with a `track_build.py` of its own, whose progress
is in `tmp/roll/build` and whose copy of a failed build's console is beside it, and a build that a
newer one superseded is followed into that one. A push no such build follows, a PilotDeploy push or
one whose build never appears, is watched for its roll alone. [The follow](#following-a-build) comes
after it, which diagnoses the build and follows the pin commit into Argo CD. The check prints how
often each URL gave each status. `/` answers `200` (the UI's nginx) and `/api/auth/self` answers
`401` (the backend, through that nginx, refusing a request with no session); any other status is a
failed read: a `502` or `504` is nothing answering behind a proxy, a `503` traffic that reached a
pod while it was not ready, a draining one included, and a `000` no answer at all. `tmp/roll/probes`
has each answer's time (UTC), and `tmp/roll/pods` each listing of the pods to set beside it: a pod's
name and phase, each container's readiness and its own, and its deletion's time and grace, `<none>`
until its termination starts, through which its phase stays `Running`. The pod the roll produced is
named in `tmp/roll/new`, which is empty where the last listing had none but the old one. The next
check wipes `tmp/roll`, so the command copies it to `roll` in its own folder.

**A read that fails in the gap is the strategy's, and no finding. Any other failed read is one.**
The check tells them apart:

- The gap opens when the old pod stops serving, 15 s after its termination started, which the pod's
  own data gives: its deletion's time less its grace. The API server's clock is not this
  environment's, so the check opens the gap 2 s before that time, though never before the last
  listing that had the old pod with no termination, and at that listing where none caught the
  termination. A read counts by when it began, so one that failed while the old pod still served is
  a finding.
- It closes for each URL by itself, at its first good read after the old pod is gone. The front door
  may need a moment after the new pod is ready, and one URL may be back before the other: a read
  that fails until then is the gap's, and one that fails after its URL came back is a finding.
- With no roll there is no gap, and every failed read is a finding.

It prints how long the site was down, from when the first failed read in the gap began until both
URLs were back. Two minutes hold the old pod's longest drain, 55 s of its grace, and a start of the
new one of a minute; a longer gap is a finding of its own.

Its exit status says how the roll went:

| Exit | Meaning |
|------|---------|
| `0` | The new pod is ready, the site was down for two minutes at most, and no read failed outside the gap. |
| `1` | As `0`, but a read failed outside the gap, a finding; the summary gives the first and last such read's time. |
| `2` | The old pod outlived the check, a finding: no roll came within 80 minutes, 15 after a PilotDeploy push, or the old pod's termination did not end within ten. |
| `3` | As `2`, and a read failed outside the gap, a finding too. |
| `4` | No check, and no push: the listing failed three times, or named no pod or two, or the chart did not render. The driver tries the push again, three times in all. |
| `5` | The push failed, and nothing was measured. Fix the push and run it again. |
| `6` | The build the push started ended other than green, failed or aborted, so nothing rolled. The finding is the build's, the follow's exit `1`; the push that fixes it gets a check of its own. |
| `7` | As `6`, and a read failed, a finding too. |
| `8` | The build the push started ended green and wrote no pin, so nothing rolled. Where its description opens with `Skipped:` it had nothing to build, which is no finding, and no deployed check is owed; any other is a finding. |
| `9` | As `8`, and a read failed, a finding too. |
| `10` | The site came back, but was down for over two minutes, a finding. `tmp/roll/pods` shows what took the time: the old pod's termination, or the new one's start, by a long migration or by waiting, `Pending`, for memory on its node ([`deployment.md`](deployment.md#the-roll)). |
| `11` | As `10`, and a read failed outside the gap, a finding too. |
| `12` | The old pod is gone and the roll did not end, a finding: no new pod got ready, or one did and a URL still does not answer as expected. `track_build.py`'s exit `5` or `6` has the diagnosis. |
| `13` | As `12`, and a read failed outside the gap, a finding too. |

One roll at a time: a push waits until the check of the one before it has ended. A plain push has
git's own exit, and its output says that it had no check. After an exit `2`, `3`, `12` or `13` the
stage may be down, and then the push that mends it ends in a failed read whatever its own roll does,
since the reads before that roll fail.

## Where the session delivers

In two cases Acceptance's session pushes and waits in the driver's place, and its dispatch says so:

- **the plan says the slice is delivered by hand**, for one of the reasons
  [above](#the-order-of-the-pushes), with the order it goes in;
- **the driver left `origin` out of a repo**, the rebase conflicting or both sides adding
  migrations.

The gate, the project's checks and the devlock came before it as in any slice, so production's pod
and images are on record too. The session does the rest at step 3 of
[`slice-test-plan.md`](slice-test-plan.md#3-the-push-where-this-session-delivers), with the driver's
own commands, each run from the root of the repo it is about:

1. **Rebase, never force**, each repo the dispatch says the driver left `origin` out of, and any
   whose `origin` has moved since: `git fetch -q && git rebase origin/main`. In PilotApp, where both
   sides added migrations, the slice's alembic revisions are renumbered after origin's head
   (`backend/alembic/versions/`: the file's number, its `revision`, its `Revises:` and
   `down_revision`, the first of them revising origin's head), so that a revision clash is no push
   blocker. PilotDeploy's `origin/main` moves with every green PilotApp build, which commits its
   pins there, and ArgoCDDeploy's and Architecture's with the whole estate's pushes: a rejected push
   means a commit landed first, so fetch and rebase again.
2. **Run the gate on the rebased tree**, which nothing has run against: PilotApp's as
   [`suites.md`](suites.md#a-full-run-by-hand) has it, another repo's from its own root. A red tree
   is not pushed; the red is a finding.
3. **Scan and read what the driver has not.** A rebase that resolved a conflict or renumbered a
   revision, and any commit of the session's own, came after the driver's scan and after the slice
   review, and a repo with no entry in the table was never scanned. Run the scan again in each repo
   to be pushed, over `origin/main..main`, and read those commits in `git log -p origin/main..main`
   for what a public repository never carries and no pattern finds
   ([`change-discipline.md`](change-discipline.md#public-code-private-specs)). What is found comes
   out of the history before the push; it is never pushed:

   ```bash
   scripts/scan-credentials.py                                  # PilotApp; exit 0
   (cd ../PilotDeploy && ../PilotApp/scripts/scan-credentials.py)   # and so in each other repo
   ```

4. **Push in [the order above](#the-order-of-the-pushes)**, a repo at a time, and follow each to its
   end before the next. The range is read before the push, since `origin/main` moves with it. Run
   both in the background, one after the other:

   ```bash
   RANGE="$(git rev-parse origin/main)..$(git rev-parse main)"
   timeout 6600 scripts/push-delivery.py; echo "exit $?"            # the roll check's exits
   timeout 7200 scripts/follow-delivery.py "$RANGE"; echo "exit $?" # 0 delivered, 1 the build, 2 the rollout, 3 it could not tell
   ```

   PilotDeploy's are the same two, `../PilotApp/scripts/…` from its root. The check's files are then
   in `tmp/roll`, and the follow's logs in `tmp/delivery`, of PilotApp. PilotProjects and AIWorkflow
   are a plain `git push origin main`, with nothing to follow. A push to Architecture or
   ArgoCDDeploy is followed by its job, and ArgoCDDeploy's into the registry too, as [a stage's
   first deploy](#a-stages-first-deploy), step 3, has it. A red build or a rollout that failed is a
   finding here, and [what the exits mean](#following-a-build) holds.

## A stage's first deploy

While Argo CD has no Application for a stage (`cexec iac kubectl -n argocd-prd get application
pilot-<stage>` answers `NotFound`), the slice that adds it takes it live. Its plan has it delivered
by hand, since each push waits on something the one before it made, and the session follows each
push as the step says. The commands name `pilot-dev`, whose first deploy also put production on the
`prd` branch (step 2).

1. **PilotDeploy's `main`**, with the stage's `config/<stage>/`: its `values.yaml` holds every key
   the build pins, pinned to images the registry holds (a build's tag, never the `:0` seed), so
   that the stage syncs before PilotApp's push; its `terraform.tfvars` sets `manage_webhook =
   false`, the repository's one webhook being production's. Follow the push into the Applications
   that track `main` already with `scripts/follow-delivery.py`; with none, `track_build.py` refuses
   with exit `3`, and there is nothing to follow.
2. **PilotDeploy's `prd`, while `origin` has none** (`git -C ../PilotDeploy ls-remote --heads origin
   prd` prints nothing). It is made once, by hand, at the commit step 1 pushed, whose
   `config/prd/values.yaml` pins no `:prd-<n>` tag: the promotion job admits that tip unrecorded
   and refuses every other one no release records ([`deployment.md`](deployment.md)). Production's
   render there is the one `pilot-prd` runs, so moving it onto `prd` (step 3) rolls nothing. The
   push starts `AaC/PilotDeploy`'s first build from `prd`:

   ```bash
   git -C ../PilotDeploy show HEAD:config/prd/values.yaml | grep -cE '^[^#]*:prd-[0-9]'   # 0
   git -C ../PilotDeploy push origin "$(git -C ../PilotDeploy rev-parse HEAD):refs/heads/prd"
   timeout 900 track_build.py AaC/PilotDeploy --hash "$(git -C ../PilotDeploy rev-parse HEAD)" --appear-timeout 120 --diagnose
   ```

   From then on only the promotion moves `prd`.
3. **ArgoCDDeploy**, the stage's entry. Follow `AaC/ArgoCDDeploy` by the pushed commit, and the
   registry's sync:

   ```bash
   timeout 900 track_build.py --deploy ArgoCDDeploy main "$(git -C /work/scratch/ArgoCDDeploy rev-parse HEAD)"
   ```

   The Application `releases` rolls the commit, and that creates `pilot-<stage>`. `argocd-prd`, Argo
   CD's own Application, follows the same repo and branch and is synced by hand on purpose, so the
   run ends `7` with `argocd-prd` the one Application reported as having no automated sync policy,
   or `0` if it had compared the commit already. Either is the expected end when the summary lists
   `releases` as rolled; anything else is a finding. An Application the commit moved onto another
   branch, `pilot-prd` onto `prd`, is `Synced` there at the commit it ran before, its pod the one
   recorded before the first push:

   ```bash
   cexec iac kubectl -n argocd-prd get application pilot-prd \
     -o jsonpath='{.spec.source.targetRevision} {.status.sync.revision} {.status.sync.status} {.status.health.status}{"\n"}'
   ```

4. **The first sync**, which has no pod before it and so no roll check. `pilot-dev` syncs on its
   own: Argo applies the chart's Namespace `pilot-dev` first, before it creates the hook Job; then
   the PreSync hook (Job `tf-presync-pilot-dev` in `argocd-hooks`) applies PilotDeploy's Terraform
   with `config/dev/`, which makes the stage's role and database, `pilot_dev_db`, on `postgres-pas`
   and writes the Secret `pilot-db` into `pilot-dev`; then the secret generators and the
   ExternalSecrets; then the Deployment, whose init container `migrate` applies the migrations
   before the backend starts. Follow it:

   ```bash
   timeout 300 sh -c 'until cexec iac kubectl -n argocd-prd get application pilot-dev -o name; do sleep 5; done'
   git -C ../PilotDeploy fetch -q
   timeout 900 track_build.py --deploy PilotDeploy main "$(git -C ../PilotDeploy rev-parse origin/main)"
   ```

   Exit `0` is `pilot-dev` `Synced` at that commit and no longer `Progressing`. Read the hook's
   apply at once, while its pod is still there to read:

   ```bash
   cexec iac kubectl -n argocd-hooks logs job/tf-presync-pilot-dev | grep -E 'Creation complete|Apply complete'
   ```

   On the first sync `module.db`'s role, database and Secret are among the resources it created; a
   later sync applies `0 added`. The site's name and certificate follow the sync
   ([`slice-test-deployed.md`](slice-test-deployed.md), step 5).
5. **PilotApp**, last, now that the stage runs, so that its build's pin commit rolls `pilot-dev`
   under the roll check, as every later one does. Push and follow it with the two commands of [where
   the session delivers](#where-the-session-delivers); then `git -C ../PilotDeploy fetch -q && git
   -C ../PilotDeploy show origin/main:config/dev/values.yaml` pins the three images to `:dev-<n>`
   and `config/prd/values.yaml` to `:prd-<n>`, `<n>` the build's number. Bring the local PilotDeploy
   up to it (`git -C ../PilotDeploy rebase origin/main`).

