# Slice testing: the push and the deployed checks

Steps 3 and 4 of the slice testing strategy, [`slice-test-plan.md`](slice-test-plan.md), the doc
the test phase reads and executes: its §3 and §4 send it here, and once §4 is done it goes on to
its §5.

## 3. Push, and confirm the rollout

Pushing is this phase's job. The driver ff-merges locally and never pushes a code phase, then checks
before the doc phase that every repo in `state.json`'s `bases` reached `origin`. Push each one,
honouring any repo named in `plan.md`'s `## Push holds`, in an order that holds:

1. **Read what a public repo's push carries first.** PilotApp and PilotDeploy are public:
   `git log -p origin/main..main` in each, before its push. No secret, token or literal key
   (no client secret, no generated value, no fallback for one), neither of the test account's
   credentials, and no excerpt of a real project, chat or decision document. One found comes out of
   the history before the push; it is never pushed. The credentials are counted, never shown:

   ```bash
   for r in . ../PilotDeploy; do git -C $r log -p origin/main..main | grep -cF -e "$PILOT_DEV_TEST_USERNAME" -e "$PILOT_DEV_TEST_PASSWORD"; done   # 0 each
   ```

2. **PilotDeploy first when it adds a pin key the PilotApp build writes.** The build's last stage,
   `cicd.writeVersionPins`, edits `images.pilot`, `images.pilotUI`, `images.collector` and
   `images.codeproxy` in PilotDeploy's `config/dev/values.yaml` and `config/prd/values.yaml` in
   place, in one commit, and fails on a file or key that `origin/main` does not already hold. Every
   green build that did not [skip its work](#following-a-build) pins, so the rule is about a key the
   PilotDeploy change adds, not about pinning as such. Otherwise push the chart first when the new
   image needs what the chart adds, the image first when the chart needs the new image, and either
   when neither does.
3. **Rebase, never force.** A green PilotApp build commits its pins to PilotDeploy's `main`, so
   before a PilotDeploy push, `git -C ../PilotDeploy fetch -q && git -C ../PilotDeploy rebase
   origin/main`. A rejected push means a pin commit landed first: fetch and rebase again. The same
   holds for ArgoCDDeploy and Architecture, which the whole estate pushes to: rebase onto
   `origin/main`, run their gate again from their root, then push. PilotDeploy's `prd` is the
   promotion job's: nothing here pushes it, but for its creation ([a stage's first
   deploy](#a-stages-first-deploy), step 2).

   PilotApp's own `main` can have diverged from `origin/main` too: another slice pushed while this
   one ran (`git fetch -q && git status -sb` reads `ahead <n>, behind <m>`). The driver takes such an
   origin before it takes the lease and runs the suites on the result (`devlock.take_origin` in
   `.aiworkflowrc`), and the dispatch says so per repo, with the commit it took. A rebase, and the
   gate after it, are owed here only where origin has moved since that commit, or where the dispatch
   says that the driver left origin, as it does where both sides add a migration. Then this phase
   rebases `main` onto `origin/main` itself, renumbers the slice's alembic revisions after origin's
   head (`backend/alembic/versions/`: the file's number, its `revision`, its `Revises:` and
   `down_revision`, the first of them revising origin's head), and runs the gate as
   [§1](slice-test-plan.md#1-the-suites) runs it after a rebase, before the push. A revision clash is
   then no push blocker.
4. **A registry entry only once what it names exists.** A producer's entry in Architecture's
   `pipeline-producers.yaml` once its `AaC/<Repo>` job has a green build: a registered producer
   with no artifact fails `AaC/Architecture`'s collector. A stage of Pilot's in ArgoCDDeploy's
   `releases/values.yaml` once the PilotDeploy branch it follows is on `origin` and its values pin
   images the registry holds (`:0`, the seed, names none): the Application syncs as soon as it
   exists, and one whose branch is not on `origin` cannot resolve its revision. ArgoCDDeploy and
   Architecture are the estate's, and a push there needs the operator's ruling in the plan.
5. **The plan's `## Ordering constraints`**, where they say more.

Before the first push, record production's pod and its images, which step 4.1 reads again:

```bash
mkdir -p tmp/prd && cexec iac kubectl -n pilot-prd get pods -l app.kubernetes.io/name=pilot \
  -o jsonpath='{range .items[*]}{.metadata.name} {.spec.containers[*].image}{"\n"}{end}' | tee tmp/prd/before
```

### Following a build

Each push starts its repo's jobs, and each is followed to its end:

| Push to | Starts |
|---------|--------|
| PilotApp | `PilotApp/Build-Main` (`Jenkinsfile`: the suites, the sidecar's, the editors' proxy's and the collector's tests, five images pushed as `dev-<n>`, their `dev-latest` moved and the pin commit of four for both stages made once all of it is green) and `AaC/PilotApp` (`Jenkinsfile.architecture`: validates and archives `docs/architecture/*.yaml`) |
| PilotDeploy's `main`, the build's pin commits included | `AaC/PilotDeployDev` (`Jenkinsfile.architecture-dev`: generates and publishes the `pilot-dev-deploy` model, the dev stage's), and `pilot-dev` rolls it |
| PilotDeploy's `prd`, which a promotion moves | `AaC/PilotDeploy` (generates and publishes the `pilot-deploy` model, production's) |
| Architecture | `AaC/Architecture` |
| ArgoCDDeploy | `AaC/ArgoCDDeploy` |

**A PilotApp push of docs alone builds nothing.** Where only docs or environment configuration
changed since the last green build (`docs/`, the root's Markdown, `.kubecoder/`, `.vscode/`, the
workspace file and `.aiworkflowrc`: `scripts/skip-build.py`), `PilotApp/Build-Main` runs no test,
builds no image, moves no `dev-latest`, writes no pin and ends green. Its description opens with
`Skipped:` and names that green build. Nothing rolls, so `pilot-dev` stays as it was and no deployed
check (§4) is owed. The build judges everything since the last green one, not the push alone, so
such a push after a red or a superseded build runs everything, and so does a build a person starts;
its console says why. Either way the push is followed as any other, under the roll check.

`PilotApp/Promote-PRD` has no trigger, and nothing here starts it.

`AaC/Architecture` also runs after every green `AaC/PilotApp`, `AaC/PilotDeploy` and
`AaC/PilotDeployDev` build (an upstream trigger, after a 90 s quiet period). `track_build.py` does not wait for it: it follows an
`AaC/*` build to that build's own result alone.

```bash
timeout 4800 track_build.py PilotApp/Build-Main --hash "$(git rev-parse HEAD)" --appear-timeout 120 --diagnose
timeout 900 track_build.py AaC/PilotApp --hash "$(git rev-parse HEAD)" --appear-timeout 120 --diagnose
```

It needs `JENKINS_TOKEN`, which this environment projects, and the deploy repo's clone
(`../PilotDeploy`), which it fetches to follow the pin commit. Once `PilotApp/Build-Main`'s build is
green it reads the pin line from the console (`pvginkel/PilotDeploy <sha> pins
config/dev/values.yaml, config/prd/values.yaml.`) and waits until every Application that follows
the commit has rolled it: one whose source tracks PilotDeploy's `main` and whose values files name a
pinned file, which is `pilot-dev` alone, since `pilot-prd` tracks `prd`. A build that skipped its work
prints no pin line, and the wait ends with it, an exit `0`. The `timeout`, 80
minutes, sits above everything the wait can take: the 120 s the build may take to appear, the build
itself, the 120 s Argo CD may take to see the pin commit and the ten-minute roll deadline after
that, 74 minutes in all, so that a slow build or roll ends in `track_build.py`'s own exit (`1`,
`6`) with its diagnosis rather than in `timeout`'s `124` with none. The build is counted at the
`Jenkinsfile`'s own cap, `timeout(time: 60, unit: 'MINUTES')`, past which Jenkins aborts it, an
exit `1`, rather than at what builds take, which follows the load on their nodes: the Playwright
suite's every test runs about twice as long when its Job's node is busy. A change to that cap
changes this `timeout` and the roll check's window (below) with it. The pin
commit starts `AaC/PilotDeployDev` alone, which `track_build.py` does not follow:
`AaC/PilotDeploy` builds `prd`. While Argo CD has no
`pilot-dev` (before its first deploy below), pass `--no-follow-argocd`: the pins have nothing to
roll them yet. Its exit status says where it stopped:

| Exit | Meaning | What to do |
|------|---------|------------|
| `0` | Every build is green and `pilot-dev` rolled the pin commit (or nothing was followed into Argo CD). | Wait for the roll check to end, which it does once the site has been back for 15 s, then go on to the deployed checks, which a build that skipped its work does not owe. |
| `1` | A build failed; nothing was followed into Argo CD. | `--diagnose` printed the console tail; the full log's path is in the summary. A finding. |
| `3` | An operational problem: Jenkins or Kubernetes auth, a build that never appeared, a failed fetch; with `--deploy`, a repo and branch no Application follows. | Fix the cause and run it again; the build is not re-run. |
| `4` | The builds are green, but there is no clone of the deploy repo they pushed to. | The summary gives the `git clone` line. This environment declares PilotDeploy, so this is an environment fault, not a slice finding. |
| `5` | The roll failed: the sync failed, an error condition, or the Application settled `Degraded` or `Missing`. | A finding; the diagnosis written beside the logs names the failing resources and holds the PreSync hook's log. |
| `6` | The Application had not rolled the commit ten minutes after Argo CD saw it. | A finding; the diagnosis is on disk as for `5`. |
| `7` | Argo CD will not roll the commit on its own: it never saw it (a lost webhook), or the sync is not automated. | A finding, except where a step below expects it. This kubeconfig cannot sync or refresh an Application, and waiting longer does not help. |

A push to PilotDeploy's `main` that no build made is followed into Argo CD by its commit, once it is
on `origin/main`; `pilot-dev` is the Application that rolls it:

```bash
timeout 900 track_build.py --deploy PilotDeploy main "$(git -C ../PilotDeploy rev-parse HEAD)"
```

### The roll check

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
(`chart/templates/deployment.yaml`, or a value of `config/dev/values.yaml` it reads). A PilotDeploy
push that leaves dev's pod template alone rolls nothing and has no roll check. The check is one
command, `scripts/roll-check.py`, and it makes the push itself, once it is measuring: run it in the
background with the push after `--`, and follow the build beside it as above.

```bash
timeout 5100 scripts/roll-check.py -- git push origin main          # or: -- git -C ../PilotDeploy push origin main
```

It lists `pilot-dev`'s pods first, up to three tries of 10 s each, and writes the one pod that runs
before the push to `tmp/roll/old`. It stops at once, the push not run, unless the listing names
exactly one pod: none means the listing failed, a roll is between its two pods, or `pilot-dev` is
not deployed yet (a first deploy has no roll check); two, a roll already under way. Wait for a roll
to end and run it again. It then probes the site every half second, with reads that write nothing,
and runs the push only once both URLs have answered, so the roll is measured from its start; a push
that fails ends the check. It lists the pods every 5 s, and ends on its own once a listing had the
new pod ready and the site has been back for 15 s, which it still reads. Where the site does not
come back, it ends ten minutes after the gap opened, as long as `track_build.py` gives Argo CD for
the whole roll. It never goes on for longer than 80 minutes after the push (`--timeout`): the
build's wait above, 74 minutes at its longest and with the whole roll in it, up to the new pod's
readiness, and those 15 s after it. The `timeout` around it sits five minutes above that, for the
listing before the push and the summary after it, so that a roll that outlives the window ends in
the check's own exit and its tally rather than in `timeout`'s `124`. It ends early, too, as soon as
the build its push started has ended and rolls nothing: other than green, or green with no pin line
in its console, as one that skipped its work ends; a roll that has started by then is still watched
to its end. Where the push moved this checkout's `origin/main`, the check follows that commit's
`PilotApp/Build-Main` build with a `track_build.py` of its own, whose progress is in
`tmp/roll/build` and whose copy of a failed build's console is beside it, and a build that a newer
one superseded is followed into that one. A push no such build follows, a PilotDeploy push or one
whose build never appears, is watched for its roll alone. It is no replacement for the
`track_build.py` above, which diagnoses the build and follows the pin commit into Argo CD; the two
run side by side. It prints how often each URL gave each status. `/` answers `200` (the UI's nginx)
and `/api/auth/self` answers `401` (the backend, through that nginx, refusing a request with no
session); any other status is a failed read: a `502` or `504` is nothing answering behind a proxy, a
`503` traffic that reached a pod while it was not ready, a draining one included, and a `000` no
answer at all. `tmp/roll/probes` has each answer's time (UTC), and `tmp/roll/pods` each listing of
the pods to set beside it: a pod's name and phase, each container's readiness and its own, and its
deletion's time and grace, `<none>` until its termination starts, through which its phase stays
`Running`. The pod the roll produced is named in `tmp/roll/new`, which is empty where the last
listing had none but the old one.

**A read that fails in the gap is the strategy's, and no finding. Any other failed read is one.** The
check tells them apart:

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
| `2` | The old pod outlived the check, a finding: no roll came within 80 minutes, or the old pod's termination did not end within ten. |
| `3` | As `2`, and a read failed outside the gap, a finding too. |
| `4` | No check, and no push: the listing failed three times, or named no pod or two. |
| `5` | The push failed, and nothing was measured. Fix the push and run it again. |
| `6` | The build the push started ended other than green, failed or aborted, so nothing rolled. The finding is the build's, `track_build.py`'s exit `1`; the push that fixes it gets a check of its own. |
| `7` | As `6`, and a read failed, a finding too. |
| `8` | The build the push started ended green and wrote no pin, so nothing rolled. Where its description opens with `Skipped:` it had nothing to build, which is no finding, and no deployed check is owed; any other is a finding. |
| `9` | As `8`, and a read failed, a finding too. |
| `10` | The site came back, but was down for over two minutes, a finding. `tmp/roll/pods` shows what took the time: the old pod's termination, or the new one's start, by a long migration or by waiting, `Pending`, for memory on its node ([`deployment.md`](deployment.md#the-roll)). |
| `11` | As `10`, and a read failed outside the gap, a finding too. |
| `12` | The old pod is gone and the roll did not end, a finding: no new pod got ready, or one did and a URL still does not answer as expected. `track_build.py`'s exit `5` or `6` has the diagnosis. |
| `13` | As `12`, and a read failed outside the gap, a finding too. |

One roll at a time: a push waits until the check of the one before it has ended. After an exit `2`,
`3`, `12` or `13` the stage may be down, and then the push that mends it ends in a failed read
whatever its own roll does, since the reads before that roll fail.

### A stage's first deploy

While Argo CD has no Application for a stage (`cexec iac kubectl -n argocd-prd get application
pilot-<stage>` answers `NotFound`), the slice that adds it takes it live, and the order is fixed.
Steps 1 to 4 of the order above decide it; this is how each push is followed. The commands name
`pilot-dev`, whose first deploy also put production on the `prd` branch (step 2).

1. **PilotDeploy's `main`**, with the stage's `config/<stage>/`: its `values.yaml` holds every key
   the build pins, pinned to images the registry holds (a build's tag, never the `:0` seed), so
   that the stage syncs before PilotApp's push; its `terraform.tfvars` sets `manage_webhook =
   false`, the repository's one webhook being production's. Follow the push into the Applications
   that track `main` already with `track_build.py --deploy` (above); with none, it refuses with
   exit `3`, and there is nothing to follow.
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
   later sync applies `0 added`. The site's name and certificate follow the sync (step 4.5).
5. **PilotApp**, last, now that the stage runs, so that its build's pin commit rolls `pilot-dev`
   under the roll check, as every later one does. Follow `PilotApp/Build-Main` and `AaC/PilotApp` to
   green as above; then
   `git -C ../PilotDeploy fetch -q && git -C ../PilotDeploy show origin/main:config/dev/values.yaml`
   pins the four images to `:dev-<n>` and `config/prd/values.yaml` to `:prd-<n>`, `<n>` the build's
   number. Bring the local PilotDeploy up to it (`git -C ../PilotDeploy rebase origin/main`).

## 4. The deployed checks

After every push that deployed to `pilot-dev` (a roll, a PilotDeploy sync, a first deploy), all of
them. A first deploy's run after its step 5: until PilotApp's build pins `dev-<n>`, the stage runs
the seed pins and the registry holds no `dev-*` tag for step 2 to find. Steps 1 to 5 and 8 only
read, through the read-only kubeconfig (`cexec iac kubectl`), which cannot read Secrets, exec,
port-forward or proxy; step 6 signs in, and step 7 may write.

Once `track_build.py` has exited `0` and any roll check has ended, the old pod is gone and the new
one ready, so the label names one pod, the one the push produced:

```bash
POD=$(cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot -o name | cut -d/ -f2)
```

1. **The Applications.** `pilot-dev`'s revision is the head of PilotDeploy's `origin/main`, which
   carries the pins of build `<n>` (step 2), `Synced` and `Healthy`; the namespace is the chart's, as
   Argo CD tracks it (`pilot-dev:/Namespace:pilot-dev/pilot-dev`), not Terraform's. `pilot-prd` is
   where the pushes found it: on `prd`, `Synced` at `origin/prd`'s tip, its pod and images the ones
   recorded before the first push:

   ```bash
   git -C ../PilotDeploy fetch -q && git -C ../PilotDeploy log -1 --format='%H %s' origin/main
   cexec iac kubectl -n argocd-prd get application pilot-dev \
     -o jsonpath='{.status.sync.revision} {.status.sync.status} {.status.health.status}{"\n"}'
   cexec iac kubectl get namespace pilot-dev -o jsonpath='{.metadata.annotations.argocd\.argoproj\.io/tracking-id}{"\n"}'
   git -C ../PilotDeploy rev-parse origin/prd
   cexec iac kubectl -n argocd-prd get application pilot-prd \
     -o jsonpath='{.spec.source.targetRevision} {.status.sync.revision} {.status.sync.status} {.status.health.status}{"\n"}'
   cexec iac kubectl -n pilot-prd get pods -l app.kubernetes.io/name=pilot \
     -o jsonpath='{range .items[*]}{.metadata.name} {.spec.containers[*].image}{"\n"}{end}' | diff tmp/prd/before - && echo "pilot-prd unchanged"
   ```

2. **The pod and its images.** One pod, `4/4 Running`; `migrate` terminated `Completed`; `backend`,
   `mcp`, `ui` and `codeproxy` ready with no restarts; `pilot`, which `backend` and `mcp` both run,
   `pilot-ui` and `pilot-codeproxy` at the tag `origin/main`'s `config/dev/values.yaml` pins,
   `:dev-<n>`, `<n>` the latest green `PilotApp/Build-Main` build that did not skip its work, which
   the third command prints, and each `imageID` the digest the registry holds for that tag. The
   build pushed `pilot-sync` and `pilot-collector` too, and each image's `dev-latest` is its
   `dev-<n>`:

   ```bash
   cexec iac kubectl -n pilot-dev get pod $POD -o wide
   cexec iac kubectl -n pilot-dev get pod $POD -o jsonpath='{range .status.initContainerStatuses[*]}{.name} {.state.terminated.reason}{"\n"}{end}{range .status.containerStatuses[*]}{.name} {.ready} {.restartCount} {.image} {.imageID}{"\n"}{end}'
   curl -fsSg -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Build-Main/api/json?tree=builds[number,result,description]" |
     python3 -c 'import json, sys; print(next(b["number"] for b in json.load(sys.stdin)["builds"] if b["result"] == "SUCCESS" and not (b["description"] or "").startswith("Skipped:")))'
   for img in pilot pilot-ui pilot-sync pilot-collector pilot-codeproxy; do for tag in dev-<n> dev-latest; do
     echo "$img:$tag $(curl -sI -H 'Accept: application/vnd.oci.image.manifest.v1+json' http://registry:5000/v2/$img/manifests/$tag | grep -i docker-content-digest)"
   done; done
   cexec iac kubectl -n pilot-dev logs $POD -c migrate    # the migrations, run before the backend served
   ```

   The backend's log is the pod's: `cexec iac kubectl -n pilot-dev logs $POD -c backend`. Once
   step 6 has signed in, it holds the test account's username, because every signed-in request logs
   the caller's email, and the realm signs in by email: from then on it is read only through a
   `grep` for the lines a check wants, never whole, and no line of a signed-in request is printed.

   The collector, once `images.collector` is pinned: one pod `1/1 Running`, ready with no restarts,
   on srvk8s4, the node labelled `homelab.local/storage: zpool5`, at the tag dev's values pin. Its
   log says the readings are served on port 3503, then one line per walk that published, set aside
   or left anything; a walk that ended early, or a transcript set aside, is a finding to read
   ([`collector.md`](collector.md#the-walk)), but for a walk refused its connection while the roll
   had no pod. A refusal by admission shows as `FailedCreate` in its
   ReplicaSet's events, with no pod, and a folder the node lacks as the pod's `FailedMount`:

   ```bash
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-collector -o wide
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-collector -o jsonpath='{range .items[*]}{.spec.containers[*].image}{"\n"}{end}'
   cexec iac kubectl -n pilot-dev logs deploy/pilot-collector | grep -E 'served on port|A walk over|ended early|set aside' | tail -n 20
   ```

3. **The backend's readiness, on the pod's IP, its controller and its fleet stream.** `200` with
   `"status": "ok"`: `checks.database` `ok` (connected, no migration pending) and
   `checks.controller` `ok` (the controller's `/readyz` answers, verified against the homelab root
   the chart mounts), and `checks.collector` `ok`, its `detail` "the collector's latest walk ended
   at <UTC ISO time>" ([`collection.md`](collection.md#a-walks-end)). Neither check is critical: a
   controller that does not answer, and a collector before its first walk or with no walk for two
   intervals, read `"status": "degraded"`, still `200`, and are a finding here. A passing result is
   reused for 30 s, so the walk's time can be that much old. `checks.collector` reads `disabled`
   until `images.collector` is pinned. The controller is
   `kubecoder-dev`'s, never the operator's fleet:

   ```bash
   IP=$(cexec iac kubectl -n pilot-dev get pod $POD -o jsonpath='{.status.podIP}')
   curl -s -m 10 -w '\n%{http_code}\n' "http://$IP:3501/health/readyz"
   cexec iac kubectl -n pilot-dev get pod $POD \
     -o jsonpath='{.spec.containers[?(@.name=="backend")].env[?(@.name=="CONTROLLER_URL")].value}{"\n"}'   # https://kubecoder-dev.home
   ```

   Never through `https://pilot-dev.home/health/readyz`: `/health/` is registered at the app root,
   outside `/api/`, and the UI's nginx answers every such path with `index.html` and `200`, ready
   backend or not (ElectronicsInventory's `https://parts.ginbov.nl/health/readyz` does today:
   `200`, `text/html`). This pod reaches pod IPs directly.

   The controller's `/readyz` asks for no token. What shows the token works is the fleet
   consumer's connect line in the backend's log, `Fleet stream connected; <n> environments listed`,
   `<n>` `kubecoder-dev`'s environments: its list of them is authenticated. A `Loop fleet raised;
   restarting in <n> s` after it is the stream dropping and the supervisor reopening it; one that
   keeps coming is a finding:

   ```bash
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E 'Fleet stream connected|Loop fleet'
   ```

4. **The secrets.** Eight ExternalSecrets, each `SecretSynced` and ready: `pilot-kubecoder`,
   `pilot-sync` and `pilot-vapid` (from `openbao-prd`, `eso/prd/pilot/dev/kubecoder`,
   `eso/prd/pilot/dev/sync` and `eso/prd/pilot/dev/vapid`), `pilot-projects-token` (the shared
   `eso/prd/pilot/projects-token`), and the generated `pilot-secret-key`, `pilot-drain-auth`,
   `pilot-collector-token` and `pilot-extensions-key`. The two Keycloak clients' ids and secrets,
   the sign-in client's and the MCP server's service user's, are no ExternalSecret: the stage's
   Terraform writes them to the Secrets `keycloak-client` and `keycloak-client-service` (PilotDeploy
   `terraform/keycloak.tf`):

   ```bash
   cexec iac kubectl -n pilot-dev get externalsecrets
   cexec iac kubectl -n pilot-dev get externalsecrets -o jsonpath='{range .items[*]}{.metadata.name} {.spec.data[*].remoteRef.key}{"\n"}{end}'
   ```

   The Secrets themselves are unreadable here: the running backend (step 3's database connection and
   fleet stream, step 6's sign-in, the store's sync calls answered with no `401`, a public key from
   `GET /api/web-push`) is what shows they reached it.

5. **The site and its certificate.** `200`, curl exit `0`, against the homelab root alone; the
   certificate the homelab CA's (issuer `homelab-ca Intermediate CA`), for `pilot-dev.home`; the
   Service carries `nginx.webathome.org/server-name: pilot-dev.home`,
   `nginx.webathome.org/is-public: "false"` and `nginx.webathome.org/enable-ssl: "yes"`, from which
   the homelab DNS publishes the name and the front door serves it with that certificate:

   ```bash
   mkdir -p tmp/ca-none
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' https://pilot-dev.home/; echo "exit $?"
   echo | openssl s_client -connect pilot-dev.home:443 -servername pilot-dev.home 2>/dev/null | openssl x509 -noout -issuer -subject -ext subjectAltName -enddate
   cexec iac kubectl -n pilot-dev get service pilot -o jsonpath='{.metadata.annotations}{"\n"}'
   ```

   Not plain `curl`: the system bundle holds the public CAs beside the homelab root, and curl reads
   `/etc/ssl/certs` as its CA path even beside `--cacert`, hence the empty `--capath`. Exit `60` is
   a certificate the homelab root does not vouch for, or one for another name: the front door serves
   its default certificate for a host it has no certificate for. Exit `6` is a name that does not
   resolve yet. After the first sync the homelab DNS publishes the name, and the front door's
   manager (`nginx-prd`, Deployment `nginxmanager`) requests the site's first certificate from the
   homelab step-ca, so retry for ten minutes; past that it is a finding, with `cexec iac kubectl -n
   nginx-prd logs deploy/nginxmanager --all-containers` beside it. `pilot-dev.home` is internal: it
   resolves on the LAN alone, and there is no outside path to check.

   Pilot's MCP server's host the same way: `https://pilot-dev-mcp.home/health/readyz` answers `200`
   `{"status":"ok"}` against the homelab root alone, a `POST /mcp` with no bearer `401`, a
   `POST /mcp/projects` with no bearer `401` too, from the projects surface's door, where a `503` is
   an `mcp` container that started without the surface's settings
   ([`deployment.md`](deployment.md)), and the Service `pilot-mcp` carries
   `server-name: pilot-dev-mcp.home`, `is-public: "false"` and `enable-ssl: "yes"`. The site never
   reaches the worker's routes: the UI's nginx answers a `POST` to
   `https://pilot-dev.home/tools/pilot-work/documents` itself, `405` `text/html`
   ([`mcp.md`](mcp.md)). Everything under `/code/` is the editors' proxy's: with no sign-in it
   answers `401`, an empty body to curl, where the UI's nginx's own `502` page is a proxy that does
   not run ([`codeproxy.md`](codeproxy.md#when-an-editor-cannot-answer)):

   ```bash
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -w '\n%{http_code}\n' https://pilot-dev-mcp.home/health/readyz
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev-mcp.home/mcp
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev-mcp.home/mcp/projects
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code} %{content_type}\n' -X POST -H 'Content-Type: application/json' -d '{}' https://pilot-dev.home/tools/pilot-work/documents
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' https://pilot-dev.home/code/no-such-environment
   cexec iac kubectl -n pilot-dev get service pilot-mcp -o jsonpath='{.metadata.annotations}{"\n"}'
   ```

6. **Sign-in, as the test account.** `scripts/dev-sign-in.py` walks the app's sign-in as a browser
   does, through Keycloak's real login page, with the test account's username and password from
   `PILOT_DEV_TEST_USERNAME` and `PILOT_DEV_TEST_PASSWORD`, which this environment projects from its
   secret catalog (`.kubecoder/config.yaml`):

   ```bash
   scripts/dev-sign-in.py          # https://pilot-dev.home; exit 0 signed in as an editor
   ```

   It prints a line a step: an anonymous `/api/auth/self` answers `401`; the login route answers
   `302` to `auth.ginbov.nl`'s authorization endpoint in realm `homelab`, with `redirect_uri`
   `https://pilot-dev.home/api/auth/callback`; Keycloak answers `200` with its login form; the
   form's post answers `302` to the app's callback with a code; the callback answers `302` to `/`
   and sets `access_token`, `refresh_token` and `id_token`; the signed-in `/api/auth/self` answers
   `200` with `editor` among its roles. The test account holds the dev client's `editor` role alone,
   so that role shows the backend signs in on dev's own client (`pilot-app-dev`). A step
   that answers otherwise ends the script with exit `1` and a `FAIL:` line naming it, a Keycloak
   page by what it asks (refused credentials, a required action). Exit `2` is the two variables
   unset, which leaves every signed-in check *not verified*, never passed.

   Neither credential is printed, nor anything that carries one: the script never prints Keycloak's
   pages, which echo the username back, nor `/api/auth/self`'s `email` and `name`, the email being
   the username; a check that reads `/api/auth/self` itself prints `roles` alone. Neither credential
   goes into a file, a commit or the close-out. The session is the app's cookies, which the script
   writes to `tmp/dev-session/`, readable by this user alone: `cookies.txt` for curl and
   `state.json` for Playwright (step 7).

7. **The slice's own checks on dev**: every acceptance criterion in `verification.json` that only
   the deployment can show, exercised against `https://pilot-dev.home` as the test account, through
   the API or the UI. A check may write; what it writes is invented, as on the dev stack. A check
   makes its record through the record's testing endpoints, which answer on dev to the signed-in
   test account ([`projects.md`](projects.md)): a project with its opening, its items of each kind,
   an agent's save of one. A check of the dashboard on known figures loads the tally
   ([`collection.md`](collection.md#testing-it)) on two testing projects of its own, the people its
   Turns are by, `ada` and `ben`, put on the record first with `POST /api/testing/people` where dev
   lacks one, and reads one view through `GET /api/dashboard/rows` and on the page opened after the
   load at `#dash/<tab>/<state>`, the engine reading the record at the query; the tally's figures
   are known on its own projects alone. A data tool's answer on them is read through dev's projects
   surface, one JSON-RPC `tools/call` POSTed to `https://pilot-dev-mcp.home/mcp/projects` under
   `Authorization: Bearer $PILOT_PROJECTS_TOKEN`, with no `initialize` before it, as a script calls
   a tool ([`mcp.md`](mcp.md#handed-to-every-session)), its thing's token from `find_work` or a
   row of `read_view` ([`data-tools.md`](data-tools.md)). One that needs a project as a person makes it starts a draft from the
   plus with its first message, `POST /api/projects` `{words}`, and drives it to Create project
   through the definition chat on the real brain. Through the API, curl sends the session and keeps the cookies a refresh replaces:

   ```bash
   S=tmp/dev-session/cookies.txt
   curl -s -m 10 -b $S -c $S https://pilot-dev.home/api/auth/self | python3 -c 'import json, sys; print(json.load(sys.stdin)["roles"])'
   ```

   The access token lasts minutes; the backend refreshes it from `refresh_token` on the next
   request, and `-c` keeps the new pair. A `401` once the refresh token has expired too is the
   session's end: run `scripts/dev-sign-in.py` again.

   Through the UI, a Playwright script loads the session as its context's `storageState`. It runs in
   the `modern-app` container, whose Chromium does not trust the homelab root that curl does, so
   `ignoreHTTPSErrors` stands in for it, step 5 having checked the certificate; `NODE_PATH` lets a
   script under `tmp/` resolve `@playwright/test`:

   ```bash
   mkdir -p tmp/dev-ui && cat > tmp/dev-ui/check.cjs <<'EOF'
   const { chromium } = require('@playwright/test');
   (async () => {
     const browser = await chromium.launch();
     const context = await browser.newContext({ storageState: 'tmp/dev-session/state.json', ignoreHTTPSErrors: true });
     const page = await context.newPage();
     await page.goto('https://pilot-dev.home/');
     // The check's own steps; its screenshots go into tmp/dev-ui/.
     await browser.close();
   })();
   EOF
   cexec modern-app env NODE_PATH=frontend/node_modules timeout 300 node tmp/dev-ui/check.cjs
   ```

   The UI shows the signed-in person, so a check reads what it checks, never a page's text whole.
   A failed call's error carries Playwright's call log, the request's `cookie` header in it, so a
   script prints the first line of an error's message alone, never the error whole.

   An environment's editor opens at `https://pilot-dev.home/code/<env id>`, for a running
   environment of `kubecoder-dev` whose `editor.state` reads `running` in `GET /api/environments`
   ([`codeproxy.md`](codeproxy.md)). Nothing renews the sign-in while a script works in an editor
   alone, so a check that takes minutes asks `/api/auth/self` once a minute from its page. An edit
   is on the environment's disk about a second after it is typed, VS Code saving by itself, so a
   check of unsaved work across a roll turns that off first.

   When the phase ends, `rm -rf tmp/dev-session tmp/dev-ui`: the cookies are a live session.

   **The dev stage's store**, `pilot-store`, `pvginkel-pilotprojects-160b95` on `kubecoder-dev`
   ([`deployment.md`](deployment.md#the-store-environments)), is the slices' own, as `pilot-dev`
   is. A check that needs it
   reads its sidecar's log. A session there whose working directory is `/work/PilotProjects` gets
   the store's hooks ([`sync.md`](sync.md)). The dev stage's chats run there: a message to a
   project's chat on `pilot-dev`, `POST /api/projects/<id>/chat/messages` as the signed-in person,
   starts the store where it is stopped and the chat's session in it, boxed and briefed, its records
   read as any session's ([`chats.md`](chats.md)). So does a chat with Pilot, `POST
   /api/standalone-chats` `{"kind": "pilot", "words": …}`, which reads only; a chat in an
   environment, `{"kind": "environment", "environment_id": …, "cwd": …, "words": …}`, runs in the
   environment it names, on `kubecoder-dev`, its records read across its runs by `GET
   /api/standalone-chats/<id>/records`. A check of a chat's close and resume closes its open run
   with `POST /api/testing/standalone-chats/<id>/close` rather than waiting out `CHAT_CLOSE_TIMEOUT`
   ([`standalone-chats.md`](standalone-chats.md)).

   A PilotProjects change reaches the store through the store's update
   ([`store-update.md`](store-update.md)), `POST /api/testing/store-update` on `pilot-dev` as the
   signed-in person, and never through a stop or a
   reset on `kubecoder-dev`'s API, which takes the store from under `pilot-dev`'s running sessions.
   The route makes the update, `201`, a `reset` since the dev stage's record names its store, or
   answers `409` while one is under way. Its hold on the
   store's work stands from the request's commit, a chat's message refused and a job's start held
   from then. At its timer's next tick the server stops the store's running jobs, chats and conversations, stops,
   resets and starts the store, which clones PilotProjects' `main` again and empties the sidecar's
   data, waits for the sidecar's first manifest, retries the jobs it stopped and lifts the hold.
   The update stands while `GET /api/conditions` holds `store_update`, and the backend's log has a
   line a phase. The server makes an update of its own, a `restart`, when the store's images drift
   and its work is at rest ([`store-update.md`](store-update.md#the-stores-refresh)); a make the
   route asks while it stands answers `409`. `{"lift": true}` asks the lift of one that stands, skipping the phases it has not
   reached, and answers its row, its `error` in it. A check of the chat after a PilotProjects
   change runs the update first, so the chat runs the skill as pushed. Production's store is never
   touched:

   ```bash
   STORE=pvginkel-pilotprojects-160b95
   cexec iac kubectl -n kubecoder-dev logs $STORE -c pilot-sync --tail=50
   curl -s -m 15 -b $S -c $S -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' \
     -d '{}' https://pilot-dev.home/api/testing/store-update   # 201; with '{"lift": true}', 200
   SECONDS=0
   until ! curl -s -m 10 -b $S -c $S https://pilot-dev.home/api/conditions | grep -q '"store_update"' ||
     [ $SECONDS -ge 900 ]; do sleep 5; done
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep "The store's update"   # stopped, reset, reconciled, retried, lifted
   ```

8. **The builds.** Each of `PilotApp/Build-Main` and `AaC/PilotApp` has a green latest build, and
   `AaC/PilotDeploy` too where the phase pushed `prd` (a first deploy's step 2). `PilotApp/Promote-PRD`
   has no build the phase started: its last build, if it has one, is older than the phase:

   ```bash
   for j in job/PilotApp/job/Build-Main job/AaC/job/PilotApp job/AaC/job/PilotDeploy; do
     curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/$j/lastBuild/api/json?tree=fullDisplayName,result"; echo
   done
   curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Promote-PRD/api/json?tree=lastBuild%5Bnumber,timestamp%5D"; echo
   ```
