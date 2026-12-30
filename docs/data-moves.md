# Moving data from one app to another

Where an app takes over data that another one saved until then, the data goes over once on each
stage, by a script that is no app's code, while neither app has a pod. No app has an API, a
migration, a setting or a login for it, and none reads another's database. The first such move is
that of the Users, from today's app to Core, and every later one goes the same way (D499).

`pilot-dev` goes first, and production gets the same script in the same way. Whoever runs the steps
here has to be able to write on the stage: to create a Job in its namespace and to push to
PilotDeploy. This repository's environment can't do the first, so a work item of Pilot's does it.

## What a move is made of

All of it is in [`moves/`](../moves):

| What | For |
|---|---|
| `job.yaml` | The Kubernetes Job that runs a move on a stage |
| `move.py` | What the Job runs: it carries the data over and prints what the script answers |
| `users/`, a folder for each move | Its script, two files of SQL. `old_owner.sql` reads the data where it was, and `new_owner.sql` puts it where it goes |
| `tests/` | The tests, on databases that both apps' own migrations made |

**The Job** has two containers, both of the image of the new owner's backend that the stage pins.
The first one, `tables`, makes the new owner's tables by its own migrations. The second one, `move`,
runs the script. The only logins it has are those of the two databases, from the Secrets `pilot-db`
and `pilot-core-db`.

**The move is one transaction.** Either the new owner has all of the data, and the last line of the
output is `Moved.`, or its tables are as they were. The old owner's database is only read. So the Job
can be run again for as long as both apps are down.

## The steps on a stage

They are the same on both stages. [Production](#on-production) needs some more around them.

The commands run in a checkout of PilotApp at the commit that the stage's images were built from,
with one of PilotDeploy beside it. `kubectl` works on the `prd` cluster, where both stages are, with
the right to write there. In a KubeCoder environment that has it, the two lines before all others are:

```bash
stage=dev          # or prd
kubectl() { cexec iac kubectl --kubeconfig ~/.kube/config-prd-write --context prd "$@"; }
```

### 1. Both apps are down

A stage is held down by `heldDown: true` in PilotDeploy's `config/<stage>/values.yaml`. Neither
`pilot` nor `pilot-core` has a pod then, whatever is synced meanwhile. The release that the stage is
to start with has to be there already, since the Job runs on its image.

```bash
kubectl -n argocd-prd get application pilot-$stage \
  -o jsonpath='{.status.sync.status} {.status.sync.revision}{"\n"}'
git -C ../PilotDeploy fetch -q
git -C ../PilotDeploy show <that revision>:config/$stage/values.yaml | grep -E '^heldDown:|^  (pilot|core): '
kubectl -n pilot-$stage get deployments pilot pilot-core \
  -o custom-columns='NAME:.metadata.name,PODS:.spec.replicas,IMAGE:.spec.template.spec.containers[0].image'
kubectl -n pilot-$stage get pods -l 'app.kubernetes.io/name in (pilot,pilot-core)'
```

**It is so when** the first command says `Synced`, the values have `heldDown: true` and the
build that the stage is to start with, both Deployments have `0` pods and that build's image, and the
last command finds none. A pod that has ended, `Failed` or `Completed`, runs nothing and doesn't count.

**Where it isn't:** a pod takes up to 70 seconds to go. Where the values don't hold the stage down,
that comes first, by [a commit that does](#hold-the-stage-down). Go no further while either app has a
pod: whoever changed something meanwhile would lose it.

### 2. Run the Job

`moves/users` is the folder of the move.

```bash
image=$(kubectl -n pilot-$stage get deployment pilot-core -o jsonpath='{.spec.template.spec.containers[0].image}')
kubectl -n pilot-$stage create configmap pilot-move --from-file=moves/move.py --from-file=moves/users
sed "s|IMAGE|$image|" moves/job.yaml | kubectl -n pilot-$stage create -f -
kubectl -n pilot-$stage wait --for=condition=complete --timeout=180s job/pilot-move
kubectl -n pilot-$stage logs job/pilot-move -c tables
kubectl -n pilot-$stage logs job/pilot-move -c move
```

The fourth command waits out its three minutes where the Job fails, and says that it timed out. Then
the logs say why. That of `move` can't be read where `tables` failed, since `move` never began.

### 3. Read what it says

Nothing starts before somebody has read this. The log of `tables` ends in the migrations that it
applied, or in `Database is up to date`. For the Users, that of `move` looks so:

```text
From pilot_dev_db to pilot_dev_core_db.

kind     Users in today's app  Users at Core
-------  --------------------  -------------
agent    1                     1
person   2                     2
service  1                     1
all      4                     4

handle  kind     place in the colours  alarms  the same in every value
------  -------  --------------------  ------  -----------------------
agent   agent                          on      yes
ada     person   1                     on      yes
ben     person   2                     off     yes
tools   service                        on      yes

Moved.
```

**It is right when** its first line names the databases of the stage, `pilot_dev_…` or `pilot_prd_…`,
both columns have the same numbers, everybody is there whom you know to be, each line ends in `yes`,
and the last one is `Moved.` Keep the output: until the apps start, it is all that shows the move.

**Where it says anything else,** nothing was moved, and both apps stay down:

| The log of `move` | What it is | What to do |
|---|---|---|
| Can't be read, and that of `tables` ends in an error | The new owner's migrations failed | Mend them in PilotApp. The build pins its images while the stage is held down |
| `Not moved: Core has somebody whom today's app has not by their id…` | They chose their handle at Core, or were made there, and would be lost | [Somebody whom the script names](#somebody-whom-the-script-names) |
| `Not moved: today's app has no User for Pilot…` | The table of today's app is not the one that Pilot worked with | Find out which database it is. Don't run the Job again before that |
| `Not moved: …` with an error of the database's | A row that Core's table refuses, or a database that can't be reached | Run it again where it was the connection. Otherwise mend the script in PilotApp, with a case for that row in its test |
| Has neither `Moved.` nor `Not moved` | The Job was cut off | Run it again |

To run it again, take the first one away and repeat step 2:

```bash
kubectl -n pilot-$stage delete job/pilot-move configmap/pilot-move
```

### 4. Start the apps

The stage starts by the commit that takes `heldDown: true` out of its values, with the comment above
it. On production this commit has [conditions of its own](#on-production).

```bash
git -C ../PilotDeploy switch main && git -C ../PilotDeploy pull --ff-only
sed -i '/^# Pilot and Core are held down/,/^$/d' ../PilotDeploy/config/$stage/values.yaml
git -C ../PilotDeploy diff          # the five lines and the blank one behind them, and nothing else
git -C ../PilotDeploy commit -m "pilot-$stage starts again: its data is moved" -- config/$stage/values.yaml
git -C ../PilotDeploy push origin main
```

Argo CD sees it within two minutes. Then both apps start:

```bash
kubectl -n pilot-$stage rollout status deployment/pilot-core --timeout=600s
kubectl -n pilot-$stage rollout status deployment/pilot --timeout=600s
```

Each says `successfully rolled out`. It says so of a stage that is still held down too, so look at the
pods as well: there are two.

### 5. Everybody is there

For the Users, today's app takes all of them from Core as it starts, and only where each of its own is
among them by their id:

```bash
kubectl -n pilot-$stage logs deployment/pilot -c backend | grep "Took Core's"
ip=$(kubectl -n pilot-$stage get pods -l app.kubernetes.io/name=pilot -o jsonpath='{.items[0].status.podIP}')
curl -s "http://$ip:3501/health/readyz"
curl -s "http://$ip:3501/metrics" | grep '^pilot_stuck_event_seconds'
```

The addresses of pods are reached from inside the cluster, as from a KubeCoder environment.

**It is right when:**

- the log has `Took Core's 4 Users, current up to event 0`, with the number that the Job had under
  `all`;
- the health check has `"status":"ok"` and no `problems`;
- the last command gives `pilot_stuck_event_seconds{follows="core"} 0.0`;
- whoever opens Pilot is in it at once, and is not asked for a handle.

**Where only the check `collector` reads `error`,** and the status is `degraded` by it, wait a minute and
read the health check again: the collector can't end a walk while Pilot is down, so this is normal until
its first one after the start has ended.

**Where today's app says `core_event` among its problems,** Core's Users don't fit its own. It took
none of them and works on by its copy, and its log names them. [Hold the stage
down](#hold-the-stage-down) again and begin at step 1. Where it says `core_connection`, it doesn't
reach Core, and the log says why. The move has no part in that.

### 6. Clean up

```bash
kubectl -n pilot-$stage delete job/pilot-move configmap/pilot-move
```

## On production

**Before anything is stopped there, run the tests** on the commit that production is to get. The build
runs them where something of the root's changed, and not for a change of an app alone. A change of
Core's Users that the script doesn't fit shows here first. In an environment of PilotApp's, with that
commit checked out:

```bash
kc project test --project moves
```

**There are two promotions,** each by [the job](deployment.md#how-a-change-gets-to-production)
`PilotApp/Promote-PRD` with a commit of PilotDeploy's `main` as `commit`:

1. The release, by a commit that holds production down and pins the images it is to start with. Pilot
   goes, the sync makes what the release needs, and nothing starts. Then come steps 1 to 3 above.
2. The commit of step 4, which starts it.

**The second one has the same images as the first, so no build may pin others in between.** Nobody
pushes to PilotApp's `main` from the first promotion until the commit of step 4 is on PilotDeploy's.
Before that commit, look:

```bash
git -C ../PilotDeploy fetch -q
git -C ../PilotDeploy diff --stat <the commit of the first promotion> origin/main
```

- **It prints nothing:** make the commit.
- **It has only `config/dev/values.yaml` and `config/prd/values.yaml`:** a build came in between. Take
  production's values as the first promotion had them, and then take the hold out:

  ```bash
  git -C ../PilotDeploy switch main && git -C ../PilotDeploy pull --ff-only
  git -C ../PilotDeploy checkout <the commit of the first promotion> -- config/prd/values.yaml
  ```

- **It has anything else:** the second promotion would bring that along. Settle first whether
  production is to have it. Until then it stays down.

Behind the push, the commit that is promoted differs from the first one in production's values by the
hold alone:

```bash
git -C ../PilotDeploy diff <the commit of the first promotion> <the commit of step 4> -- config/prd chart terraform
```

**Until the second promotion the release before can come back,** since the move only read the database
of today's app ([a rollback](deployment.md#how-a-change-gets-to-production)). Behind it that depends on
what the migrations of today's app changed as it started.

## Where Core's database was lost or set back

Core's Users are put back from today's app, which has a copy of each one. It is the same script and
the same steps.

**How it shows:** today's app has the problem `core_event` in its health check, its log names Users
that don't fit, and `pilot_stuck_event_seconds` rises. Whoever opens Pilot may be asked for a handle
that they have already.

1. [Hold the stage down](#hold-the-stage-down).
2. See that Core's database is there. PilotDeploy's Terraform makes one that is gone at the next sync.
   One that comes from a dump is restored before the Job runs.
3. Do the steps from [step 1](#1-both-apps-are-down) on. On production both commits, the one that holds
   it down and the one that starts it, are promotions, and [no other images may come in
   between](#on-production).

Three things are different from the first time:

- **When somebody was last seen is empty at Core** until they next open Pilot. Today's app has no copy
  of it.
- **The [badges](../apps/core/docs/what-stands.md#the-tables) that Core had go** with the Users whom the
  script replaces. Each app that sends some sends them again at its start.
- **The line `Took Core's … Users` may not come.** Where today's app can go on from the last event that
  it handled, it asks for nobody. The other signs of [step 5](#5-everybody-is-there) count then.

### Hold the stage down

A commit on PilotDeploy's `main` puts this into `config/<stage>/values.yaml`, under `stage`, and on
production it is promoted. A revert of the commit that took it out does the same:

```yaml
# Pilot and Core are held down for a move of data between their databases: while this stands, the
# Deployments `pilot` and `pilot-core` have no pod, whatever is synced meanwhile, a build's pins among
# it, and everything else is there (chart/templates/deployment.yaml). The stage starts again by the
# commit that takes this out, once the data is over.
heldDown: true
```

### Somebody whom the script names

They are at Core, and today's app has nobody with their id. So nothing in Pilot points to that User.
It is one of these:

- **a person whom today's app has under another id.** Core didn't know them any more, and they chose
  their handle a second time. After the move they are who they were;
- **a new person.** After the move they are asked for their handle once more. Tell them;
- **a service user** that somebody made at Core. Make it again after the move, by the [command for
  one](deployment.md#sign-in).

Let them go, by a line in front of the script in your checkout. It has the handles that the script
named, and nobody else's:

```bash
sed -i "1i DELETE FROM users WHERE handle IN ('their-handle');" moves/users/new_owner.sql
```

Then run the Job again, as step 3 has it. The line is part of the same transaction. Put the file back
afterwards, with `git checkout moves/users`.

## Where the database of today's app was set back

As when it is put back from a dump. Core's Users are right then, and no Job runs. But today's app goes
on from the last event that the dump has, and Core may have deleted some of those behind it since. It
gives the ones that it still has, and nothing says that others are missing. Whoever changed something
in between then has their old name, or alarms that they had turned off, until their next change.

So today's app has to begin with all of Core's Users again:

1. [Hold the stage down](#hold-the-stage-down) before the dump is put back.
2. Once it is, run this in the database of today's app, `pilot_dev_db` or `pilot_prd_db`:

   ```sql
   DELETE FROM followed_apps WHERE name = 'core';
   ```

   A dump from before today's app followed Core has no such table, and needs nothing.
3. Start the apps, as in [step 4](#4-start-the-apps).

**It is right when** the log has the line `Took Core's … Users` of [step 5](#5-everybody-is-there), and
the health check has no `problems`. Where it has `core_event`, [Core's database was set back
too](#where-cores-database-was-lost-or-set-back).

## Another move

It gets a folder of its own in `moves/`, with its two files and a test beside that of the Users, on
tables that both apps' migrations made. `move.py` gives `new_owner.sql` what `old_owner.sql` read, as
JSON in the temporary table `moved`, and its head has the rest. The script has to:

- change nothing where somebody or something would be lost, and name it;
- say what the new owner has now, as read back, beside what the old one has;
- say nothing private, since the output is copied around.

Where the data changes its shape, the folder has a `move.py` of its own in place of the two files, by
the same two settings and with the same last line. `job.yaml` is made for a move from today's app to
Core. For two other apps the names of the two Secrets differ, and so does the Deployment whose image
it runs.
