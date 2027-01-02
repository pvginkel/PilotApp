# Slice testing: the deployed checks

Step 4 of the slice testing strategy, [`slice-test-plan.md`](slice-test-plan.md), the doc Acceptance
reads and executes: its §4 sends the session here, and once the checks are done it goes on to its
§5. How the slice got onto `pilot-dev` is [`slice-delivery.md`](slice-delivery.md)'s.

## 4. The deployed checks

After every push that deployed to `pilot-dev` (a roll, a PilotDeploy sync, a first deploy), all of
them; a push whose build skipped its work owes none, nor does a slice of PilotProjects, AIWorkflow or
KubeCoderConfig alone, whose push deploys nothing. A criterion of such a slice that a chat or another
session of the store shows is still checked on `pilot-dev`, behind the store's update (step 7), which
alone brings PilotProjects' `main` to that store. [A first
deploy's](slice-delivery.md#a-stages-first-deploy) run after its step 5: until PilotApp's build pins
`dev-<n>`, the stage runs the seed pins and the registry holds no `dev-*` tag for step 2 to find.
Steps 1 to 5 and 8 only read, through the read-only kubeconfig (`cexec iac kubectl`), which cannot
read Secrets, exec, port-forward or proxy; step 6 signs in, and step 7 may write.

**Look first whether the stage is held down for a move of data.** While it is, neither app has a pod
and none of the steps can be made. [What is done then](#a-stage-that-is-held-down) comes before
everything else here.

Two pods serve the site: Core's, whose page server is what `https://pilot-dev.home` leads to and has [the
shell](../apps/core/docs/shell.md), and whose backend signs people in; and Pilot's own, today's app's, whose page, API and
editors Core's page server passes on. The collector and the fleet's MCP server have a pod each beside them (step 2). Each has a
label of its own, and the Application is `Healthy` (step 1) only with all of
them ready. Once the slice is delivered and [the roll check](slice-delivery.md#the-roll-check) has ended,
every old pod that the push rolled is gone and its new one ready, so each label names one running
pod. A pod that an eviction ended stays listed beside it, and the selector leaves it out:

```bash
POD=$(cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot --field-selector=status.phase=Running -o name | cut -d/ -f2)
CORE=$(cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-core --field-selector=status.phase=Running -o name | cut -d/ -f2)
```

### A stage that is held down

`heldDown: true` in PilotDeploy's `config/dev/values.yaml` keeps every pod of Pilot's and Core's
away while data goes over from the one database to the other ([`data-moves.md`](data-moves.md)). The
builds go on pinning their images meanwhile. The move takes a Job on the stage, which this
environment can't create, so somebody else makes it, and the stage starts behind it.

```bash
git -C ../PilotDeploy fetch -q
SYNCED=$(cexec iac kubectl -n argocd-prd get application pilot-dev -o jsonpath='{.status.history[-1:].revision}'); echo "$SYNCED"
git -C ../PilotDeploy show "$SYNCED:config/dev/values.yaml" | grep -E '^heldDown:|^  (pilot|pilotUI|codeproxy|core|coreUI|tools): '
cexec iac kubectl -n pilot-dev get deployments pilot pilot-core \
  -o custom-columns='NAME:.metadata.name,PODS:.spec.replicas,IMAGES:.spec.template.spec.containers[*].image'
cexec iac kubectl -n pilot-dev get pods -l 'app.kubernetes.io/name in (pilot,pilot-core)'
```

- **No line `heldDown: true`:** nothing holds the stage down. Go on with [the steps](#the-steps).
  Where the plan's rulings have a move that was made for this slice, read what was pasted back
  first, as the last paragraph here has it.
- **`heldDown: true`, both Deployments with `0` pods and each image at the build's `dev-<n>`, and no
  pod but one that has ended:** the stage is as it has to be, and that its site doesn't answer is no
  finding. Neither is a pod of `pilot-collector` or `pilot-tools` that runs: `heldDown` leaves both, and
  the calls of the latter's tools fail meanwhile. The move is owed. Hand back `action`, as below, and
  rule on no criterion that needs the stage.
- **`heldDown: true` with a pod that runs, or with the images of another build:** a finding, by
  [what follows](#after-a-rollout-that-failed). A pod has up to 70 seconds to go.

**The `action` stands by itself,** since whoever makes the move reads it and [the move's
page](data-moves.md) and nothing else. Its `summary` has:

- **where and who:** the stage `dev`, namespace `pilot-dev`, in an environment that may write on the
  prd cluster and push PilotDeploy. This one may not do the first. Where that environment has no
  checkout of PilotApp, clone PilotApp and PilotDeploy side by side in `/work/scratch/`;
- **what:** the steps 1 to 6 of `docs/data-moves.md`, with `stage=dev`, and which folder of `moves/`
  it is;
- **what is filled in,** each value whole: the commit of PilotApp to check out, the build `<n>`, and
  the revision `$SYNCED` of PilotDeploy. The commit is the one that build `<n>` was made from:

  ```bash
  curl -fsSg -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Build-Main/<n>/api/json?tree=actions[lastBuiltRevision[SHA1],remoteUrls]" |
    python3 -c 'import json, sys; print(*(a["lastBuiltRevision"]["SHA1"] for a in json.load(sys.stdin)["actions"] if "PilotApp" in str(a.get("remoteUrls"))))'
  ```

- **each step that the slice's plan adds** to those of the page, with what shows that it worked;
- **that both apps stay down** where the Job doesn't end in `Moved.`, and that what it said is then
  what is pasted back.

`paste_back` asks for four things: the whole log of the Job's container `move`; what step 5 of the
page showed; when the first of the steps began and when the stage answered again; and what each step
of the slice's own came to.

**The next round finds that in the plan's rulings.** It is right when the last line of the Job's log
is `Moved.`, both columns of its first table have the same numbers, and today's app took as many
Users as the Job has under `all`. Then every step is made. Anything else is a finding, and a stage
that is still held down is owed its move as before.

### After a rollout that failed

Steps 1 to 3 come first, and say what the stage runs and why: the Application's sync and health,
Pilot's pod and Core's, each with its images, its events and `migrate`'s log, and each one's backend's
readiness, beside the diagnosis the follow left in its folder. No result they expect is taken for
granted then.

- **One of the two does not run the slice's images or its chart, or is not ready**: steps 4 to 7
  show nothing of the slice, and are not run. With Core's pod not ready the site is down. With Pilot's the shell
  stands, and says in the app's place that Projects doesn't answer. What the
  operator has to read of it is the cause, what the stage runs meanwhile, and what mends it, as [a
  sync run again](slice-delivery.md#a-sync-run-again).
- **Both run the slice's images and its chart, and are ready**, as after a sync that failed on
  another resource or ended late: every step is made.

What either makes of a criterion, and how the cause reaches the operator, the dispatch says.

**The images do not tell which chart the stage runs**: after a push of PilotDeploy that failed, the
old pod may run the same ones and be ready. The commit `pilot-dev` last synced does. The
Application's `status.sync.revision` does not, since it is the commit to be synced:

```bash
SYNCED=$(cexec iac kubectl -n argocd-prd get application pilot-dev -o jsonpath='{.status.history[-1:].revision}')
git -C ../PilotDeploy merge-base --is-ancestor <the slice's last push of PilotDeploy> "$SYNCED"; echo "exit $?"
# 0: the stage has the slice's chart; 1: it has the one before it, or a part of the slice's alone
```

### The steps

1. **The Applications.** `pilot-dev`'s revision is the head of PilotDeploy's `origin/main`, which
   carries the pins of build `<n>` (step 2), `Synced` and `Healthy`; the namespace is the chart's,
   as Argo CD tracks it (`pilot-dev:/Namespace:pilot-dev/pilot-dev`), not Terraform's. `pilot-prd`
   is on `prd`, `Synced` at `origin/prd`'s tip, and nothing of the slice moved it: it runs the images
   the driver recorded before the push, or those of a promotion since, which is the operator's to
   make when they like and no finding. The comparison goes by the release tag that the promotion job
   puts on each commit it moves `prd` to, says where `prd` was and is, and holds a commit with no
   such tag for one that somebody moved it to by hand. A promotion that still runs has none yet:
   with one under way, compare again once it has ended.
   `<recorded>` below is the file `production` in the folder the dispatch gives for the check
   `scripts/production-record.py`; where it gives one for each repo pushed, compare each:

   ```bash
   git -C ../PilotDeploy fetch -q && git -C ../PilotDeploy log -1 --format='%H %s' origin/main
   cexec iac kubectl -n argocd-prd get application pilot-dev \
     -o jsonpath='{.status.sync.revision} {.status.sync.status} {.status.health.status}{"\n"}'
   cexec iac kubectl get namespace pilot-dev -o jsonpath='{.metadata.annotations.argocd\.argoproj\.io/tracking-id}{"\n"}'
   git -C ../PilotDeploy rev-parse origin/prd
   cexec iac kubectl -n argocd-prd get application pilot-prd \
     -o jsonpath='{.spec.source.targetRevision} {.status.sync.revision} {.status.sync.status} {.status.health.status}{"\n"}'
   scripts/production-record.py --compare <recorded>; echo "exit $?"
   # 0: the images recorded, or a promotion's; 2: it could not tell
   # 1, a finding: any other images, no pod, or a prd that moved to a commit no release records
   ```

2. **The pod and its images.** One pod, `4/4 Running`; `migrate` terminated `Completed`; `backend`,
   `mcp`, `ui` and `codeproxy` ready with no restarts; `pilot`, which `backend` and `mcp` both run,
   `pilot-ui` and `pilot-codeproxy` at the tag `origin/main`'s `config/dev/values.yaml` pins,
   `:dev-<n>`, `<n>` the latest green `PilotApp/Build-Main` build that did not skip its work, which
   the third command prints, and each `imageID` the digest the registry holds for that tag. The
   build gave `pilot-sync`, `pilot-collector`, `pilot-core`, `pilot-core-ui` and `pilot-tools` that
   tag too, on an image it built or, for an app that did not change, on one an earlier build did,
   and each image's `dev-latest` is its `dev-<n>`:

   ```bash
   cexec iac kubectl -n pilot-dev get pod $POD -o wide
   cexec iac kubectl -n pilot-dev get pod $POD -o jsonpath='{range .status.initContainerStatuses[*]}{.name} {.state.terminated.reason}{"\n"}{end}{range .status.containerStatuses[*]}{.name} {.ready} {.restartCount} {.image} {.imageID}{"\n"}{end}'
   curl -fsSg -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Build-Main/api/json?tree=builds[number,result,description]" |
     python3 -c 'import json, sys; print(next(b["number"] for b in json.load(sys.stdin)["builds"] if b["result"] == "SUCCESS" and not (b["description"] or "").startswith("Skipped:")))'
   for img in pilot pilot-ui pilot-sync pilot-collector pilot-codeproxy pilot-core pilot-core-ui pilot-tools; do for tag in dev-<n> dev-latest; do
     echo "$img:$tag $(curl -sI -H 'Accept: application/vnd.oci.image.manifest.v1+json' http://registry:5000/v2/$img/manifests/$tag | grep -i docker-content-digest)"
   done; done
   cexec iac kubectl -n pilot-dev logs $POD -c migrate    # the migrations, run before the backend served
   ```

   The backend's log is the pod's: `cexec iac kubectl -n pilot-dev logs $POD -c backend`, and Core's
   is `$CORE`'s, `-c backend` too. A signed-in request is in either by its caller's subject and
   roles, and never by the email, which is the username, since the realm signs in by email. Both are
   read through a `grep` for the lines a check wants, never whole: every probe is a line.

   The collector, once `images.collector` is pinned: one pod `1/1 Running`, ready with no restarts,
   on srvk8s4, the node labelled `homelab.local/storage: zpool5`, at the tag dev's values pin. Its
   log says the readings are served on port 3503, then one line per walk that published, set aside
   or left anything; a walk that ended early, or a transcript set aside, is a finding to read
   ([`collector.md`](../apps/projects/docs/collector.md#the-walk)), but for a walk refused its connection while the roll
   had no pod. A refusal by admission shows as `FailedCreate` in its ReplicaSet's events, with no
   pod, and a folder the node lacks as the pod's `FailedMount`:

   ```bash
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-collector -o wide
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-collector -o jsonpath='{range .items[*]}{.spec.containers[*].image}{"\n"}{end}'
   cexec iac kubectl -n pilot-dev logs deploy/pilot-collector | grep -E 'served on port|A walk over|ended early|set aside' | tail -n 20
   ```

   Core: one pod, `2/2 Running`; `migrate` terminated `Completed`; `backend` and `ui` ready with no
   restarts, `pilot-core` and `pilot-core-ui` at the tag dev's values pin, each `imageID` the digest
   the loop above printed for it. The first line of `migrate`'s log names the database it migrated,
   which is Core's own, `pilot_dev_core_db`:

   ```bash
   cexec iac kubectl -n pilot-dev get pod $CORE -o wide
   cexec iac kubectl -n pilot-dev get pod $CORE -o jsonpath='{range .status.initContainerStatuses[*]}{.name} {.state.terminated.reason}{"\n"}{end}{range .status.containerStatuses[*]}{.name} {.ready} {.restartCount} {.image} {.imageID}{"\n"}{end}'
   cexec iac kubectl -n pilot-dev logs $CORE -c migrate
   ```

   The fleet's MCP server ([its page](../apps/mcp/docs/server.md)), once `images.tools` is pinned: one
   pod `1/1 Running`, on Core's node, its one container `tools` ready with no restarts and `pilot-tools`
   at the tag dev's values pin, its `imageID` the digest the loop printed. A roll starts the new pod
   before the old one goes, so for some 20 seconds there can be two. The pod waits for a Secret that isn't
   there, `CreateContainerConfigError`, and a setting that is no good ends the process, its log naming it:

   ```bash
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-tools -o wide
   cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-tools -o jsonpath='{range .items[*].status.containerStatuses[*]}{.name} {.ready} {.restartCount} {.image} {.imageID}{"\n"}{end}'
   cexec iac kubectl -n pilot-dev logs deploy/pilot-tools | grep -E 'Uvicorn running on|Traceback|ValidationError' | tail -n 5
   ```

3. **The backend's readiness, on the pod's IP, its controller and its fleet stream.** `200` with
   `"status": "ok"`: `checks.database` `ok` (connected, no migration pending) and
   `checks.controller` `ok` (the controller's `/readyz` answers, verified against the homelab root
   the chart mounts), `checks.core` `ok` (Core says what a sign-in is checked with), and
   `checks.collector` `ok`, its `detail` "the collector's latest walk ended at <UTC ISO time>"
   ([`collection.md`](../apps/projects/docs/collection.md#a-walks-end)). None of the last three is
   critical: a controller or a Core that does not answer, and a collector before its first walk or
   with no walk for two intervals, read `"status": "degraded"`, still `200`, and are a finding here.
   So is a `checks.core` that reads `disabled`: that backend's sign-in is off. A passing result is
   reused for 30 s, so the walk's time can be that much old. `checks.collector` reads `disabled`
   until `images.collector` is pinned. The controller is `kubecoder-dev`'s, never the operator's
   fleet:

   ```bash
   IP=$(cexec iac kubectl -n pilot-dev get pod $POD -o jsonpath='{.status.podIP}')
   curl -s -m 10 -w '\n%{http_code}\n' "http://$IP:3501/health/readyz"
   cexec iac kubectl -n pilot-dev get pod $POD \
     -o jsonpath='{.spec.containers[?(@.name=="backend")].env[?(@.name=="CONTROLLER_URL")].value}{"\n"}'   # https://kubecoder-dev.home
   ```

   **The answer has no `problems`.** It has them only while a part of the app reports one, and is
   `degraded` then, still `200`. Each of these is a finding here, but the first two for as long as
   Core itself has no ready pod and half a minute more:

   - `core_connection`: the stream of Core's events isn't open. Today's app goes on with the Users
     it has;
   - `core_channels`: the web socket isn't open on which today's app sends Core its events for the
     pages. Those that come meanwhile are dropped;
   - `core_event`: it can't take an event of Core's, or the whole of Core's Users, and nothing
     behind it either. The words name whom it is about, and [the move's
     page](data-moves.md#where-cores-database-was-lost-or-set-back) has what to do;
   - `agents_connection` and `agents_event`: the same two about [Agents' side of today's
     app](../apps/projects/docs/agents.md#its-events), whose events its copies of the environments follow. Both
     ends are in the one backend, so neither is ever Core's doing or the network's.

   Never through `https://pilot-dev.home/health/readyz`: `/health/` is registered at the app root,
   outside `/api/`, and Core's page server answers every such path with the shell and `200`, ready backend or not.
   This pod reaches pod IPs directly.

   The controller's `/readyz` asks for no token. What shows the token works is the fleet
   consumer's connect line in the backend's log, `Fleet stream connected; <n> environments listed`,
   `<n>` `kubecoder-dev`'s environments: its list of them is authenticated. A `Loop fleet raised;
   restarting in <n> s` after it is the stream dropping and the supervisor reopening it; one that
   keeps coming is a finding:

   ```bash
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E 'Fleet stream connected|Loop fleet'
   ```

   Core's backend answers on its own pod's IP, at port 3521: `200` with `"status": "ok"`,
   `checks.database` `ok`, which says that no migration is pending on its database, and
   `checks.keycloak` `ok`, which says that Keycloak answers it. The second is not critical: while
   Keycloak is away it reads `error`, the status `degraded`, still `200`, and is a finding here. No
   address of Pilot's leads to this health check, or to the backend's metrics and its drain:

   ```bash
   CORE_IP=$(cexec iac kubectl -n pilot-dev get pod $CORE -o jsonpath='{.status.podIP}')
   curl -s -m 10 -w '\n%{http_code}\n' "http://$CORE_IP:3521/health/readyz"
   ```

   **Today's app follows Core, and tells it how it is.** Core has the Users, and today's app has a
   copy of them that it keeps by Core's events. It calls Core as itself, by the client
   `pilot-app-dev-projects`:

   ```bash
   curl -s -m 10 "http://$IP:3501/metrics" | grep '^pilot_stuck_event_seconds'          # {follows="core"} 0.0, {follows="agents"} 0.0
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E "Took Core's|Following core from event" | tail -n 3
   cexec iac kubectl -n pilot-dev logs $CORE -c backend | grep -E 'app=pilot-app-dev-projects |PUT /api/core/apps/projects' | tail -n 4
   ```

   - **Both figures are `0.0`:** the app isn't stuck on an event, of Core's or of Agents'. Prometheus
     reads them at this port, 3501.
   - **The app's log says `Following core from event <n> on`,** the last of its lines on Core.
   - **`Took Core's <number> Users, current up to event <n>`** is there where the app began with all
     of them, as it does the first time it starts behind a move of the Users. It takes them only
     where each User of its own is among them by their id, so the line shows that everybody is at
     Core. A pod that goes on from the event before has no such line.
   - **Core's log has a pair of lines once a minute:** the caller `app=pilot-app-dev-projects` with
     `roles=['editor']`, and `PUT /api/core/apps/projects` with `204`. The first comes a minute
     after the app started. While the app has any trouble it tells nothing, a collector or a
     controller that is away among it, so without the pair look at its readiness first. A `403`
     there says that Core has another client for Projects than the one that calls.

   **Today's app keeps its copies of the environments, and sends Agents its leases**
   ([`leases.md`](../apps/projects/docs/leases.md#the-list)). Both are in the one backend, so its own log has
   both:

   ```bash
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E 'Took the whole of agents|Following agents from event' | tail -n 2
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E 'Loop (agents|leases) raised|Timer leases raised|is left out: Agents has no environment' | tail -n 5
   ```

   - **The first ends with `Following agents from event <n> on`.** `Took the whole of agents, up to
     event <n>` is there where the app began with everything, as it does once on a database.
   - **The second prints nothing.** A list that raised goes again at the next try, and one that keeps raising is
     a finding, since what needs a lease waits for it. A lease that is left out is on an environment that Agents
     has none of: what it is for says whether that is a finding.

   **Today's app holds a web socket to Core**, on which its events go to Core's channels, and sends
   Core its badge and its conditions as whole lists:

   ```bash
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep 'web socket to Core' | tail -n 3
   cexec iac kubectl -n pilot-dev logs $CORE -c backend | grep -E 'projects has a web socket open|A web socket of projects has ended' | tail -n 3
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep -E 'Core dropped an event|Dropped an event on|[Tt]he list of projects/' | tail -n 5
   ```

   - **The last line of the first is `The web socket to Core is open`,** and that of the second
     `projects has a web socket open, and <n> streams of pages end for it`. Lines before them that say
     that it is lost, can't be opened or has ended are those of a roll, of today's app or of Core.
   - **The third prints nothing of an event.** One that Core dropped is a finding, and the line names
     its channel. `Dropped an event on` a session's channel is none: such a record is larger than Core
     takes, and the pages are told its number in its place.
   - **A list that Core didn't take is in the third too,** as `The list of projects/chats isn't sent`,
     or `projects/holding`. It is a finding where no `… is sent again` stands behind it. `Core refuses
     the list of` one is a finding always, with Core's reason in it.

4. **The secrets.** Ten ExternalSecrets, each `SecretSynced` and ready: `pilot-kubecoder`,
   `pilot-sync` and `pilot-vapid` (from `openbao-prd`, `eso/prd/pilot/dev/kubecoder`,
   `eso/prd/pilot/dev/sync` and `eso/prd/pilot/dev/vapid`), `pilot-projects-token` (the shared
   `eso/prd/pilot/projects-token`), and the generated `pilot-secret-key`, `pilot-drain-auth`,
   `pilot-collector-token` and `pilot-extensions-key`, and Core's, `pilot-core-secret-key` and
   `pilot-core-drain-auth`. The three Keycloak clients' ids and secrets are no ExternalSecret: the
   stage's Terraform writes each client's to a Secret of its own (PilotDeploy
   `terraform/keycloak.tf`), and each database's credentials to `pilot-db` and `pilot-core-db`
   (`terraform/main.tf`):

   - `keycloak-client`, the sign-in client's, which Core's backend signs people in with;
   - `keycloak-client-service`, that of the service user of both MCP servers, the `mcp` container and the
     fleet's;
   - `keycloak-client-projects`, that of today's app as it calls Core. Today's backend signs in with
     it, and Core's backend has its id, by which it knows that app.

   ```bash
   cexec iac kubectl -n pilot-dev get externalsecrets
   cexec iac kubectl -n pilot-dev get externalsecrets -o jsonpath='{range .items[*]}{.metadata.name} {.spec.data[*].remoteRef.key}{"\n"}{end}'
   ```

   The Secrets themselves are unreadable here. What shows that each reached who reads it is what
   works: for the backend's, step 3's database connection and fleet stream, the store's sync calls
   answered with no `401`, and a public key from `GET /api/projects/ui/web-push`; for Core's own,
   its readiness (step 3); for the sign-in client's, step 6's sign-in; for the service user's and
   the shared `pilot-projects-token`, step 6's tool of each of the two MCP servers; and for
   today's app's own, that Core lets it tell how it is (step 3), which takes the secret at today's
   backend and the same client's id at Core's.

5. **The site and its certificate.** `200`, curl exit `0`, against the homelab root alone; the
   certificate the homelab CA's (issuer `homelab-ca Intermediate CA`), for `pilot-dev.home`. Pilot's
   address is on the Service `pilot-core`, Core's: it carries `nginx.webathome.org/server-name:
   pilot-dev.home`, `nginx.webathome.org/is-public: "false"` and `nginx.webathome.org/enable-ssl:
   "yes"`, from which the homelab DNS publishes the name and the front door serves it with that
   certificate. The Service `pilot`, Pilot's own pod's, carries none of `nginx.webathome.org/`, and
   has Prometheus's three, `prometheus.io/port: "3501"` among them:

   ```bash
   mkdir -p tmp/ca-none
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' https://pilot-dev.home/; echo "exit $?"
   echo | openssl s_client -connect pilot-dev.home:443 -servername pilot-dev.home 2>/dev/null | openssl x509 -noout -issuer -subject -ext subjectAltName -enddate
   cexec iac kubectl -n pilot-dev get service pilot-core pilot -o jsonpath='{range .items[*]}{.metadata.name} {.metadata.annotations}{"\n"}{end}'
   ```

   Not plain `curl`: the system bundle holds the public CAs beside the homelab root, and curl reads
   `/etc/ssl/certs` as its CA path even beside `--cacert`, hence the empty `--capath`. Exit `60` is
   a certificate the homelab root does not vouch for, or one for another name: the front door serves
   its default certificate for a host it has no certificate for. Exit `6` is a name that does not
   resolve yet, as for up to half a minute after [a push that moved it to another
   Service](slice-delivery.md#a-push-that-moves-a-sites-name). After the first sync the homelab DNS
   publishes the name, and the front door's manager (`nginx-prd`, Deployment `nginxmanager`)
   requests the site's first certificate from the homelab step-ca, so retry for ten minutes; past
   that it is a finding, with `cexec iac kubectl -n nginx-prd logs deploy/nginxmanager
   --all-containers` beside it. `pilot-dev.home` is internal: it resolves on the LAN alone, and
   there is no outside path to check.

   Pilot's MCP server's host the same way: `https://pilot-dev-mcp.home/health/readyz` answers `200`
   `{"status":"ok"}` against the homelab root alone, a `POST /mcp` with no bearer `401`, a
   `POST /mcp/projects` with no bearer `401` too, from the projects surface's door, where a `503` is
   an `mcp` container that started without the surface's settings
   ([`deployment.md`](deployment.md)), and the Service `pilot-mcp` carries
   `server-name: pilot-dev-mcp.home`, `is-public: "false"` and `enable-ssl: "yes"`. The site never
   reaches the worker's routes: Core's page server knows nothing of them and answers a `POST` to
   `https://pilot-dev.home/tools/pilot-work/documents` itself, `405` `text/html`, as one to any address that is the
   shell's ([`mcp.md`](../apps/projects/docs/mcp.md)). Everything under
   `/code/` is the editors' proxy's: with no sign-in it answers `401`, an empty body to curl, where
   the UI's nginx's own `502` page is a proxy that does not run
   ([`codeproxy.md`](../apps/projects/docs/codeproxy.md#when-an-editor-cannot-answer)):

   ```bash
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -w '\n%{http_code}\n' https://pilot-dev-mcp.home/health/readyz
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev-mcp.home/mcp
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev-mcp.home/mcp/projects
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code} %{content_type}\n' -X POST -H 'Content-Type: application/json' -d '{}' https://pilot-dev.home/tools/pilot-work/documents
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' https://pilot-dev.home/code/no-such-environment
   cexec iac kubectl -n pilot-dev get service pilot-mcp -o jsonpath='{.metadata.annotations}{"\n"}'
   ```

   The fleet's MCP server has a host of its own, the same way: `https://pilot-dev-tools.home/health/readyz`
   answers `200` `{"status":"ok"}` against the homelab root alone, a `POST /mcp` with no bearer `401`, and
   the Service `pilot-tools` carries `server-name: pilot-dev-tools.home`, `is-public: "false"` and
   `enable-ssl: "yes"`. The name and its certificate come with the first sync that renders the Service, as
   the site's do, so retry for ten minutes then:

   ```bash
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -w '\n%{http_code}\n' https://pilot-dev-tools.home/health/readyz
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev-tools.home/mcp
   cexec iac kubectl -n pilot-dev get service pilot-tools -o jsonpath='{.metadata.annotations}{"\n"}'
   ```

   **Core's page server answers every address with [the shell](../apps/core/docs/shell.md) but these:**

   - what is under `/ui/projects`, `/api/projects/` and `/code/`, the page, the API and the editors of today's app, which
     it passes on to Pilot's own pod;
   - what is under `/api/core/`, Core's API, which it passes on to Core's backend beside it;
   - `/health`, its own health check: `200` and `healthy`;
   - `/api/core` and `/api/projects` with nothing behind them, and whatever else is under `/api/`: a JSON `404` whose
     `error` is `No app has this address`;
   - whatever else is under `/ui/`: a plain `404`;
   - the files beside the shell's page, as `/sw.js`, `/manifest.json`, `/version.json` and the icons.

   An address under `/api/projects/` or `/api/core/` that no route has gets a JSON `404` too, that app's
   backend's, whose `error` is `Resource not found`. A `502` of Core's page server is what is behind the
   address not answering: Pilot's own pod, or, under `/api/core/`, Core's backend. **Of Core's backend its API is all
   that an address leads to**: `/metrics` and `/health/readyz` are the shell here, `200` `text/html`, as every address
   that is nobody's.

   The shell and today's page have the same title, so the script that a page names tells them apart: the shell's is in
   `/assets/`, and today's in `/ui/projects/_assets/`. The service worker names the addresses outside the shell, from the
   list that the image was built with:

   ```bash
   for path in /health /api/core /api/projects /api/tasks/1 /ui/no-such-app /api/core/no-such-address /api/core/metrics /api/projects/no-such-address; do
     echo "$path"
     curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -w '\n%{http_code} %{content_type}\n' "https://pilot-dev.home$path"
   done
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code} %{content_type}\n' https://pilot-dev.home/metrics   # 200 text/html
   for page in / /projects/no-such-project /ui/projects/; do     # twice the one of /assets/, and one of /ui/projects/_assets/
     echo "$page $(curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none "https://pilot-dev.home$page" | grep -oE 'src="[^"]*/index-[^"]*\.js"')"
   done
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none https://pilot-dev.home/sw.js | grep '^const OUTSIDE'   # const OUTSIDE = ["/code/"];
   ```

   **Core's API checks its caller at every route but a few.** What a sign-in is checked with, the
   two descriptions of the API and the ways to Keycloak, in and out, ask for none, and Keycloak's
   way back goes by what Keycloak hands it. All else answers `401` without a sign-in or a token, but
   the suites' own routes, which are refused with `400` whoever asks. The two testing routes that
   make somebody are none of these: on this stage they are for whoever is signed in as an editor
   (step 7):

   ```bash
   core() { printf '%s %s ' "$1" "$2"; curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code} %{content_type}\n' -X "$1" "https://pilot-dev.home$2"; }
   core GET /api/core/public/sign-in                      # 200, the certificates among it
   core GET /api/core/docs/openapi.json                   # 200
   core GET /api/core/ui/docs/openapi.json                # 200
   core GET '/api/core/ui/auth/login?redirect=/'          # 302
   core GET /api/core/public/auth/callback                # 400, with no code
   core GET /api/core/ui/auth/self                        # 401
   core POST /api/core/ui/auth/renew                      # 401
   core GET /api/core/ui/ui-setup                         # 401
   core GET /api/core/ui/people/self                      # 401
   core GET /api/core/ui/badges                           # 401
   core GET /api/core/ui/conditions                       # 401
   core POST /api/core/ui/sse/channels                    # 401
   core POST /api/core/token                              # 401
   core GET /api/core/people                              # 401
   core GET /api/core/events                              # 401
   core GET /api/core/apps                                # 401
   core PUT /api/core/apps/projects                       # 401
   core PUT /api/core/apps/projects/badges                # 401
   core PUT /api/core/apps/projects/conditions            # 401
   core POST /api/core/testing/people                     # 401
   core POST /api/core/testing/service-users              # 401
   core POST /api/core/testing/auth/session               # 400
   ```

   Two refusals look otherwise. [A page's stream](../apps/core/docs/channels.md#a-pages-stream) says its own
   in a `200`, and [the web socket of an app](../apps/core/docs/channels.md#what-an-app-sends) is refused by
   a plain `401` where the call asks for one, and by a `400` where it doesn't:

   ```bash
   anyone() { curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none "$@"; }
   anyone 'https://pilot-dev.home/api/core/ui/sse/stream?request_id=check'      # event: rejected, and data: {"status":401,"message":"UNAUTHORIZED"}
   anyone -o /dev/null -w '%{http_code} %{content_type}\n' --http1.1 -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
     https://pilot-dev.home/api/core/apps/projects/channels                     # 401 application/json
   ```

   **The external API of today's app opens to nobody without a token, and its description to anyone**
   ([`external-api.md`](../apps/projects/docs/external-api.md)). The stage answers the committed
   description, `as committed: True`, and every call that it has, with an id of nobody's where one takes an
   id, is a `401`:

   ```bash
   mkdir -p tmp/external-api
   anyone https://pilot-dev.home/api/projects/docs/external/openapi.json > tmp/external-api/answered.json
   python3 - <<'EOF'
   import json, re
   described = json.load(open('tmp/external-api/answered.json'))
   print('as committed:', described == json.load(open('apps/projects/backend/openapi-cache/external.json')))
   nobody = '00000000-0000-4000-8000-000000000000'
   with open('tmp/external-api/calls', 'w') as calls:
       for path, methods in described['paths'].items():
           for method in methods:
               print(method.upper(), re.sub('{.*?}', nobody, path), file=calls)
   EOF
   while read -r method path; do core "$method" "$path"; done < tmp/external-api/calls     # each 401
   ```

6. **Sign-in, as the test account.** `scripts/dev-sign-in.py` walks Core's sign-in as a browser
   does, through Keycloak's real login page, with the test account's username and password from
   `PILOT_DEV_TEST_USERNAME` and `PILOT_DEV_TEST_PASSWORD`, which this environment projects from its
   secret catalog (`.kubecoder/config.yaml`):

   ```bash
   scripts/dev-sign-in.py          # https://pilot-dev.home; exit 0 signed in as an editor
   ```

   It prints a line a step: an anonymous `/api/core/ui/auth/self` answers `401`; the login route,
   `/api/core/ui/auth/login`, answers `302` to `auth.ginbov.nl`'s authorization endpoint in realm
   `homelab`, with `redirect_uri` `https://pilot-dev.home/api/core/public/auth/callback`; Keycloak
   answers `200` with its login form; the form's post answers `302` to Core's callback with a code;
   the callback answers `302` to `/` and sets `access_token`, `refresh_token` and `id_token`; the
   signed-in `/api/core/ui/auth/self` answers `200` with `editor` among its roles. The test
   account holds the dev client's `editor` role alone, so that role shows that Core signs in on
   dev's own client (`pilot-app-dev`). A step that answers otherwise ends the script with exit `1`
   and a `FAIL:` line naming it, a Keycloak page by what it asks (refused credentials, a required
   action). Exit `2` is the two variables unset, which leaves every signed-in check *not verified*,
   never passed.

   Neither credential is printed, nor anything that carries one: the script never prints Keycloak's
   pages, which echo the username back, nor `/api/core/ui/auth/self`'s `email` and `name`, the
   email being the username; a check that reads that address itself prints `roles` alone. Neither
   credential goes into a file, a commit or the close-out. The session is Pilot's three cookies,
   which the script writes to `tmp/dev-session/`, readable by this user alone: `cookies.txt` for curl
   and `state.json` for Playwright (step 7).

   **In a browser, the shell signs in, out and in again, and stays signed in, with today's app in its frame.** It takes
   whoever has no session to Keycloak's form, and there the script fills in the test account's
   credentials, which the `modern-app` container has in its environment too. It prints the cookies as
   the browser has them, without their values. Then it keeps the page open for six minutes, past the five that an access
   token lives. It takes seven minutes in all:

   ```bash
   mkdir -p tmp/dev-ui && cat > tmp/dev-ui/sign-in.cjs <<'EOF'
   const { chromium } = require('@playwright/test');
   const SITE = 'https://pilot-dev.home', AUTH = `${SITE}/api/core/ui/auth`, KEYCLOAK = 'https://auth.ginbov.nl/**';
   (async () => {
     const browser = await chromium.launch();
     const context = await browser.newContext({ ignoreHTTPSErrors: true });
     const page = await context.newPage();
     let renewals = [], loads = 0;
     page.on('response', (answer) => { if (answer.url() === `${AUTH}/renew`) renewals.push(answer.status()); });
     page.on('request', (request) => { if (request.isNavigationRequest() && request.frame() === page.mainFrame()) loads += 1; });
     const self = async () => (await page.request.get(`${AUTH}/self`)).status();
     const accessToken = async () => (await context.cookies(SITE)).find(({ name }) => name === 'access_token')?.value;
     const avatar = page.getByTestId('app-shell.topbar.user');
     const signIn = async () => {
       await page.waitForURL(KEYCLOAK);
       await page.locator('#username').fill(process.env.PILOT_DEV_TEST_USERNAME);
       await page.locator('#password').fill(process.env.PILOT_DEV_TEST_PASSWORD);
       await page.locator('#kc-login').click();
       await avatar.waitFor();
     };

     await page.goto(`${SITE}/`);
     await signIn();
     console.log('signed in:', await self());
     await page.getByTestId('shell.frame.projects').contentFrame().getByTestId('shell.app').waitFor();
     console.log('the app in its frame, at:', new URL(page.url()).pathname);
     for (const { name, domain, path, secure, httpOnly, sameSite, expires } of await context.cookies(SITE))
       console.log(' ', name, domain, path, { secure, httpOnly, sameSite }, Math.round((expires - Date.now() / 1000) / 60), 'minutes');

     await avatar.click();
     await page.getByTestId('app-shell.topbar.user.logout').click();
     await page.waitForURL(KEYCLOAK);
     await page.locator('#username').waitFor();
     console.log('signed out, at Keycloak\'s form:', await self());
     await signIn();
     console.log('signed in again:', await self());

     const first = await accessToken();
     [renewals, loads] = [[], 0];
     await page.waitForTimeout(360_000);
     console.log('six minutes later:', await self(), '| renewals', renewals, '| page loads', loads, '| a new access token', (await accessToken()) !== first);
     await browser.close();
   })().catch((error) => { console.log('FAIL:', error.message.split('\n')[0]); process.exit(1); });
   EOF
   cexec modern-app env NODE_PATH=apps/projects/frontend/node_modules timeout 600 node tmp/dev-ui/sign-in.cjs
   ```

   - `signed in: 200`, and the three cookies: each on `pilot-dev.home`, with no dot before it, which
     would be a cookie for more hosts than this one; the path `/`; `secure` and `httpOnly` `true` and
     `sameSite` `Lax`; and 30 minutes to live for `refresh_token`, five for `access_token` and
     `id_token`.
   - `the app in its frame, at: /projects`, or that with a project's address behind it, which the app goes on to by
     itself.
   - `signed out, at Keycloak's form: 401`, the form asking for the credentials again, so that
     Keycloak's own session is over too. A sign-out more than five minutes after the sign-in, when
     `id_token` is gone, first shows Keycloak's page "Logging out" with its button `Logout`.
   - `signed in again: 200`, and `six minutes later: 200`, with one renewal, `[ 200 ]`, no page load
     and a new access token.

   **Each MCP server signs in as itself.** The `mcp` container and the fleet's MCP server each get a
   token from Core, for the one service user of both, and today's backend checks that token as it does a
   person's, so a tool that answers from the record shows the whole of it. The answer of either is dev's
   list of projects, the same one, and Core's log names the client that it gave the token to. Today's
   backend gets its own there too, so the line is read by the client. A server keeps a token until shortly
   before its end, so that line may be some minutes old, and it doesn't say which of the two asked:

   ```bash
   for url in https://pilot-dev-mcp.home/mcp/projects https://pilot-dev-tools.home/mcp; do
     curl -s -m 30 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -X POST $url \
       -H "Authorization: Bearer $PILOT_PROJECTS_TOKEN" -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
       -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}}' |
       sed -n 's/^data: //p' | python3 -c 'import json, sys; r = json.load(sys.stdin)["result"]; print("error:", r["isError"], "|", len(r["structuredContent"]["projects"]) if not r["isError"] else r["content"][0]["text"])'   # error: False | <n>
   done
   cexec iac kubectl -n pilot-dev logs $CORE -c backend | grep 'Token given: app=pilot-app-dev-service' | tail -n 1
   ```

7. **The slice's own checks on dev**: every acceptance criterion in `verification.json` that neither
   the suites nor the dev stack settled, exercised against `https://pilot-dev.home` as the test
   account, through the API or the UI. A check may write; what it writes is invented, as on the dev
   stack. A check makes its record through the record's testing endpoints, which answer on dev to
   the signed-in test account ([`projects.md`](../apps/projects/docs/projects.md)): a project with its opening, its items
   of each kind, an agent's save of one. A check of the dashboard on known figures loads the tally
   ([`collection.md`](../apps/projects/docs/collection.md#testing-it)) on two testing projects of
   its own, the people its Turns are by, `ada` and `ben`, made at Core and waited for
   first, as below, and reads one view through `GET
   /api/projects/ui/dashboard/rows` and on the page opened after the load at `/projects/dashboard#<tab>/<state>`,
   the engine reading the record at the query; the tally's figures are known on its own projects
   alone. A data tool's answer on them is read through dev's projects surface, one JSON-RPC
   `tools/call` POSTed to `https://pilot-dev-mcp.home/mcp/projects` under `Authorization: Bearer
   $PILOT_PROJECTS_TOKEN`, with no `initialize` before it, as step 6 calls one
   ([`mcp.md`](../apps/projects/docs/mcp.md#handed-to-every-session)), its thing's token from
   `find_work` or a row of `read_view` ([`data-tools.md`](../apps/projects/docs/data-tools.md)), or
   through the fleet's MCP server, as below, under its own names. One
   that needs a project as a person makes it starts a draft from the plus with its first message,
   `POST /api/projects/ui/projects` `{words}`, and drives it to Create project through the
   definition chat on the real brain. Through the API, curl sends the session:

   ```bash
   S=tmp/dev-session/cookies.txt
   curl -s -m 10 -b $S https://pilot-dev.home/api/core/ui/auth/self | python3 -c 'import json, sys; print(json.load(sys.stdin)["roles"])'
   ```

   **Only Core's call renews that session.** The access token lives five minutes, and then every call
   answers `401`, `auth/self` too, until the session is renewed. `-c` keeps the new pair:

   ```bash
   curl -s -m 20 -b $S -c $S -o /dev/null -w '%{http_code}\n' -X POST https://pilot-dev.home/api/core/ui/auth/renew
   ```

   - `200`: renewed, for five minutes more.
   - `401`: the session is over, as one is that nobody renewed for 30 minutes. Run
     `scripts/dev-sign-in.py` again.
   - `503`: Keycloak doesn't answer at this moment, and the jar is as it was. Ask again.

   So the renewal comes before each check, and inside a loop that waits, as in those below: such a
   loop may take a `401` for the answer that it waits for.

   **The external API of today's app refuses a person**, by their sign-in in the cookies with a `401`, since
   it reads none, and by their token in the header with a `403`. The calls are step 5's list, and none of
   them makes anything, since the gate comes first:

   ```bash
   curl -s -m 20 -b $S -c $S -o /dev/null -X POST https://pilot-dev.home/api/core/ui/auth/renew
   T=$(awk '$6 == "access_token" {print $7}' $S)
   while read -r method path; do
     printf '%s %s cookie ' "$method" "$path"
     curl -s -m 10 -b $S -o /dev/null -w '%{http_code}' -X "$method" "https://pilot-dev.home$path"        # 401
     curl -s -m 10 -o /dev/null -w ' token %{http_code}\n' -X "$method" -H "Authorization: Bearer $T" "https://pilot-dev.home$path"     # 403
   done < tmp/external-api/calls
   ```

   What they answer a service is seen through the fleet's MCP server, whose tools call them as one, since a
   service's secret can't be read from here.

   **The tools of the fleet's MCP server** are called with one JSON-RPC message each, with no
   `initialize` before it ([its page](../apps/mcp/docs/server.md#the-tools)). They read every project of
   dev's. A start and a conversation write, and Pilot answers them in dev's store, so their words are
   invented. A conversation is about a project that is no draft, and belongs to the environment that the
   header names, which the projects surface of the `mcp` container goes by too, `TOOLS` below:

   ```bash
   mcp() {   # <method> <its parameters, as JSON>
     curl -s -m 330 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -X POST "${TOOLS:-https://pilot-dev-tools.home/mcp}" \
       -H "Authorization: Bearer $PILOT_PROJECTS_TOKEN" -H "X-Pilot-Environment: $KUBECODER_ENVIRONMENT_ID" -H 'X-Pilot-Session: check' \
       -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
       -d "{\"jsonrpc\": \"2.0\", \"id\": 1, \"method\": \"$1\", \"params\": $2}" | sed -n 's/^data: //p' | tail -n 1
   }
   tool() {  # <name> <its arguments, as JSON>
     mcp tools/call "{\"name\": \"$1\", \"arguments\": $2}" |
       python3 -c 'import json, sys; r = json.load(sys.stdin)["result"]; print("error:", r["isError"]); print(json.dumps(r["structuredContent"]) if not r["isError"] else r["content"][0]["text"])'
   }
   mcp tools/list '{}' | python3 -c 'import json, sys; t = [t["name"] for t in json.load(sys.stdin)["result"]["tools"]]; print(len(t), *sorted(t))'   # 21, get_work_item and analyze_work among them
   tool list_projects '{}' | cut -c1-300
   tool get_project '{"project": "<id>"}'                          # its work with the number that get_work_item takes
   tool get_work_item '{"project": "<id>", "number": <seq>}'
   tool start_conversation '{"project": "<id>", "text": "Which steps are left?"}'      # its id
   tool get_response '{"conversation": "<id>", "wait_ms": 240000}'   # running where the wait was over first: call it again
   TOOLS=https://pilot-dev-mcp.home/mcp/projects tool get_conversation '{"conversation": "<id>"}'   # the same conversation, from the other server
   tool end_conversation '{"conversation": "<id>"}'
   ```

   **Core gives the signed-in page its stream and what stands now**
   ([`channels.md`](../apps/core/docs/channels.md), [`what-stands.md`](../apps/core/docs/what-stands.md)).
   The stream is held for a minute and a half, past the minute after which the page server cuts a
   connection on which nothing is said. A channel is added to it and taken away meanwhile:

   ```bash
   U=https://pilot-dev.home/api/core/ui
   curl -s -m 20 -b $S -c $S -o /dev/null -X POST $U/auth/renew
   curl -s -m 10 -b $S $U/badges; echo           # {"entries":[…]}
   curl -s -m 10 -b $S $U/conditions; echo       # {"conditions":[…]}
   (curl -sN -m 90 -b $S "$U/sse/stream?request_id=check&channel=core/conditions" > tmp/dev-session/stream; echo "exit $?" >> tmp/dev-session/stream) &
   sleep 3
   channels() { curl -s -m 10 -b $S -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d "$1" $U/sse/channels; }
   channels '{"request_id": "check", "add": ["example/thing"], "drop": ["core/conditions"]}'     # 204
   channels '{"request_id": "none", "add": ["example/thing"]}'                                   # 409: no such stream
   wait; head -n 2 tmp/dev-session/stream; grep -c '^event: heartbeat' tmp/dev-session/stream; tail -n 1 tmp/dev-session/stream
   ```

   It says `event: ready` with `data: {"heartbeat":5}` first, then some 17 heartbeats, and `exit 28` last,
   curl's own end after its 90 seconds. Any other exit is a stream that ended before. An opening of an app's
   web socket and a roll of Core end each stream, so one that ended is asked for again before it is a
   finding. The two lists have what stands now, which can be nothing. That an event, a badge and a condition
   of today's app come out there is looked at with the store's update and behind it, below.

   **Somebody whom a check names on the record is made at Core, and waited for.** Core's testing
   route makes the person and answers `201`, or `409` where somebody has the handle already. They
   never sign in, so today's app hears of them by Core's event alone, mostly within a second, and
   until then its record knows nobody of that name. Its own testing read says whom it has:

   ```bash
   for who in ada ben; do
     curl -s -m 10 -b $S -o /dev/null -w "$who %{http_code}\n" -X POST -H 'Content-Type: application/json' \
       -d "{\"handle\": \"$who\"}" https://pilot-dev.home/api/core/testing/people      # 201, or 409: there already
   done
   SECONDS=0
   until curl -s -m 10 -b $S https://pilot-dev.home/api/projects/testing/people |
       python3 -c 'import json, sys; sys.exit(not {"ada", "ben"} <= set(json.load(sys.stdin)["handles"]))' ||
     [ $SECONDS -ge 60 ]; do sleep 1; done; echo "there after $SECONDS s"
   ```

   Sixty seconds without them is a finding: today's app doesn't follow Core (step 3). A service user
   is made in the same way, by `POST /api/core/testing/service-users` with its `handle`, its `name`
   and its `subject`. Without a sign-in both routes answer `401`, and production refuses them
   whoever asks.

   Through the UI, a Playwright script loads the session as its context's `storageState`. It runs in
   the `modern-app` container, whose Chromium does not trust the homelab root that curl does, so
   `ignoreHTTPSErrors` stands in for it, step 5 having checked the certificate; `NODE_PATH` lets a
   script under `tmp/` resolve `@playwright/test`. The page is the shell's, and **what today's app draws is in its
   frame**, `app` below, while the address, the history, the bar with the navigation and the toasts are the shell's, on
   `page`. The shell renews the session by itself for as long as the page is open. What the script asks on its own, by
   `page.request`, renews nothing, and a `401` there asks for
   `page.request.post('https://pilot-dev.home/api/core/ui/auth/renew')`, whose cookies the page gets
   too:

   ```bash
   mkdir -p tmp/dev-ui && cat > tmp/dev-ui/check.cjs <<'EOF'
   const { chromium } = require('@playwright/test');
   (async () => {
     const browser = await chromium.launch();
     const context = await browser.newContext({ storageState: 'tmp/dev-session/state.json', ignoreHTTPSErrors: true });
     const page = await context.newPage();
     await page.goto('https://pilot-dev.home/');
     const app = page.getByTestId('shell.frame.projects').contentFrame();
     await app.getByTestId('shell.app').waitFor();
     // The check's own steps; its screenshots go into tmp/dev-ui/.
     await browser.close();
   })();
   EOF
   cexec modern-app env NODE_PATH=apps/projects/frontend/node_modules timeout 300 node tmp/dev-ui/check.cjs
   ```

   The UI shows the signed-in person, so a check reads what it checks, never a page's text whole.
   A failed call's error carries Playwright's call log, the request's `cookie` header in it, so a
   script prints the first line of an error's message alone, never the error whole.

   An environment's editor opens at `https://pilot-dev.home/code/<env id>`, for a running
   environment of `kubecoder-dev` whose `editor.state` reads `running` in `GET
   /api/projects/ui/environments` ([`codeproxy.md`](../apps/projects/docs/codeproxy.md)). Nothing
   renews the sign-in while a script works in an editor alone, so a check that takes minutes asks for
   the renewal itself, by the same `page.request.post`, once a minute. An edit is on the
   environment's disk about a second after it is typed, VS Code saving by itself, so a check of
   unsaved work across a roll turns that off first.

   **A real session in the dashboard and its reader.** A work item is placed on a testing project
   with `POST /api/projects/testing/projects/<id>/work`
   ([`projects.md`](../apps/projects/docs/projects.md#testing-it)), by the repository
   `pvginkel/KubeCoderTestRepo`, whose session runs on `kubecoder-dev`; it is *not verified* while
   that is down. The item's id, which the route answers, is its Session's. Once its turn has ended,
   its line at rest on the project's timeline, the next walk that begins, one every 30 s or so,
   publishes its transcript. Its Pilot session is then a row that holds Calls of its own, the
   stand-ins left out by `c=estimate:0`, its conversation an item, and the conversation's reading
   `served`:

   ```bash
   D=https://pilot-dev.home/api/projects/ui/dashboard; SID=<the work item's id>; SECONDS=0
   renew() { curl -s -m 20 -b $S -c $S -o /dev/null -X POST https://pilot-dev.home/api/core/ui/auth/renew; }
   until renew; curl -s -m 60 -G -b $S $D/rows --data-urlencode "state=t=all&by=psession&c=psession:$SID&c=estimate:0&m=calls.count" |
     python3 -c 'import json, sys; sys.exit(json.load(sys.stdin)["total_rows"] == 0)' || [ $SECONDS -ge 300 ]; do sleep 10; done
   curl -s -m 60 -G -b $S $D/items --data-urlencode "state=t=all&by=psession&c=psession:$SID&c=estimate:0&m=calls.count&d=items&ig=conversation" |
     python3 -c 'import json, sys; print(*(item["key"] for item in json.load(sys.stdin)["items"]))' | tee tmp/dev-session/conversations
   C=$(cut -d' ' -f1 tmp/dev-session/conversations)
   curl -s -m 60 -G -b $S "$D/conversations/$C/reading" --data-urlencode "state=t=all&by=conversation&m=cost.sum&col=none&d=items&it=conversation,$C" |
     python3 -c 'import json, sys; a = json.load(sys.stdin); print(a["status"], a["held"], a["total"])'   # served <n> <n>
   ```

   On the page the reader opens at
   `/projects/dashboard#t=all&by=psession&c=psession:<id>&m=cost.sum&col=none&d=items&it=conversation,<C>`: its
   title names the work item, its rail has a line a call (`dashboard.reader.rail.call`), and its
   texts stand under each call's bar (`dashboard.reader.call.texts`). A real chat is read the same
   way, its Session the `chat` that a message to it answers: each message a person sent stands in
   the reading as a block of `kind` `user` with their handle as `person` and `text` the words sent
   alone, and in the reader with nothing over it. The check rests on no label of the workflow's, and
   prints ids, counts and statuses, never a text of the conversation's but the words the check sent.

   When the checks are over, `rm -rf tmp/dev-session tmp/dev-ui`: the cookies are a live session.

   **The dev stage's store**, `pilot-store`, `pvginkel-pilotprojects-160b95` on `kubecoder-dev`
   ([`deployment.md`](deployment.md#the-store-environments)), is the slices' own, as `pilot-dev` is.
   A check that needs it reads its sidecar's log.

   **The store gets the slice's sidecar before any check that needs the store.** A store takes
   `pilot-sync` at its start alone, so after a push whose sidecar is another it goes on with the one
   from before, which may call what the server no longer has: a save is then answered `404` and
   reaches no record. The store's update, below, brings the new one. The store has it where the two
   digests are the same, and its log then says `reconciled`:

   ```bash
   STORE=pvginkel-pilotprojects-160b95
   cexec iac kubectl -n kubecoder-dev get pod $STORE -o jsonpath='{.spec.initContainers[?(@.name=="pilot-sync")].image}{"\n"}'
   curl -sI -H 'Accept: application/vnd.oci.image.manifest.v1+json' http://registry:5000/v2/pilot-sync/manifests/dev-latest | grep -i docker-content-digest
   cexec iac kubectl -n kubecoder-dev logs $STORE -c pilot-sync --tail=300 | grep -E 'reconciled|dropped' | tail -n 3
   ```

   A session there whose working directory is `/work/PilotProjects` gets the store's hooks
   ([`sync.md`](../apps/projects/docs/sync.md)). The dev stage's chats run there: a message to a
   project's chat on `pilot-dev`, `POST /api/projects/ui/projects/<id>/chat/messages` as the
   signed-in person, starts the store where it is stopped and the chat's session in it, boxed and
   briefed, its records read as any session's ([`chats.md`](../apps/projects/docs/chats.md)). So
   does a chat with Pilot, `POST /api/projects/ui/chat` `{"kind": "pilot", "words": …}`, which reads
   only; a chat in an environment, `{"kind": "environment", "environment_id": …, "cwd": …, "words":
   …}`, runs in the environment it names, on `kubecoder-dev`, its records read across its runs by
   `GET /api/projects/ui/chat/<id>/records`. A check of a chat's close and resume closes its open
   run with `POST /api/projects/testing/standalone-chats/<id>/close` rather than waiting out
   `CHAT_CLOSE_TIMEOUT` ([`standalone-chats.md`](../apps/projects/docs/standalone-chats.md)).

   A PilotProjects change reaches the store through the store's update
   ([`store-update.md`](../apps/projects/docs/store-update.md)), `POST
   /api/projects/testing/store-update` on `pilot-dev` as the signed-in person, and never through a
   stop or a reset on `kubecoder-dev`'s API, which takes the store from under `pilot-dev`'s running
   sessions. The route makes the update, `201`, a `reset` since the dev stage's record names its
   store, or answers `409` while one is under way. Its hold on the store's work stands from the
   request's commit, a chat's message refused and a job's start held from then. At its timer's next
   tick the server stops the store's running jobs, chats and conversations, stops, resets and starts
   the store, which clones PilotProjects' `main` again and empties the sidecar's data, waits for the
   sidecar's first manifest, retries the jobs it stopped and lifts the hold. The update stands while
   `GET /api/projects/ui/conditions` holds `store_update`, and the backend's log has a line a phase.
   The server makes an update of its own, a `restart`, when the store's images drift and its work is
   at rest ([`store-update.md`](../apps/projects/docs/store-update.md#the-stores-refresh)); a make
   the route asks while it stands answers `409`. `{"lift": true}` asks the lift of one that stands,
   skipping the phases it has not reached, and answers its row, its `error` in it. A check of the
   chat after a PilotProjects change runs the update first, so the chat runs the skill as pushed.
   Production's store is never touched:

   ```bash
   renew() { curl -s -m 20 -b $S -c $S -o /dev/null -X POST https://pilot-dev.home/api/core/ui/auth/renew; }
   renew; curl -s -m 15 -b $S -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' \
     -d '{}' https://pilot-dev.home/api/projects/testing/store-update   # 201; with '{"lift": true}', 200
   SECONDS=0
   at_core() { curl -s -m 10 -b $S https://pilot-dev.home/api/core/ui/conditions | python3 -c 'import json, sys; print([one["key"] for one in json.load(sys.stdin)["conditions"]])'; }
   sleep 15; at_core                                                  # store_update among them
   until renew; curl -s -m 10 -b $S https://pilot-dev.home/api/projects/ui/conditions |
       python3 -c 'import json, sys; sys.exit("store_update" in [one["code"] for one in json.load(sys.stdin)["conditions"]])' ||
     [ $SECONDS -ge 900 ]; do sleep 5; done
   sleep 1; at_core                                                   # and no more
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep "The store's update"   # stopped, reset, reconciled, retried, lifted
   ```

   **Core has the conditions of today's app** ([`what-stands.md`](../apps/core/docs/what-stands.md)), so
   `at_core` lists `store_update` for as long as the update stands. Today's app tells of it at its timer's
   next tick, which comes within ten seconds. Another key there is another condition that holds, as
   `outage`, `week_halt` or `five_hour_halt`. None of these can be brought about from here.

   **An event of today's app and its badge come out of Core's side.** A message in a chat with Pilot gives
   both: `standalone_chat_changed` on the channel `projects/chats` for each move of the chat, and the entry
   `chat` in the badges two seconds after the reply ended, for as long as the account hasn't read it. The
   store's session answers it, so it goes behind the store's update where there is one. Whatever the account
   has unread from an earlier check is read first:

   ```bash
   P=https://pilot-dev.home/api/projects/ui; U=https://pilot-dev.home/api/core/ui
   renew() { curl -s -m 20 -b $S -c $S -o /dev/null -X POST $U/auth/renew; }
   dots() { printf '%s ' "$(date +%T.%1N)"; curl -s -m 10 -b $S $U/badges; echo; }
   unread() { curl -s -m 20 -b $S "$P/chat?limit=200" | python3 -c 'import json, sys; print(*(chat["id"] for chat in json.load(sys.stdin)["chats"] if chat["unread"]))'; }
   mark_read() { curl -s -m 10 -b $S -o /dev/null -w 'read %{http_code}\n' -X PUT "$P/chat/$1/read"; }
   renew; for id in $(unread); do mark_read "$id"; done; sleep 1; dots          # {"entries":[]}
   curl -sN -m 900 -b $S "$U/sse/stream?request_id=chats&channel=projects/chats" > tmp/dev-session/chats & STREAM=$!
   sleep 3
   CHAT=$(curl -s -m 30 -b $S -H 'Content-Type: application/json' -d '{"kind": "pilot", "words": "Say hello in one word."}' $P/chat |
     python3 -c 'import json, sys; print(json.load(sys.stdin)["id"])')
   SECONDS=0; until grep -q '"turn_ended"' tmp/dev-session/chats || [ $SECONDS -ge 600 ]; do sleep 0.1; done; renew
   for look in 1 2 3 4 5 6 7 8; do dots; sleep 0.5; done                        # [] at first, then ["chat"]
   renew; mark_read "$CHAT"; sleep 1; dots                                      # read 200, {"entries":[]}
   kill $STREAM; grep "$CHAT" tmp/dev-session/chats
   ```

   - **The last line prints the chat's events,** each with `"type":"standalone_chat_changed"` and
     `"channel":"projects/chats"`: a `change` of `made` first, then `turn_ended`, and `titled` where the
     chat got another title. The read mark's isn't among them, since it goes on a channel of its person's.
   - **The dot comes some two seconds behind `turn_ended`** and is gone a second after the read mark.
   - **No `turn_ended` in ten minutes** is a stream that ended or a chat that got no reply: a roll ends the
     stream, and `GET $P/chat/$CHAT` says whether the chat is still `answering`. Both are looked at before
     it is a finding of the events.

8. **The builds.** Each of `PilotApp/Build-Main` and `AaC/PilotApp` has a green latest build, and
   `AaC/PilotDeploy` too where a first deploy pushed `prd` (its step 2). `PilotApp/Promote-PRD` has
   no build that this run started. One newer than the push is the operator's and no finding, and
   step 1's comparison says whether production runs what it pinned:

   ```bash
   for j in job/PilotApp/job/Build-Main job/AaC/job/PilotApp job/AaC/job/PilotDeploy; do
     curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/$j/lastBuild/api/json?tree=fullDisplayName,result"; echo
   done
   curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Promote-PRD/api/json?tree=lastBuild%5Bnumber,timestamp%5D"; echo
   ```
