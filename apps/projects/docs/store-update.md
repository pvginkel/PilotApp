# The store's update

The store's update acts on the store environment while Pilot runs, under one hold on the store's
work. Its act is one of three: a `reset` brings the store onto PilotProjects' `main`; a `create`,
made where the record names no store, creates the store Pilot's own, `pilot-store`, in place of the
hand-made one, the switch; and a `restart`, the server's own, brings the store onto current images
when they drift. The operator's command makes a reset or a create, an app-wide hold on the store's
work. The server then stops the store's running jobs, chats and conversations, acts on the store,
waits for its sidecar's manifest, retries the jobs it stopped and lifts the hold. A PilotProjects
change reaches a store this way ([`deployment.md`](../../../docs/deployment.md)). This page is the update as
built: the command, the hold, the sequence, the switch, the store's refresh, the retry and the
testing route. The gate it holds starts at is [`sessions.md`](sessions.md)'s, the store
[`controller.md`](controller.md#the-store)'s, the calls by which it creates, resets, restarts and closes the
store's environment [`leases.md`](leases.md#an-environment-that-an-app-runs-itself)'s, and the manifest
[`sync.md`](sync.md)'s.

| Piece | Does |
|---|---|
| `update-store` (`backend/app/store_update_cli.py`) | the command, run as D135 says ([`slice-test-plan.md`](../../../docs/slice-test-plan.md#the-operator-gate)): makes an update or asks its lift, and prints each phase |
| `StoreUpdateService` (`store_update_service.py`) | makes an update and asks its lift, writing the row and nothing else; makes the server's restart; `unlifted(db)`, the hold |
| `StoreUpdater` (`store_updater.py`) | the job and the timer `store-update`, which run the update's sequence from its row |
| `StoreRefresh` (`environment_store_refresh.py`) | the timer `store-refresh`, which makes a restart when the store's images drift |

The three services are in `backend/app/services/`. The record is the table `store_updates`
([`record.md`](record.md)).

## The command

```bash
# Before the promotion: the pod its roll replaces
cexec iac kubectl --context prd -n pilot-prd get pod -l app.kubernetes.io/name=pilot -o name
# After it: that pod gone, then the new one ready
cexec iac kubectl --context prd -n pilot-prd wait --for=delete pod/<old pod> --timeout=30m
cexec iac kubectl --context prd -n pilot-prd rollout status deployment/pilot --timeout=10m
# The update
cexec iac kubectl --kubeconfig ~/.kube/config-prd-write --context prd -n pilot-prd exec deploy/pilot -c backend -- python -m app.cli update-store
```

The first three lines are owed only after a roll, a promotion's or a push's: an `exec` sent before
the roll reaches the pod, or while the old pod terminates, lands in the old one. The read-only
kubeconfig does for them, but it cannot `exec`: the update takes `~/.kube/config-prd-write`, which
only an environment with the capability `kubePrdWrite` has: an Ansible environment does, and
PilotApp's do not.

The command runs inside the stage's backend container, `-n pilot-dev` on the dev stage. It makes an
update, a `create` while the record names no store and a `reset` otherwise, and waits until the
server lifts it, printing each phase once, as the server first writes it. Times are in UTC, to the
second:

- `Update made at <time>, <what>: Pilot's chats and jobs are held.`, `<what>` by its act: `a reset
  of the store`, `the store's create, Pilot having none`, or, for the server's own,
  `the server's restart of the store onto current images`;
- `The store's chats and jobs stopped at <time>.`, but for a restart, which stops nothing;
- the act's line: `The store reset and running again at <time>.`; `The store <id> created and
  running at <time>; <replaced id>, which it replaces, stopped.`, or `…; it replaces none.` where
  the setting named no store; `The store restarted onto current images at <time>.`;
- `The store's tree written down again at <time>, on PilotProjects <commit>.`: the tree is Pilot's
  record, written down in the store, and `<commit>`, whole, is where the store's checkout of
  PilotProjects stands. The command reads it once, as it prints the line, from the checkout's
  reflog through the controller ([`controller.md`](controller.md#the-client)). The line ends at
  `<time>.` where the commit cannot be read, which never fails the command and holds it for less
  than a minute, and for a restart, which clones nothing;
- `Lift asked at <time>: the server skips what remains, retries what the update stopped and lifts
  the hold.`, once a lift is asked;
- what the lift did with the jobs the update stopped: `Retried 2 jobs; 1 left to a person's Retry:
  <title> in <project> (<refusal>).`, or `Retried 1 job.`, and no line when the update stopped no
  job whose item was open;
- `Lifted at <time>: Pilot's chats and jobs go on.`

The row's `error` prints each time it appears anew: `The update's last attempt failed, the server
tries again: <error>`. The command reads the row every 2 s. The retry line is read as of
`lifted_at`. A job counts as retried when a Retry was placed for it by then, a person's under the
hold included. A job counts as left when its item was open then and no retry was placed. The
reason in brackets is Retry's refusal as it reads at the print.

- **`--no-wait`** returns once the update is made, or the lift asked.
- **`--lift`** asks the server to lift the update under way: to skip the phases it has not
  reached, retry what the update stopped, and lift the hold. A second ask keeps the first's time.

A refusal goes to stderr, and the command exits 1. A second make is refused "Cannot update the
store because an update is under way since <time>", followed by "`update-store --lift` asks the
server to lift it.". A lift with no update is refused "Cannot lift the store's update because no
update is under way".

The command writes the row and nothing else. The CLI builds the app without its background
services, so it tells no one. The server takes the row up from the record at its timer's next
tick.

## The hold

An update not yet lifted is the hold, and at most one stands (`uq_store_updates_unlifted`). A make
locks the table, so of two makes at once the second is refused. The hold stands from the make's
commit:

The hold is the same whatever the update's act, the server's restart's included:

- **At the gate**, a job's start, a Chat's and a Conversation's are held, `held_reason` `store_update`,
  and so is the run of a chat on no project in the store, a chat with Pilot's or one bound to an
  environment that is or was the store ([`standalone-chats.md`](standalone-chats.md#chats-use)). The update is
  read after the pause and before the outage. The setup and Pilot's read of a document are held too,
  though the pause lets them through. A work item's start, Resume and nudge go on: a worker's run is
  in an environment of its own and never touches the store ([`sessions.md`](sessions.md)). A held job's session log reads "Waiting
  for Pilot's update" in its tail, and so does the setup's line ([`work.md`](work.md)).
- **A job's owed nudge** is not sent until the lift ([`usage.md`](usage.md)).
- **A message to a project's chat** is refused `409` "Cannot send a message to Pilot in <project>
  because Pilot is updating", and the composer keeps the words ([`chats.md`](chats.md)). A send
  that began before the make lands with its chat's start held. A conversation's opening and its
  message are refused so ("Cannot open a conversation with Pilot in <project> because Pilot is
  updating"), the caller calling again after the lift ([`conversations.md`](conversations.md)).
- **A message to a chat on no project in the store**, its first Send included, is refused `409`
  with nothing written: "Cannot send a message to Pilot because Pilot is updating" for a chat with
  Pilot, and "Cannot send a message because Pilot is updating its store" for one bound to an
  environment that is or was the store. Chats in every other environment go on
  ([`standalone-chats.md`](standalone-chats.md)).
- **The gold bar** shows the condition `store_update` from `made_at`, after the outage and before
  the halts: the badge "Pilot is updating since <time>", the line "Pilot is updating its store
  since <time>. No chat answers and no job of Pilot's starts until it is done; work items go on."
  ([`ui.md`](ui.md)). It alarms nobody ([`notifications.md`](notifications.md)).

The make tells no one. The timer asks the gate again and tells the conditions at its tick's commit
when the unlifted update is not the one this process last told of, so that a held job's, Chat's or
Conversation's Hold turns to the update ([`sessions.md`](sessions.md#the-holds)), and the lift does both at its
commit. So the gold bar shows the update
within a tick.

## The sequence

The job `store-update` runs the unlifted update's sequence on one loop, from the row's columns.
Its acts, the stop, the wait for the turns it ends and the restart's read of the store's work,
select a Session by where it runs (`EnvironmentStore.in_store`): in the store, an Environment that
is or was the store, the one the setting names or any that a `create` ever made, gone or not; or, holding no
Environment yet, while its use's start takes the store (`SessionUse.takes_store`,
[`sessions.md`](sessions.md#a-sessions-use)), a job's, a Chat's, a Conversation's and a chat with
Pilot's run. A work item runs in an environment of its own, never the store, and none of them takes
it.
Each phase is a transaction of its own that locks the row. Each writes its column once, in order,
while the column is unwritten and no lift is asked:

1. **`stopped_at`**, for a reset or a create; a restart stops nothing and goes to step 2. Every
   Session in the store `running` or `starting`, a job's, a Chat's, a Conversation's or a chat run's
   on no project, is stopped
   by Pilot, one by one, in `created_at` order, as Stop stops one (`SessionStartService.stop_for_update`,
   [`sessions.md`](sessions.md)). A turn in flight is interrupted once its stop commits. A start
   under way ends its Turn unsent. A Chat and a Conversation stay open with their conversation, and
   a held Session stays held. The update then waits up to 60 s, reading every 0.5 s, for the turns those stops
   interrupted to end. Past the wait, the store's stop ends what is left, as a stop made elsewhere
   does. A Session gone `running` or `starting` since, one whose gate read came before the make's
   commit, is stopped before the column is written. The transaction that writes it gives each use
   what it owes its Sessions in the store then (`SessionUse.store_stopped`): every open run of a
   chat on no project there that is not `held` closes at `stopped_at`, its close's record
   `store_update`, written then, or at the end of a turn still ending; a held one's start goes on at
   the lift, and the next message to a closed one's chat resumes it in a run of its own
   ([`standalone-chats.md`](standalone-chats.md#the-close)). The log says `The store's update <id>:
   stopped <n> sessions`.
2. **`acted_at`**, once the update's act has returned the store running, the act the row's
   `act_code`. Each act names its environment on the update's row, `environment_id`:
   - **`reset`**: the store as it stands then ([`controller.md`](controller.md#the-store)), its
     copy made first where Pilot has none, is stopped, reset and brought up by
     `Agents.reset_for_holder`. The reset clones PilotProjects' `main` again and empties the
     sidecar's data, its shadow with it (`The store's update <id>: reset the store <env id>`).
   - **`create`**: the switch ([below](#the-switch)).
   - **`restart`**: first, under the row's lock, the store's work is read again: a Session in the
     store `running` or `starting`, a start begun just before the update being
     `starting` and not `held`, lifts the update there with no act (`lifted with no restart, the
     store's work under way`). Else the store as it stands then, its copy made first where Pilot has
     none, is restarted onto a new pod by `Agents.restart_for_holder`, which awaits the new pod's
     settle. It stops no Session: the restart ends the store's controller sessions, and an open
     chat's or conversation's next message re-creates its own (`RelayService.send`). At the
     commit that writes `acted_at` the sidecar is asked for a reconcile, the `manifest` event
     ([`sync.md`](sync.md)), since the new pod's sidecar keeps its shadow and may have posted its
     first manifest before that commit (`The store's update <id>: restarted the store <env id>`).

   **The store is closed for starts as the act begins**, and the one that a `create` replaces before its
   stop, in the words "Pilot is updating its store": Agents then refuses to bring it up under a lease, but
   for what the update asks for itself ([`leases.md`](leases.md#an-environment-that-an-app-runs-itself)). The
   gate holds every start there from the make's commit on, so only one that read the gate just before that
   meets a closed store. It goes back to `held`, for the update, and goes on behind the lift.

   The step takes a turn across processes, an advisory lock (`advisory_turn`, key `279`, `0`). A
   second process ([`jobs.md`](jobs.md#shutdown-and-two-processes)) waits for the first's act and
   then finds `acted_at` written, rather than stopping the store the first is bringing up or
   creating a second. Some failures are the controller's own answer: a refusal, a name the fleet
   holds, a settle other than `running`, any other. Each is written to the row's `error` and raised,
   so the supervisor's backoff makes the next attempt, which clears it. A call the controller does
   not answer writes no `error`. With no store to reset or restart, the row's `error` ends "Pilot
   has no store environment", retried in the same way.
3. **`reconciled_at`.** This is the sync's column, written at a manifest the store's sidecar posts
   while neither `reconciled_at` nor a lift is ([`sync.md`](sync.md)): for a reset or a create, a
   manifest with an empty shadow, a fresh sidecar's, once `stopped_at` is set; for a restart, any
   manifest once `acted_at` is set, nothing in a manifest marking a restart. The loop ends while
   the update waits for it, and runs again at that commit (`The store's update <id>: its tree
   reconciled`). A fresh sidecar may post before the reset or the create returns, so the column can
   come before `acted_at`; a restart's cannot.
4. **`lifted_at`.** Some jobs the update stopped have an open item and no Work retrying them. Each
   is retried once, in the order the jobs were made, by a person's Retry made by Pilot
   (`JobService.retry`, [`sessions.md`](sessions.md)), which closes the job it retries, done
   `cancelled` by Pilot. Each retry is a transaction of its own under the row's lock:
   - the retry is placed as Retry places one, behind the project's held jobs (`retried <id>`);
   - a refusal rolls its transaction back, what the Retry wrote before it, its close of the job
     among it, and the events it queued with it, and is then logged, the job's Retry left to a person (`left <id> to a person's Retry:
     <reason>`), and the asks that job kept Pilot's handed to the person at `lifted_at`
     ([`round-trip.md`](round-trip.md#when-an-ask-became-the-persons));
   - a stopped turn still ending, which Retry refuses too, holds the lift to a later run (`lifts
     once <id>'s stopped turn ends`).

   The transaction that writes `lifted_at` takes, after the row, the Project's row of each job left
   to a person's Retry `FOR UPDATE`, in id order, before any Session's: a pre-ruling pass so left is
   at its end, and the debrief's notice of the run it followed is placed in that transaction
   ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)); a pass the lift retried places it at the retry's end.
   Before that transaction the store is opened for starts, and every other environment that an update ever
   had for it, since its commit releases the starts that waited. So the update stays unlifted until Agents has
   answered, and where the answer doesn't come the lift is made again, by this process or the next. A loop that
   finds no update unlifted opens the store once more, as another process can have lifted the update while this
   one closed it.

   Once `lifted_at` commits (`lifted`), the held starts are released, the nudges sent and the
   conditions told. Under the hold, a retry is held as any job's start is.

A lift asked goes to step 4 from wherever the sequence stands. The job's reconcile at STARTUP and
the timer `store-update`, on every tick, start the loop while an update is unlifted and not waiting
for the sync. A roll, a crash or an outage costs a restart of the sequence and never a phase: the
next process meets the columns the last one wrote, and an act cut before `acted_at` is made again.
The job needs the controller ([`jobs.md`](jobs.md)). With none configured, no loop runs, so
nothing runs the sequence, the lift included.

**The jobs it stopped** are derived from their stop, never linked: a job's Session stopped by Pilot
at or after the update's `made_at` and, once lifted, before its `lifted_at`. A job whose item a
Finish closed at that stop's instant does not count, since Finish stops what it closes, and
neither does one a person took over meanwhile, its stop then the person's
([`round-trip.md`](round-trip.md)). Until the lift, a job it stopped is still in flight for what
Pilot works on: the documents its pass goes over stay Pilot's. A chat is
not retried: it stays the open one, and the next message after the lift goes to it
([`chats.md`](chats.md)).
A stopped job shows stopped on the item it follows from, the setup's line reading "Stopped for
Pilot's update · <time>", and its session log ends "Stopped by Pilot for its update · <time>". Once
retried, the item shows the retry's job in its place, and the setup reads as its line under an
orange triangle, its session log adding "Retried as a new job · <time>" ([`work.md`](work.md)).

## The switch

An update made while the record names no store is a `create`, and its act makes the store Pilot's
own ([`controller.md`](controller.md#the-store)):

1. The store it replaces, the one `STORE_ENVIRONMENT_ID` names, is closed for starts and stopped for good
   (`Stopped <id>, the store a create replaces`; a `404`, `The store <id> a create replaces is gone
   already`), Pilot's claim there ended. The update then waits for the turns that stop ends, as their relays
   end them, so that no Session moves with a turn in flight its relay could end no more. With no
   setting, it replaces none, and nothing is stopped or moved.
2. `pilot-store` is created from `pvginkel/PilotProjects` under a lease of its own, which this app has for
   it from the update's making on ([`leases.md`](leases.md#what-has-a-lease)) and which Agents has before
   anything is created (`LeaseSender.have_lease_for_a_store`, `Agents.create_for_holder`). From that commit of
   Agents' on the environment is the lease's. The create makes room at the node's cap where KubeCoder refuses
   it ([`controller.md`](controller.md#room-made-at-the-nodes-cap)): KubeCoder counts a create before it reads
   the new store's exemption. A name the fleet holds, `409 name-conflict`, is the row's `error`, as any refusal
   is.
3. Agents moves the leases on the replaced store to the new one, and then one transaction of this app's makes
   the new one the store (`_take_place`). It holds the store's turn alone (`store_turn`, an
   advisory lock, key `645`, `0`), which every sync call holds shared from before it reads the store
   to its commit, so that a call from the replaced store either commits before the switch or reads
   the new store and is refused ([`sync.md`](sync.md)). In it the new store's copy is made and the
   environment named on the update, by which it is the store; what of each use's own names the replaced
   store follows it, before its Sessions move (`SessionUse.follow_store`): every chat on no project bound to
   the replaced store is bound to the new one, in its own folder, its chat's row locked before any Session's
   and told `bound`; every Session of the replaced store is moved to it, the `controller_session` of each not
   `ended` cleared; and the Save Errors the replaced store holds are deleted. Each use is told of its own
   moved Sessions together, in their creation order (`SessionUse.switched`), so each project with a
   Session moved is told it changed once, and a job's timeline is rendered once per project (`The
   store's update: recorded the store <id>, moved <n> sessions from <id>`).
4. The new store's bring-up is awaited (`Agents.wait_until_up`; `The store's update <id>: created the store
   <id>, in place of <id>`, or `none`).

**A create that was cut goes on from where it was.** Between the two transactions it asks Agents for the store
of the lease again, which is the one that is there. Behind the second the record names the store, and it only
awaits that one. One that KubeCoder had answered and Agents had not saved yet is lost: its name is taken, so the
next attempt fails on that, and deleting it is the operator's.

A moved chat's or conversation's next message re-creates its controller session in the new store,
resuming its conversation, its `session-gone` record's reason "its store was replaced, and it moved
to the new store" ([`sessions.md`](sessions.md)). The store it replaced is never started, reset or
stopped by the server again, and deleting it is the operator's.

## The store's refresh

`StoreRefresh` is the timer `store-refresh` ([`jobs.md`](jobs.md)), which reads at its first tick
and then once every hour, a read that raised counting as one. It asks Agents which images are out of
date of the store as it stands (`stale_images`), the setting's while the record names none, and does
nothing with no store. When an image of its pod is `stale` (`unchecked` alone never restarts it), it
makes an update of act `restart` (`StoreUpdateService.make_restart`), only while no update is
unlifted and the store's work is not under way: no job's, Chat's, Conversation's or chat run's
Session in the store `running` or `starting`. It hands it to `StoreUpdater.made`, which at its
commit tells the conditions and starts the loop (`The store <id>'s images drifted (<names>): made
the store's update <n>, a restart`). Not made, it logs `…: its restart waits for it at rest`; once a
refresh has been owed for more than a day, stale at every read since as this process read it, each
read warns `The store <id>'s refresh is owed since <iso>: it has not been at rest at any read
since`.

The restart's hold is any update's: the gold bar's "Pilot is updating" and a chat's message refused
until the lift. Its lift retries nothing, since it stopped no job. A restart that fails is retried
with the backoff, as any act is, the hold standing meanwhile: a store its new pod left other than
`running` is refused `409 conflict` at each retry, until a lift is asked.

## Testing it

**`POST /api/projects/testing/store-update`** `{lift?}` is one of the record's testing routes, open on
every stage but `prd` ([`projects.md`](projects.md)). With no `lift` it makes an update as the
command does, `201`. With `{"lift": true}` it asks the unlifted update's lift, `200`. It answers
`409` in the service's words for what the command refuses, and `400` for an invalid body and on
`prd`. Each answer is the row as it stood at the request: `id`, `act`, `made_at`, `stopped_at`,
`acted_at`, `reconciled_at`, `lift_requested_at`, `lifted_at` and `error`. The route wakes nothing:
the server takes the row up at its timer's next tick, `SCHEDULER_TICK_SECONDS` after the last. On
`pilot-dev` it is how a check updates the dev store ([`slice-test-deployed.md`](../../../docs/slice-test-deployed.md)
§4 step 7).

In the Playwright suite the worker's backend runs the update on its fake controller, whose record
names its store from its first test on ([`controller.md`](controller.md#the-fake)), so every update
there is a `reset`, which clears the fake store's tree. No sidecar posts a manifest there, so an update stands at the
reconcile until its lift. The `storeUpdate` fixture (`frontend/tests/support/store-update.ts`)
gives:

- `make()`, which puts the store in the fake first (`chats.stock()`), since the update's reset needs
  it there;
- `lift()`, which returns once the condition is gone, waiting two ticks at most.

The fixture also lifts an update a spec left standing. The cases are `tests/chat/composer.spec.ts`
(a message refused, its words kept), `tests/projects/new-project.spec.ts` and
`tests/chats/new-chat.spec.ts` (a first message refused, nothing made). How the update reads is the
unit suite's: the condition before the week's halt in
`src/components/shell/gold-bar.browser.test.tsx`, its badge among all the others in
`usage-ring.browser.test.tsx` beside it, and a held job's button and its log's cue, and a stopped
job's and its log's tail, in `src/lib/utils/status-labels.test.ts`. The backend's are
`tests/services/store_updater/`, its `test_store_updater_lift.py` the retry of each stopped job at
the lift, `test_store_updater_cut.py` an app that ends on the way and
`test_store_updater_at_agents.py` the calls to Agents that get no answer,
`test_store_update_service.py`, `test_environment_store_refresh.py`, `tests/test_cli.py`
`TestUpdateStore` and `tests/api/testing_record/test_testing_record_scenarios.py`
`TestCreateStoreUpdate`.
