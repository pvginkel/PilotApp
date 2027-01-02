# Slice delivery: the push, the build and the rollout

How what a slice's run committed reaches `origin` and `pilot-dev`. The run loop's driver does it,
with no session: it runs this project's checks, pushes once and follows the build and the rollout to
their end. A short session, Acceptance, then rules the criteria on what was delivered
([`slice-test-plan.md`](slice-test-plan.md)).

The commands are this project's own. `.aiworkflowrc`'s `[delivery]` table names them for each repo
the driver delivers, and each script's own text says what it does and what its exits mean:

| Command | PilotApp | PilotDeploy | PilotProjects, AIWorkflow, KubeCoderConfig |
|---------|----------|-------------|--------------------------------------------|
| `scripts/scan-credentials.py`, [before the push](#before-the-push) | yes | yes | yes, and every other repo |
| `scripts/production-record.py`, [before the push](#before-the-push) | yes | yes | no |
| `scripts/push-delivery.py`, [the push](#the-roll-check) | yes | yes | no, a plain `git push` |
| `scripts/follow-delivery.py`, [after it](#following-a-build) | yes | yes | no, `true`: a push starts nothing |

Each runs by hand too, as [where the session delivers](#where-the-session-delivers). The two checks
stand under a `timeout` of 15 minutes, and the push and the follow end by themselves inside the three
hours after which the driver ends a command.

**The fixes pass delivers with the same commands and has no Acceptance.** It pushes what the operator
had fixed once they answered the close-out report. No session looks at the stage behind it, so nobody
rules on the exit of the push command there, runs [the deployed checks](slice-test-deployed.md) or
compares production with its record.

This page has what PilotApp alone knows: what the commands do, what their exits mean, the order the
pushes hold and what a session does where it delivers in the driver's place. What the driver does
around them, what holds a push, what it makes of each exit and where it stops, is in the `dev`
plugin's docs: `docs/run-loop.md`, § After the last phase and § The fixes pass, and
`docs/project-contract.md`, § Delivery. What a slice's plan has to say for its delivery is in
[`change-discipline.md`](change-discipline.md#what-a-plan-owes-the-delivery), which the plan-writer
and the plan review are handed.

## Before the push

Two checks of this project's run over the range about to be pushed, and one that fails holds the push:

- **The scan for credentials**, `scripts/scan-credentials.py`, in every repo the slice reaches: those
  of the table, and by its key `others` any that has no entry there, as Architecture, which is
  public. It reads all that the push adds, as `git log -p` shows it, the commit messages and the
  paths included, and a line that a later commit of the range takes out again. It looks for the
  patterns of tokens and keys, for a generated value written as a literal, and for the values of this
  environment's own secrets, the two credentials of the test account among them. It names where a hit
  is and never prints what it found. [A hit](#a-hit-of-the-scan) is always a stop. What has no
  pattern, an excerpt of a real project, chat or decision document, is the slice review's to find
  ([`change-discipline.md`](change-discipline.md#public-code-private-specs)).
- **Production as it stands**, `scripts/production-record.py`, before a push of PilotApp or
  PilotDeploy. Production's pod of the Deployment `pilot` and its images, the commit PilotDeploy's
  `prd` is at and the release that moved it there are recorded in the file `production` in the
  command's folder, for Acceptance, which compares them once the stage has rolled
  ([`slice-test-deployed.md`](slice-test-deployed.md), step 1). The other pods there, the
  collector's, Core's, the fleet's MCP server's and the status-matrix glue's
  ([`deployment.md`](deployment.md#what-runs)), are not in the record.

**The devlock** (D024) is the lease `slices/.devlock.lock` in the spec repo, the mount every
environment of the project shares, so that two slices never push, roll and check `pilot-dev` at once.
The driver takes it and lets it go, and no session does either.

### A hit of the scan

**A hit always stops the run, and the operator alone clears it.** Nothing that a slice commits or
leaves in the tree does: the scan that runs is the one PilotApp's `origin/main` has, not the tree's,
and no list of exceptions stands anywhere. A change of the scan itself, or of its line in
`.aiworkflowrc`, is a hit too, since later pushes are scanned with it.

The stop is a document with the end of the scan's output, a line a hit with its place, its rule and
an id. Then:

1. **The operator says what each hit is.** They look at the line in the commit named, or have
   somebody look, and answer the document:
   - **None is a secret**, a test's invented key say: `Accept it`. That covers every hit the
     document lists, and needs no note. A note with it is the reason, and has to say that they are
     none: "These are not secrets", "Invented for the tests".
   - **It is a secret:** `Clear it`, and in the note who takes it out. The commit that has it has to
     change, since a later one does not take it back out of the history, so somebody rewrites the
     slice's unpushed commits. A secret that was anywhere else meanwhile is revoked too.
   - **Some are none and others are secrets:** `Clear it`, with a note that begins `accept <id>`,
     with one id or several, for those that are none. What to do with the others goes behind a full
     stop, with no id in it. **An id clears its hit at once, whatever the note says behind it**:
     `accept <id>, once it is revoked` waits for nothing. So the id of a secret goes into no note.
2. **The scan runs again and reads the answer** in the slice's `asks/`, where Pilot writes it, so
   nobody enters it anywhere. It lets a hit pass that a person's answer accepts, never Pilot's own
   (`by: agent`), and prints it as `ACCEPTED`, with the document and the words. An answer that leaves
   in doubt what it accepts clears nothing, and the output names it: one without ids whose reason
   says so of some of the hits alone ("only the second is invented"), sets a condition, or does not
   say that they are none.

An acceptance covers what was looked at: that value under that rule in that file. Another value in
the file, or the same one elsewhere, is a new hit. A private key is looked at whole, so a key whose
lines change is another. It holds for this slice alone.

## The order of the pushes

The driver pushes one repo at a time and follows each to its end before the next, in the order that
`plan.md` names, or else in that of their paths, PilotApp before PilotDeploy.
[`change-discipline.md`](change-discipline.md#what-a-plan-owes-the-delivery) says what a plan has to
name, for these reasons:

- **PilotDeploy goes first in a slice that changes both**, so its plan always names the order. A
  build of PilotApp pins its images in PilotDeploy (`cicd.writeVersionPins`): it edits
  `images.pilot`, `images.pilotUI`, `images.collector`, `images.codeproxy`, `images.core`,
  `images.coreUI` and `images.tools` in `config/dev/values.yaml` and `config/prd/values.yaml` in
  place, in one commit, and fails on a file or key that PilotDeploy's `origin/main` does not
  already hold. A key the slice adds there has to be on `origin` before that build, and so does
  what the new image needs of the chart. Where neither side needs the other it still goes first,
  because every green build that did not [skip its work](#following-a-build) commits its pins to
  PilotDeploy's `main`, which then has to be taken in and tested again before a push there.
- **The image first, where the chart needs the new image**: the order is `- root`, then
  `- ../PilotDeploy`. The driver follows PilotApp's build to its end and takes in the pin commit it
  made before it pushes the chart.
- **A slice that reaches a repo with no entry in the table is delivered by hand**, since no command
  here follows what a push there starts, and the driver would go on to the next repo at once.
  ArgoCDDeploy and Architecture are such: no environment of the project declares them, and preflight
  fails every run on an entry whose clone is not there. The scan runs over them all the same, before
  that session starts. They are the estate's, and a push there needs the operator's ruling in the
  plan too. Where the plan left `by hand` out, the driver pushes the repo and follows nothing, and
  Acceptance follows the build ([`slice-test-plan.md`](slice-test-plan.md#0-preconditions)). The
  fixes pass has no session to deliver by hand, so there the driver always pushes such a repo itself,
  and nobody follows what that starts.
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
| PilotApp | `PilotApp/Build-Main` (`Jenkinsfile`: the suites and the images of [each part that what changed asks for](deployment.md#the-parts-a-build-runs); once all of it is green, eight images at `dev-<n>`, those of a part that did not run tagged again, their `dev-latest` moved and the pin commit of seven for both stages made) and `AaC/PilotApp` (`Jenkinsfile.architecture`: validates and archives `docs/architecture/*.yaml`) |
| PilotDeploy's `main`, the build's pin commits included | `AaC/PilotDeployDev` (`Jenkinsfile.architecture-dev`: generates and publishes the `pilot-dev-deploy` model, the dev stage's), and `pilot-dev` rolls it |
| PilotDeploy's `prd`, which a promotion moves | `AaC/PilotDeploy` (generates and publishes the `pilot-deploy` model, production's) |
| Architecture | `AaC/Architecture` |
| ArgoCDDeploy | `AaC/ArgoCDDeploy` |
| PilotProjects, AIWorkflow, KubeCoderConfig | nothing |

**A PilotApp push of docs alone builds nothing.** Where only docs or environment configuration
changed since the last green build (`docs/`, each app's `apps/<app>/docs/`, the root's Markdown,
`.kubecoder/`, `.vscode/`, the workspace file and `.aiworkflowrc`: `scripts/build-parts.py`),
`PilotApp/Build-Main` runs no test, builds no image, moves no `dev-latest`, writes no pin and ends
green. Its description opens with `Skipped:` and names that green build. Nothing rolls, so
`pilot-dev` stays as it was and no [deployed check](slice-test-deployed.md) is owed. The build
judges everything since the last green one, not the push alone, so such a push after a red or a
superseded build runs the parts that build still owed. A build a person starts runs everything. Its
description says what it runs and why. Either way the push is made and followed as any other.

`PilotApp/Promote-PRD` has no trigger, and nothing here starts it.

`AaC/Architecture` also runs after every green `AaC/PilotApp`, `AaC/PilotDeploy` and
`AaC/PilotDeployDev` build (an upstream trigger, after a 90 s quiet period). `track_build.py` does
not wait for it: it follows an `AaC/*` build to that build's own result alone.

**`scripts/follow-delivery.py` follows a push to its end**, with the fleet's `track_build.py`:

- **PilotApp's**: `PilotApp/Build-Main`, and once a build is green its pin commit into Argo CD; then
  `AaC/PilotApp`. `track_build.py` reads the pin line from the console
  (`pvginkel/PilotDeploy <sha> pins config/dev/values.yaml, config/prd/values.yaml.`) and waits
  until every Application that follows the commit has rolled it: one whose source tracks
  PilotDeploy's `main` and whose values files name a pinned file, which is `pilot-dev` alone, since
  `pilot-prd` tracks `prd`. A build that skipped its work prints no pin line, and the wait ends with
  it. The pin commit starts `AaC/PilotDeployDev` alone, which is not followed.
- **PilotDeploy's**: every commit of the pushed range into `pilot-dev`, the newest first, since
  `track_build.py --deploy` goes by one commit's own diff and a commit of docs may stand on one of
  the chart's; then `AaC/PilotDeployDev`. An empty commit has Argo CD [run a failed sync
  again](#a-sync-run-again), so the newest commit of the stage's under it is followed in its place.

**Which build says how the push ended.** The command asks Jenkins for every build a job still has
and goes by those that carry the pushed commit: checked out at it, or at one that stands on it,
whoever started them. The first of these that there is counts:

1. **The first one that no newer one superseded, where it is green and skipped its work**: the push
   gave it nothing to build, whatever a later push's build does.
2. **The newest green one that did its work.** It is followed into Argo CD.
3. **One that runs, or waits in the queue.** It is waited for until its time is over, and Jenkins is
   asked again. A commit that no build carries yet is given two minutes for one.
4. **A green one further on that skipped its work.** It does not count after a red build of the very
   commit, which had work to do.
5. **The newest red one of the very commit**, or, where a newer build superseded the commit's own,
   the first red one that carries it.

So the command can be started again on the same commit at any time, days later too, and a red build
is over once somebody built it again. A build superseded by a newer one is no red.

It needs `JENKINS_TOKEN`, which this environment projects, and the clone of `../PilotDeploy`, which
it fetches. It ends by itself within two and three quarter hours. A wait for a build has 130
minutes, above everything it can take: the 120 s the build may take to appear, a build superseded at
the end of its time, and the one that replaced it. A roll has 15, above the 120 s Argo CD may take
to see the pin commit and the ten-minute roll deadline after that, so that a slow one ends in
`track_build.py`'s own exit with its diagnosis. A build is counted at the `Jenkinsfile`'s own cap,
`timeout(time: 60, unit: 'MINUTES')`, past which Jenkins aborts it, rather than at what builds take,
which follows the load on their nodes: the Playwright suite's every test runs about twice as long
when its Job's node is busy. A change to that cap changes the script's `BUILD_WAIT` and the roll
check's `BUILD_LONGEST` with it.

**Its exit is how the push ended**, and its last line says it in words, with the build it goes by:

| The command | What it saw | What it is for the slice |
|-------------|-------------|--------------------------|
| `0`, delivered | Every build is green and `pilot-dev` rolled the commit, or nothing had to roll | The deployed checks are next. The roll check ended before the follow began, which it does once the site has been back for 15 s. A build that skipped its work, which the last line says, owes no deployed check. |
| | `track_build.py`'s `8`: the stage rolled the commit and is unhealthy by a CronJob's run from before the sync alone | As above. The push did not cause it, and Acceptance reports it to the operator. |
| `1`, the build is red | A build failed or was aborted, and nothing was followed into Argo CD | [A red build](#a-red-build). |
| | `AaC/PilotApp` or `AaC/PilotDeployDev` alone is red, which the last line says | The stage does run the slice. The architecture model is what the fix is for. |
| `2`, the rollout failed or never came | `track_build.py`'s `5`: the sync failed, an error condition, or the Application settled `Degraded` or `Missing` | The diagnosis written into the command's folder names the failing resources and holds the PreSync hook's log. What a cause outside the slice broke, [a sync run again](#a-sync-run-again) mends. |
| | Its `6`: the Application had not rolled the commit ten minutes after Argo CD saw it | As for `5`, its diagnosis beside it. |
| | Its `7`: Argo CD never saw the commit (a lost webhook), or the sync is not automated | As for `5`. This kubeconfig cannot sync or refresh an Application, and waiting longer does not help. |
| | A green build that did its work and gave no Application a commit to roll | As for `5`: it wrote no pin, or nothing follows the pin it wrote. |
| `3`, it could not tell | Jenkins or the cluster did not answer for two minutes, a fetch failed, there is no clone of PilotDeploy, or its time ran out, the last line naming a build that still runs | The cause is put right, and the command is run again on the same commit, which starts no build. |
| | A build ended before its checkout, so that Jenkins has no commit for it, or none ever came. The output names each one that may be the push's, and its console is kept in the command's folder | The build is lost, and is [made again by a push](#a-build-made-again) of an empty commit, which the last line gives as a command. |

Where the first of a repo's jobs is green, the second's red or silence is the command's exit.

### A build made again

**Nobody starts one by hand for a slice**, by Rebuild or by Build Now: its roll would come with the
devlock free and no roll check. An empty commit goes on top and is pushed as any other, so that its
roll is under both. Its build does all that the one before it left undone, since
`scripts/build-parts.py` judges everything since the last green one.

**After a red build** the driver makes that commit. **After a lost build**, one that ended before its
checkout or never came, it is made by the session that resumes the run or the fixes pass, which
stopped on the follow's `3`:

1. Find why the build was lost, from the console that the follow kept of one that did start, and see
   that the cause is gone.
2. `git fetch` in the repo whose build was lost. Where `origin/main` has moved on past the pushed
   commit, no commit is needed: the later push's build carries this one too, and the resume finds it.
3. Otherwise make the commit there, on `main`, as the follow's last line has it:

   ```bash
   git -C <the repo> commit --allow-empty -m "Build it again: the last push's build was lost"
   ```

4. Then resume. **A resume without the commit stops again**: it follows the same commit, for which
   there is still no build.

A session that [delivers in the driver's place](#where-the-session-delivers) makes the commit too, and
pushes it with `scripts/push-delivery.py`.

A build that somebody did start by hand counts all the same, as a later push's does: started again
on the same commit, the follow goes by [the build that counts now](#following-a-build).

### A sync run again

**Argo CD tries a sync that failed a few times more, and then never again for that commit.** Once a
cause outside the slice is gone, as a provider's download that timed out in the PreSync hook, one of
two things has it try again:

- **The operator presses Sync** on `pilot-dev` in Argo CD, which this environment's kubeconfig cannot.
- **An empty commit on PilotDeploy's `main`**, which is a new revision to sync, as `4fb3fb3` was for
  `b8cdb6c`. It is made and pushed as one after a lost build, with a message that says what it runs
  again. Only a run that reaches PilotDeploy pushes there. An empty commit in PilotApp on top of a
  green build comes to the same by a longer way: its build runs everything and commits new pins, a
  new revision too.

The follow, run again on the commit whose rollout failed, then says how that ended.

### A red build

**The failing tests are listed by name**, in the file `DEV_FAILED_TESTS` names, as
[`suites.md`](suites.md#a-tests-name) has them: the command reads them from the reports the
backend's suite, Playwright's and the frontend's unit suite give Jenkins. What the driver does with
the list, and with a red that has none, is the plugin's `docs/run-loop.md`'s to say. A test that
Playwright's retries in CI passed is not red there, and is in no list.

**The list is all that is red, or there is none**, since the driver takes a part for the whole. There is none
where a stage beside those three suites is red (Core's three suites, the MCP server's, the two client packages',
the root's, a library's of `libs/`, `pilot-core-frame`'s, `pilot-agents-ui`'s, the moves', the look for a
transcript, the sidecar's tests, the editors' proxy's, the collector's, an image, or `Build codeproxy`, after
which no suite runs), where a red suite reported no failed test, as one that ran out of its time does, where
Playwright or the unit suite met an error that belongs to no test, as a file that does not load, and where
`AaC/PilotApp` is known to be red too. The output says why, and the test-fixer goes by it and by the logs in the
command's folder: the build's console, and the output of each red Job's suites, Core's and the MCP server's too,
which the console does not have. A stage of a part that the build did not run is no red one.

## The roll check

**Every roll of a pod that the site needs is watched from before its push until the new pod
serves.** `pilot-dev` has two such pods: Core's, whose page server is what the site's address leads
to and has [the shell](../apps/core/docs/shell.md), and Pilot's own, today's app's, whose page, API and editors that page
server passes on. Core's going takes the site down, and Pilot's own going all that is today's app's. Each rolls under the
strategy `Recreate`, as on production: the old pod is gone
before the new one starts, so every roll has a gap in which the site, or that part of it, answers nothing, from when the
old pod stops serving until the new one is ready ([`deployment.md`](deployment.md#the-roll)). A push
rolls both at once, as a PilotApp build does, or one alone, and either way there is one gap.
Measured with Pilot's own pod alone, it lasted 27 s and 70 s on `pilot-dev` and 57 s on production.
Each of an old pod's containers goes on serving for 15 s after its termination starts, then the
backend drains: its `preStop` calls `/health/drain` and waits for it 40 s at most, and the drain
stops the backend's long-lived jobs (Pilot's fleet stream, relays and timers) within
`GRACEFUL_SHUTDOWN_TIMEOUT`, 20 s. Nothing drains to completion: a relay cut mid-turn is resumed by
the new pod. The termination grace is 70 s (15 + 40 + 15), so an old pod is gone within 70 s. This
environment reads the prd cluster, where both stages run, but cannot roll anything there (its
kubeconfig is read-only outside `development`), so the check rides the roll a push causes: a
PilotApp push, whose build pins a new number for every image unless it skips its work, and a push to
PilotDeploy's `main` that changes the pod template of either Deployment on dev
(`chart/templates/deployment.yaml`, `chart/templates/core.yaml`, or a value of
`config/dev/values.yaml` they read).

**`scripts/push-delivery.py` makes the push**, of the commit the driver gated and scanned and of no
later one, and decides whether it has a roll check:

- A PilotApp push has one. Its build may still roll nothing, which ends the check.
- A PilotDeploy push has one where it rolls either pod: the command renders the chart for the dev
  stage, as Argo CD does, at the pushed commit and at the one `pilot-dev` last synced, and compares
  the pods the Deployments `pilot` and `pilot-core` get. Nothing else there replaces one: no
  reloader restarts it for a changed Secret, and `pilot-collector` and `pilot-tools` are Deployments of
  their own. A push that leaves both alone is a plain `git push`. So is one of the status-matrix glue
  alone, which dev does not run ([`deployment.md`](deployment.md#what-runs)).
- A push where the site cannot roll is plain at once. That is any push, of either repo, while
  `pilot-dev` gives one of the two Deployments no pod, as while it is [held
  down](deployment.md#the-roll), and a PilotDeploy push by whose commit one of them gets none.
- Any other push waits for a roll under way first, eleven minutes at most, until a ready pod of each
  Deployment stands, and then settles whether the push rolls. After that time it has the check watch
  the only pod there is of either, ready or not. Where one of the two has no pod, or one that does
  not end its termination beside a successor that is not ready, nothing serves and there is nothing
  to watch: the push, which may be the one that mends the stage, goes out plainly. A pod that ended,
  `Failed` or `Succeeded`, as an eviction leaves one, counts nowhere.

The check itself is `scripts/roll-check.py`, which makes the push once it is measuring. Its exit is
the command's, and Acceptance's to rule on. The driver does not go by it: it asks `origin` whether the
push went out. So in the fixes pass, which has no Acceptance, nobody rules on it.

Its files are in `roll` in the command's folder, and in `tmp/roll` for a run by hand, which the next
such run wipes:

| File | Holds |
|------|-------|
| `old`, `new` | The two pods that stood before the push, and those the push produced, a line each: `new` has none of a Deployment that did not roll, or whose new pod the last listing lacked |
| `probes` | Each answer of the site: its time (UTC), its status, the error that a JSON answer names, and its URL |
| `pods` | Each listing of the pods, to set beside it: name, Deployment and phase, each container's readiness and the pod's own, its deletion's time and grace, `<none>` until its termination starts, through which its phase stays `Running`, and the hash of its template |
| `build`, `summary` | How the check followed the push's build, and what that came to, with a failed build's console beside them |

1. **It lists the pods of `pilot` and `pilot-core`**, in up to three tries, and takes one of each to
   watch: the ready one, or the only one there is. Where either has neither it stops, the push not
   run. A first deploy has no pod and no roll check.
2. **It probes the site** every half second, with reads that write nothing, and runs the push only
   once each of three URLs has answered, so that the roll is measured from its start. A push that fails, or
   takes over two minutes, ends the check. `/` answers `200`, the shell, which Core's page server has itself, whatever
   today's app does. `/ui/projects/` answers `200`, today's page, by Pilot's own page server behind Core's.
   `/api/projects/no-such-address`, which no route has and
   which needs no session, answers `404` with the error `Resource not found`, the backend's own. Any
   other answer is a failed read:
   - a `502` or `504` is nothing answering behind a proxy;
   - a `503` is traffic that reached a pod while it was not ready, a draining one included;
   - a `000` is no answer at all, or a name that does not resolve;
   - `404 No app has this address` is Core's page server's own `404`: it no longer passes the API
     on.
3. **It lists the pods every 5 s**, and ends once a listing had a new pod ready for each Deployment
   that rolled and the site has been back for 15 s, which it still reads. Where the site does not
   come back, it ends ten minutes after the gap opened, as long as `track_build.py` gives Argo CD
   for the whole roll. A pod of the old one's template is no roll's, since every roll changes it:
   where the old pod is evicted or deleted, the one its ReplicaSet makes in its place is the pod to
   watch, and the check goes on to the push's own roll.
4. **It follows the push's `PilotApp/Build-Main` build** beside that, with a `track_build.py` of its
   own, where the push moved this checkout's `origin/main`; a build that a newer one superseded is
   followed into that one. What the build comes to ends the check, or cuts its time, while both old
   pods still stand. One that rolls nothing ends it: other than green, or green with no pin line in
   its console, as one that skipped its work ends. One that wrote its pins leaves the roll 15
   minutes, so that a sync that fails does not hold the stage for the rest of the time, and one that
   is not followed leaves 75. A roll that has started is always watched to its end.

It waits for a roll to begin for 137 minutes after a PilotApp push at most: the build's two minutes
to appear, a build superseded at the end of its 60, the 60 of the one that replaced it, and 15 for
the roll. A PilotDeploy push has no build before its roll, and 15 minutes. Every command it runs has
a limit of its own, so that the whole push ends within two hours and 56 minutes whatever hangs. [The
follow](#following-a-build) comes after it, which diagnoses the build and follows the pin commit
into Argo CD.

**A read that fails in the gap is the strategy's, and no finding. Any other failed read is one.**
The check tells them apart:

- The gap opens when the first of the two old pods stops serving, 15 s after its termination
  started, which the pod's own data gives: its deletion's time less its grace. The API server's
  clock is not this environment's, so the check opens the gap 2 s before that time, though never
  before the last listing that had that pod with no termination, and at that listing where none
  caught the termination. A read counts by when it began, so one that failed while the old pods
  still served is a finding.
- It closes for each URL by itself, at its first good read after every old pod that rolls is gone.
  The front door may need a moment after a new pod is ready, and one URL may be back before the
  other: a read that fails until then is the gap's, and one that fails after its URL came back is a
  finding.
- With no roll there is no gap, and every failed read is a finding. An eviction
  opens none either: the reads that failed meanwhile are a finding, whatever the roll comes to.

The check makes no exception for [a push that moves the site's
name](#a-push-that-moves-a-sites-name), whose failed reads before the gap Acceptance rules.

It prints how long the site was down, from when the first failed read in the gap began until all three
URLs were back. Two minutes hold an old pod's longest drain, 55 s of its grace, and a start of the
new one of a minute, and two pods that roll at once do so side by side. A longer gap is a finding of
its own.

Its exit status says how the roll went:

| Exit | Meaning |
|------|---------|
| `0` | Each Deployment that rolled has its new pod ready, the site was down for two minutes at most, and no read failed outside the gap. The output names a Deployment that did not roll. |
| `1` | As `0`, but a read failed outside the gap, a finding but where [the front door cost it](#a-push-that-moves-a-sites-name); the summary gives the first and last such read's time. |
| `2` | The old pods outlived the check, a finding: no roll came in its time, 15 minutes after a build that wrote its pins or a PilotDeploy push, or the termination of one did not end within ten. |
| `3` | As `2`, and a read failed outside the gap, a finding too. |
| `4` | No check, and no push: no listing was answered, or the last one named no pod to watch of one Deployment, the site's first reads hung, or whether a PilotDeploy push rolls a pod could not be told. |
| `5` | The push failed, and nothing was measured. One that was cut off after its two minutes may have gone out, a plain one too. |
| `6` | The build the push started ended other than green, failed or aborted, so nothing rolled. The finding is the build's, the follow's exit `1`; the push that fixes it gets a check of its own. |
| `7` | As `6`, and a read failed, a finding too. |
| `8` | The build the push started ended green and wrote no pin, so nothing rolled. Where its description opens with `Skipped:` it had nothing to build, which is no finding, and no deployed check is owed; any other is a finding. |
| `9` | As `8`, and a read failed, a finding too. |
| `10` | The site came back, but was down for over two minutes, a finding. `pods` shows which pod took the time and with what: the old one's termination, or the new one's start, by a long migration or by waiting, `Pending`, for memory on its node ([`deployment.md`](deployment.md#the-roll)). |
| `11` | As `10`, and a read failed outside the gap, a finding too. |
| `12` | The old pods are gone and the roll did not end, a finding: a new pod did not get ready, whose Deployment the output names, or each did and a URL still does not answer as expected. `track_build.py`'s exit `5` or `6` has the diagnosis. |
| `13` | As `12`, and a read failed outside the gap, a finding too. |
| `14` | The check itself broke, its error in the output. Whether the push went out and what it rolled is not known from it: the driver asks `origin`, and the follow says how the roll ended. |

**It watches the two pods of the site and no other.** A push whose new pod of the collector or of the
fleet's MCP server doesn't start still has a good roll here. The follow is what finds it, by the
Application's health, and [the deployed checks](slice-test-deployed.md#the-steps) look at both pods.

**The check can say less than is so.** The follow asks Jenkins and Argo CD, so where it says more,
its word holds:

- `2` or `3` is a lost build's end too, some 77 minutes after the push: two for the build to appear
  and 75 for a roll. The follow then ends in `3` and says how [the build is made
  again](#a-build-made-again). That is no finding of its own: the push that has it built again gets a
  check too.
- `3` ends a good roll where the cluster answered no listing from the push on, and one that was taken
  back before its pod was ready.
- `5` can be a push that did go out: the connection dropped once `origin` had the commit.

One roll at a time: a push waits until the check of the one before it has ended. A plain push has
git's own exit, and its output says that it had no check. After an exit `2`, `3`, `12` or `13` the
stage may be down, and after a `7` or a `9` too where an eviction came just before it. Then the push
that mends it ends in a failed read whatever its own roll does, since the reads before that roll
fail.

### A push that moves a site's name

**The front door goes by the annotations `nginx.webathome.org/` of a Service**, and Pilot's address
is on `pilot-core` ([`slice-test-deployed.md`](slice-test-deployed.md), step 5). A push that moves a
site's name to another Service sets off two things some ten seconds before the check's gap opens,
and both can cost reads:

- **The homelab DNS moves the name.** It can be gone for a moment, and the cluster's own DNS can
  keep a "no such name" for up to 30 s.
- **The front door is started anew**, as at any change of any site, which cuts every held connection
  of the estate.

**A failed read outside the gap is the front door's where its time in `probes` lies in this
window:**

- It opens 2 s before the first of the two Services changed, `pilot` or `pilot-core`. It is not the
  restart that opens it, since the name can be gone before that.
- It closes a minute and 2 s after the last new ReplicaSet that the front door got for this push.
  One push can make two, about a second apart.

The 2 s on either side are for the cluster's clock, as the check itself has them. Both times are the
cluster's to give, in UTC as those of `probes` are. Of a Service, the first command prints when it
last changed: a time from before the push is that of one the push left alone. A sync that changes
nothing leaves the time as it was:

```bash
cexec iac kubectl -n pilot-dev get service pilot pilot-core --show-managed-fields \
  -o jsonpath='{range .items[*]}{.metadata.name} {.metadata.managedFields[*].time}{"\n"}{end}'
cexec iac kubectl -n nginx-prd get replicasets --no-headers --sort-by=.metadata.creationTimestamp \
  -o custom-columns=NAME:.metadata.name,MADE:.metadata.creationTimestamp | tail -n 4
command grep -vE ' (200 https://pilot-dev\.home/|404 Resource not found https://pilot-dev\.home/api/.*)$' <the command's folder>/roll/probes   # each failed read, those of the gap among them
```

**Such reads are no finding, and are reported with their number and their times. Every other failed
read outside the gap is a finding**, and so is each one after a push that moved no name, where there
is no window.

## Where the session delivers

Acceptance's session pushes and waits in the driver's place where its dispatch says so: the plan has
the slice delivered by hand, for one of the reasons [above](#the-order-of-the-pushes), or the driver
could not take `origin` into a repo.

The gate, the project's checks and the devlock came before it as in any slice, so production's pod
and images are on record too. The session does the rest at step 3 of
[`slice-test-plan.md`](slice-test-plan.md#3-the-push-where-this-session-delivers), with the driver's
own commands, each run from the root of the repo it is about:

1. **Rebase, never force**, each repo the dispatch says the driver left `origin` out of, and any
   whose `origin` has moved since: `git fetch -q && git rebase origin/main`. Write down the head
   from before it first, `git rev-parse HEAD`: step 2 goes by it. In PilotApp, where both sides
   added migrations, the slice's alembic revisions are renumbered after origin's head
   (`apps/projects/backend/alembic/versions/`: the file's number, its `revision`, its `Revises:` and
   `down_revision`, the first of them revising origin's head), so that a revision clash is no push
   blocker. PilotDeploy's `origin/main` moves with every green PilotApp build, which commits its
   pins there, and ArgoCDDeploy's and Architecture's with the whole estate's pushes: a rejected push
   means a commit landed first, so fetch and rebase again.
2. **Test again what the rebase touched, and no more** (D503). The dispatch has a command ready for
   each repo, the plugin's `tools/rebase_gate.py`. Give it the head from before the rebase, and run
   all that it prints under `Gate` on the rebased tree, PilotApp's as
   [`suites.md`](suites.md#a-full-run-by-hand) has it, another repo's from its own root. A red tree
   is not pushed; the red is a finding. The hand-back names each app that the command gives as not
   tested on the pushed head. The plugin's `docs/run-delivery.md`, *Where the acceptance session
   delivers*, says what the command goes by, and [`suites.md`](suites.md#what-a-merge-has-tested-again)
   how it knows PilotApp's libraries.
3. **Scan and read what the driver has not.** A rebase that resolved a conflict or renumbered a
   revision, and any commit of the session's own, came after the driver's scan and after the slice
   review. Run the scan again in each repo to be pushed, from its root, over `origin/main..main`, by
   the copy PilotApp's `origin/main` has as the driver does, and read those commits in `git log -p
   origin/main..main` for what a public repository never carries and no pattern finds
   ([`change-discipline.md`](change-discipline.md#public-code-private-specs)):

   ```bash
   S=$(git -C /work/PilotApp show origin/main:scripts/scan-credentials.py) &&
     python3 -I -c "$S" --answers <slice>/asks origin/main..main; echo "exit $?"   # 0
   ```

   A hit, or an excerpt, is never pushed, and no session clears one: this one hands back `blocked`,
   which ends the run with no document of the hit. Its summary has the scan's lines and says to
   resume the run: the driver's own scan then finds the hit and puts it to
   [the operator](#a-hit-of-the-scan), whose answer is in `<slice>/asks`, where `--answers` has the
   scan find it. An excerpt no scan finds, so for one the summary names the commit and the path, and
   says that the operator has to rule before the run is resumed.

4. **Push in [the order above](#the-order-of-the-pushes)**, a repo at a time, and follow each to its
   end before the next. The range is read before the push, since `origin/main` moves with it. From
   the repo's root, each command in the background as one of its own:

   ```bash
   git rev-parse origin/main main                                            # <origin's> and <main's>
   /work/PilotApp/scripts/push-delivery.py; echo "exit $?"                   # the roll check's exits
   /work/PilotApp/scripts/follow-delivery.py <origin's>..<main's>; echo "exit $?"   # 0 delivered, 1 the build, 2 the rollout, 3 it could not tell
   ```

   Both can take longer than the 30 minutes a background command of a session has by default, so
   give each the Bash tool's largest `timeout`, two hours. That holds all but a build that a newer
   one superseded late. Where a command is ended by it, nothing is lost: `git fetch` says whether
   the push went out, and the follow is started again on the same range, as often as it takes. The
   check's files are then in `tmp/roll`, and the follow's logs in `tmp/delivery`, of PilotApp.
   PilotProjects, AIWorkflow and KubeCoderConfig are a plain `git push origin main`, with nothing to
   follow. A push
   to Architecture or ArgoCDDeploy is followed by its job, and ArgoCDDeploy's into the registry too,
   as [a stage's first deploy](#a-stages-first-deploy), step 3, has it. A red build or a rollout
   that failed is a finding here, and [what the exits mean](#following-a-build) holds.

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
   with `config/dev/`, which makes the stage's two roles and databases, `pilot_dev_db` and Core's
   `pilot_dev_core_db`, on `postgres-pas` and writes the Secrets `pilot-db` and `pilot-core-db` into
   `pilot-dev`; then the secret generators and the ExternalSecrets; then the Deployments, Pilot's
   and Core's each with an init container `migrate` that applies the migrations before the backend
   starts. Follow it:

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

   On the first sync the role, the database and the Secret of `module.db` and of `module.core_db`
   are among the resources it created; a later sync applies `0 added`. The site's name and
   certificate follow the sync ([`slice-test-deployed.md`](slice-test-deployed.md), step 5).
5. **PilotApp**, last, now that the stage runs, so that its build's pin commit rolls `pilot-dev`
   under the roll check, as every later one does. Push and follow it with the two commands of [where
   the session delivers](#where-the-session-delivers); then
   `git -C ../PilotDeploy fetch -q && git -C ../PilotDeploy show origin/main:config/dev/values.yaml`
   pins the seven images to `:dev-<n>` and `config/prd/values.yaml` to `:prd-<n>`, `<n>` the build's
   number. Bring the local PilotDeploy up to it (`git -C ../PilotDeploy rebase origin/main`).

