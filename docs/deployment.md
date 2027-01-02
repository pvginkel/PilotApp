# The deployment

Pilot has two stages, each an Argo CD Application on the prd cluster, registered in
`pvginkel/ArgoCDDeploy`'s `releases/values.yaml`, that renders the chart in `pvginkel/PilotDeploy`
with the stage's `config/<stage>/`:

- **dev**, `pilot-dev`, at `https://pilot-dev.home`, internal. Every green build of PilotApp's
  `main` deploys it, with no hand step, but one of docs or environment configuration alone, which
  [builds nothing](#a-push-of-docs-alone). Its sessions and environments are `kubecoder-dev`'s, a
  KubeCoder with a fleet of its own, never the operator's.
- **prd**, `pilot-prd`, production, at `https://pilot.ginbov.nl`. It moves only when a commit is
  promoted: the Jenkins job `PilotApp/Promote-PRD`, started by hand by the operator or, on their
  standing word, by the session working with them.

The chart is the same; what differs is each Application and its values (`<n>` is a PilotApp build
number):

| | dev | prd |
|---|---|---|
| Application and namespace | `pilot-dev` | `pilot-prd` |
| Follows PilotDeploy's | `main` | `prd` |
| Site | `https://pilot-dev.home`, internal | `https://pilot.ginbov.nl`, public |
| Pilot's MCP server ([`mcp.md`](../apps/projects/docs/mcp.md)) | `https://pilot-dev-mcp.home/mcp`, internal | `https://pilot-mcp.home/mcp`, internal |
| Its projects surface | `https://pilot-dev-mcp.home/mcp/projects` | `https://pilot-mcp.home/mcp/projects` |
| The fleet's MCP server ([its page](../apps/mcp/docs/server.md)) | `https://pilot-dev-tools.home/mcp`, internal | `https://pilot-tools.home/mcp`, internal |
| Images | `:dev-<n>` | `:prd-<n>` |
| `STAGE` | `dev` | `prd` |
| The record's testing endpoints ([`projects.md`](../apps/projects/docs/projects.md)) | answer a signed-in editor | refused, `400` |
| KubeCoder | `https://kubecoder-dev.home` | `https://kubecoder.home` |
| Store environment ([below](#the-store-environments)) | the record's `pilot-store`, `pvginkel-pilotprojects-160b95` | the record's `pilot-store`, `pvginkel-pilotprojects-e372d8` |
| The store's `pilot-sync` | `:dev-latest` | `:prd-latest` |
| The collector's fleet's home, on srvk8s4 | `/zpool5/kubecoder-dev/system/home` | `/zpool5/kubecoder/system/home` |
| OpenBao leaves | `eso/prd/pilot/dev/{kubecoder,sync,vapid}` and the shared `eso/prd/pilot/projects-token` | `eso/prd/pilot/prd/{kubecoder,sync,vapid,youtrack-webhook-token,status-matrix-mqtt}` and the shared `eso/prd/pilot/projects-token` |
| Sign-in's Keycloak client | `pilot-app-dev` | `pilot-app` |
| Service user's Keycloak client | `pilot-app-dev-service` | `pilot-app-service` |
| Today's backend's own Keycloak client, by which it calls Core | `pilot-app-dev-projects` | `pilot-app-projects` |
| The status-matrix glue's Keycloak client ([below](#what-runs)) | none, the glue not running there | `pilot-status-matrix` |
| Databases ([below](#the-databases)) | `pilot_dev_db`, and Core's `pilot_dev_core_db` | `pilot_prd_db`, and Core's `pilot_prd_core_db` |

## How a change gets to dev

A push to PilotApp's `main` starts two Jenkins jobs, each triggered by GitHub's push hook:

- **`PilotApp/Build-Main`** runs the `Jenkinsfile`: it tests the apps that changed, builds their
  images and pins every app's for both stages ([below](#the-build)).
- **`AaC/PilotApp`** runs `Jenkinsfile.architecture` (below).

The build job and the promotion job (below) sit together in the Jenkins folder `PilotApp`, named
as KubeCoder's pair is, `KubeCoder/Build-Main` and `KubeCoder/Promote-PRD` (D022).

`pilot-dev` follows PilotDeploy's `main` and syncs on its own, pruning what the chart no longer
renders, so a pin commit rolls dev's pod (below). A PilotDeploy commit to `main` that changes the
chart or the values deploys to dev the same way, and reaches production only when a promotion
carries it.

### The build

`PilotApp/Build-Main` runs tests and image builds side by side, and lets nothing reach dev until all
that it runs is green. It has a part for each app of `apps/` that is more than its libraries, which is
all the app's suites and all its images, one for the libraries of an app that has any, which is their own
tests and no image, and one for the repository's root, which is [the root's own
suite](suites.md#the-roots-own-suite). [What changed](#the-parts-a-build-runs) decides which parts a
build runs. A red one holds back every app (D423): no image reaches a stage, and no app goes out
alone. Its stages, in order, those with no part named being of `projects`, today's app's:

1. **`Checkout`** makes the tree whole, since nothing may write into it while the suites take their copies, and
   judges which parts run. It writes the commit to `git-rev` in each app's `frontend/`, which the suites' tree,
   which holds no `.git`, and the page's image read. Each page so has the commit that it is built from in it, and its
   page server has the same in a file, `/version.json` and `/ui/projects/version.json`, by which an open page finds [a
   newer one](#an-open-page-on-a-new-version). That is the commit of the build that made the image, which a later build or
   a promotion only tags again. No screen of Pilot's names it (D506).
2. **`Build codeproxy`** builds the editors' proxy and the fake editor into `codeproxy/bin/`
   (`codeproxy/scripts/build.sh`, in the `golang` container). Every worker of the browser suite runs
   both, and the suite's Job has no Go to build them with, so they go to it with the tree
   ([`codeproxy.md`](../apps/projects/docs/codeproxy.md#the-fake-editor)).
3. **`Test and build images`** starts twenty-one stages at once, of which the unit suite's waits for
   Playwright's to end. A red one stops no other, so a build's page names every failure:
   - `Test frontend`, the Playwright suite, once on a test-mode build under `vite preview`
     ([`ui.md`](../apps/projects/docs/ui.md#testing-it)), at four workers, in the frame of [the
     shell](suites.md#the-shell-around-todays-page), which the run builds too;
   - `Test frontend-unit`, the frontend's unit suite ([`unit-tests.md`](../apps/projects/docs/unit-tests.md)), with no build
     of the app, on the config's four workers. It starts its Job once `Test frontend` is over, green or
     red, so the time a build's page gives the stage has that wait in it;
   - `Test backend (1 of 2)` and `Test backend (2 of 2)`, a half of the backend's suite each
     ([`suites.md`](suites.md#the-halves-ci-runs)), on three processes each;
   - `Test core`, Core's part: [its three suites](suites.md#cores-suites), one after the other;
   - `Test mcp`, the MCP server's part: [its suite](suites.md#the-mcp-servers-suite), which runs the
     backends of Core and of today's app;
   - `Test sidecar`, `go vet` and `go test -race` of `sidecar/` in a `golang` container on the image
     this environment's `go` tool runs;
   - `Test codeproxy`, the same of `codeproxy/`, in that container;
   - `Test collector`, the collector's tests in the pod's `modern-app-toolchain` container, on the
     image the suites' Jobs run ([`collector.md`](../apps/projects/docs/collector.md#testing-it)). A red one shows in its
     stage's console alone: it is no JUnit suite of the build;
   - `Test core-client`, the part `core-libs`, and `Test projects-client`, the part `projects-libs`: the
     tests of [Core's client package](../apps/core/docs/client-package.md) and of [today's
     app's](../apps/projects/docs/client-package.md), in that container and no JUnit suite either;
   - `Test root`, of the root's part, the same way, and `Test pilot-dsl` and `Test pilot-scenario`, of
     that part too: the tests of [the block DSL](../apps/projects/docs/block-dsl.md#the-package) and of
     [the invented fleet](../apps/projects/docs/collection.md#testing-it);
   - `Test pilot-platform`, `Test pilot-ui` and `Test moves`, of the root's part too: the tests of [the
     library of the events](events.md), of [the shared React parts](pilot-ui.md) and of [the moves of
     data](data-moves.md);
   - `Test pilot-core-frame`, the part `core-libs` too: the tests of [Core's library for an app in a
     frame](../apps/core/docs/frame-library.md);
   - `Test pilot-agents-ui`, the part `agents-libs`: the tests of [Agents' React
     library](../apps/agents/docs/pilot-agents-ui.md);
   - `Check for transcripts`, of no part: every build that does any work looks for a committed
     transcript in the whole tree, since a change to any app can add one;
   - `Build images`, one after another in the pod's one kaniko container, so that a red one skips
     those after it: `registry:5000/pilot` (the backend), `registry:5000/pilot-ui` (the UI),
     `registry:5000/pilot-sync` (the store's sync sidecar), `registry:5000/pilot-collector` (the
     collector, [`collector.md`](../apps/projects/docs/collector.md#its-image)) and
     `registry:5000/pilot-codeproxy` (the editors' proxy, [`codeproxy.md`](../apps/projects/docs/codeproxy.md#its-image)),
     then, of Core's part, `registry:5000/pilot-core` (its backend) and
     `registry:5000/pilot-core-ui` (its page server), and of the MCP server's
     `registry:5000/pilot-tools`, each pushed as `dev-<n>`, `<n>` the build number.
4. **`Tag unchanged images`** gives the images of a part that did not run the number of this
   build too, `dev-<n>`, a second tag on the image that is there. So one number stands for all.
5. **`Move dev-latest tags`** moves each of the eight images' `dev-latest` to its `dev-<n>`.
6. **`Write image pins`** pins every image but `pilot-sync` for both stages, in one commit to
   PilotDeploy's `main`, as `images.pilot`, `images.pilotUI`, `images.collector`,
   `images.codeproxy`, `images.core`, `images.coreUI` and `images.tools`: `:dev-<n>` in
   `config/dev/values.yaml` and `:prd-<n>` in `config/prd/values.yaml`, tags that exist only once a
   promotion has made them ([below](#how-a-change-gets-to-production)). The step edits those lines in
   place and never creates a key, so the seven keys stay in each file.

**Six images are built with the repository's root as their context**: `pilot` and `pilot-core` for Core's client
package and `pilot-platform`, which both backends take by path, `pilot-core` for [the list of the
apps](../apps/core/docs/shell.md#the-list-of-the-apps) too, which stands with Core's page, and `pilot` for
today's app's client package and two more of the top-level libraries, the collector's for the packages it takes
so, `pilot-tools` for the client packages of both apps, `pilot-ui` for the library of the same name
([`pilot-ui.md`](pilot-ui.md)), Core's `pilot-core-frame` and the backend's OpenAPI documents, and
`pilot-core-ui` for `pilot-ui`, `pilot-core-frame`, Agents' `pilot-agents-ui` and the OpenAPI documents of Core's
backend (D438).
What such an image takes of the root is listed in the `Dockerfile.dockerignore` beside its `Dockerfile`, which
kaniko goes by. The other two are built from their own folders. Lint holds what an image copies to its app and
the libraries that the app uses
([`change-discipline.md`](change-discipline.md#what-an-app-takes-from-outside-its-folder)), so that a change
that leaves an app's part out changes none of its images.

**Every image is built by `buildImage` of the `Jenkinsfile`**, which removes
`/kaniko/Dockerfile.dockerignore` and then calls the pipeline library's `helmCharts.kaniko2`. kaniko
copies the `Dockerfile.dockerignore` beside an image's `Dockerfile` to that place and leaves it there
when the build is over, and all the images are built in one container. Without the removal, the next
image that has no such list would be built by the one left there, in place of its own folder's
`.dockerignore`.

**Only a build of `main` builds the images and runs the last three stages.** A job on another branch
runs the tests alone and says so in its build's description, which opens with `Tests alone`: it
counts its builds from 1, so its images would write over old `dev-<n>` of `main`'s. `Checkout` takes
the branch from what its own checkout answers, `GIT_BRANCH`, `origin/main` in `PilotApp/Build-Main`.
`BRANCH_NAME`, which `when { branch 'main' }` reads, is set in a multibranch job alone, which none of
these is.

A build with a red test or image reaches none of the last three: its `dev-<n>` images stay behind
in the registry, and dev's pod and every `dev-latest`, the dev store's `pilot-sync` among them, stay
at the last green build's. One that fails as it writes its pins has moved `dev-latest` already. A new
build aborts one still running, and Jenkins aborts one that takes over 60 minutes (D371).

**The halves of the backend's suite, the frontend's two suites, Core's three together, the MCP server's,
`pilot-platform`'s, `pilot-ui`'s, `pilot-core-frame`'s, `pilot-agents-ui`'s and the moves' run in a pod of their
own each**, a Kubernetes Job, through the pipeline library's `modernApp.testSuites`; each but the unit suite's
and the three React libraries' has a PostgreSQL in it. The other ten stages run in the build's one agent pod,
which prefers srvk8s1, the node for Jenkins' pods (D366).

- **Playwright's**, `pilot-frontend-validation-<n>`, prefers srvk8s1 too, for the cores
  Playwright's four workers keep busy, and requests one CPU, which holds its share against the agent
  pod's work.
- **The backend's two**, `pilot-backend-validation-<n>` and `pilot-backend-2-validation-<n>`, go to
  srvk8s2 or srvk8s3, so that they take no CPU from Playwright, and neither is tied to one of them: a
  half that finds a small node full takes the other, and where neither has room it runs beside
  Playwright on srvk8s1 and does not wait (D367, D412). Each pod is limited to 2.4 cores, which leaves
  production's pods a share of a small node's three, and requests `100m`, since those pods request
  none and a larger request would outweigh them. `run-suite` stops pytest after 45 minutes, and the
  unit suite too, so that a busy node makes a build slow and not red (D372).
- **The unit suite's**, `pilot-frontend-unit-validation-<n>`, goes where Playwright's does, once
  Playwright's is over (D413). Beside it, on a host that a dev environment's suites kept busy, it
  was left so little CPU that some of its tests ran into their time limit. It requests one CPU, as
  Playwright's does, and is limited to six of srvk8s1's eight cores, which leaves two to
  production's pods there. The `Jenkinsfile` has it wait inside its own stage, in place of a stage
  after Playwright's, which a red Playwright would skip.
- **Core's**, `pilot-core-validation-<n>`, goes where the backend's two do and requests as little. Its limit is
  one core, since beside one of them on a small node it takes from the share that production's pods have there,
  and the times that its unit suite gives a test are sized for that.
- **The MCP server's, `pilot-platform`'s and the moves'**, `pilot-mcp-validation-<n>`,
  `pilot-platform-validation-<n>` and `pilot-moves-validation-<n>`, go where Core's does, with the same
  request and the same limit. The processes of the first, the two apps among them, mostly wait for each
  other, so one core does for them all.
- **The three React libraries'**, `pilot-ui-validation-<n>`, `pilot-core-frame-validation-<n>` and
  `pilot-agents-ui-validation-<n>`, go there too, as small. None can wait for Playwright's as the unit suite's
  does, since a build that runs no part but theirs has none. So the times that their settings give a test are
  sized for one core of a busy node ([`pilot-ui.md`](pilot-ui.md#its-suite)).

None of the eleven tolerates srvk8s4's taint, and none states a memory request: the cluster sets it, from what a
Job of the same name used before, so one under a new name has none on its first day. The build's description
opens with [what it runs and why](#the-parts-a-build-runs) and has a part for each Job after that, in the order
they ended,
`… | exit=0; core-backend …; core-frontend-unit …; core-frontend … | exit=0; mcp-server … | exit=0; frontend … | exit=0; backend … | exit=0; backend … | exit=0; frontend-unit …`;
its test report counts those that ran, and its archive has each one's logs, in the folder of its Job's name
without the number.

#### The parts a build runs

`Checkout` compares the tree with the last green build's commit, whatever pushes lie between
(`scripts/build-parts.py`), so a push after a red or an aborted build runs what that build still
owed too. What changed asks for:

| What changed | What runs for it |
|---|---|
| Docs, an app's own `docs/` among them, or what configures the development environment | nothing ([below](#a-push-of-docs-alone)) |
| A file of a component's | the part of the component's group |
| Anything else in an app's folder | the app's part |
| A library, in the top-level `libs/` or in an app's | the part it is in by the lines above, the root's for a top-level one, and the part of each app, and of each group of libraries, that uses it, through another library too |
| Anything else, the `Jenkinsfile` among it | the root's part |

- **A part is a group of components** in `.kubecoder/project.yaml`, by the word before the colon in
  their names (D471): `projects`, `projects-libs`, `core`, `core-libs`, `mcp` and `agents-libs`, beside
  the root's. Agents is its libraries alone, and has no part `agents`. A file is that of the innermost
  component whose folder it is in. So a change of a library of an app's runs the library's own tests,
  and the app around it only where that app uses it:

  | A change of | What runs for it |
  |---|---|
  | Core's client package | `core-libs`, and `core`, `projects` and `mcp`, which all take it |
  | `pilot-core-frame` | `core-libs`, and `core` and `projects`, whose frontends take it |
  | today's app's client package | `projects-libs`, and `projects` and `mcp`, which take it |
  | `pilot-agents-ui` | `agents-libs`, and `core`, whose frontend takes it |
  | `pilot-platform` | the root's part, `core` and `projects` |
  | `pilot-dsl` or `pilot-scenario` | the root's part and `projects` |
  | `pilot-ui` | the root's part, `agents-libs`, `core-libs`, `core` and `projects` |

- **A part runs whole or not at all.** The stages of one that does not run are left out, and turn
  nothing red.
- **Who uses a library is read from the projects' own files**, a Python project's `pyproject.toml`
  with its `uv.lock` and a TypeScript one's `package.json` (`scripts/app_libraries.py`), and no list
  of it is kept. Where that cannot be told, for a file of a `libs/` that is in no library or a
  project's file that cannot be read, the part of each that may use it runs.
- **Everything runs** in a build that a push alone did not start, as one that a person or the
  version poller starts, and in each push's after it until one ends green. So it does where no build
  before is green, where the checkout has not got the last green one's commit, and where nothing
  differs from it, as after an empty commit on top of a green build. A build started by hand is the
  way to ask for everything.
- **A part that does not run keeps its images**, those of the last green build that did its
  work. `Checkout` asks the registry for them, and where one is gone, or no such build is known, the
  part runs. So every build that does any work, one of the root's part alone too, pins every
  image at its own number and rolls `pilot-dev`.
- **The build's description says what runs and why**, as `Runs core
  (apps/core/backend/app/startup.py changed), compared with #390, the last green build. The images
  of projects are those of #390.`, or `Runs everything: <why>.`

A new group, an app's or that of its libraries, has a line in `parts` of the `Jenkinsfile`, with its
images or with none, and its suites and images in stages under its part, each image's stage calling
`buildImage`. The tests of a component with no colon in its name, as a top-level library's, have a
stage `Test <name>` of the root's part, and run in no other. The root's suite is red without any of
these (`scripts/tests/test_jenkinsfile.py`).

#### A push of docs alone

A push that leaves nothing to build skips the build's work (D370). Where only docs, an app's own
among them (D437), or environment configuration differ from the last green build's commit, every
stage after `Checkout` is skipped, and the build ends green having tested nothing, built no image,
moved no `dev-latest` and written no pin. Its description opens with `Skipped:` and names that green
build. The look for a committed transcript is skipped too, so the lint of each docs folder's
component has it, [before the push](suites.md#the-gate). The root's suite reads two of these
settings, `.kubecoder/project.yaml` and `.aiworkflowrc`, so a mistake in one that is pushed outside
a slice shows first in the next build with the root's part.

Which paths count, and how such a push is followed, is in
[`slice-delivery.md`](slice-delivery.md#following-a-build).

### An open page on a new version

**Each of Pilot's two pages is loaded again for a newer version of its own, by itself**, with no banner and no press of
anybody's, [once that takes nothing from the person](../apps/core/docs/shell.md#reloads-and-versions): the shell's with
the apps in it, and today's app's alone, in another frame at its place.

- **Each finds its version by the stream.** A roll of Core's or of today's app's ends the stream of every open page. As it
  stands again a page compares the commit in it with the one that its page server names, the shell's in `/version.json`
  (`use-newer-version.ts`) and today's app's in `/ui/projects/version.json` (`src/lib/own-version.ts`). Today's page asks
  the shell for the reload then, once for each newer version.
- **Today's page asks until it has an answer**, after 1, 2, 4 and then every 5 seconds, since the stream is back some
  seconds before its page server is. It takes no answer and a status of 500 or more for a server that is away, and an
  answer that is no JSON, as a dev server's page, for one that names no version.

`tests/shell/new-version.spec.ts` of today's browser suite has the reload of its page, with what holds it back: a
console's words, their answer on its way, a write that no press made, and the focus in a field. `src/lib/own-version.test.ts`
has when it looks and what it asks for.

**A page hears of nothing once a release has moved its stream's address**, since nothing answers at the
old one. "Retrying…" then covers it until the person reloads
it by hand, once on each stage (D454).

## How a change gets to production

`pilot-prd` follows PilotDeploy's `prd` branch, which nothing moves but `PilotApp/Promote-PRD`. The
job has no trigger: the operator starts it whenever dev holds what they want in production. It
runs PilotDeploy's `Jenkinsfile.promote`, with one parameter, `commit`: the commit on PilotDeploy's
`main` to promote, its tip when empty. Its steps run in order, each only once the one before it
succeeded, so `prd` never pins a tag that does not exist:

1. **Retag.** The commit's `config/prd/values.yaml` pins the backend, the UI, the collector, the
   editors' proxy, Core's two images and the fleet's MCP server to `:prd-<n>`, all of one build,
   or the job refuses; the pins of the backend and the UI apart, each may be empty or absent, a
   commit without that part, which the job promotes with that image not retagged. `pilot`,
   `pilot-ui`, `pilot-sync`, and `pilot-collector`, `pilot-codeproxy`, `pilot-core`,
   `pilot-core-ui` and `pilot-tools` where they are pinned, are tagged `prd-<n>` in
   `registry:5000` from that build's `dev-<n>`. A `prd-<n>` an earlier promotion made is left as
   it is.
2. **Advance `prd`.** `prd` fast-forwards to the commit, in a push with no force, which is refused
   unless it fast-forwards. `pilot-prd` syncs it and rolls its pod (below).
3. **Move `pilot-sync:prd-latest`** to that build's `pilot-sync:prd-<n>`, so it names the sidecar
   of the build `prd` runs, a rollback's older build included. Production's store runs it
   ([the store environments](#the-store-environments)).
4. **Tag the release.** An annotated tag `release-<m>`, `<m>` the job's build number, goes on the
   commit, its message naming the images it released.

Production therefore runs only commits of `main`, which dev follows, and images retagged from a
build's `dev-<n>`. A re-run for the commit `prd` already names finishes a promotion whose
`prd-latest` move or tag failed, running those two steps alone, or changes nothing when a release
tag records it. A run with `commit` empty that would move `prd` refuses while no release tag
records `prd`'s tip, so a stuck promotion is never passed over; the one tip it admits unrecorded is
the commit `prd` was created at by hand before the first promotion, whose `config/prd` pins bare
build numbers. A second run waits for the first: an abort between its steps would leave a promotion
half made.

**A rollback is a revert on PilotDeploy's `main`, promoted** like any other commit: the job has no
rollback parameter and never moves `prd` backwards. The revert of a pin commit pins the build
before it again, which the promotion retags unless an earlier one already has, moving `prd-latest`
back to that build's sidecar, and rolls dev back first, as every commit on `main` does. The next
PilotApp build to write its pins puts its own images over the revert. A revert cannot take
production back past its first promotion: the commit before it pins bare build numbers, which the
job refuses.

**A rollback to an earlier release takes that release's `chart/` and `config/prd/values.yaml`, and
never its `terraform/`.** The Terraform that runs before a sync deletes what the folder no longer
declares, a database among it, and says nothing. A second commit in the same push puts the two back,
so that `pilot-dev`, which follows the last commit of `main`, stays as it is, and the first of the
two is the one to promote.

## The roll

The site needs two pods, Pilot's own, today's app's, and Core's, whose page server stands in front of
it ([below](#the-sites-door)). A sync that changes one of them replaces it, under the strategy
`Recreate` on both stages: the old pod is gone before the new one starts, so what it serves is down from when
the old pod stops serving until the new one has run its migrations and is ready, about a minute. Core's roll takes the
whole site down. While Pilot's own rolls alone the shell stands, and its page, its API and the editors are away: [an app
that opens then doesn't answer](../apps/core/docs/shell.md#the-frames), and a press in an open one fails. A build rolls
both, and Core's is back some seconds ahead of Pilot's.
Where a migration fails, the stage stays down until a commit that mends it has rolled. So it does
after a rollback past a release that added a migration, since the older image's `migrate` stops on a
revision it does not know.

The old pod's containers go on serving for 15 s once its termination starts, while the Service
drops it from its endpoints. Then the backend's preStop calls `/health/drain`, waiting 40 s at
most, and the drain stops the server's jobs within `GRACEFUL_SHUTDOWN_TIMEOUT`, which the chart
sets to 20 s. Nothing drains to completion: every job resumes from its rows on the new pod
([`jobs.md`](../apps/projects/docs/jobs.md)). `terminationGracePeriodSeconds` is 70 (15 + 40 + 15), so the old pod is gone
within 70 s. An editor open through the pod loses its WebSockets with it, and VS Code connects again
by itself once the new one serves ([`codeproxy.md`](../apps/projects/docs/codeproxy.md#a-requests-way)).

Core's pod has the same times, and its page server, once it is told to stop, waits 5 s at most for
what is still open: an event stream or an editor's WebSocket ends with it, and is opened again.

**The fleet's MCP server rolls by itself**, and no roll of it takes the site down: its new pod is ready
before the old one goes. A tool's call that still waits when the old pod ends, 15 s after its
termination starts, is cut off, a wait for Pilot's reply say, and its agent calls again. While the site
rolls the server stays up, and its calls to Pilot fail for that minute.

**A stage can be held down**, for [a move of data](data-moves.md) between its two databases. With
`heldDown: true` in `config/<stage>/values.yaml` the Deployments `pilot` and `pilot-core` have no
pod, whatever is synced meanwhile, a build's new pins among it, and everything else that the chart
renders is there, the pods of the collector and of the fleet's MCP server too, the calls of the latter's
tools failing. The site is down then. The commit that takes the value out starts the stage again: the
value is true or left out, and PilotDeploy's tests refuse a `false`.

**The pods' node** is srvk8s1 alone, on both stages: each pod requires the label
`homelab.local/performance: medium`, which only that node carries (PilotDeploy's README, *The pod's
node*). While srvk8s1 is drained or down, so is Pilot. It is also the node CI's pods prefer, and a
new pod needs room there for its memory requests, which Kyverno sets as the pod is created: for
Pilot's own about 1.7 GiB on production and a third of a GiB on dev. Where builds have taken the
memory the old pod freed, the new pod stays `Pending`, and Pilot down, until enough of it is free.

## What runs

PilotDeploy's chart `pilot`, on the estate's `homelab-shared` library chart, renders the same
objects into each stage's namespace, and the status-matrix glue into production's alone:

- **Deployment `pilot`**, one pod. Its init container `migrate` applies the database migrations
  (`python -m app.cli upgrade-db`) to completion before the pod's containers start, then runs the
  step after them (`post_migration_hook` in `backend/app/startup.py`), each part logging a line:
  it loads the price file and prices the Calls it changes ("Prices loaded: …",
  [`collection.md`](../apps/projects/docs/collection.md#a-calls-cost-and-caches)), so that a file that changed a rate
  it already holds fails the init container and the roll; gives each stored Call with none its
  caches ("Call caches derived: …"); and makes Pilot's own system views of the dashboard what the
  release holds ("Pilot's system views: …", [`dashboard.md`](../apps/projects/docs/dashboard.md#what-the-dashboard-stores)).
  The containers: `backend` (the Flask API and the SSE stream, port 3501), `mcp` (Pilot's MCP
  server, the backend image's `python -m pilot_mcp`, port 3502), `ui` (the SPA's nginx, port 3500,
  which proxies `/api/` to the backend, nothing else of it, and `/code/` to `codeproxy`) and
  `codeproxy` (the editors' proxy, port 3504, [below](#the-editors-proxys-container)). `migrate` and
  `backend` run with the stage's `STAGE` and with `HOMELAB_INTERNAL` true in both stages.
  `mcp` calls the backend over the pod's loopback (`PILOT_MCP_API_URL` `http://localhost:3501`,
  `PILOT_MCP_PORT` 3502): the tools' routes, `/tools/pilot-work/` and `/tools/pilot-store/`, for its
  first two servers, and the API's for other programs, under `/api/projects`, for `pilot-projects`
  ([`mcp.md`](../apps/projects/docs/mcp.md)).
  Its other settings are the surface's four: `PILOT_MCP_PROJECTS_TOKEN` from the Secret
  `pilot-projects-token`, key `token`; `PILOT_MCP_SERVICE_CLIENT_ID` and
  `PILOT_MCP_SERVICE_CLIENT_SECRET` from the Secret `keycloak-client-service`, keys `client_id` and
  `client_secret` ([below](#secrets)); and `PILOT_MCP_CORE_URL`, `http://pilot-core`, where Core gives
  it the service user's token. Each Secret's reference is optional: an `mcp` started while one is
  absent refuses every call to the surface, `503`, and serves its two other servers and its probes,
  its next start. No other container gets any of the four, and it reads no database or
  `FLASK_ENV`. Its readiness and liveness are
  `/health/readyz` and `/health/healthz` on its port, which ask for no bearer, and its preStop waits
  the 15 s that `ui`'s does. The backend's `MCP_SERVER_URL` is `https://<mcp.host>/mcp`, `mcp.host` the stage's in the
  values, the address a work item's session is handed, and a brain session
  `https://<mcp.host>/mcp/store` ([`mcp.md`](../apps/projects/docs/mcp.md)); the backend refuses to start without it, and
  `migrate` gets none.
  The backend checks each sign-in by what [Core](../apps/core/docs/sign-in.md) gives it, and [keeps its
  copy of the Users](../apps/projects/docs/core.md) by Core's events, at `CORE_URL`, `http://pilot-core`,
  which reaches Core's API through its page server. It calls Core as itself by `CORE_CLIENT_ID` and
  `CORE_CLIENT_SECRET`, from the Secret `keycloak-client-projects`, keys `client_id` and `client_secret`
  ([below](#secrets)). Without any of the three a server in production refuses to start, and `migrate`
  gets none. `BASEURL`, the stage's site, is what the links that Pilot hands out begin with. The two
  addresses of Core, the backend's and `mcp`'s, are set only where the stage runs Core.
  The brain's settings ([`chats.md`](../apps/projects/docs/chats.md)) come from `brain` in the values, each required, so
  that a stage without the block fails its render: `model` as `BRAIN_MODEL`, `reasoningEffort` as
  `BRAIN_REASONING_EFFORT` and `chatCloseTimeout` as `CHAT_CLOSE_TIMEOUT`, `opus`, `xhigh` and 3300
  on both stages, the backend's own defaults. `migrate` sets none of them.
  The backend serves the store's sync routes, `/api/projects/sync/`
  ([`sync.md`](../apps/projects/docs/sync.md)), to the stage's store alone, the one its record names
  ([below](#the-store-environments)). It takes the store's bearer as `SYNC_TOKEN`, from the Secret
  `pilot-sync`.
  That reference is optional: a backend started while the Secret is absent runs with `SYNC_TOKEN`
  unset, which refuses every sync call, until its next start, and never fails to start for it.
  `migrate` does not set it. Where the stage has a collector (below), the backend takes the
  collector's bearer as `COLLECTOR_TOKEN` from the Secret `pilot-collector-token`, key `password`,
  a read that is not optional; where it has none it takes no bearer, so the collector's door
  refuses every call and the readiness check `collector` reads `disabled`
  ([`collection.md`](../apps/projects/docs/collection.md#a-walks-end)). With the bearer the backend asks the collector's
  Service for a conversation's reading, `COLLECTOR_URL` `http://pilot-collector:3503`; with no
  collector it has none and refuses every read of a conversation. It keeps the readings it is
  served in `DASHBOARD_READINGS_DIR`, `/var/cache/pilot/readings`, the mount of the pod's volume
  `readings`, an `emptyDir` on the node's disk with a `sizeLimit` of 1Gi, the backend's alone and
  rendered on every stage: a new pod starts with none. The cache's bound,
  `DASHBOARD_READINGS_MAX_BYTES`, is the backend's 256 MiB default, and the limit stands at least
  twice it, since the kubelet evicts the whole pod past the limit and counts the files being written
  beside the kept ones ([`dashboard.md`](../apps/projects/docs/dashboard.md#a-conversations-reading)).
  No other container gets any of them. The walk's interval and the settling time are the
  backend's defaults on both stages, and so are the dashboard's engine's settings.
  Production's backend takes YouTrack's webhook token, which its tracker-events endpoint compares
  with each delivery's `X-YouTrack-Token` ([`waits.md`](../apps/projects/docs/waits.md)), as `YOUTRACK_WEBHOOK_TOKEN`
  from the Secret `pilot-youtrack-webhook-token`, key `token` ([below](#secrets)). That reference
  is optional too: a backend started while the Secret is absent
  refuses every delivery until its next start. The chart sets it only where a stage's values carry
  the Secret, so the dev stage, which gets no tracker events, refuses every delivery; `migrate`
  sets it on neither stage. The waits' quiet window, `CACHE_EXPIRATION_TTL` and the bound on Create's
  refusals to an unattended draft, `CREATE_REFUSALS_MAX` ([`chats.md`](../apps/projects/docs/chats.md)), are the backend's
  defaults on both stages.
  The backend's link settings ([`ui.md`](../apps/projects/docs/ui.md)) come from `links` in the values:
  `ticketUrlTemplate` as `TICKET_URL_TEMPLATE` and `environmentLinkBaseUrl` as
  `ENVIRONMENT_LINK_BASE_URL`, each left unset where the values say nothing. Both stages' ticket
  links are `https://issues.webathome.org/issue/{id}`; each stage's environment links open through
  its own KubeCoder (the table above). The ticket id pattern is the app's default.
  The backend reaches its stage's KubeCoder controller ([`controller.md`](../apps/projects/docs/controller.md)) at
  `controller.url` in the values, as `CONTROLLER_URL`, with `CONTROLLER_TOKEN` from the Secret
  `pilot-kubecoder`. Its `CONTROLLER_CA_FILE` is the homelab root CA, against which both
  controllers' certificates verify and which the image does not trust: the chart renders
  `chart/files/homelab-root.crt` into the ConfigMap `homelab-root-ca` and mounts it read-only at
  `/etc/ssl/homelab`. `migrate` sets none of the three. The backend refuses to start without the
  URL and the token; with them it holds the controller's fleet stream open and keeps a row of each
  environment of the fleet current. A session starts only in a project: the record's testing route
  `POST /api/projects/testing/projects/<id>/work`, which `prd` refuses, places a work item by repository on
  the dev stage, whose start takes or creates an environment of Pilot's own on `kubecoder-dev` and
  starts its session there; the claim's stop then stops that environment, and the delete timer
  deletes it once it has stood free for 7 days ([`work.md`](../apps/projects/docs/work.md), [`sessions.md`](../apps/projects/docs/sessions.md),
  [`controller.md`](../apps/projects/docs/controller.md)). A message to a project's chat, a draft's definition chat among
  them, starts the stage's store where it is stopped, and the chat's session there
  ([`chats.md`](../apps/projects/docs/chats.md)), and Create project starts the setup's there ([`work.md`](../apps/projects/docs/work.md)), on
  production as on dev. On either stage a controller that does not answer shows on the gold bar,
  a badge in the top bar or a line on a phone ([`core.md`](../apps/projects/docs/core.md#the-conditions)), as does the store's update
  ([`store-update.md`](../apps/projects/docs/store-update.md)); `kubecoder-dev` runs on the prd
  cluster beside `pilot-dev`, as `kubecoder-prd` does beside `pilot-prd`. The idle stop's
  threshold comes from `environments` in the values, `idleStopAfterSeconds` as
  `ENVIRONMENT_IDLE_STOP_AFTER_SECONDS`, 7200 on both stages: the backend stops a running
  environment of its fleet that no other client manages and that Pilot does not hold once it has
  stood unused for two hours ([`controller.md`](../apps/projects/docs/controller.md#the-upkeep-sweep)). Where the values
  leave it out it is not set at all, and the idle stop is off; `migrate`, `mcp` and `ui` never get
  it. Each stage's usage
  limits read the subscription's usage as its own controller serves it on the fleet stream, and run
  on the backend's default limits and halt settings, which the chart does not set
  ([`usage.md`](../apps/projects/docs/usage.md)).
  The backend notifies each person through web push ([`notifications.md`](../apps/projects/docs/notifications.md)),
  calling each browser's push service straight from the pod, under the stage's VAPID key (below).
  A browser turns its notifications on at one stage's site and is subscribed with that stage's key,
  in that stage's database, so pilot-dev pushes only the browsers turned on at
  `https://pilot-dev.home`.
- **Deployment `pilot-collector`** and **Service `pilot-collector`**, the collector
  ([`collector.md`](../apps/projects/docs/collector.md)), rendered only where the stage's `images.collector` is set and
  nothing of either while it is the empty string (`chart/templates/collector.yaml`). One pod, the
  image's own command, on the node labelled `homelab.local/storage: zpool5`, srvk8s4, whose taint
  `homelab.local/performance=high:NoSchedule` it tolerates, one at a time (`Recreate`), so that a
  roll never runs two walks. It mounts two folders of the stage's fleet's home, `collector.home` in
  the values (the table above), read-only: `<home>/.claude/projects` and `<home>/.claude/plugins`
  at `/home/ubuntu/.claude/projects` and `/home/ubuntu/.claude/plugins`, host paths of type
  `Directory`, so that a folder the node lacks keeps the pod from starting; never `.claude` whole,
  no other volume and no service account token. The labeller it runs is the home's installed copy,
  under `plugins` ([`collector.md`](../apps/projects/docs/collector.md#the-labeller)). It runs as uid 1000, the image's
  user, which owns the transcripts. It requests and is limited to 4Gi of ephemeral storage, its
  writable layer, which keeps the clones of the mirror at `/tmp/pilot-collector/clones`, under no
  mount ([`collector.md`](../apps/projects/docs/collector.md#the-clones)); past the limit the kubelet evicts the pod. Its
  settings are `COLLECTOR_HOME` `/home/ubuntu/.claude`, `COLLECTOR_PILOT_URL` `http://pilot`,
  Service `pilot`, whose nginx proxies `/api/` to the backend, and `COLLECTOR_TOKEN` from the Secret
  `pilot-collector-token`; the labeller's command and time, the mirror's address, owners and
  cadence and the clones' folder are set only where a stage's values give them, and neither stage
  gives one, so each runs the image's defaults. The Service, port 3503, is the
  backend's way to the readings, `http://pilot-collector:3503` in the stage's own namespace, and
  carries none of the front door's annotations, so nothing outside the cluster reaches it. The
  probes are TCP probes of that port, since every path there asks for the bearer. A walk that meets
  Pilot down in a roll gets no answer and ends there, its end untold; the next starts over an
  interval later ([`collector.md`](../apps/projects/docs/collector.md#the-walk)).
- **Deployment `pilot-core`**, Core, the app that Pilot's other apps stand on (`apps/core/`),
  rendered only where the stage's `images.core` and `images.coreUI` are both set
  (`chart/templates/core.yaml`). One pod, on Pilot's node, one at a time (`Recreate`), with no
  volume and no service account token. Its init container `migrate` applies the migrations of Core's
  own [database](#the-databases); `backend`, on the same image, is its Flask API on port 3521, which
  has [Pilot's people](../apps/core/docs/people.md), signs them in
  ([`sign-in.md`](../apps/core/docs/sign-in.md)), hands the apps' events on to the open pages
  ([`channels.md`](../apps/core/docs/channels.md)) and keeps [what stands
  now](../apps/core/docs/what-stands.md); and `ui`, an nginx on port 3520, is the page
  server that the site's address leads to ([below](#the-sites-door)). `backend` runs with `STAGE`,
  `HOMELAB_INTERNAL` and the shutdown budget that Pilot's has, a `SECRET_KEY` and a `DRAIN_AUTH_KEY`
  of its own, its database's settings and the sign-in's: `BASEURL` the stage's site, `OIDC_ENABLED`
  `true`, `OIDC_ISSUER_URL` the realm, and `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` from the Secret
  `keycloak-client` ([below](#secrets)). `PROJECTS_CLIENT_ID`, the key `client_id` of the Secret
  `keycloak-client-projects`, says by which client [today's app tells how it
  is](../apps/core/docs/events.md#how-the-apps-are). It refuses to start without the sign-in's or
  that one, and `migrate` gets none of them. `ui` requests a tenth of a core, `cpu: 100m`, since
  every request to Pilot passes it, and no other of the pod's containers requests any.
- **Deployment `pilot-tools`** and **Service `pilot-tools`**, [the fleet's MCP
  server](../apps/mcp/docs/server.md) (`apps/mcp/`), rendered only where the stage's `images.tools` and
  both of Core's images are set (`chart/templates/tools.yaml`). One pod, on Core's node, with no volume
  and no service account token, its one container `tools` the image's own command as uid 1000, on port
  3506. It reads no database. It calls Core at `http://pilot-core` for its token
  (`PILOT_TOOLS_CORE_URL`) and Pilot at `http://pilot` (`PILOT_TOOLS_PROJECTS_URL`), the UI's nginx,
  past Core's page server, so that the calls under a token that it still has go on while Core is down.
  The token at its door, `PILOT_TOOLS_TOKEN`, is that of `mcp`'s projects surface, from the Secret
  `pilot-projects-token`, and so is the service user that it signs in as, `PILOT_TOOLS_CLIENT_ID` and
  `PILOT_TOOLS_CLIENT_SECRET` from `keycloak-client-service`. No reference is optional: the pod waits
  for a Secret that isn't there yet. It turns off the variables that Kubernetes makes of the namespace's
  Services (`enableServiceLinks: false`), since that of its own Service has the name of the server's
  setting for its port, `PILOT_TOOLS_PORT`. Its probes ask for the process's own health. The Service,
  port 80, has the front door's annotations for the stage's `tools.host`, `pilot-dev-tools.home` or
  `pilot-tools.home`, with `is-public: "false"` and `enable-ssl: "yes"` on both stages, as `pilot-mcp`
  below has them. Nothing of the site's address leads to it.
- **Deployment `pilot-status-matrix`**, the status-matrix glue (`pvginkel/PilotStatusMatrix`), which
  draws Pilot's board on the LED displays on the operator's desk, rendered only where the stage's
  `statusMatrix.image` is set, production's alone (`chart/templates/status-matrix.yaml`). One pod,
  the image's own command as uid 1000, one at a time (`Recreate`). It follows production's Pilot at
  `https://pilot.ginbov.nl` through its event stream, reads it as a service user of its own, whose
  Keycloak client is `pilot-status-matrix`, and publishes the board, retained, to each display's
  topic on the house's MQTT broker, where it keeps its own state too. The operator's handle, the
  displays' device ids and the broker's address are in `statusMatrix` of `config/prd/values.yaml`.
  It listens on no port and writes no file, so it has no Service, no probe and no volume: a setting
  it refuses, or a token Keycloak or Pilot refuses, ends the process, a crash loop whose log names
  the cause. No PilotApp build pins its image and the promotion retags nothing of it: the pin is a
  build of the Jenkins job `PilotStatusMatrix`, a new one is a commit by hand on PilotDeploy's
  `main`, and production takes it at the next promotion.
- **Service `pilot-core`**, port 80 to Core's `ui`, rendered with Core, is the site's, and today's
  backend, `mcp` and the fleet's MCP server call Core's API by its name: its annotation
  `nginx.webathome.org/server-name` is the stage's host. Production's `nginx.webathome.org/is-public:
  "true"` has the estate's front door serve it as a public site, over HTTPS with a Let's Encrypt
  certificate. Dev's `is-public: "false"` and `enable-ssl: "yes"` have the front door serve
  `pilot-dev.home` as an internal site, over HTTPS with a certificate from the homelab step-ca
  (D023), and the homelab DNS publish the name, with no hand step.
- **Service `pilot`**, port 80 to the UI, is what Core's page server passes Pilot's page, its API and the editors on to. The
  collector, the fleet's MCP server and YouTrack's webhook, inside the cluster, call it by its name,
  past Core. Prometheus scrapes the backend's `/metrics` on port 3501 by its annotations. It has the
  front door's only on a stage whose values leave out either of Core's images: the chart renders nothing
  of Core there, and the site's address leads to the UI (`chart/templates/service.yaml`). No such stage works: today's
  backend has no `CORE_URL` there and does not start. So emptying Core's pins is no way back.
- **Service `pilot-mcp`**, port 80 to `mcp`, its `server-name` the stage's `mcp.host`,
  `pilot-dev-mcp.home` or `pilot-mcp.home`, with `is-public: "false"` and `enable-ssl: "yes"` on
  both stages: the front door serves it as an internal site over HTTPS from the homelab step-ca, and
  the homelab DNS publishes the name. A bearer is the whole of a caller's authentication, a session's
  own at `/mcp` and `/mcp/store` and the surface's shared token at `/mcp/projects`, so it is never
  public. Neither stage's site reaches the tools' routes: what Core's page server passes on, and what the UI's nginx
  proxies to the backend of that, has no `/tools/` in it.
- The secrets below.

### The site's door

Every request to the site comes to Core's page server, the nginx of `apps/core/frontend/nginx.conf`,
which has Pilot's page, [the shell](../apps/core/docs/shell.md), stands in front of the apps and passes on what is theirs
(D416). Behind it are Core's own backend, in the same pod, and today's app, at the UI's nginx, `http://pilot`.

- **Every address is the shell's but those below**, an app's addresses in the address bar among them, and so is one that
  nobody has. Its page is never cached, its hashed files in `/assets/` are for a year, and what stands beside them, the
  icons, the manifest, `/version.json` and [the service
  worker](../apps/core/docs/shell.md#the-installed-app-and-the-service-worker), is asked for anew at each load.
- **What is today's app's goes to the UI's nginx:** its page with each file of it, `/ui/projects`, which the shell loads
  into its frame, its API under `/api/projects/`, and the editors under `/code/`. [That
  nginx](../apps/projects/docs/ui.md#the-page-server) has the page there and nowhere else, or a page that somebody opens by
  itself would load itself again and again.
- **What is under `/api/core/` is Core's API**, and goes to that backend ([the
  addresses](../apps/core/docs/api.md)), an app's web socket and a page's stream among it. A connection
  there on which nothing was said for a minute is cut, so each of the two has [a sign of
  life](../apps/core/docs/channels.md) far more often.
- **It answers three things itself:** `/health`, its own health check; a JSON `404`, `No app has
  this address`, for `/api/core` and `/api/projects` with nothing behind them and for whatever else is
  under `/api/`; and a plain `404` for whatever else is under `/ui/`, where the shell would load inside its own frame. An
  address under one of the two APIs that no route has gets that app's backend's
  `404`, `Resource not found`.
- **Of Core's backend its API is all that an address leads to**, and never its health, its metrics or its drain.
- **What it passes on goes through as it is.** The answer gets no header of Core's and is compressed
  only where the UI's nginx did, a stream comes line by line, and an editor's WebSocket may be quiet
  for an hour, as at the UI's nginx.
- **Its routes are written by hand in one folder**, `apps/core/frontend/other-apps/`, where all that Core's
  settings say of another app stands, beside [the list of the
  apps](../apps/core/docs/shell.md#the-list-of-the-apps) (D427): each an address and the Service it goes to, all
  of them passed on by one snippet, `snippets/pass-on.conf`.
- **The site is up only while Core's pod is ready.** A Service leads to a pod only while all its
  containers are, so where Core's backend or its database fails, Pilot's site is gone with it. Where
  Pilot's own pod is not ready, the shell stands, and Core's page server answers `502` for what it would pass
  on.

`apps/core/frontend/tests/nginx.spec.ts` pins the routes, that they fit the list, and how they pass on, and
`apps/projects/frontend/src/nginx.test.ts` the UI's nginx behind them.

### The editors' proxy's container

`codeproxy` runs `registry:5000/pilot-codeproxy` ([`codeproxy.md`](../apps/projects/docs/codeproxy.md)) in the pilot pod,
only where the stage's `images.codeproxy` is set: while it is the empty string the pod has the three
other containers and `/code/` answers the UI's nginx's own `502`. The UI's nginx reaches it over the
pod's loopback, so it has no Service, and neither the front door nor Core's page server knows
anything of it.

- **The sign-in** it checks by itself, always on (`OIDC_ENABLED` `true`), with Keycloak's own keys
  and not by what Core gives: `BASEURL` the stage's site, `OIDC_ISSUER_URL` the realm, and
  `OIDC_CLIENT_ID` from the Secret `keycloak-client`. It gets no client secret.
- **The controller** is the backend's too: `CONTROLLER_URL`, `CONTROLLER_TOKEN` from the Secret
  `pilot-kubecoder`, and `CONTROLLER_CA_FILE`, the homelab root on a read-only mount. So dev's site
  publishes the editors of `kubecoder-dev`'s environments and production's site production's.
- **`EXTENSIONS_KEY_SECRET`** comes from the Secret `pilot-extensions-key`, key `password`
  ([below](#secrets)), which no other container reads.
- **Its probes** read `/healthz`, the process's own health, whatever the controller and Keycloak
  answer, and its preStop waits the 15 s that the other containers' do.

It gets no database.

## The store environments

Each stage has a store: a KubeCoder environment of `pvginkel/PilotProjects` on the stage's fleet,
whose `pilot-sync` sidecar is the one sidecar the stage's sync admits ([`sync.md`](../apps/projects/docs/sync.md)). It is
`pilot-store`, Pilot's own, a managed environment of Pilot's client that the store's update created
where the stage's record named no store, and which the record names from then on
([`store-update.md`](../apps/projects/docs/store-update.md#the-switch), [`controller.md`](../apps/projects/docs/controller.md#the-store)): the
dev stage's is `pvginkel-pilotprojects-160b95` on `kubecoder-dev`, production's
`pvginkel-pilotprojects-e372d8` on KubeCoder's production fleet. Neither stage sets
`STORE_ENVIRONMENT_ID`, which names a hand-made store for a stage whose record names none, so a
stage has no store until its update has created one. Nothing PilotDeploy renders runs
`pilot-sync`, the one image no pin names: KubeCoder composes it into the store's pod from its catalog entry,
which is KubeCoderDeploy's. The brain's sessions there are boxed ([`sessions.md`](../apps/projects/docs/sessions.md)),
which needs the store's pod composed with KubeCoder's sandbox profile: one started before its fleet
had the profile answers a boxed create `409 capability-unavailable` until it is restarted
([`controller.md`](../apps/projects/docs/controller.md)).

**The image floats per stage and is pinned nowhere** (D029). A build pushes it as `dev-<n>` and
moves `dev-latest` to it once all of it is green, and a promotion tags it `prd-<n>` with the pinned
images and then moves `prd-latest` to it (above). The catalog entry names `registry:5000/pilot-sync:dev-latest` in
KubeCoderDeploy's `config/dev/values.yaml` and `:prd-latest` in its `config/prd/values.yaml`, with
no pull policy: `registry:5000` is one of KubeCoder's digest registries, so each start of the store
composes the sidecar at the digest its tag names then. A green build reaches the dev store at its next
start, and a promotion reaches production's at its next, unless the store's refresh restarts the
store first: at its hourly read of the store's image drift, an image of its pod stale, the
sidecar's among them, and the store's work at rest
([`store-update.md`](../apps/projects/docs/store-update.md#the-stores-refresh)). A pinned tag would make every sidecar
change a KubeCoderDeploy commit, and on production a KubeCoder promotion after each of Pilot's.
Until the store's next start its sidecar may be older than the server, and the sync's protocol
version keeps an incompatible one out: a sidecar outside the server's range is answered `426`.
**A release that moves an address the sidecar calls is the exception**: nothing answers at the old one,
so the sidecar from before gets a `404` for a save, takes the file for no document of the record, and
saves nothing (D456). On production such a release goes out with nothing running in the store, and the
store is restarted right after. The new sidecar's reconcile then sends up every file that was left; a
reset, as `update-store` makes it, would lose them.

**How a change reaches a store.** A push to KubeCoderDeploy's `main` rolls `kubecoder-dev`'s
controller onto the catalog entry, and production's reaches KubeCoder's production fleet through
KubeCoder's own promotion, `KubeCoder/Promote-PRD`. PilotProjects' files, the service list and the
hooks among them, reach a store's checkout through the store's update, which holds the store's
work, stops the store's jobs, chats and conversations, and resets the store, or creates it where the
record names none. The reset clones the repo again and empties the sidecar's data, its shadow with
it; a restart, the store's refresh's among them, does not pull it. The update is the
backend's command, `cexec iac kubectl --kubeconfig ~/.kube/config-prd-write --context prd -n
pilot-prd exec deploy/pilot -c backend -- python -m app.cli update-store`, `-n pilot-dev` on dev,
after a roll only once [the new pod is ready](../apps/projects/docs/store-update.md#the-command), and the testing route
`POST /api/projects/testing/store-update` on dev ([`store-update.md`](../apps/projects/docs/store-update.md)). A reset through
the controller's API, under the running stage, would take the store from under its sessions. The brain's
scripts run in the catalog's `python` tool container, which PilotProjects' `.kubecoder/config.yaml`
lists beside the service, and the store's pod start syncs their environment: the block DSL they
run on is `pilot-dsl` at the PilotApp commit PilotProjects pins, fetched from GitHub, whatever the
stage's server runs ([`block-dsl.md`](../apps/projects/docs/block-dsl.md#the-package)).

## The databases

PostgreSQL on the estate's shared `postgres-pas` cluster, a database for Pilot and one for Core on
each stage. Before every sync, Argo CD's PreSync hook applies PilotDeploy's `terraform/` with the
stage's `config/<stage>/terraform.tfvars` and `rotation.tfvars`, in a Terraform state of the stage's
own. It makes the login role and database named after the namespace, `pilot_dev_db` or
`pilot_prd_db`, and writes their connection details into the namespace's Secret `pilot-db` (keys
`database`, `username`, `password`). `migrate` and `backend` compose `DATABASE_URL` from it, against
the pooler at `postgres-pooler-rw.postgres-pas-prd.svc.cluster.local`. Core's is made the same way,
whatever the stage's values pin: the role and the database `pilot_dev_core_db` or
`pilot_prd_core_db`, and the Secret `pilot-core-db`, which Core's `migrate` and `backend` alone
read, but for the Job of [a move of data](data-moves.md), which has both. Nothing about either database
is made by hand.

The pooler is CloudNativePG's PgBouncer, in transaction mode: it hands each transaction whichever
server connection is free, and it drops the `options` a client sends at connect, so a
`-c name=value` there never reaches PostgreSQL. What the backend sets, it therefore sets per
transaction: its engine's `begin` listener (`configure_engine()` in `backend/app/startup.py`) opens
every transaction with `SET LOCAL jit = off`. No read of the app gains from JIT, and once a plan
passes `jit_above_cost`, its compile alone took seconds where the query ran in milliseconds.

Production's database also has a read-only login role, `pilot_prd_readonly`, which the backend never
uses: it reads every table and sequence of `pilot_prd_db`, those a later migration creates included,
in a schema that one creates too, as `agents`, and writes nothing. The same Terraform makes it, in
prd alone, with its credentials in the Secret `pilot-db-readonly` (PilotDeploy's README has its
grants). A copy of its password in KubeCoder's prd catalog, key `pilot-prd-db-readonly-password`,
reaches this repository's environment as `PILOTAPP_PRD_DB_PASSWORD`, beside `PILOTAPP_PRD_DB_HOST`,
`PILOTAPP_PRD_DB_NAME` and `PILOTAPP_PRD_DB_USER` (`.kubecoder/config.yaml`), for the ad-hoc tools
that read production, the cost dashboard among them.

Production's state also owns PilotDeploy's GitHub webhook, which delivers the repository's pushes
to Argo CD (`terraform/webhook.tf`): the webhook is one per repository, so `manage_webhook` is true
in `config/prd/terraform.tfvars` alone.

## Secrets

PilotApp is a public repository and PilotDeploy a private one, and no secret is committed to either.
Each stage reads its own OpenBao leaves, under `eso/prd/pilot/<stage>/`, and the one leaf both read,
the projects surface's token, which is the fleet's MCP server's too, through the `openbao-prd` store.

- **The Keycloak clients' ids and secrets** are no OpenBao leaf: the stage's Terraform, which
  declares the clients, writes each one's (`client_id`, `client_secret`) into the namespace
  (`terraform/keycloak.tf`). The Secret `keycloak-client` is the sign-in client's, for Core's
  backend, and its id alone for `codeproxy`. `keycloak-client-service` is the service user's
  ([below](#sign-in)), for `mcp` and the fleet's MCP server. `keycloak-client-projects` is that of
  today's backend as it calls Core, for that backend, and its id alone for Core's. On production
  `keycloak-client-status-matrix` is the status-matrix glue's, which reads its secret there and has
  its id from the values.
- **The KubeCoder controller's token**, Pilot's named client credential on the stage's KubeCoder,
  is the operator's to write, to the stage's `kubecoder` leaf (`token`): production's is for
  `https://kubecoder.home`, dev's for `https://kubecoder-dev.home`. The ExternalSecret
  `pilot-kubecoder` brings it into the namespace, for the backend and `codeproxy`.
- **The store's sync bearer** is the operator's to write: a random token per stage, the same value
  in two leaves (D030). Pilot's is the stage's `sync` leaf (`token`), which the ExternalSecret
  `pilot-sync` brings into the namespace for the backend's `SYNC_TOKEN`. It reads that leaf alone
  and no other ExternalSecret reads it, so a missing leaf leaves only the sync refused. KubeCoder's
  is the key `pilot-sync-token` of the same stage's KubeCoder catalog leaf,
  `eso/prd/kubecoder/<stage>/catalog`, which KubeCoder reads whole and hands to the store's sidecar
  as `PILOT_SYNC_TOKEN`.
- **Flask's `SECRET_KEY`, the drain endpoint's `DRAIN_AUTH_KEY`, the collector's bearer and the
  editors' proxy's half of the extensions' key** are generated in each namespace, once, by External
  Secrets `Password` generators, into the Secrets `pilot-secret-key`, `pilot-drain-auth`,
  `pilot-collector-token` and `pilot-extensions-key`, and Core's own `SECRET_KEY` and
  `DRAIN_AUTH_KEY`, where Core runs, into `pilot-core-secret-key` and `pilot-core-drain-auth`.
  Nobody places them. The collector and the backend both read the bearer, as `COLLECTOR_TOKEN`. The
  extensions' key is never rotated: a new one, as after the Secret or its ExternalSecret is deleted,
  loses every browser what its editors' extensions stored
  ([`codeproxy.md`](../apps/projects/docs/codeproxy.md#the-key-of-the-extensions-secrets)).
- **The stage's VAPID key**, which signs every web push, is the stage's `vapid` leaf
  (`private_key`), a P-256 key in PKCS#8 PEM minted for that stage. It is not the operator's to
  write: it is placed through Ansible's tooling, as a new random secret at a known OpenBao path is.
  The ExternalSecret `pilot-vapid` brings it into the namespace as the leaf holds it, through no
  template, for the backend's `VAPID_PRIVATE_KEY`, and no other container gets it. It is never
  generated in the cluster (D153): every browser's subscription is bound to the stage's public key,
  so a new key ends all of them, and each person turns their notifications on again. The read is
  required, as the sign-in client's and the controller token's are, since a production backend
  refuses to start without the key: a pod rolled before the Secret is synced waits for it while the
  old one serves.
- **YouTrack's webhook token** is production's alone, since the dev stage gets no tracker events.
  It is not the operator's to write: production's `youtrack-webhook-token` leaf (`token`) is a copy
  of the YouTrack instance's one shared webhook token that SecretRotator keeps, and the
  ExternalSecret `pilot-youtrack-webhook-token` brings it into the namespace for the backend's
  `YOUTRACK_WEBHOOK_TOKEN` (D129, [`waits.md`](../apps/projects/docs/waits.md)).
- **The status-matrix glue's broker login** is production's alone: the MQTT broker's user
  `pilot-status-matrix`, in production's `status-matrix-mqtt` leaf (`username`, `password`). It is
  not the operator's to write: Pilot's work in `pvginkel/Ansible` minted it. The ExternalSecret
  `pilot-status-matrix-mqtt` brings it into the namespace for the glue alone, and the broker's half,
  the password's hash, is in HomelabAppsDeploy's `mosquitto/` values.
- **The projects surface's token** is one random value for both stages (D208), since a session
  pointed at dev's surface sends what it sends production's, so its leaf,
  `eso/prd/pilot/projects-token` (`token`), sits under neither stage's tree. It is placed through Ansible's tooling as Pilot's work
  (D121), its value never handled, and the ExternalSecret `pilot-projects-token` brings it into each
  namespace for `mcp`'s `PILOT_MCP_PROJECTS_TOKEN` and for `PILOT_TOOLS_TOKEN` of the fleet's MCP
  server. Its copy is the key `pilot-projects-token` of
  KubeCoder's production catalog leaf, `eso/prd/kubecoder/prd/catalog`, which KubeCoder hands every
  environment of its production fleet as `PILOT_PROJECTS_TOKEN`. SecretRotator renews it on its
  schedule, rolling Pilot's pods and, through the catalog, restarting that fleet's environments.
  Its ExternalSecret is its own, so a missing leaf refuses the surface alone, and keeps the fleet's MCP
  server alone from starting.
- **The databases' passwords** are Terraform's (above).

A secret a later feature needs comes the same way: a value from outside the cluster, or one that
must outlive the namespace's Secret, is an OpenBao leaf per stage, read through `externalSecrets`
in each `config/<stage>/values.yaml`; one nothing outside the pod depends on is a generator.

## Sign-in

Keycloak at `https://auth.ginbov.nl`, realm `homelab`. Production's client is `pilot-app`; dev has a
client of its own in the same realm, which registers `https://pilot-dev.home/*` as a redirect URI
and `https://pilot-dev.home` as a web origin, and whose `editor` role is granted apart from
production's. Core signs people in under it ([its page](../apps/core/docs/sign-in.md)), and who gets
in is in today's app's [`sign-in.md`](../apps/projects/docs/sign-in.md). Each stage's service user,
the party that `mcp`'s set `pilot-projects` and the fleet's MCP server both call the API as, has a
client of its own in the realm, confidential, with service accounts its one flow and its service
account holding the stage client's `editor`: `pilot-app-service` on production,
`pilot-app-dev-service` on dev. Core gets it its token. Its User is made once the client exists, by
[Core's command](../apps/core/docs/people.md#a-service-user), `cexec iac kubectl --kubeconfig
~/.kube/config-prd-write --context prd -n pilot-prd exec deploy/pilot-core -c backend -- python -m
app.cli create-service-user --handle <handle> --name <name> --subject <subject>`, `-n pilot-dev` on
dev, after a roll only once the new pod is ready. On dev Core's testing route `POST
/api/core/testing/service-users` makes it too. Its subject is the `sub` the backend logs at the
client's first call, which until then reads and is refused every write
([`sign-in.md`](../apps/projects/docs/sign-in.md#the-service-user)).

Today's backend has a client of its own too, by which it [calls Core as
itself](../apps/projects/docs/core.md#as-whom-it-calls), made as the service user's is:
`pilot-app-projects` on production, `pilot-app-dev-projects` on dev. It is no User, and Core knows
the app by it. A slice's Acceptance signs in on dev as a test account that holds dev's `editor` role
alone; its credentials are catalog secrets, in no commit
([`slice-test-deployed.md`](slice-test-deployed.md)).

## The architecture model

Three producers publish Pilot into the estate's architecture model, all registered in
`pvginkel/Architecture`'s `pipeline-producers.yaml`:

- **`pilot-app`** is this repo's hand-authored `docs/architecture/architecture.yaml`: the products
  `app:pilot`, `app:pilot-ui`, `app:pilot-collector` and `app:pilot-codeproxy`, and
  `app:pilot-core`, one for Core whichever of its two images a container runs, and `app:pilot-tools`,
  the fleet's MCP server, the services they expose and what they consume, the collector the API's
  `/api/projects/collector` routes, the editors' proxy Keycloak and KubeCoder's controller, Core
  Keycloak, a database and the UI's nginx, which its page server passes on to, and the fleet's MCP
  server the API and Core. The lint of the component `docs:root` validates it;
  `AaC/PilotApp` validates and archives it on every push to `main`. The central architecture update
  in `pvginkel/Architecture` brings it in line with the code. Every product carries `logo: pilot`,
  the Pilot mark from the Architecture repo's logo library, which the model stamps onto every
  instance, service and interface behind them.
- **`pilot-deploy`** is production's, generated from PilotDeploy's chart with `config/prd/` by
  `AaC/PilotDeploy`, with the judgment layer in PilotDeploy's `architecture.yaml`. The job builds
  PilotDeploy's `prd`, so it runs on every promotion that moves `prd`, and a change on `main` to
  the judgment layer or `Jenkinsfile.architecture` publishes once a promotion carries it.
- **`pilot-dev-deploy`** is the dev stage's, generated the same way with `config/dev/` by
  `AaC/PilotDeployDev`, which runs PilotDeploy's `Jenkinsfile.architecture-dev` on `main`, so every
  pin commit republishes it.

Both stages are published (D025), each as a producer of its own, as Keycloak's two are: a pipeline
publishes one stage, from the branch Argo CD syncs it from. The judgment layer is the stages' one
file, and marks each stage's host, which is on Core's page server, a web UI, `pilot.ginbov.nl` and
`pilot-dev.home`. The Home launcher titles a tile with the label of the product behind the host, so
Core's is `Pilot`, as the UI's is, and the launcher shows Pilot as two tiles under the Pilot mark, one
tagged PRD and one DEV; the hosts of the two MCP servers, the `mcp` container's and the fleet's, are
machine endpoints. PilotDeploy's
`kc project test` generates both and reads this repo's model, so it needs PilotApp checked out
beside it.

`AaC/Architecture` collects the model after every green build of any of the three jobs.

## Checking it

[`slice-delivery.md`](slice-delivery.md): the order of the pushes, and following a build into
`pilot-dev`. [`slice-test-deployed.md`](slice-test-deployed.md): the checks against the running app
there. Nothing checks production after a promotion.
