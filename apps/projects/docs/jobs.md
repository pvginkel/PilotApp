# The server's jobs

The backend's long-lived work runs as threads of its own process, under the supervisor
(`backend/app/services/supervisor.py`, the container's `supervisor` singleton): the fleet stream's
consumer, a relay per session with a turn in flight, an interrupt per turn stopped under it, a start
per session coming up, the release of the held ones, the usage halts' hard stop and the nudges, the
halt file's writes and deletes, the reads and the write-backs of the documents a work item's run
registered, the store's update, the list of the app's leases, the outage's turn told, the notifications'
and the alarms' pushes, the following of Core and of Agents, the telling of how the app is, and the timers.
Every job resumes from rows, so nothing drains to completion: a roll or a crash costs a restart of
the job, never its work.

| Name | Kind | Does |
|---|---|---|
| `fleet` | a job with one loop | keeps a row of each environment of the fleet from the controller's fleet stream ([`controller.md`](controller.md#the-fleet-stream)) |
| `relay:<session id>` | a loop of the job `relay` | relays a Session's turn in flight into its records ([`sessions.md`](sessions.md)) |
| `interrupt:<session id>` | a loop of the job `interrupt` | asks the controller's interrupt of a turn stopped under it ([`sessions.md`](sessions.md)) |
| `start:<session id>` | a loop of the job `start` | brings a `starting` Session up ([`sessions.md`](sessions.md)) |
| `start:start-failed:<session id>` | a loop of the job `start` | ends the run of a job whose start failed, a pre-ruling pass's at its end ([`sessions.md`](sessions.md)) |
| `start:pass-stopped:<session id>` | a loop of the job `start` | places the debrief's notice a pre-ruling pass stopped elsewhere owes ([`progress-and-debrief.md`](progress-and-debrief.md#its-debriefs-notice)) |
| `start:held` | a loop of the job `start` | moves the held Sessions on once the gate opens for them ([`sessions.md`](sessions.md)) |
| `start:hard-stop` | a loop of the job `start` | stops every running work item while a usage halt whose setting is the hard stop holds ([`usage.md`](usage.md)) |
| `start:nudges` | a loop of the job `start` | sends the nudges owed that nothing holds any more, after settling each quota wall a reading decided missed ([`usage.md`](usage.md)) |
| `halt-file` | a loop of the job `halt-file` | the sweep: starts the loop of every environment whose halt file is owed a write or a delete ([`usage.md`](usage.md)) |
| `halt-file:<env id>` | a loop of the job `halt-file` | writes or deletes the halt file in the environment until it is as the rows want it ([`usage.md`](usage.md)) |
| `read:<session id>` | a loop of the job `read` | reads the documents a work item's ended run registered, and publishes each or fails its read ([`round-trip.md`](round-trip.md)) |
| `write-back:<session id>` | a loop of the job `write-back` | writes a run's closed registered documents back to their files ([`round-trip.md`](round-trip.md)) |
| `environment-stopped` | a loop of the job `environment-stopped` | at the app's start, hands every Session between its turns whose environment the record reads stopped or gone to its use ([`sessions.md`](sessions.md#an-environment-restarted-or-stopped-under-the-turn)) |
| `environment-stopped:<env id>` | a loop of the job `environment-stopped` | the same, for one environment whose copy has come to say that it is stopping, stopped, deleting or gone |
| `leases` | a job with one loop | sends Agents the list of this app's leases, at the app's start and behind each commit that changed what they are worked out from ([`leases.md`](leases.md#the-list)) |
| `chat-title:<chat id>` | a loop of the job `chat-title` | reads the title KubeCoder reports for a chat on no project's session at its turn's end ([`standalone-chats.md`](standalone-chats.md#the-title)) |
| `store-update` | a job with one loop | runs the unlifted store's update's sequence from its row: the stop, the act (a reset, the store's create or a restart), the retry and the lift ([`store-update.md`](store-update.md)) |
| `usage-halts` | a timer | decides the usage halts again, for a stale reading's window past its reset ([`usage.md`](usage.md)) |
| `halt-file` | a timer | sweeps the halt files ([`usage.md`](usage.md)) |
| `environment-upkeep` | a timer | the upkeep sweep, a rule per kind of environment: the claim's stop of the environments Pilot started, and the idle stop ([`controller.md`](controller.md#the-upkeep-sweep)) |
| `environment-delete` | a timer | clears the name of a free environment of the pool, and deletes one that stays free ([`controller.md`](controller.md)) |
| `leases` | a timer | asks for the list of the leases every three minutes, and has the marks looked for that an app left over as it ended ([`leases.md`](leases.md#a-message-to-a-chats-open-run)) |
| `chat-close` | a timer | closes the project chats, the conversations and the runs of the chats on no project that have stood quiet past their timeout ([`chats.md`](chats.md)) |
| `relay-watchdog` | a timer | restarts a relay the fleet stream shows stuck or stopped ([`sessions.md`](sessions.md)) |
| `controller-probe` | a timer | while the controller is unreachable, asks whether it answers ([`controller.md`](controller.md)) |
| `nudges` | a timer | asks for `start:nudges` while a nudge owed is held by nothing, one whose time came by the clock among them, or a wall decided missed still owes one ([`usage.md`](usage.md)) |
| `store-update` | a timer | tells the conditions when the unlifted store's update turned, and runs the job `store-update` while one stands not waiting for the sync ([`store-update.md`](store-update.md)) |
| `store-refresh` | a timer | reads every hour whether the store's images have drifted, and makes its restart where they have ([`store-update.md`](store-update.md#the-stores-refresh)) |
| `core` | a job with one loop | follows Core's events, and keeps the copy of its Users by them ([`core.md`](core.md#the-copy-of-cores-users)) |
| `agents` | a job with one loop | follows Agents' events, and keeps the copies of the environments by them ([`agents.md`](agents.md#its-events)) |
| `agents-event-clean-up` | a job with one loop | deletes Agents' old events, by how Core says every app is ([the rule](../../../docs/events.md#the-clean-up)) |
| `core-telling` | a job with one loop | tells Core once a minute for how long the app has been without trouble ([`core.md`](core.md#how-this-app-is)) |
| `conditions` | a job with one loop | tells the outage's turn, off the thread of the call that met it: the conditions' listeners, then every person's connections ([`controller.md`](controller.md)) |
| `notification:<project id>` | a loop of the job `notification` | reconciles each member of the project: pushes their browsers a notification of each item that waits on them that they have not been alerted of ([`notifications.md`](notifications.md)) |
| `alarm` | a job with one loop | pushes each person a notification of each condition that alarms, begun since they were last alerted of the conditions ([`notifications.md`](notifications.md)) |
| `app-page-expiry` | a timer | deletes the pages of Pilot whose beat is ninety seconds old, and tells what that turns ([`notifications.md`](notifications.md)) |
| `alarm-due` | a timer | asks for the alarms' reconcile when the conditions due differ from those the last reconcile read ([`notifications.md`](notifications.md)) |
| `wait-due` | a timer | fires each open timed wait whose due time has passed, once ([`waits.md`](waits.md)) |
| `wait-batch` | a timer | places the run of each wait whose oldest pending firing is the quiet window old ([`waits.md`](waits.md)) |

Each but Core's two, Agents' two, the leases', the conditions', the notifications', the alarms' and
the timers `usage-halts`, `leases`, `nudges`, `store-update`, `app-page-expiry`, `alarm-due` and
`wait-due` needs the controller. With `CONTROLLER_URL` unset (the backend suite, a dev stack without
the credential), none of them starts, and the log says so once at STARTUP: `No controller configured
(CONTROLLER_URL unset): the jobs and timers that need one do not start (<names>)`. Production
refuses to start without `CONTROLLER_URL` and `CONTROLLER_TOKEN`; the check is in the server's
background start, which the CLI, and so the `migrate` init container, never runs. The notifications'
and the alarms' need the stage's VAPID key instead: with `VAPID_PRIVATE_KEY` unset (the backend
suite, the dev stack), none of them is registered, and production refuses to start so. Core's two
need Core: with `CORE_URL` unset (most of the backend suite) neither is registered, and production
refuses to start so too. The clean-up of Agents' events isn't registered there either, since nobody
can say then how the apps are.

## Jobs, loops and timers

A service registers its job or timer on the supervisor when the container builds it, before STARTUP;
a registration after STARTUP raises `InvalidOperationException`.

- **A job**: `register_job(job, *, needs_controller, reconcile=None)`. Its reconcile,
  `Callable[[Session], None]`, runs once at STARTUP in a database session of its own, which commits
  when it returns and rolls back when it raises. The reconciles run in registration order (`core`,
  `agents`, `agents-event-clean-up`, `core-telling`, `fleet`, `halt-file`, `leases`, `read`,
  `relay`, `interrupt`, `environment-stopped`, `start`, `store-update`, `write-back`,
  `notification`, `alarm`) on a thread of the supervisor's, not the lifecycle coordinator's, so the
  server serves while they run. One that raises is logged, and its job's loops start regardless.
- **A loop**: `start_loop(job, run, key=None, *, again=False, quiet=False) -> bool` runs `run(handle)` as the
  loop `job` or `job:key`, on a daemon thread of its own, one live loop per name. A loop requested
  before its job's reconcile has run waits for it. A request for a name with a live or waiting loop
  does nothing, a loop whose run is past its last action and has not returned included; with `again`,
  a request for a live loop has it run `run` once more after the current run returns. A loop gives up
  its name before its thread ends, whose last act is to log `ended`. `start_loop` returns False for a
  request that did nothing, at and after PREPARE_SHUTDOWN, and for a job that needs the controller
  when none is configured. With `quiet`, the loop's `started`, `runs again` and `ended` lines are
  logged at DEBUG: a timer's loop that finds nothing to do at most ticks says nothing at INFO, as the
  halt file's re-writes; a raise is logged as ever.
- **A run that returns** ends its loop, on purpose. **One that raises** is run again after 1 s, the
  delay doubling to 30 s, and back to 1 s after a run that lasted 30 s or more. Nothing is run again
  once the loop is told to stop.
- **The handle**: `handle.stopping`; `handle.wait(seconds)`, True if the loop was told to stop;
  `with handle.holding(stream):`, which closes the stream when the loop is told to stop, or at once
  if it already was. A closed controller stream's iteration ends without raising, and the run then
  returns. `interrupt_loop(job, key=None) -> bool` closes what a live loop's run holds without
  stopping the loop, and is True when it closed something.
- **A timer**: `register_timer(timer, run, *, needs_controller)`. The scheduler runs the timers in
  registration order (`usage-halts`, `halt-file`, `environment-upkeep`, `environment-delete`, `leases`,
  `chat-close`, `relay-watchdog`, `controller-probe`, `nudges`, `store-update`, `store-refresh`,
  `app-page-expiry`, `alarm-due`, `wait-due`, then `wait-batch`), the first round at STARTUP,
  then each round `SCHEDULER_TICK_SECONDS` after the last ended. Each run has a database session of its
  own; one that raises is logged and counted, and the rest of the round runs.

The suite and the CLI never fire STARTUP, so there a requested loop never runs. A test that needs
loops builds a supervisor on a lifecycle coordinator of its own with the `supervise` fixture
(`backend/tests/conftest.py`) and drives the coordinator's `fire_startup()` and `shutdown()`; its
tick is 0.05 s and its backoff 0.05 s to 0.2 s. `backend/tests/support/supervisor.py` has the
helpers to wait on a log line, a metric or a condition. Their limit is `WAIT_SECONDS`, 30 s, and a
test that waits on a thread by an event, a join or a future takes the same one. It is there to catch
a thread that hangs: a busy host can leave a thread without CPU for seconds, so a short limit turns a
test red with nothing wrong. A test is not written to pass by waiting it out.

## Shutdown, and two processes

At PREPARE_SHUTDOWN the supervisor drops the loops still waiting for a reconcile, tells every loop
to stop and closes the I/O each holds; the scheduler finishes the timer it is running. Its shutdown
waiter joins the threads, that of a loop which has given up its name already among them, within the
coordinator's budget, `GRACEFUL_SHUTDOWN_TIMEOUT` (the template's setting, 600 s by default, 20 s in
both deployed stages), and logs the names of those that still run at its end. Every thread is a
daemon, so the process exits at the end of the budget even with a loop still running: whatever it was
doing, the next process resumes from the rows. What goes to [Core](core.md#its-events-on-cores-channels) ends
behind the jobs, the two lists at SHUTDOWN and the web socket at AFTER_SHUTDOWN, each within five seconds. The
pod's timing around it is in [`deployment.md`](../../../docs/deployment.md).

Each write a job makes is conditional on rows it reads under their lock. Four cases need that:

- **After a crash** between a job's call and its write, the next process finds the row as it was and
  makes the call again.
- **In one process**, a job's thread, the scheduler's and a request's reach one row at once.
- **The CLI's commands** run in a second process on the same database.
- **A pod deleted or evicted outside a roll** is replaced at once, `Recreate` ordering a roll's pods
  alone, and until it has stopped both backends run every job. A roll never runs two
  ([`deployment.md`](../../../docs/deployment.md#the-roll)).

The lock is the Session row's for a relay, a start, the release of a held one, the hard stop, a nudge
and a send. It is an Environment's for the halt file's write or delete, its copy's, and Agents' row's for
the shutdown and delete timers and a start's take, and a chat's Session's for the chat-close timer; the
timers and the take skip a row another transaction holds. The list of the leases is made one at a time
under an advisory lock, and Agents takes none that is older than the last
([`leases.md`](leases.md#the-list)). A read's or a write-back's take is under the Project's, the
Session's and the Document's rows, re-checked there. A member's pushes in a project, and a person's
alarms, take turns under an advisory lock of their own, held by the one transaction of the turn, so
that two processes push them once; a person's pages are written under their User row's lock, the
expiry skipping one another transaction holds, so that they go offline once
([`notifications.md`](notifications.md)). A usage reading is recorded under a lock of its table, so
once, and an overrule's taking hold and its end are each written once, under a lock of theirs, by
whichever decision or press gets there first ([`usage.md`](usage.md)). The watchdog restarts only
this process's relays.

## Settings and metrics

| Setting | Default | |
|---|---|---|
| `SCHEDULER_TICK_SECONDS` | 10 | the wait between two rounds of the timers; above 0 |
| `GRACEFUL_SHUTDOWN_TIMEOUT` | 600 | the lifecycle coordinator's budget for its shutdown waiters, the supervisor's included |

The metrics, on the backend's `/metrics`:

- `pilot_job_up{job}`, a gauge: the job's loops running now; one waiting out its backoff is not.
- `pilot_job_restarts_total{job}`: the restarts of the job's loops after one raised.
- `pilot_timer_runs_total{timer, outcome}`: each timer's runs, `ok` or `error`.

The log lines: `Loop <name> started`, `Loop <name> raised; restarting in <n> s` with its traceback,
`Loop <name> runs again`, `Loop <name> ended`, `Reconciling job <job>`, `Timer <name> raised`,
`Supervisor stopping <n> loops` at PREPARE_SHUTDOWN, and `Supervisor's threads still running at the
shutdown deadline: <names>`, a loop's thread as `job-<name>`.
