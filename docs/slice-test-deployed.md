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

Two pods serve the site: Core's, whose page server is what `https://pilot-dev.home` leads to and
whose backend signs people in, and Pilot's own, today's app's, which Core's page server passes the
site on to. Each has a label of its own, and the Application is `Healthy` (step 1) only with both
ready. Once the slice is delivered and [the roll check](slice-delivery.md#the-roll-check) has ended,
every old pod that the push rolled is gone and its new one ready, so each label names one running
pod. A pod that an eviction ended stays listed beside it, and the selector leaves it out:

```bash
POD=$(cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot --field-selector=status.phase=Running -o name | cut -d/ -f2)
CORE=$(cexec iac kubectl -n pilot-dev get pods -l app.kubernetes.io/name=pilot-core --field-selector=status.phase=Running -o name | cut -d/ -f2)
```

### After a rollout that failed

Steps 1 to 3 come first, and say what the stage runs and why: the Application's sync and health,
Pilot's pod and Core's, each with its images, its events and `migrate`'s log, and each one's backend's
readiness, beside the diagnosis the follow left in its folder. No result they expect is taken for
granted then.

- **One of the two does not run the slice's images or its chart, or is not ready**: steps 4 to 7
  show nothing of the slice, and are not run. With either pod not ready the site is down. What the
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
   build gave `pilot-sync`, `pilot-collector`, `pilot-core` and `pilot-core-ui` that tag too, on an
   image it built or, for an app that did not change, on one an earlier build did, and each image's
   `dev-latest` is its `dev-<n>`:

   ```bash
   cexec iac kubectl -n pilot-dev get pod $POD -o wide
   cexec iac kubectl -n pilot-dev get pod $POD -o jsonpath='{range .status.initContainerStatuses[*]}{.name} {.state.terminated.reason}{"\n"}{end}{range .status.containerStatuses[*]}{.name} {.ready} {.restartCount} {.image} {.imageID}{"\n"}{end}'
   curl -fsSg -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/PilotApp/job/Build-Main/api/json?tree=builds[number,result,description]" |
     python3 -c 'import json, sys; print(next(b["number"] for b in json.load(sys.stdin)["builds"] if b["result"] == "SUCCESS" and not (b["description"] or "").startswith("Skipped:")))'
   for img in pilot pilot-ui pilot-sync pilot-collector pilot-codeproxy pilot-core pilot-core-ui; do for tag in dev-<n> dev-latest; do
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

   Never through `https://pilot-dev.home/health/readyz`: `/health/` is registered at the app root,
   outside `/api/`, and the UI's nginx, which Core's page server passes the path on to, answers
   every such path with `index.html` and `200`, ready backend or not. This pod reaches pod IPs
   directly.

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

4. **The secrets.** Ten ExternalSecrets, each `SecretSynced` and ready: `pilot-kubecoder`,
   `pilot-sync` and `pilot-vapid` (from `openbao-prd`, `eso/prd/pilot/dev/kubecoder`,
   `eso/prd/pilot/dev/sync` and `eso/prd/pilot/dev/vapid`), `pilot-projects-token` (the shared
   `eso/prd/pilot/projects-token`), and the generated `pilot-secret-key`, `pilot-drain-auth`,
   `pilot-collector-token` and `pilot-extensions-key`, and Core's, `pilot-core-secret-key` and
   `pilot-core-drain-auth`. The two Keycloak clients' ids and secrets, the sign-in client's and the
   MCP server's service user's, are no ExternalSecret: the stage's Terraform writes them to the
   Secrets `keycloak-client`, which Core's backend signs people in with, and
   `keycloak-client-service` (PilotDeploy `terraform/keycloak.tf`), and each database's credentials
   to `pilot-db` and `pilot-core-db` (`terraform/main.tf`):

   ```bash
   cexec iac kubectl -n pilot-dev get externalsecrets
   cexec iac kubectl -n pilot-dev get externalsecrets -o jsonpath='{range .items[*]}{.metadata.name} {.spec.data[*].remoteRef.key}{"\n"}{end}'
   ```

   The Secrets themselves are unreadable here. What shows that each reached who reads it is what
   works: for the backend's, step 3's database connection and fleet stream, the store's sync calls
   answered with no `401`, and a public key from `GET /api/projects/ui/web-push`; for Core's own, its
   readiness (step 3); for the sign-in client's, step 6's sign-in; and for the service user's, step
   6's tool of the projects surface.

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
   reaches the worker's routes: Core's page server knows nothing of them and passes a `POST` to
   `https://pilot-dev.home/tools/pilot-work/documents` on as any other, and the UI's nginx answers
   it itself, `405` `text/html` ([`mcp.md`](../apps/projects/docs/mcp.md)). Everything under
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

   **Core's page server passes every address on to today's app but these:**

   - `/health`, its own health check, which it answers itself: `200` and `healthy`;
   - what is under `/api/core/`, Core's API, which it passes on to Core's backend beside it;
   - `/api/core` and `/api/projects` with nothing behind them, and whatever else is under `/api/` and
     not under `/api/projects/`, which it answers itself: a JSON `404` whose `error` is `No app has
     this address`.

   An address under `/api/projects/` or `/api/core/` that no route has gets a JSON `404` too, that
   app's backend's, whose `error` is `Resource not found`. A `502` of Core's page server is the
   backend behind the address not answering: Pilot's own pod, or, under `/api/core/`, Core's. **Of
   Core's backend its API is all that an address leads to, and to Core's own page none does**, though
   its image carries it: `/metrics` and `/health/readyz` are today's page here, `200` `text/html`, as
   every path that the UI's nginx does not know, and `/` has today's page's title and never Core's,
   "The app that the other apps of Pilot stand on":

   ```bash
   for path in /health /api/core /api/projects /api/tasks/1 /api/core/no-such-address /api/core/metrics /api/projects/no-such-address; do
     echo "$path"
     curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -w '\n%{http_code} %{content_type}\n' "https://pilot-dev.home$path"
   done
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -o /dev/null -w '%{http_code} %{content_type}\n' https://pilot-dev.home/metrics   # 200 text/html
   curl -s -m 10 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none https://pilot-dev.home/ | grep -o '<title>.*</title>'   # Pilot - AI powered work orchestration
   ```

   **Core's API checks its caller at every route but a few.** What a sign-in is checked with, the two
   descriptions of the API and the ways to Keycloak, in and out, ask for none, and Keycloak's way
   back goes by what Keycloak hands it. All else answers `401` without a sign-in or a token, but the
   suites' own routes, which are refused with `400` whoever asks:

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
   core POST /api/core/token                              # 401
   core POST /api/core/testing/auth/session               # 400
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

   **In a browser, the page itself signs in, out and in again, and stays signed in.** The page takes
   whoever has no session to Keycloak's form, and there the script fills in the test account's
   credentials, which the `modern-app` container has in its environment too. It prints the cookies as
   the browser has them, without their values. Then it keeps the page in use, which a pointer moved
   or a key pressed in the last two minutes makes it, for six minutes, past the five that an access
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
     for (let turn = 0; turn < 36; turn += 1) {
       await page.mouse.move(200 + 40 * (turn % 10), 300);
       await page.waitForTimeout(10_000);
     }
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
   - `signed out, at Keycloak's form: 401`, the form asking for the credentials again, so that
     Keycloak's own session is over too. A sign-out more than five minutes after the sign-in, when
     `id_token` is gone, first shows Keycloak's page "Logging out" with its button `Logout`.
   - `signed in again: 200`, and `six minutes later: 200`, with one renewal, `[ 200 ]`, no page load
     and a new access token.

   **The MCP server signs in as itself.** It gets a token for its service user from Core, and today's
   backend checks that token as it does a person's, so a tool that answers from the record shows the
   whole of it. The answer is dev's list of projects, and Core's log names the client that it gave
   the token to. The MCP server keeps a token until shortly before its end, so that line may be some
   minutes old:

   ```bash
   curl -s -m 30 --cacert /usr/local/share/ca-certificates/homelab-root.crt --capath tmp/ca-none -X POST https://pilot-dev-mcp.home/mcp/projects \
     -H "Authorization: Bearer $PILOT_PROJECTS_TOKEN" -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
     -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}}' |
     sed -n 's/^data: //p' | python3 -c 'import json, sys; r = json.load(sys.stdin)["result"]; print("error:", r["isError"], "|", len(r["structuredContent"]["projects"]) if not r["isError"] else r["content"][0]["text"])'   # error: False | <n>
   cexec iac kubectl -n pilot-dev logs $CORE -c backend | grep 'Token given' | tail -n 1   # app=pilot-app-dev-service
   ```

7. **The slice's own checks on dev**: every acceptance criterion in `verification.json` that neither
   the suites nor the dev stack settled, exercised against `https://pilot-dev.home` as the test
   account, through the API or the UI. A check may write; what it writes is invented, as on the dev
   stack. A check makes its record through the record's testing endpoints, which answer on dev to
   the signed-in test account ([`projects.md`](../apps/projects/docs/projects.md)): a project with its opening, its items
   of each kind, an agent's save of one. A check of the dashboard on known figures loads the tally
   ([`collection.md`](../apps/projects/docs/collection.md#testing-it)) on two testing projects of
   its own, the people its Turns are by, `ada` and `ben`, put on the record first with `POST
   /api/projects/testing/people` where dev lacks one, and reads one view through `GET
   /api/projects/ui/dashboard/rows` and on the page opened after the load at `#dash/<tab>/<state>`,
   the engine reading the record at the query; the tally's figures are known on its own projects
   alone. A data tool's answer on them is read through dev's projects surface, one JSON-RPC
   `tools/call` POSTed to `https://pilot-dev-mcp.home/mcp/projects` under `Authorization: Bearer
   $PILOT_PROJECTS_TOKEN`, with no `initialize` before it, as step 6 calls one
   ([`mcp.md`](../apps/projects/docs/mcp.md#handed-to-every-session)), its thing's token from
   `find_work` or a row of `read_view` ([`data-tools.md`](../apps/projects/docs/data-tools.md)). One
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

   Through the UI, a Playwright script loads the session as its context's `storageState`. It runs in
   the `modern-app` container, whose Chromium does not trust the homelab root that curl does, so
   `ignoreHTTPSErrors` stands in for it, step 5 having checked the certificate; `NODE_PATH` lets a
   script under `tmp/` resolve `@playwright/test`. The page renews its session by itself, ahead of the
   end while it is in use and else at its next call. What the script asks on its own, by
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
   `#dash/t=all&by=psession&c=psession:<id>&m=cost.sum&col=none&d=items&it=conversation,<C>`: its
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
   until renew; curl -s -m 10 -b $S https://pilot-dev.home/api/projects/ui/conditions |
       python3 -c 'import json, sys; sys.exit("store_update" in [one["code"] for one in json.load(sys.stdin)["conditions"]])' ||
     [ $SECONDS -ge 900 ]; do sleep 5; done
   cexec iac kubectl -n pilot-dev logs $POD -c backend | grep "The store's update"   # stopped, reset, reconciled, retried, lifted
   ```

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
