# Leases: what keeps an environment

A lease says that an app needs an environment: what for, and how strongly. From the leases
[Agents' side](agents.md) decides which environments of [the pool](controller.md#the-pool) are free and what
may be stopped, and from nothing else: it knows no work item, no document and no store. This page is what
has a lease, how the list of them gets to Agents, what Agents does by it, and how a start goes by its lease.

The leases are kept twice. **This app's registrations are the truth** (`lease_registrations`), and Agents
has the copy (`agents.leases`), by lists alone: [`record.md`](record.md) has the tables.

## What has a lease

| What | While | Strength |
|---|---|---|
| A work item, a clarification run too, and a job once it is in the store | its Session is `starting` or `running`, or `held` by anything but a pause or a usage halt | `kept_running` |
| The same, in an environment | a pause or a usage halt holds its start. Before it has an environment it has no lease then, since either can last for days (D362) | `kept_idle` |
| The same, in an environment | nothing runs there: its Session is `stopped`, `failed` or owed its nudge with its item open, or a document is open that it registered there, one closed for good too | `reserved` |
| A chat on no project, in an environment that isn't the store | Claude is answering, and [before that](#a-message-to-a-chats-open-run) while a message to it is on its way | `kept_running` |
| The store, and the environment that `STORE_ENVIRONMENT_ID` names | always | `kept_running` |
| The store that an update is to create | from the update on, with no environment until the record names that | `kept_running` |

Whatever else runs in the store, a project's chat or a conversation, is kept by the store's own.

- **It is worked out in one place, by one statement** (`NEEDS`, `backend/app/services/lease_registrations.py`),
  so from one view of the record. Whatever swaps one need for another does it in one transaction, as the close
  of a run's last document and the placing of its continuation are, and so no read finds a gap between the two.
- **No place that changes the record writes a registration**, but for the mark of a message that is on its
  way. One that is forgotten makes a list late, and frees nothing.
- **A work item has one lease at a time.** Its strength changes on it, and where it goes and comes again, as
  after the Undo of a close, it is as old as before: `since` is when the work item was placed.
- **Its reason is a line for a person**, a work item's or a chat's title. The question of the Environments
  popup names the work items by it ([`environments.md`](environments.md#the-routes)).
- **Agents never reads what a lease is for.** `held_for` is this app's own word: `work/<id>`, `chat/<id>` or
  `store`.

## The list

**A list has all the leases that this app holds.** There is no call for a single one, and a lease that the
next list doesn't have is released.

**One step makes each list** (`LeaseRegistrations.step`): it brings the registrations in line with what
needs a lease now, and gives the list its number, from a sequence, above that of every earlier one. One step is
made at a time, across processes too, by an advisory lock. The list goes out behind the step's commit.

`LeaseSender` (`backend/app/services/lease_sender.py`) sends it:

- **at the app's start, and every three minutes**, by the job `leases` and its timer;
- **behind each commit that changed what the leases are worked out from** (`lease_changes.py`). That is seen as
  the ORM writes it, and the columns are read off the statement itself, so a new one needs no code. What plain
  SQL writes waits for the timer;
- **for what can't go on without its lease**, which sends the list by itself and waits for the answer: a start,
  a message to a chat's open run, and the create of a store. So does the popup's question, so that it has what
  the record says as it opens.

**Where the record can't be read nothing goes out**, and Agents goes by the last list. That, and an answer that
doesn't come, is made good by the next try.

**What Agents does with a list**, in one transaction (`backend/app/agents/lease_rows.py`):

- **It takes none whose number isn't above the last**, and says so. Two processes can have a list on its way at
  once, and the older one may come in last. To whoever waits, that a newer one was taken is an answer as good.
- **It adds, changes and deletes by the leases' ids.** Two things of a lease are Agents' own, whatever a list
  says: the environment that it gave one from the pool, until that is being deleted or gone, and the last try
  that it was [made afresh](#a-start) for. An environment that was created under a lease is the lease's for as
  long as the list names none.
- **A lease on an environment that Agents has none of is left out**, and the others are taken. What needed it
  asks Agents for the environment, and where KubeCoder has it the list goes out once more.
- **It sets and clears the deadlines**: an environment's is set as the last lease goes that kept it running,
  and cleared as one comes ([`controller.md`](controller.md#the-shutdown-timer)).

**A lease never expires.** Neither its age nor a silence of its holder's takes it away. An empty list releases
all of them.

**The locks go in one order**: the holder, then the environments that a lease comes to or leaves, or is of
another strength on, by their ids, then the leases by theirs. So a list waits for whoever has such an
environment's row.

## What a strength allows

This is what Agents does by itself (`backend/app/agents/lease_rules.py`). What a person does with an
environment, and what its holder asks for, is done whatever leases there are. Of several leases on one
environment the strongest counts.

| | `kept_running` | `kept_idle` | `reserved` | none |
|---|---|---|---|---|
| Given to another lease, its name cleared, deleted | no | no | no | yes, where it is the pool's |
| Stopped at its deadline ([the claim's stop](controller.md#the-upkeep-sweep)) | no, and it has none | yes | yes | yes |
| Stopped to make [room](controller.md#room-made-at-the-nodes-cap) for a start of Pilot's, one of the pool's under Pilot's claim | no | yes | yes | yes |
| Stopped for standing unused, or to make room as one of the operator's | no | no | yes, without Pilot's claim | yes, without Pilot's claim |
| Stopped to make room for a start for a person | no | no | as for a start of Pilot's | as for a start of Pilot's |

**So an environment with a lease can be stopped.** Its lease keeps it from being given away, reset for other
work or deleted, and not from being stopped (D510). A stop keeps the disk, and the environment is started again
as its work goes on.

## Kept up for a lease that waits

An environment that a start will take stays up, so that the start reuses its place on the node (`awaited`).
Of a repository's free ones these are as many as there are leases with that repository and no environment, in
[the order in which they are given](controller.md#the-pool). Neither the claim's stop nor the room made at the
node's cap has one of them.

- **One whose bring-up of Pilot's is not over** counts as the running one that it becomes.
- **A lease for which one is being created** has none kept for it, since there was none to give. The process
  that creates it knows that for the length of the create, so another process's room keeps one for it.
- **Its deadline stands meanwhile, and can pass.** The stop is then due at the first round in which nothing
  waits for it.
- **A start that a pause or a usage halt holds keeps nothing up** (`KEEPS_NOTHING_UP`, `holds.py`): either can
  last for days, and a full node needs the place for work that can run (D362). With no environment it has no
  lease, and with one a `kept_idle`, under which that has its deadline from then on. Under any other reason, a
  slot, the outage, a store's update, the project's queue or the other run on its conversation, a held start
  keeps its environment up.

## A start

A start does nothing at KubeCoder before Agents has answered a list with its lease (`_leased`,
`backend/app/services/session_start_loop.py`). One in the store needs no list, since the store's lease stands.

**A start in a tree made afresh makes two calls under the id of its lease**, and any other start the second
alone, since it has its environment (`backend/app/services/session_start_environment.py`, and on Agents' side
`backend/app/agents/lease_starts.py`):

1. **Give this lease its environment** (`give_environment`): the one that it has, else a free one of its
   repository, else one that is created. One that is being deleted or gone is replaced. The answer comes once
   the environment has the name that the lease asks for, and doesn't wait for it to run. The start then saves
   it with its Session and writes "Preparing <name>…".
2. **Bring it up** (`bring_up_environment`): reset, as it stands, or by waiting for a bring-up of Pilot's that
   is under way. The answer comes once it runs, an hour later at the most.

**Both can be made again and go on from where they were.** For that a start in a tree made afresh says which
try it is, and Agents keeps with the lease the last try that the tree was made for (`fresh_for`). The same try
is never reset a second time, one that is owed its reset gets it, and one that was created for it needs none.

**The try is worked out from the record** (`_try`), so that it is the same after a restart of the app: the Turn
that the start sends, the last pause or usage halt that held the Session, and the last controller session that
was gone. So a fresh Resume, a start that goes on from a pause or a halt, and one whose controller session went
before its first turn each have the tree made anew.

- **One that is given for a reset has Pilot's claim from then on**, whatever ran there. So wherever its start
  ends before the reset, the environment gets its deadline like any other.
- **One that is leased by name is never reset or renamed**, as one that a work item was placed in. Nor is one of
  the pool's in which a conversation goes on, since its start asks for no tree made afresh.
- **Where the Session moved on meanwhile**, stopped or stopped and resumed, nothing is saved. An environment
  that was created for it is left to Agents (`leave_environment`), behind a new list: a Resume that waits for
  one has it, and else it is stopped, unless a lease that waits will get it.
- **What KubeCoder has answered and Agents has not saved**, since the app ended in between, is lost: the next
  call creates another environment, or resets once more.
- **A start that Agents doesn't know the lease of** has the list sent first, once. A Session in an environment
  that was the store once has no lease of any kind, and goes on without one.

A start for a person takes no lease and no claim ([`controller.md`](controller.md#the-start-for-a-person)).

## A message to a chat's open run

A message to a session that is open goes to KubeCoder before a row says so, and all that time the record has the
chat at rest. So the chat's registration comes first, marked as ahead of its message, `ahead_since`
(`backend/app/services/leases_ahead.py`): it is saved, sent and answered, and then the message goes.

- **A step keeps a registration that is marked**, whatever the record says. The send's commit takes the mark
  off and says that Claude is answering, so a step sees both or neither.
- **The mark comes off only under the chat's row**, which the send holds from before KubeCoder's call to its
  commit: by the send, by who refuses the message, or by a step that looks for marks that are left over. Once
  the send has the row it goes on only while its registration stands with its mark, and begins again else.
- **A mark is left over where the app ended on the way.** The job `leases` looks for them at the app's start
  and every three minutes, and takes off each whose chat nobody has locked. That lock ends with the process
  that held it, so nothing goes by how long a mark has stood.
- **Without an answer of Agents' the message doesn't go out.** Its Turn ends with the error, as where KubeCoder
  is silent.

The first message of a run needs none of this, since its Session is `starting` before its start does anything,
and a message in the store goes by the store's lease.

## An environment that an app runs itself

To Agents the store is an environment like any other, with a lease on it by name that is never released. What
[the store's update](store-update.md) does with it goes by calls for an app that runs an environment itself
(`backend/app/agents/lease_acts.py`). They go whatever leases there are:

- **Create it under a lease** (`create_for_holder`) that has neither a repository nor an environment yet. It is
  the lease's own from the commit of its row on, so the call made again gives the same one.
- **Wait until it is up, reset it, restart it, or stop it for good** (`wait_until_up` and the three
  `…_for_holder`). A reset or a restart that is asked for again is made once more.
- **Close it for starts, and open it** (`close_for_starts`, `open_for_starts`). A start under a lease is refused
  there in the words that the app gave. What the app itself asks for goes on, and so does a start that has no
  lease, and one for a person.
- **Move every lease on one environment to another** (`move_everything`). Where its own are to be is the word of
  each holder's next list.

## Testing it

On this side the tests are `test_lease_registrations.py`, `test_lease_sender.py`, `test_lease_changes.py` and
`test_leases_at_an_apps_start.py` in `backend/tests/services/`, and at Agents' `test_lease_rows.py`,
`test_lease_rules.py`, `test_lease_starts.py` and `test_lease_acts.py` in `backend/tests/agents/`.
`record_of_every_kind` and `add_the_stores` (`backend/tests/support/leases.py`) make a record with a row of
every kind that needs a lease, and say which lease each has.

The ways on which a run's tree could be lost are in `backend/tests/services/session_start/`:
`test_session_start_tree_kept.py` has another start ask for an environment behind each commit of a run's way,
before the list and behind it, `test_session_start_two_calls.py` has the two calls unanswered, cut by a list
and made by two starts at once, and `test_session_start_cut.py` ends the app behind each step. A chat's
message on its way is in `standalone_chat/test_standalone_chat_service_lease.py`.
