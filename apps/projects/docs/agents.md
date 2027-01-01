# Agents' side of this app

Agents is to be the app that does environments, sessions and chats for the whole of Pilot. It is built
inside this app first, as a package of its own, `backend/app/agents/`, behind [a line as strict as one
between two apps](change-rules.md#agents-side-and-the-rest-import-nothing-of-each-other), whose page says
whose each part is. It has the environments and the files in them. The sessions, the chats and the usage
are still the rest of the app's.

This page is what crosses that line: the calls, the events, and the copy of an environment that the rest
keeps by them. What Agents does with an environment is in [`controller.md`](controller.md), and what keeps
one for whoever needs it in [`leases.md`](leases.md).

## The calls

`Agents` (`backend/app/agents/calls.py`), the container's `agents`, is all that the rest of the app calls.
It is one object for the process, and is there without a controller too.

| The call | What it is for |
|---|---|
| `environment(env_id, afresh=False)` | an environment as it is. KubeCoder is asked where Agents has none of it or has it as gone, and with `afresh` in any case |
| `known_environment(env_id)` | the same without asking KubeCoder, None where Agents has none of it |
| `settling_environment(env_id, wait_ms)` | an environment as KubeCoder has it once it came to rest or the wait ran out, and at once with 0 |
| `stale_images(env_id)` | the images of its pod that there is a newer one of, each by what carries it |
| `last_said(env_id)` | what KubeCoder's stream last said of it, from memory: its status, how often its pod restarted, and its sessions. Nothing while the stream is down |
| `fleet()`, `folders(env_id)`, `recent_repositories()`, `search_repositories(query)` | what [the environment picker and the Environments popup](environments.md) show |
| `repository_index(text=None)` | [where each repository sits](controller.md#where-each-repository-sits) |
| `start_for_person(env_id)`, `bring_up_for_person(env_id)` | [a start for a person](controller.md#the-start-for-a-person). The first answers once KubeCoder has accepted it, the second once the environment is up |
| `stop_environment`, `kill_environment`, `restart_environment`, `reset_environment`, `rename_environment`, `delete_environment`, `create_environment(repo)` | a person's acts, each answered as soon as KubeCoder has taken it |
| `read_file`, `write_file`, `delete_file`, `list_folder_files`, `check_folder` | a file or a folder under an environment's `/work`, a stopped one's too |
| `take_leases(holder, number, leases)` | [the whole list of an app's leases](leases.md#the-list) |
| `give_environment`, `bring_up_environment`, `leave_environment` | [a start under a lease](leases.md#a-start) |
| `create_for_holder`, `wait_until_up`, `reset_for_holder`, `restart_for_holder`, `stop_for_holder`, `move_everything`, `close_for_starts`, `open_for_starts` | [an environment that an app runs itself](leases.md#an-environment-that-an-app-runs-itself) |
| `put_environment(env_id, name, own_from=None)` | an environment that KubeCoder was never asked for, for the testing endpoints and the dev seed |

`event_stream` beside them is [the stream of its events](#its-events).

- **An answer on an environment** (`EnvironmentAnswer`) has its `id`, `name`, `repo` and `state`, the
  leases on it, the one placed first first, and `as_of`, the number of the newest event when it was read.
  The number is read before the environment, so that it claims no more than the answer has. The name is
  the id where KubeCoder has no name for it, and the state KubeCoder's word for its status, or `gone`.
- **What KubeCoder refuses reaches the caller as KubeCoder worded it**, a `ControllerProblem` where it is
  one ([`controller.md`](controller.md#the-client)).
- **No answer at all is one case**, `ControllerUnreachable` with [the outage](controller.md#the-outage) on,
  whether KubeCoder is silent or Agents. Within one process Agents always answers, so only a test has it
  silent.
- **A call may be made again** after an answer that was lost. What Agents has saved it goes on from. What
  a second call does all over, as the create for a person does, its docstring says.
- **A call comes before the caller's transaction or behind its commit.** One on a file, and one that reads
  KubeCoder or its stream alone, touches no table and may stand in a transaction.

**What Agents needs of the rest is handed to it as a function** where the two are put together
(`backend/app/services/container_process.py`): `EnvironmentPages` tells the open pages of a change of the
fleet and of the end of a start for a person, `UsageService` takes the usage readings that the fleet's
stream carries, `EnvironmentCopies` takes each list of the fleet, and `CoreService` says how the apps are.

## Its events

Agents has one kind of event, `environment_changed`, with an environment's `id`, `name`, `repo` and
`state`. What an app's events are is on [the root's page](../../../docs/events.md).

- **It is told where the name, the repository or the state changed**, and of an environment that Agents
  hears of for the first time. KubeCoder reports one far more often, and then there is none.
- **Agents tells of the whole fleet**, whether Pilot ever touched an environment or not.
- **It is the last thing that its transaction saves** (`backend/app/agents/environment_rows.py`). Whoever
  changes one of the three does it by `write`, and the event is saved as the transaction commits, one for
  each environment that changed in it. So no call to KubeCoder comes behind an event.
- **The stream has no address yet** (`backend/app/agents/events.py`). The rest of the app is handed the
  stream itself and reads the lines that an address would give. Asked with no number, it gives every
  environment as it stands first, those that are gone too.
- **The old ones go** by the job `agents-event-clean-up`, which asks Core how every app is ([the
  rule](../../../docs/events.md#the-clean-up)). Where there is no Core the job isn't there, and none goes.

**The job `agents` follows them** (`backend/app/services/agents_following.py`, [`jobs.md`](jobs.md)), with a
controller and a Core or without. It begins with everything as it stands and goes on from there, its place
kept in `followed_apps` beside Core's. What goes wrong with it is a problem in [the app's
health](../../../docs/health.md), `agents_connection` or `agents_event`.

## The copy of an environment

Agents' row of an environment is the truth, and the table `environments` has the rest of the app's copy of
it: its name, its repository and its state ([`record.md`](record.md)). `EnvironmentCopies`
(`backend/app/services/environment_copies.py`) is all that writes these.

**There is a copy from Pilot's own first touch of an environment on, and of no other**, since the names
that a text may hold are read from every copy. Such a touch is:

- a work item that is placed there by name, and the folder of a chat there or the pick of another
  environment for it;
- a start for a person;
- a file there that an item of the brain's is given ([`mcp.md`](mcp.md));
- a conversation that is opened from there, and a transcript of it;
- the store's first sync call and its start, and the lease on the store that the deployment names.

**A copy only goes forward.** It has the number of the newest event that it reflects, `as_of`, and takes an
event or an answer only where its number is above that. So an answer is in the copy at once, and an older
event that comes in behind it changes nothing.

**Agents is asked between two transactions.** Who needs an answer for what it writes asks first, and takes
the answer in the transaction that writes, so that a copy is there only where what named its environment is:

| The way | For whom |
|---|---|
| `first_told(db, env_id)`, `asked(db, env_id)`, then `take(db, answer)` | a request. The ask ends the transaction of `db` first, and with it every lock, so whatever a lock kept true is checked again behind it. `asked` asks KubeCoder in any case, and `first_told` only where there is no copy that Agents told of |
| `touch(env_id)` | a caller with no transaction open, as a start in the store |
| `mention(db, env_id)` | who only names an environment, as a transcript. The copy goes by the id, and as Agents has it once the caller has committed |
| `heard(db, answer)` | who brings up to date a copy where there is one, and makes none |

**A copy with no number** is of an environment that Agents never told of. It goes by its id until a list of
the fleet has the environment, and is `gone` once one doesn't.

**What follows on a change**, behind its commit:

- Where the environment stopped or went, each Session there that is between its turns is handed to its use
  ([`sessions.md`](sessions.md#an-environment-restarted-or-stopped-under-the-turn)).
- Where its name or its repository changed, or it went, the open pages read again what they show of it
  beside the fleet: an empty `fleet_changed` tells them
  ([`environments.md`](environments.md#the-fleet-in-the-browser)).

## Testing it

Agents is never faked: what calls it runs the real one, on [the fake KubeCoder](controller.md#the-fake). A
test of a caller is on `committed_app`, whose sessions are real. The tests of Agents' own side are in
`backend/tests/agents/`. What the tests of both share, in `backend/tests/support/`:

- **No answer**: `unanswered(container, "<call>", arrived=…)` of `agents.py` has a call get none, either
  since it never got there or since the answer was lost after Agents had done it. `@no_answer` runs a test
  both ways. `behind(container, call, act)` has something done once Agents has answered and before the
  caller goes on.
- **An app that ends between two transactions**: the fixture `app_runs` (`app_runs.py`) starts whole apps
  one after the other on one database. `run.ended(behind="<table>")` ends one behind the commit that wrote
  the table, `before=` right before that, and `run.ended_at(…)` at a call. Two that run side by side are two
  processes. `first="timers"` or `first="loops"` says what the next one begins with. The test's fake
  KubeCoder, the fixture `fake_controller` or a `fake` of its own, serves until the apps have stopped.
- **What is there before such an app**: `app_runs.on_its_own()` gives a session on the database while no app
  runs, and refuses beside one that does. An environment of the fleet is inserted so: an app on the fleet
  makes Agents' row of each by itself, and a test that inserts one beside it meets the same key. Beside a
  running app a test has the app make the rows, by `EnvironmentCopies.touch`.
- **The rows**: `environments.py` makes an environment with both rows, or with one of them alone, and
  `brought` brings a copy up to date on the fixture `session`, where nobody follows the events.
- **The leases**: `leases.py` makes them, and `send_leases(container)` sends the list, which on `session`
  never goes out by itself.
