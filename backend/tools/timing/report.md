# The engine's timing (F154.9)

The engine is timed on a copy of production's record and on a generated history of 2,982,086
Calls, at production's database settings, each record read at one instant before and after a
change. It was timed whole before and after slice 069 rewrote its statements, on a copy of 740,063
Calls, and in the parts slice 055 changed before and after that slice, on a copy of 854,900
([The parts slice 055 changed](#the-parts-slice-055-changed)). For those parts the later times
stand; every other time, plan and sum below is the whole timing's.

At production's size a view over a quota week answers in under two seconds, and at three million
within 2.6 s. Over all time the rows by project, the Projects view and the Work types view answer
within 1.7 s at production's size and two seconds at three million. Most other views over all time
pass two seconds somewhere between today's record and 2.6 million Calls. The slowest at production's
size are the rows by call, 22 s, the lanes by project, 15 s, a unit's digest, 9.4 s, and the dots of
a unit's conversations, 6.3 s ([Past two seconds](#past-two-seconds)).

Slice 055 left the rows by project and the Projects view within two seconds at three million Calls.
It brought one view nearer to them: a series that reads no Call, colored, passes two seconds over
all time at about 1.7 million Calls, where it passed them at 3 million, and keeps its color at that
price as ruled. A list of calls and the dots of a unit's conversations came out faster.

The walk's event, every 30 s, has a page with the dashboard open read its view's rows and the
quick filters' counts again: 1.1 to 1.3 s over a quota week and 3.9 to 4.7 s over all time at
740,063 Calls; at three million 17.2 to 19.0 s and 26.8 to 30.1 s, the quick filters' counts
nearly all of it ([One walk](#one-walk)). A view by project now adds the read of what its rows
open, 0.1 s or less over a quota week.

## How it was timed

- **The database**: PostgreSQL 18.3 on production's image, `shared_buffers` 256MB, `work_mem`
  4MB, `temp_file_limit` 2GB, two parallel workers a gather, a 2Gi memory limit and three CPUs,
  a StatefulSet of its own in the prd cluster's `development` namespace (`instance.yaml`). It is
  kept between timings: started for each with `instance.py up` and stopped after it with
  `instance.py stop`, never removed, its volume holding the history and the copy. Every results
  file records the settings its database was read at, the same in all four.
- **The storage was not production's.** The instance's volume is Ceph RBD, network storage.
  Production's PostgreSQL stands on a node-local ZFS volume, read through ZFS's cache on the
  host, outside the pod's 2Gi. A read that goes past `shared_buffers` to disk, or a sort or a
  hash that spills, was timed on other storage than production's, which may read it faster or
  slower.
- **Production's copy** was read from production through its read-only login on 2026-12-03
  (`production.py`), dumped, restored into the database `production` on the instance, vacuumed
  and analysed: 740,063 Calls from 2026-01-09 to 2026-12-03. A restore writes it dense, 1.63 GiB
  and 416 bytes a Call where production holds 2.17 GiB and 994, so **the copy's times leave
  production's churn out**, the dead rows and free space its updates leave and a read of its
  own tables goes through. Its size on disk below is production's own, read from production at
  the copy.
- **The history**: the scenario's invented words, written by `history.py` through the app's own
  publication, every conversation labelled by the stub labeller: 2,982,086 Calls from
  2026-01-01 to 2026-11-27.
- **Before and after**: each record was timed on the engine as it stood before slice 069, then
  brought to the slice's schema with `upgrade-db`, which adds `ix_calls_completed_at` and an
  index on where a Session, a Turn, a Work Unit and a conversation start (18 MB on the copy, 70
  MB on the history), and timed again on the engine as the slice leaves it.
- **The parts**: `parts.py` read each through the app as the page reads it, over all time and
  over the last whole quota week (Where the week went over its last eight weeks), at the
  record's last Call: once to warm, then three times, the median taken, or once where the first
  read took over 20 s. The timing after read each record at the instant and the thresholds of
  the timing before. Every read's answer was digested, each number at ten significant digits,
  and each answer after compared with the one before. Each statement was then run again under
  `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)` on its read's own connection, under whatever the read set
  as it opened, its time slower than the part's.
- **The labeller's parts name the record's own kinds.** Their labels say "leg" and "errand", the
  history's words; on the copy the same parts read production's dispatches and slices.
- **Figures only.** The copy's results hold figures and digests, no id, name or text of
  production's record; each answer was kept outside every repository.

Regenerate the tables with
`uv run python -m tools.timing.report tools/timing/results/production/before.json tools/timing/results/production/after.json tools/timing/results/3000000/before.json tools/timing/results/3000000/after.json --copy tools/timing/results/production/copy.json`.

## The record on disk

Production's volume is 10 Gi, and every database of the cluster shares it. Production's own
figures were read at revision `0060`, before slice 069's indexes; the history's after them.

| | 740,063 calls | 2,982,086 calls |
|---|---:|---:|
| calls | 740,063 | 2,982,086 |
| transcripts | 24,862 | 107,174 |
| launches | 15,917 | 78,290 |
| tool_calls | 896,960 | 3,043,541 |
| events | 2,131 | 32,667 |
| compactions | 125 | 27,245 |
| sessions | 1,763 | 28,447 |
| turns | 2,024 | 37,454 |
| work_units | 13,623 | 26,675 |
| segments | 202,350 | 1,790,826 |
| On disk | 2.17 GiB, 22% of 10 Gi, production's own | 2.90 GiB, 29% of 10 Gi |
| A Call's bytes, `calls` with its indexes | 994, production's own | 528 |
| Calls from | 2026-01-09 | 2026-01-01 |

## Each part

"Passes 2 s at" is the Calls at which the line through the two times reaches two seconds,
before and after: "below 740,063" where it took longer already, "beyond" where it would not
within ten times the larger size, "—" where it did not grow. "Answer after" is "same" where each
record's answer after is its answer before.

| Part | Range | 740,063 before, ms | 740,063 after, ms | 2,982,086 before, ms | 2,982,086 after, ms | Answer after | Passes 2 s at, before → after | Slowest statement after at 2,982,086, ms | Gone to disk after at 2,982,086 |
|---|---|---:|---:|---:|---:|---|---|---:|---|
| Rows by project, five measures | all | 1,613 | 464 | 9,336 | 1,673 | same | 850,000 → 3,600,000 | 2,442 | none |
| Rows by project, five measures | lqw | 128 | 78 | 441 | 130 | same | 14,200,000 → beyond | 168 | none |
| The Projects view: four measures, colored by work type | all | 2,446 | 622 | 12,860 | 1,592 | same | below 740,063 → 3,900,000 | 2,211 | none |
| The Projects view: four measures, colored by work type | lqw | 158 | 89 | 513 | 141 | same | 12,400,000 → beyond | 148 | none |
| The Work types view: four measures, colored by model | all | 2,056 | 834 | 11,657 | 1,391 | same | below 740,063 → 5,400,000 | 1,634 | none |
| The Work types view: four measures, colored by model | lqw | 126 | 59 | 483 | 96 | same | 12,500,000 → beyond | 93 | none |
| Median, mean and P90 per conversation, by project | all | 2,338 | 837 | 14,021 | 3,561 | same | below 740,063 → 1,700,000 | 2,526 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Median, mean and P90 per conversation, by project | lqw | 192 | 142 | 702 | 212 | same | 8,700,000 → beyond | 178 | none |
| Rows by project under a threshold on the By's rows | all | 1,873 | 323 | 8,401 | 1,259 | same | 780,000 → 4,800,000 | 1,770 | none |
| Rows by project under a threshold on the By's rows | lqw | 182 | 73 | 797 | 158 | same | 7,400,000 → beyond | 171 | none |
| Rows by project under a condition on each conversation | all | 1,716 | 1,138 | 8,329 | 4,572 | same | 840,000 → 1,300,000 | 7,131 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Rows by project under a condition on each conversation | lqw | 824 | 258 | 4,493 | 1,923 | same | 1,460,000 → 3,100,000 | 2,388 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| The attributes' counts (By's panel), a task | all | 82,984 | 13,567 | refused | 90,427 | none before at 2,982,086 | refused → below 740,063 | 43,458 | Hash in 16 batches; Hash in 2 batches; Sort to disk |
| The attributes' counts (By's panel), a task | lqw | 4,450 | 1,492 | 18,259 | 4,065 | same | below 740,063 → 1,180,000 | 1,194 | Hash in 16 batches; Hash in 2 batches; Sort to disk |
| The quick filters' counts and amounts, an each-item one among them, a task | all | 4,561 | 3,581 | 24,584 | 25,514 | same | below 740,063 → below 740,063 | 28,382 | Aggregate (Hashed) to disk; Aggregate (Mixed) to disk |
| The quick filters' counts and amounts, an each-item one among them, a task | lqw | 2,315 | 1,059 | 14,770 | 17,058 | same | below 740,063 → 870,000 | 20,470 | Aggregate (Hashed) to disk |
| An attribute's values for a filter's pane: the calls | all | 2,318 | 1,503 | 11,102 | 16,565 | same | below 740,063 → 810,000 | 17,840 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker; WindowAgg stored on disk |
| An attribute's values for a filter's pane: the calls | lqw | 112 | 91 | 446 | 142 | same | 13,400,000 → beyond | 158 | Aggregate (Hashed) to disk |
| An attribute's values for a filter's pane: the conversations | all | 818 | 304 | 4,588 | 1,570 | same | 1,440,000 → 3,700,000 | 1,653 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker; WindowAgg stored on disk |
| An attribute's values for a filter's pane: the conversations | lqw | 88 | 52 | 402 | 78 | same | 14,400,000 → beyond | 112 | none |
| Over time by local day, colored by model | all | 3,488 | 794 | 13,439 | 2,473 | same | below 740,063 → 2,350,000 | 1,891 | Hash in 2 batches; Sort to disk |
| Over time by local day, colored by model | lqw | 2,428 | 523 | 8,199 | 1,401 | same | below 740,063 → 4,500,000 | 1,830 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| Over time by local weekday, colored by model | all | 1,292 | 281 | 5,680 | 1,236 | same | 1,100,000 → 4,800,000 | 1,482 | none |
| Over time by local weekday, colored by model | lqw | 96 | 51 | 393 | 82 | same | 15,100,000 → beyond | 86 | none |
| Over time by local hour, colored by model | all | 1,229 | 284 | 5,695 | 1,253 | same | 1,130,000 → 4,700,000 | 1,627 | none |
| Over time by local hour, colored by model | lqw | 89 | 49 | 362 | 82 | same | 16,400,000 → beyond | 89 | none |
| Where the week went: by quota week, with the overhead, colored by source | all | 7,366 | 823 | 36,228 | 2,884 | same | below 740,063 → 2,020,000 | 1,974 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| Where the week went: by quota week, with the overhead, colored by source | l8 | 4,232 | 671 | 11,986 | 1,806 | same | below 740,063 → 3,400,000 | 2,085 | Hash in 2 batches; Sort to disk |
| In order: each Pilot session's cost by its start, with its band | all | 3,245 | 870 | 12,677 | 3,339 | same | below 740,063 → 1,770,000 | 1,593 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each Pilot session's cost by its start, with its band | lqw | 2,862 | 618 | 10,818 | 1,538 | same | below 740,063 → 4,100,000 | 1,652 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| The events strip of the series by day | all | 3,644 | 244 | 18,220 | 2,400 | same | below 740,063 → 2,570,000 | 2,694 | none |
| The events strip of the series by day | lqw | 3,457 | 162 | 14,361 | 578 | same | below 740,063 → 10,600,000 | 692 | none |
| The lanes by project | all | 25,774 | 12,494 | 138,214 | 89,101 | moved at 740,063; moved at 2,982,086 | below 740,063 → below 740,063 | 51,615 | CTE Scan stored on disk; Hash in 16 batches; Sort to disk; Sort to disk in a worker |
| The lanes by project | lqw | 4,305 | 708 | 18,361 | 2,358 | moved at 2,982,086 | below 740,063 → 2,500,000 | 965 | CTE Scan stored on disk |
| The lanes by conversation | all | 5,808 | 1,910 | 31,576 | 5,510 | same | below 740,063 → 800,000 | 2,046 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| The lanes by conversation | lqw | 3,688 | 352 | 15,436 | 536 | same | below 740,063 → 20,900,000 | 289 | none |
| The items: the conversations of the rows a threshold keeps | all | 3,456 | 1,299 | 19,306 | 5,051 | same | below 740,063 → 1,160,000 | 4,116 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker; WindowAgg stored on disk |
| The items: the conversations of the rows a threshold keeps | lqw | 292 | 175 | 1,556 | 376 | same | 3,800,000 → 21,000,000 | 277 | Sort to disk |
| A conversation's calls: the longest thread's | all | 3,386 | 168 | 16,432 | 148 | same | below 740,063 → — | 7 | none |
| A conversation's calls: the longest thread's | lqw | 3,410 | 236 | 16,406 | 231 | same | below 740,063 → — | 6 | none |
| Rows by the widest kind of work: its units, their measure and the cost | all | 1,330 | 688 | 5,127 | 3,289 | same | 1,140,000 → 1,870,000 | 3,284 | Sort to disk; Sort to disk in a worker |
| Rows by the widest kind of work: its units, their measure and the cost | lqw | 123 | 87 | 397 | 170 | same | 16,100,000 → beyond | 183 | none |
| Rows by project, colored by the widest kind of work | all | 1,881 | 949 | 7,573 | 3,028 | same | 790,000 → 1,870,000 | 4,413 | Sort to disk; Sort to disk in a worker |
| Rows by project, colored by the widest kind of work | lqw | 146 | 129 | 489 | 198 | same | 12,900,000 → beyond | 230 | none |
| Rows by a unit's role, with the share of work done again | all | 725 | 244 | 3,083 | 926 | same | 1,950,000 → 6,500,000 | 1,431 | none |
| Rows by a unit's role, with the share of work done again | lqw | 81 | 56 | 313 | 96 | same | 19,300,000 → beyond | 73 | none |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | all | 3,875 | 1,201 | 15,322 | 2,922 | same | below 740,063 → 1,780,000 | 1,918 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 3,653 | 719 | 13,158 | 1,553 | same | below 740,063 → 4,200,000 | 1,671 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each errand by its start, its conversations as dots, each with its role | all | 7,039 | 6,502 | 24,648 | 17,028 | same | below 740,063 → below 740,063 | 7,450 | Aggregate (Hashed) to disk; Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each errand by its start, its conversations as dots, each with its role | lqw | 3,601 | 1,148 | 13,396 | 2,077 | same | below 740,063 → 2,800,000 | 1,810 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| The lanes by conversation, their runs colored by model | all | 6,399 | 1,822 | 31,822 | 7,027 | moved at 2,982,086 | below 740,063 → 820,000 | 2,168 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| The lanes by conversation, their runs colored by model | lqw | 3,596 | 209 | 15,203 | 618 | same | below 740,063 → 10,600,000 | 226 | none |
| Pilot's inventory with what it hands the labeller, a collector's call | all | 356 | 563 | 2,756 | 3,652 | same | 2,280,000 → 1,780,000 | 203 | Sort to disk |

## The answers compared

Of the 53 parts and ranges, 52 answer after as before on the copy and 49 of 52 at three million.
None that moved is a wrong figure:

- **The lanes by project over all time** on the copy (11 runs' costs) and at three million (209
  numbers), **over a quota week** at three million (11), and **the lanes by conversation colored
  by model over all time** at three million (a run color's total): each differing number is one
  unit apart in the tenth significant digit, every run's start, end, color, thread and count the
  same. The runs no merge keeps apart are now summed in the statement, where the process summed
  each run's cost one at a time: the same sum, taken in another order.
- **By's counts over all time at three million** were refused before, so they have no answer to
  compare and are not counted as compared; their answer after is the next timing's baseline.
- No band's values before the range moved: each order and dots part is the same on both records,
  although a value is now found before the range by where it starts.

## The plans

Each part's statements, as `EXPLAIN` planned and ran them, read for the width of what a fact's
union hands on, whether the workers ran, and a sub-select run once a row:

- **The columns' width.** Before, every statement over the Call fact handed on its union whole,
  500 bytes a row. After, a statement's widest union is 14 to 84 bytes over the Call fact in the
  rows' parts, up to 149 in the quick filters' counts and 272 in By's, and 41 to 269 in the parts
  that read the Event fact, whose union is then the widest. Where the planner
  reduces the Call fact's union to its Calls' half, in a read of one conversation or one
  Transcript, a statement holds no union: its width is a scan's or a join's whole row, not the
  fact's. A baseline kept a union's width only where the union was the widest node: "not kept"
  where it was not.
- **Whether the workers ran.** Every view's read over all time planned and launched the
  cluster's two workers, where before none did, but a conversation's calls, a read of one
  conversation: rows by project over all time 2 and 2 on both records, an attribute's values for
  a filter's pane among them. The count tasks' reads plan none,
  `max_parallel_workers_per_gather` 0 in the settings of each of their statements but the
  address's read of the quota weeks, a few rows that plan no worker anyway. Over a quota week
  the planner gives some views none, judging the week's rows too few. No statement sets
  `work_mem`.
- **No correlated sub-select is left.** Before, a Call's work type was found by two sub-selects
  run once a Call: 2,399,477 loops each over all time at three million. After, no statement of
  the engine runs a sub-select more than twice. Pilot's inventory, a collector's call and not the
  engine's, runs one once a Session, as before.

On the copy:

| Part | Range | Widest union, bytes, before → after | Workers planned, launched, before → after | Most loops of a sub-select, before → after |
|---|---|---|---|---|
| Rows by project, five measures | all | 500 → 70 | 0, 0 → 2, 2 | 1 → — |
| Rows by project, five measures | lqw | 500 → 70 | 2, 2 → 2, 2 | 1 → — |
| The Projects view: four measures, colored by work type | all | 500 → 75 | 0, 0 → 2, 2 | 1 → — |
| The Projects view: four measures, colored by work type | lqw | 500 → 75 | 2, 2 → 2, 2 | 1 → — |
| The Work types view: four measures, colored by model | all | 500 → 74 | 0, 0 → 2, 2 | 1 → — |
| The Work types view: four measures, colored by model | lqw | 500 → 74 | 2, 2 → 0, 0 | 1 → — |
| Median, mean and P90 per conversation, by project | all | 500 → 38 | 0, 0 → 4, 4 | — → — |
| Median, mean and P90 per conversation, by project | lqw | 500 → 32 | 4, 4 → 0, 0 | — → — |
| Rows by project under a threshold on the By's rows | all | 500 → 38 | 0, 0 → 2, 2 | — → — |
| Rows by project under a threshold on the By's rows | lqw | 500 → 38 | 4, 4 → 2, 2 | — → — |
| Rows by project under a condition on each conversation | all | 500 → 38 | 0, 0 → 2, 2 | 1 → 2 |
| Rows by project under a condition on each conversation | lqw | 500 → 38 | 2, 2 → 2, 2 | 1 → 1 |
| The attributes' counts (By's panel), a task | all | not kept → 272 | 0, 0 → 0, 0 | 1 → — |
| The attributes' counts (By's panel), a task | lqw | not kept → 272 | 4, 4 → 0, 0 | 1 → — |
| The quick filters' counts and amounts, an each-item one among them, a task | all | 500 → 149 | 0, 0 → 0, 0 | 1 → 2 |
| The quick filters' counts and amounts, an each-item one among them, a task | lqw | 500 → 149 | 4, 4 → 0, 0 | 1 → 1 |
| An attribute's values for a filter's pane: the calls | all | 500 → 18 | 0, 0 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the calls | lqw | 500 → 18 | 2, 2 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the conversations | all | 500 → 22 | 0, 0 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the conversations | lqw | 500 → 22 | 2, 2 → 2, 2 | — → — |
| Over time by local day, colored by model | all | 500 → 29 | 0, 0 → 2, 2 | — → — |
| Over time by local day, colored by model | lqw | 500 → 29 | 2, 2 → 0, 0 | — → — |
| Over time by local weekday, colored by model | all | 500 → 29 | 0, 0 → 2, 2 | — → — |
| Over time by local weekday, colored by model | lqw | 500 → 29 | 2, 2 → 0, 0 | — → — |
| Over time by local hour, colored by model | all | 500 → 29 | 0, 0 → 2, 2 | — → — |
| Over time by local hour, colored by model | lqw | 500 → 29 | 2, 2 → 0, 0 | — → — |
| Where the week went: by quota week, with the overhead, colored by source | all | 500 → 30 | 0, 0 → 2, 2 | 1 → — |
| Where the week went: by quota week, with the overhead, colored by source | l8 | 500 → 30 | 0, 0 → 2, 2 | 1 → — |
| In order: each Pilot session's cost by its start, with its band | all | 500 → 24 | 0, 0 → 4, 4 | — → — |
| In order: each Pilot session's cost by its start, with its band | lqw | 500 → 24 | 4, 4 → 0, 0 | — → — |
| The events strip of the series by day | all | not kept → 41 | 0, 0 → 4, 4 | — → — |
| The events strip of the series by day | lqw | not kept → 41 | 2, 2 → 2, 2 | — → — |
| The lanes by project | all | 500 → 266 | 0, 0 → 12, 12 | — → — |
| The lanes by project | lqw | 500 → 265 | 10, 10 → 8, 8 | — → — |
| The lanes by conversation | all | 500 → 250 | 0, 0 → 8, 8 | — → — |
| The lanes by conversation | lqw | 500 → 249 | 10, 10 → 2, 2 | — → — |
| The items: the conversations of the rows a threshold keeps | all | 500 → 83 | 0, 0 → 4, 4 | — → — |
| The items: the conversations of the rows a threshold keeps | lqw | 500 → 83 | 6, 6 → 4, 4 | — → — |
| A conversation's calls: the longest thread's | all | 500 → 228 | 0, 0 → 0, 0 | — → — |
| A conversation's calls: the longest thread's | lqw | 500 → 228 | 0, 0 → 0, 0 | — → — |
| Rows by the widest kind of work: its units, their measure and the cost | all | 500 → 22 | 0, 0 → 2, 2 | — → — |
| Rows by the widest kind of work: its units, their measure and the cost | lqw | 500 → 22 | 2, 2 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | all | 500 → 46 | 0, 0 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | lqw | 500 → 46 | 2, 2 → 2, 2 | — → — |
| Rows by a unit's role, with the share of work done again | all | 500 → 14 | 0, 0 → 2, 2 | — → — |
| Rows by a unit's role, with the share of work done again | lqw | 500 → 14 | 2, 2 → 0, 0 | — → — |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | all | 500 → 22 | 0, 0 → 2, 2 | — → — |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 500 → 22 | 4, 4 → 4, 4 | — → — |
| In order: each errand by its start, its conversations as dots, each with its role | all | 500 → 16 | 0, 0 → 2, 2 | — → — |
| In order: each errand by its start, its conversations as dots, each with its role | lqw | 500 → 16 | 8, 8 → 0, 0 | — → — |
| The lanes by conversation, their runs colored by model | all | 500 → 250 | 0, 0 → 6, 6 | — → — |
| The lanes by conversation, their runs colored by model | lqw | 500 → 249 | 10, 10 → 2, 2 | — → — |
| Pilot's inventory with what it hands the labeller, a collector's call | all | not kept → — | 0, 0 → 0, 0 | 1,753 → 1,753 |

At three million:

| Part | Range | Widest union, bytes, before → after | Workers planned, launched, before → after | Most loops of a sub-select, before → after |
|---|---|---|---|---|
| Rows by project, five measures | all | 500 → 71 | 0, 0 → 2, 2 | 2,399,477 → — |
| Rows by project, five measures | lqw | 500 → 71 | 2, 2 → 2, 2 | 52,194 → — |
| The Projects view: four measures, colored by work type | all | 500 → 76 | 0, 0 → 2, 2 | 2,399,477 → — |
| The Projects view: four measures, colored by work type | lqw | 500 → 76 | 2, 2 → 2, 2 | 52,194 → — |
| The Work types view: four measures, colored by model | all | 500 → 77 | 0, 0 → 2, 2 | 2,399,477 → — |
| The Work types view: four measures, colored by model | lqw | 500 → 77 | 2, 2 → 2, 2 | 52,194 → — |
| Median, mean and P90 per conversation, by project | all | 500 → 39 | 0, 0 → 4, 4 | — → — |
| Median, mean and P90 per conversation, by project | lqw | 500 → 39 | 4, 4 → 4, 4 | — → — |
| Rows by project under a threshold on the By's rows | all | 500 → 39 | 0, 0 → 2, 2 | — → — |
| Rows by project under a threshold on the By's rows | lqw | 500 → 39 | 4, 4 → 2, 2 | — → — |
| Rows by project under a condition on each conversation | all | 500 → 39 | 0, 0 → 2, 2 | 1 → 2 |
| Rows by project under a condition on each conversation | lqw | 500 → 39 | 2, 2 → 2, 2 | 1 → 2 |
| The attributes' counts (By's panel), a task | all | refused → 272 | refused → 0, 0 | refused → — |
| The attributes' counts (By's panel), a task | lqw | not kept → 272 | 4, 4 → 0, 0 | 52,194 → — |
| The quick filters' counts and amounts, an each-item one among them, a task | all | 500 → 149 | 0, 0 → 0, 0 | 1 → 2 |
| The quick filters' counts and amounts, an each-item one among them, a task | lqw | 500 → 149 | 4, 4 → 0, 0 | 1 → 2 |
| An attribute's values for a filter's pane: the calls | all | 500 → 19 | 0, 0 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the calls | lqw | 500 → 19 | 2, 2 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the conversations | all | 500 → 23 | 0, 0 → 2, 2 | — → — |
| An attribute's values for a filter's pane: the conversations | lqw | 500 → 23 | 2, 2 → 2, 2 | — → — |
| Over time by local day, colored by model | all | 500 → 54 | 0, 0 → 4, 4 | — → — |
| Over time by local day, colored by model | lqw | 500 → 54 | 2, 2 → 2, 2 | — → — |
| Over time by local weekday, colored by model | all | 500 → 32 | 0, 0 → 2, 2 | — → — |
| Over time by local weekday, colored by model | lqw | 500 → 32 | 2, 2 → 0, 0 | — → — |
| Over time by local hour, colored by model | all | 500 → 32 | 0, 0 → 2, 2 | — → — |
| Over time by local hour, colored by model | lqw | 500 → 32 | 2, 2 → 0, 0 | — → — |
| Where the week went: by quota week, with the overhead, colored by source | all | 500 → 54 | 0, 0 → 4, 4 | 2,399,477 → — |
| Where the week went: by quota week, with the overhead, colored by source | l8 | 500 → 54 | 0, 0 → 4, 4 | 352,404 → — |
| In order: each Pilot session's cost by its start, with its band | all | 500 → 54 | 0, 0 → 6, 6 | — → — |
| In order: each Pilot session's cost by its start, with its band | lqw | 500 → 54 | 4, 4 → 6, 6 | — → — |
| The events strip of the series by day | all | not kept → 41 | 0, 0 → 6, 6 | — → — |
| The events strip of the series by day | lqw | not kept → 41 | 2, 2 → 5, 5 | — → — |
| The lanes by project | all | 500 → 269 | 0, 0 → 14, 14 | — → — |
| The lanes by project | lqw | 500 → 269 | 10, 10 → 13, 13 | — → — |
| The lanes by conversation | all | 500 → 253 | 0, 0 → 8, 8 | — → — |
| The lanes by conversation | lqw | 500 → 253 | 10, 10 → 6, 6 | — → — |
| The items: the conversations of the rows a threshold keeps | all | 500 → 84 | 0, 0 → 4, 4 | — → — |
| The items: the conversations of the rows a threshold keeps | lqw | 500 → 84 | 6, 6 → 4, 4 | — → — |
| A conversation's calls: the longest thread's | all | 500 → 230 | 0, 0 → 0, 0 | — → — |
| A conversation's calls: the longest thread's | lqw | 500 → 230 | 0, 0 → 0, 0 | — → — |
| Rows by the widest kind of work: its units, their measure and the cost | all | 500 → 23 | 0, 0 → 2, 2 | — → — |
| Rows by the widest kind of work: its units, their measure and the cost | lqw | 500 → 23 | 2, 2 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | all | 500 → 47 | 0, 0 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | lqw | 500 → 47 | 2, 2 → 2, 2 | — → — |
| Rows by a unit's role, with the share of work done again | all | 500 → 15 | 0, 0 → 2, 2 | — → — |
| Rows by a unit's role, with the share of work done again | lqw | 500 → 15 | 2, 2 → 2, 2 | — → — |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | all | 500 → 54 | 0, 0 → 6, 6 | — → — |
| In order: each leg by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 500 → 54 | 4, 4 → 8, 8 | — → — |
| In order: each errand by its start, its conversations as dots, each with its role | all | 500 → 54 | 0, 0 → 7, 7 | — → — |
| In order: each errand by its start, its conversations as dots, each with its role | lqw | 500 → 54 | 8, 8 → 6, 6 | — → — |
| The lanes by conversation, their runs colored by model | all | 500 → 253 | 0, 0 → 6, 6 | — → — |
| The lanes by conversation, their runs colored by model | lqw | 500 → 253 | 10, 10 → 6, 6 | — → — |
| Pilot's inventory with what it hands the labeller, a collector's call | all | not kept → — | 0, 0 → 0, 0 | 28,447 → 28,447 |

## Rows by project beside PostgreSQL's own read

Over all time at three million Calls the rows by project take 1,673 ms, against 9,336 ms before
and against PostgreSQL's own read over the same four joins with a plain `GROUP BY`, 1,140 ms on
three cores and 2,340 ms on one (`research/dashboard-speed/findings.md` in the spec repository).
The engine's read plans two workers, three processes, as PostgreSQL's three-core read did; the
rest is the engine's own measures and the joins its sets resolve.

## The burst

The Projects view over all time, read by one to four clients at once. Each read now takes the
instance's three CPUs, its two workers and itself, so reads at once share them: two at once take
about twice to two and a half times what one takes. Four at once take 2.2 s at production's size, less than one alone
before, and 7.0 s at three million, where one alone took 12.6 s before.

| At once | 740,063 before, ms | 740,063 after, ms | 2,982,086 before, ms | 2,982,086 after, ms |
|---:|---|---|---|---|
| 1 | each 2,422 to 2,422, all 2,423 | each 583 to 583, all 584 | each 12,562 to 12,562, all 12,562 | each 1,693 to 1,693, all 1,693 |
| 2 | each 2,472 to 2,669, all 2,670 | each 832 to 1,077, all 1,079 | each 26,934 to 28,277, all 28,278 | each 4,207 to 4,235, all 4,241 |
| 3 | each 2,498 to 4,938, all 4,940 | each 912 to 1,468, all 1,478 | each 19,736 to 33,468, all 33,469 | each 3,111 to 4,810, all 4,815 |
| 4 | each 2,738 to 5,660, all 5,662 | each 1,113 to 2,198, all 2,201 | each 22,129 to 43,891, all 43,895 | each 3,145 to 7,016, all 7,023 |

## One walk

The collector's walk ends every 30 s on both stages, and one that published something sends the
walk's event to every person's connections. On it a page with the dashboard open reads again,
once, what its view in view shows (`frontend/tests/dashboard/walk-reads.spec.ts`): the view's
rows, the quick filters' counts and amounts, a task, and while a filter's pane is open its
values. It reads nothing of a view tab out of sight until that tab shows, nothing while the
browser page is hidden until it shows, no By's counts, no label and no normal form. The server
keeps no answer, so each person with the dashboard open reads as much again. The record sets no
bar for a walk (D288): F154.9's two seconds is an answer's.

One walk for one page, each view's rows and the quick filters' counts as each was timed alone,
and their share of the walk's 30 s:

| The view | Range | 740,063 before: rows + counts, ms, of 30 s | 740,063 after: rows + counts, ms, of 30 s | 2,982,086 before: rows + counts, ms, of 30 s | 2,982,086 after: rows + counts, ms, of 30 s |
|---|---|---|---|---|---|
| Rows by project, five measures | all | 1,613 + 4,561 = 6,174, 21% | 464 + 3,581 = 4,045, 13% | 9,336 + 24,584 = 33,920, 113% | 1,673 + 25,514 = 27,187, 91% |
| Rows by project, five measures | lqw | 128 + 2,315 = 2,443, 8% | 78 + 1,059 = 1,137, 4% | 441 + 14,770 = 15,211, 51% | 130 + 17,058 = 17,188, 57% |
| The Projects view: four measures, colored by work type | all | 2,446 + 4,561 = 7,007, 23% | 622 + 3,581 = 4,203, 14% | 12,860 + 24,584 = 37,444, 125% | 1,592 + 25,514 = 27,106, 90% |
| The Projects view: four measures, colored by work type | lqw | 158 + 2,315 = 2,473, 8% | 89 + 1,059 = 1,148, 4% | 513 + 14,770 = 15,283, 51% | 141 + 17,058 = 17,199, 57% |
| The Work types view: four measures, colored by model | all | 2,056 + 4,561 = 6,617, 22% | 834 + 3,581 = 4,415, 15% | 11,657 + 24,584 = 36,241, 121% | 1,391 + 25,514 = 26,905, 90% |
| The Work types view: four measures, colored by model | lqw | 126 + 2,315 = 2,441, 8% | 59 + 1,059 = 1,118, 4% | 483 + 14,770 = 15,253, 51% | 96 + 17,058 = 17,154, 57% |
| Median, mean and P90 per conversation, by project | all | 2,338 + 4,561 = 6,899, 23% | 837 + 3,581 = 4,418, 15% | 14,021 + 24,584 = 38,605, 129% | 3,561 + 25,514 = 29,075, 97% |
| Median, mean and P90 per conversation, by project | lqw | 192 + 2,315 = 2,507, 8% | 142 + 1,059 = 1,201, 4% | 702 + 14,770 = 15,472, 52% | 212 + 17,058 = 17,270, 58% |
| Rows by project under a threshold on the By's rows | all | 1,873 + 4,561 = 6,434, 21% | 323 + 3,581 = 3,904, 13% | 8,401 + 24,584 = 32,985, 110% | 1,259 + 25,514 = 26,773, 89% |
| Rows by project under a threshold on the By's rows | lqw | 182 + 2,315 = 2,497, 8% | 73 + 1,059 = 1,132, 4% | 797 + 14,770 = 15,567, 52% | 158 + 17,058 = 17,216, 57% |
| Rows by project under a condition on each conversation | all | 1,716 + 4,561 = 6,277, 21% | 1,138 + 3,581 = 4,719, 16% | 8,329 + 24,584 = 32,913, 110% | 4,572 + 25,514 = 30,086, 100% |
| Rows by project under a condition on each conversation | lqw | 824 + 2,315 = 3,139, 10% | 258 + 1,059 = 1,317, 4% | 4,493 + 14,770 = 19,263, 64% | 1,923 + 17,058 = 18,981, 63% |

The rows and the counts' task are read side by side. A count task's reads run on one process, a
view's at the cluster's workers, and the count tasks hold at most one of the engine's two
statements at once, so the view's read always has one. The quick filters' counts are most of
every sum: 3.6 s over all time at production's size and 25.5 s at three million. Over a quota
week at three million they take 17.1 s, against 14.8 s before, their statements no longer given
workers. Over all time at three million a walk's reads take nearly as long as the walk. A read the
page cancels, as a change of state supersedes it, stops its statement on the server, and so does a
count's task the page cancels.
Where the week went, an Over time view, is drawn as its rows until its series is; its rows were
not timed.

An open filter's pane adds its values:

| An open filter's pane | Range | 740,063 before, ms | 740,063 after, ms | 2,982,086 before, ms | 2,982,086 after, ms |
|---|---|---:|---:|---:|---:|
| An attribute's values for a filter's pane: the calls | all | 2,318 | 1,503 | 11,102 | 16,565 |
| An attribute's values for a filter's pane: the calls | lqw | 112 | 91 | 446 | 142 |
| An attribute's values for a filter's pane: the conversations | all | 818 | 304 | 4,588 | 1,570 |
| An attribute's values for a filter's pane: the conversations | lqw | 88 | 52 | 402 | 78 |

## The parts slice 055 changed

Slice 055 changed what these parts ask or what they answer, so they alone were timed again,
before it and after it, on a copy of production's record taken on 2026-12-23, 854,900 Calls, and
on the history as it stood. Nine of them had never been timed: the rows by conversation and by
call, a color of conversations, a pane searched by a name, a list of calls, the projects as dots,
a series that reads no Call, a unit's digest and a conversation in the reader, its reading left
out. Both engines read the record at revision `0075`, at one instant and at the same thresholds.

- **In turns.** The instance's node has three cores, which other pods share, and by the hour a
  part nothing had touched took up to twice as long. So each part was read on both engines in one
  sitting: once on each to warm, then before, after, after, before, before, after, the median of
  each engine's three taken. A row's two times are of the same minutes and are to be compared;
  against another row, or against the tables above, a time may be half as much again too long.
- **Two parts not in turns.** At three million the lanes by project and the rows by call, both
  over all time, were read once on each engine, some hours apart; their two times are not to be
  compared to the second.
- **On the copy** the same holds as above: a restore writes it dense, 2.55 GiB and 441 bytes a
  Call where production holds 3.05 GiB and 900.

Regenerate the tables with
`uv run python -m tools.timing.report tools/timing/results/series_items/production/before.json tools/timing/results/series_items/production/after.json tools/timing/results/series_items/3000000/before.json tools/timing/results/series_items/3000000/after.json --copy tools/timing/results/series_items/production/copy.json`.

### Their record on disk

| | 854,900 calls | 2,982,086 calls |
|---|---:|---:|
| calls | 854,900 | 2,982,086 |
| transcripts | 28,290 | 107,174 |
| launches | 18,843 | 78,290 |
| tool_calls | 1,032,976 | 3,043,541 |
| events | 2,279 | 32,667 |
| compactions | 168 | 27,245 |
| sessions | 3,173 | 28,447 |
| turns | 3,653 | 37,454 |
| work_units | 15,895 | 26,675 |
| segments | 233,261 | 1,790,826 |
| On disk | 3.05 GiB, 30% of 10 Gi, production's own | 2.90 GiB, 29% of 10 Gi |
| A Call's bytes, `calls` with its indexes | 900, production's own | 528 |
| Calls from | 2026-01-09 | 2026-01-01 |

Production grew by 114,837 Calls and 0.88 GiB in the 20 days since the copy before. Little of that
is Calls: `calls` with its indexes grew by 0.03 GiB, and the copy's largest table is now
`session_records`, 1.36 GiB.

### Each part they are

| Part | Range | 854,900 before, ms | 854,900 after, ms | 2,982,086 before, ms | 2,982,086 after, ms | Answer after | Passes 2 s at, before → after | Slowest statement after at 2,982,086, ms | Gone to disk after at 2,982,086 |
|---|---|---:|---:|---:|---:|---|---|---:|---|
| Rows by project, five measures | all | 619 | 829 | 1,802 | 1,955 | moved at 854,900; moved at 2,982,086 | 3,300,000 → 3,100,000 | 2,386 | none |
| Rows by project, five measures | lqw | 124 | 191 | 142 | 202 | moved at 854,900; moved at 2,982,086 | beyond → beyond | 150 | none |
| The Projects view: four measures, colored by work type | all | 1,337 | 1,656 | 1,520 | 1,798 | moved at 854,900; moved at 2,982,086 | 8,500,000 → 6,000,000 | 2,311 | none |
| The Projects view: four measures, colored by work type | lqw | 176 | 188 | 168 | 244 | moved at 854,900; moved at 2,982,086 | — → beyond | 186 | none |
| Median, mean and P90 per conversation, by project | all | 1,430 | 1,542 | 3,511 | 3,583 | moved at 854,900; moved at 2,982,086 | 1,440,000 → 1,330,000 | 2,764 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Median, mean and P90 per conversation, by project | lqw | 169 | 243 | 325 | 319 | moved at 854,900; moved at 2,982,086 | 25,900,000 → beyond | 240 | none |
| Rows by project under a threshold on the By's rows | all | 440 | 587 | 1,544 | 1,683 | moved at 854,900; moved at 2,982,086 | 3,900,000 → 3,600,000 | 2,708 | none |
| Rows by project under a threshold on the By's rows | lqw | 89 | 154 | 157 | 257 | moved at 854,900; moved at 2,982,086 | beyond → beyond | 314 | none |
| Rows by project under a condition on each conversation | all | 1,960 | 1,749 | 4,579 | 4,652 | moved at 854,900; moved at 2,982,086 | 890,000 → 1,040,000 | 6,370 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Rows by project under a condition on each conversation | lqw | 629 | 622 | 1,941 | 2,000 | moved at 854,900; moved at 2,982,086 | 3,100,000 → 2,980,000 | 2,467 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| An attribute's values for a filter's pane: the conversations | all | 384 | 288 | 1,440 | 903 | moved at 854,900; moved at 2,982,086 | 4,100,000 → 6,800,000 | 1,247 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker; WindowAgg stored on disk |
| An attribute's values for a filter's pane: the conversations | lqw | 73 | 67 | 67 | 49 | moved at 854,900; moved at 2,982,086 | — → — | 39 | none |
| In order: each Pilot session's cost by its start, with its band | all | 1,227 | 1,271 | 3,190 | 3,152 | moved at 854,900; moved at 2,982,086 | 1,690,000 → 1,680,000 | 1,698 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each Pilot session's cost by its start, with its band | lqw | 707 | 747 | 1,453 | 1,534 | moved at 854,900; moved at 2,982,086 | 4,500,000 → 4,200,000 | 1,627 | Hash in 2 batches; Sort to disk |
| The lanes by project | all | 15,536 | 14,956 | 98,701 | 104,451 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 43,770 | CTE Scan stored on disk; Hash in 16 batches; Sort to disk; Sort to disk in a worker |
| The lanes by project | lqw | 985 | 1,008 | 2,072 | 2,253 | moved at 854,900; moved at 2,982,086 | 2,840,000 → 2,550,000 | 830 | CTE Scan stored on disk |
| The lanes by conversation | all | 1,866 | 2,434 | 5,268 | 6,099 | moved at 854,900; moved at 2,982,086 | 940,000 → below 854,900 | 2,770 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| The lanes by conversation | lqw | 371 | 400 | 555 | 594 | moved at 854,900; moved at 2,982,086 | 19,700,000 → 18,400,000 | 239 | none |
| The items: the conversations of the rows a threshold keeps | all | 1,497 | 1,267 | 3,948 | 4,658 | moved at 854,900; moved at 2,982,086 | 1,290,000 → 1,310,000 | 3,376 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker; WindowAgg stored on disk |
| The items: the conversations of the rows a threshold keeps | lqw | 310 | 275 | 345 | 365 | moved at 854,900; moved at 2,982,086 | beyond → beyond | 178 | none |
| A conversation's calls: the longest thread's | all | 246 | 389 | 149 | 250 | moved at 854,900; moved at 2,982,086 | — → — | 22 | none |
| A conversation's calls: the longest thread's | lqw | 212 | 316 | 151 | 194 | moved at 854,900; moved at 2,982,086 | — → — | 21 | none |
| Rows by project, colored by the widest kind of work | all | 1,321 | 1,252 | 2,957 | 4,001 | moved at 854,900; moved at 2,982,086 | 1,740,000 → 1,430,000 | 4,503 | Sort to disk; Sort to disk in a worker |
| Rows by project, colored by the widest kind of work | lqw | 198 | 238 | 185 | 237 | moved at 854,900; moved at 2,982,086 | — → — | 300 | none |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | all | 1,616 | 1,527 | 2,957 | 2,858 | moved at 854,900; moved at 2,982,086 | 1,460,000 → 1,610,000 | 1,679 | Hash in 2 batches; Sort to disk |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 749 | 850 | 1,652 | 1,564 | moved at 854,900; moved at 2,982,086 | 3,800,000 → 4,300,000 | 1,657 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | all | 9,145 | 6,284 | 17,084 | 13,193 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 6,851 | Aggregate (Hashed) to disk; Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | lqw | 1,146 | 1,056 | 2,056 | 1,915 | moved at 854,900; moved at 2,982,086 | 2,850,000 → 3,200,000 | 1,759 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| The lanes by conversation, their runs colored by model | all | 3,026 | 3,097 | 6,946 | 8,377 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 2,991 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| The lanes by conversation, their runs colored by model | lqw | 320 | 313 | 832 | 762 | moved at 854,900; moved at 2,982,086 | 7,800,000 → 8,800,000 | 286 | none |
| Rows by conversation, each with its name | all | 1,376 | 1,896 | 5,459 | 6,438 | moved at 854,900; moved at 2,982,086 | 1,180,000 → 900,000 | 3,136 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Rows by conversation, each with its name | lqw | 96 | 130 | 220 | 246 | moved at 854,900; moved at 2,982,086 | beyond → beyond | 102 | none |
| Rows by call, each with its conversation | all | 19,073 | 22,018 | 72,023 | 73,172 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 24,511 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Rows by call, each with its conversation | lqw | 1,206 | 1,398 | 2,122 | 2,512 | moved at 854,900; moved at 2,982,086 | 2,700,000 → 2,000,000 | 185 | Aggregate (Hashed) to disk; Sort to disk |
| Rows by project, colored by conversation | all | 1,994 | 1,770 | 5,085 | 6,261 | moved at 854,900; moved at 2,982,086 | 860,000 → 960,000 | 4,093 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| Rows by project, colored by conversation | lqw | 137 | 194 | 338 | 356 | moved at 854,900; moved at 2,982,086 | 20,500,000 → 24,400,000 | 219 | none |
| An attribute's values for a filter's pane: the conversations, searched by their names | all | 369 | 414 | 1,630 | 1,527 | moved at 854,900; moved at 2,982,086 | 3,600,000 → 3,900,000 | 1,801 | Aggregate (Hashed) to disk; CTE Scan stored on disk; Sort to disk; Sort to disk in a worker |
| An attribute's values for a filter's pane: the conversations, searched by their names | lqw | 61 | 74 | 113 | 110 | moved at 854,900; moved at 2,982,086 | beyond → beyond | 76 | none |
| The items: the calls of the rows a threshold keeps | all | 2,153 | 2,159 | 9,359 | 5,315 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 5,116 | none |
| The items: the calls of the rows a threshold keeps | lqw | 571 | 632 | 785 | 1,033 | moved at 854,900; moved at 2,982,086 | 15,100,000 → 8,100,000 | 245 | Sort to disk; Sort to disk in a worker |
| Over time by local day, each project's cost as a dot | all | 2,206 | 2,364 | 7,790 | 7,378 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 3,249 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| Over time by local day, each project's cost as a dot | lqw | 1,135 | 1,316 | 2,150 | 2,123 | moved at 854,900; moved at 2,982,086 | 2,670,000 → 2,660,000 | 2,324 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| Over time by local day, the turns' time, which reads no call, colored by model | all | 588 | 1,109 | 2,009 | 3,376 | moved at 854,900; moved at 2,982,086 | 2,970,000 → 1,690,000 | 1,972 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| Over time by local day, the turns' time, which reads no call, colored by model | lqw | 626 | 686 | 1,375 | 1,532 | moved at 854,900; moved at 2,982,086 | 4,800,000 → 4,200,000 | 1,846 | Hash in 2 batches; Sort to disk; Sort to disk in a worker |
| The digest of a unit in a role, its parts its conversations: the one with the most | all | 8,477 | 9,396 | 28,830 | 29,702 | moved at 854,900; moved at 2,982,086 | below 854,900 → below 854,900 | 4,248 | Aggregate (Hashed) to disk; Sort to disk; Sort to disk in a worker |
| A conversation in the reader, its reading left out: the longest thread's | all | 30 | 56 | 33 | 53 | moved at 854,900; moved at 2,982,086 | beyond → — | 1 | none |

What the slice added costs, by part:

- **What a project's row opens**, one read more in every view By project: 50 ms on the copy and 130
  ms at three million over all time, 40 to 50 ms over a quota week, and 0.4 s over half a year at
  three million, where the window's Calls are most of the record's. As first written it took up to
  0.5 s over a quota week there. The Projects view over all time takes 1.8 s there against 1.5 s
  before.
- **A conversation's name**, read from the work it ran: over all time the rows by conversation take
  0.5 s more on the copy and 1.0 s at three million, the lanes by conversation 0.6 and 0.8 s, and a
  color of conversations 1.2 s more at three million. A pane of the conversations is no slower, its
  names read after its limit.
- **A series that reads no Call, colored**, reads every Call once to color its points: over all time
  it takes 1.7 to 1.9 times what it did, and passes two seconds at about 1,690,000 Calls where it
  passed them at about 3,000,000. Over a quota week it reads that week's Calls alone, a cost below
  what the timing tells apart. The points keep their color over all time at that price, as ruled.
- **A list of calls** is counted by a read of its own and joins what it shows after its limit: over
  all time 5.3 s at three million against 9.4 s. Over a quota week the two thousand calls it answers
  take up to a third longer, most of the growth in the process, which writes more columns for each.
- **The dots of a unit's conversations** over all time take 0.7 times what they did.
- **The reader** has four short reads more, by index: 13 to 20 ms.

### The names of Pilot's two orders

Those timings done, slice 055 gave the points of Pilot's own two orders, its sessions as created and
its turns as sent, the names their rows have, read with each Call. Pilot sessions' In order part was read
with those names and without them, and the same view by Pilot turn, on both records at the instant
above: two rounds of five reads each, in turns, the median of the ten.

| Range | View | 854,900 without, ms | 854,900 with, ms | 2,982,086 without, ms | 2,982,086 with, ms |
|---|---|---:|---:|---:|---:|
| all | Each Pilot session's cost by its start | 1,022 | 1,199 | 3,350 | 3,727 |
| all | Each Pilot turn's cost by its start | 1,072 | 1,176 | 3,316 | 3,392 |
| lqw | Each Pilot session's cost by its start | 618 | 636 | 1,587 | 1,564 |
| lqw | Each Pilot turn's cost by its start | 606 | 662 | 1,692 | 1,685 |

Over a quota week the names cost less than the part's own spread. Over all time the view by Pilot
session passes two seconds at 1,530,000 Calls, where it passed them at 1,750,000 without them.

### Their answers compared

Every answer moved, each for what the slice changed on purpose, read part by part against the one
before on both records:

- each row, lane and point says what a click on it opens, and a Call's row its conversation;
- a main conversation is named by the work it ran, and a search by name finds it by that name;
- a series says how many points and dots there are in all, colors each point by its largest
  value, and, where it is cut, holds the latest points and dots, with the band, the medians, the
  outliers and the markers of those;
- the items and the calls have the columns and the names the drawer shows;
- the reader names its conversation and the one that started it;
- a unit's digest gives its addresses under its project.

No figure of a row, of a lane or of a series that is not cut moved. The statements rewritten
after that reading, to bring back what the slice had slowed, each answer as they did before they
were rewritten, on both records.

### Their plans

On the copy:

| Part | Range | Widest union, bytes, before → after | Workers planned, launched, before → after | Most loops of a sub-select, before → after |
|---|---|---|---|---|
| Rows by project, five measures | all | 70 → 70 | 2, 2 → 2, 2 | — → — |
| Rows by project, five measures | lqw | 70 → 70 | 2, 2 → 2, 2 | — → — |
| The Projects view: four measures, colored by work type | all | 75 → 75 | 2, 2 → 2, 2 | — → — |
| The Projects view: four measures, colored by work type | lqw | 75 → 75 | 2, 2 → 2, 2 | — → — |
| Median, mean and P90 per conversation, by project | all | 38 → 38 | 4, 4 → 4, 4 | — → — |
| Median, mean and P90 per conversation, by project | lqw | 32 → 32 | 2, 2 → 2, 2 | — → — |
| Rows by project under a threshold on the By's rows | all | 38 → 38 | 2, 2 → 2, 2 | — → — |
| Rows by project under a threshold on the By's rows | lqw | 38 → 38 | 2, 2 → 2, 2 | — → — |
| Rows by project under a condition on each conversation | all | 38 → 38 | 2, 2 → 2, 2 | 2 → 2 |
| Rows by project under a condition on each conversation | lqw | 38 → 38 | 2, 2 → 2, 2 | 2 → 2 |
| An attribute's values for a filter's pane: the conversations | all | 22 → 22 | 2, 2 → 2, 2 | — → 200 |
| An attribute's values for a filter's pane: the conversations | lqw | 22 → 22 | 2, 2 → 0, 0 | — → 200 |
| In order: each Pilot session's cost by its start, with its band | all | 53 → 53 | 6, 6 → 6, 6 | 2,889 → 2,889 |
| In order: each Pilot session's cost by its start, with its band | lqw | 53 → 53 | 2, 2 → 2, 2 | 268 → 268 |
| The lanes by project | all | 266 → 266 | 12, 12 → 12, 12 | — → — |
| The lanes by project | lqw | 265 → 265 | 8, 8 → 8, 8 | — → — |
| The lanes by conversation | all | 250 → 250 | 8, 8 → 8, 8 | — → 27,760 |
| The lanes by conversation | lqw | 249 → 249 | 2, 2 → 2, 2 | — → 754 |
| The items: the conversations of the rows a threshold keeps | all | 83 → 91 | 4, 4 → 4, 4 | — → 2,000 |
| The items: the conversations of the rows a threshold keeps | lqw | 83 → 91 | 4, 4 → 4, 4 | — → 331 |
| A conversation's calls: the longest thread's | all | 228 → 228 | 0, 0 → 1, 1 | — → — |
| A conversation's calls: the longest thread's | lqw | 228 → 228 | 0, 0 → 1, 1 | — → — |
| Rows by project, colored by the widest kind of work | all | 46 → 46 | 2, 2 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | lqw | 46 → 46 | 2, 2 → 2, 2 | — → — |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | all | 53 → 53 | 4, 4 → 4, 4 | — → — |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 53 → 53 | 6, 6 → 6, 6 | — → — |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | all | 53 → 53 | 6, 6 → 8, 8 | — → 4,015 |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | lqw | 53 → 53 | 4, 4 → 4, 4 | — → 337 |
| The lanes by conversation, their runs colored by model | all | 250 → 250 | 6, 6 → 6, 6 | — → 27,808 |
| The lanes by conversation, their runs colored by model | lqw | 249 → 249 | 2, 2 → 2, 2 | — → 754 |
| Rows by conversation, each with its name | all | 22 → 22 | 2, 2 → 2, 2 | — → 27,760 |
| Rows by conversation, each with its name | lqw | 22 → 22 | 0, 0 → 0, 0 | — → 754 |
| Rows by call, each with its conversation | all | 26 → 42 | 2, 2 → 2, 2 | — → — |
| Rows by call, each with its conversation | lqw | 26 → 42 | 0, 0 → 0, 0 | — → — |
| Rows by project, colored by conversation | all | 38 → 38 | 2, 2 → 2, 2 | — → 27,771 |
| Rows by project, colored by conversation | lqw | 38 → 38 | 2, 2 → 0, 0 | — → 754 |
| An attribute's values for a filter's pane: the conversations, searched by their names | all | 22 → 22 | 2, 2 → 2, 2 | — → 2,455 |
| An attribute's values for a filter's pane: the conversations, searched by their names | lqw | 22 → 22 | 2, 2 → 2, 2 | — → 754 |
| The items: the calls of the rows a threshold keeps | all | 159 → 176 | 2, 2 → 7, 7 | — → 99 |
| The items: the calls of the rows a threshold keeps | lqw | 159 → 176 | 2, 2 → 5, 5 | — → 45 |
| Over time by local day, each project's cost as a dot | all | 54 → 54 | 8, 8 → 8, 8 | — → — |
| Over time by local day, each project's cost as a dot | lqw | 54 → 54 | 4, 4 → 4, 4 | — → — |
| Over time by local day, the turns' time, which reads no call, colored by model | all | 53 → 53 | 2, 2 → 4, 4 | — → — |
| Over time by local day, the turns' time, which reads no call, colored by model | lqw | 53 → 53 | 2, 2 → 2, 2 | — → — |
| The digest of a unit in a role, its parts its conversations: the one with the most | all | 59 → 59 | 25, 25 → 25, 25 | 1 → 27,760 |
| A conversation in the reader, its reading left out: the longest thread's | all | — → — | 0, 0 → 0, 0 | — → 1 |

At three million:

| Part | Range | Widest union, bytes, before → after | Workers planned, launched, before → after | Most loops of a sub-select, before → after |
|---|---|---|---|---|
| Rows by project, five measures | all | 71 → 71 | 2, 2 → 2, 2 | — → — |
| Rows by project, five measures | lqw | 71 → 71 | 2, 2 → 2, 2 | — → — |
| The Projects view: four measures, colored by work type | all | 76 → 76 | 2, 2 → 2, 2 | — → — |
| The Projects view: four measures, colored by work type | lqw | 76 → 76 | 2, 2 → 2, 2 | — → — |
| Median, mean and P90 per conversation, by project | all | 39 → 39 | 4, 4 → 4, 4 | — → — |
| Median, mean and P90 per conversation, by project | lqw | 39 → 39 | 4, 4 → 4, 4 | — → — |
| Rows by project under a threshold on the By's rows | all | 39 → 39 | 2, 2 → 2, 2 | — → — |
| Rows by project under a threshold on the By's rows | lqw | 39 → 39 | 2, 2 → 2, 2 | — → — |
| Rows by project under a condition on each conversation | all | 39 → 39 | 2, 2 → 2, 2 | 2 → 2 |
| Rows by project under a condition on each conversation | lqw | 39 → 39 | 2, 2 → 2, 2 | 2 → 2 |
| An attribute's values for a filter's pane: the conversations | all | 23 → 23 | 2, 2 → 2, 2 | — → 200 |
| An attribute's values for a filter's pane: the conversations | lqw | 23 → 23 | 2, 2 → 2, 2 | — → 200 |
| In order: each Pilot session's cost by its start, with its band | all | 54 → 54 | 6, 6 → 6, 6 | 21,318 → 21,318 |
| In order: each Pilot session's cost by its start, with its band | lqw | 54 → 54 | 6, 6 → 6, 6 | 497 → 497 |
| The lanes by project | all | 269 → 269 | 14, 14 → 14, 14 | — → — |
| The lanes by project | lqw | 269 → 269 | 13, 13 → 13, 13 | — → — |
| The lanes by conversation | all | 253 → 253 | 8, 8 → 8, 8 | — → 107,175 |
| The lanes by conversation | lqw | 253 → 253 | 6, 6 → 6, 6 | — → 2,409 |
| The items: the conversations of the rows a threshold keeps | all | 84 → 92 | 4, 4 → 4, 4 | — → 2,000 |
| The items: the conversations of the rows a threshold keeps | lqw | 84 → 92 | 4, 4 → 4, 4 | — → 1,811 |
| A conversation's calls: the longest thread's | all | 230 → 230 | 0, 0 → 0, 0 | — → — |
| A conversation's calls: the longest thread's | lqw | 230 → 230 | 0, 0 → 0, 0 | — → — |
| Rows by project, colored by the widest kind of work | all | 47 → 47 | 2, 2 → 2, 2 | — → — |
| Rows by project, colored by the widest kind of work | lqw | 47 → 47 | 2, 2 → 2, 2 | — → — |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | all | 54 → 54 | 6, 6 → 6, 6 | — → — |
| In order: each unit of the kind most often in a role, by its start, its outliers judged among its role, with the marker of a role's configuration | lqw | 54 → 54 | 8, 8 → 8, 8 | — → — |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | all | 54 → 54 | 7, 7 → 8, 8 | — → 4,015 |
| In order: each unit of the widest kind of work by its start, its conversations as dots, each with its role | lqw | 54 → 54 | 6, 6 → 8, 8 | — → 595 |
| The lanes by conversation, their runs colored by model | all | 253 → 253 | 6, 6 → 6, 6 | — → 107,175 |
| The lanes by conversation, their runs colored by model | lqw | 253 → 253 | 6, 6 → 6, 6 | — → 2,409 |
| Rows by conversation, each with its name | all | 23 → 23 | 2, 2 → 2, 2 | — → 107,175 |
| Rows by conversation, each with its name | lqw | 23 → 23 | 2, 2 → 2, 2 | — → 2,409 |
| Rows by call, each with its conversation | all | 27 → 43 | 2, 2 → 2, 2 | — → — |
| Rows by call, each with its conversation | lqw | 27 → 43 | 2, 2 → 2, 2 | — → — |
| Rows by project, colored by conversation | all | 39 → 39 | 2, 2 → 2, 2 | — → 107,182 |
| Rows by project, colored by conversation | lqw | 39 → 39 | 2, 2 → 2, 2 | — → 2,416 |
| An attribute's values for a filter's pane: the conversations, searched by their names | all | 23 → 23 | 2, 2 → 2, 2 | — → 12,434 |
| An attribute's values for a filter's pane: the conversations, searched by their names | lqw | 23 → 23 | 2, 2 → 2, 2 | — → 2,409 |
| The items: the calls of the rows a threshold keeps | all | 161 → 171 | 2, 2 → 6, 6 | — → 91 |
| The items: the calls of the rows a threshold keeps | lqw | 161 → 171 | 4, 4 → 6, 6 | — → 91 |
| Over time by local day, each project's cost as a dot | all | 55 → 55 | 8, 8 → 8, 8 | — → — |
| Over time by local day, each project's cost as a dot | lqw | 55 → 55 | 10, 10 → 10, 10 | — → — |
| Over time by local day, the turns' time, which reads no call, colored by model | all | 54 → 54 | 2, 2 → 4, 4 | — → — |
| Over time by local day, the turns' time, which reads no call, colored by model | lqw | 54 → 54 | 2, 2 → 2, 2 | — → — |
| The digest of a unit in a role, its parts its conversations: the one with the most | all | 60 → 60 | 34, 34 → 34, 34 | 1 → 107,175 |
| A conversation in the reader, its reading left out: the longest thread's | all | — → — | 0, 0 → 0, 0 | — → 1 |

## The engine's defaults

- **The timeout bounds a read whole, 45 s**, its wait for a slot and every statement it runs
  sharing one deadline, below the 60 s the proxies in front of `/api/` wait. At three million
  every view's read answers within it but two over all time: the lanes by project, 89 to 104 s,
  which it refuses from about 1.6 million Calls, against 1.12 million before slice 069, and the
  rows by call, 73 s, from about 1.8 million.
- **A count's task is held to it a read at a time.** By's counts read each dimension whose values
  are open in a statement and a read of its own, the rest together. Over all time at three
  million they took 30 statements and 90 s; the slowest, of three groupings, took 43.5 s under
  `EXPLAIN` and wrote 1.84 GB of temporary files, near a read's 45 s and the 2 GB the database
  allows a statement.
- **Two statements at once**, at least two: the count tasks hold one fewer, so that a view's read
  always has one.

## Past two seconds

Every part that passes two seconds below three million Calls, by its last timing, and what its
plans show at three million:

- **Over all time, a view reads every Call**, and those past two seconds below three million add
  a sort or a hashed grouping that goes to disk at `work_mem` 4MB, or several statements over
  every Call. Past them at 854,900 Calls already are the lanes by conversation, 2.4 s, and 3.1 s
  colored by model, the list of calls, 2.2 s, and the projects as dots, 2.4 s. The others pass
  them at:

  | Over all time | Passes 2 s at |
  |---|---:|
  | The rows by conversation | 900,000 |
  | The rows by project, colored by conversation | 960,000 |
  | The rows under a condition on each conversation | 1,040,000 |
  | The items | 1,310,000 |
  | The medians | 1,330,000 |
  | A kind of work as a color | 1,430,000 |
  | Each In order view | 1,530,000 and 1,610,000 |
  | A series that reads no Call, colored | 1,690,000 |
  | A kind's rows | 1,870,000 |
  | Where the week went | 2,020,000 |
  | The series by day | 2,350,000 |
  | The events strip | 2,570,000 |

  An In order view has the markers' statement over all time whatever its range, and the events
  strip reads the Event fact, every tool call among it. Only figures kept somewhere other than the
  Calls would hold a view over all time under two seconds as the record grows.
- **The dots of a unit's conversations over all time** take 6.3 s at 854,900 Calls and 13.2 s at
  three million: their conversations' and their band's statements each read every Call and sort
  to disk, the first given one worker.
- **The rows by call over all time** take 22 s at 854,900 Calls and 73 s at three million, past the
  engine's 45 s from about 1.8 million. Its statements are 2.1 s of it under `EXPLAIN` on the
  copy: the process takes in every Call and sorts them to answer 2,000.
- **A unit's digest**, whatever the range, takes 9.4 s at 854,900 Calls and 30 s at three million,
  as it did before slice 055: 38 statements one after the other, the slowest reading the thing's
  peers over all time.
- **The lanes by project over all time** take 15 s at 854,900 Calls and 104 s at three million,
  past the engine's 45 s from about 1.6 million: their runs' statement, 44 s under `EXPLAIN` at
  three million, keeps the runs in a common table expression that goes to disk and is read four
  times.
- **Over a quota week** four views pass them, all near the largest record: the rows by call at
  about 2,000,000 Calls, their time the process's, the lanes by project at 2,550,000, the projects
  as dots at 2,660,000 and the rows under a condition on each conversation at 2,980,000.
- **The quick filters' counts**, a task, take 3.6 s over all time at 740,063 Calls and 25.5 s
  at three million, and pass two seconds over a quota week at 870,000 Calls: one statement of
  hashed groupings that go to disk in 41 batches, 28.4 s under `EXPLAIN` at three million, on one
  process.
- **By's counts**, a task, take 13.6 s over all time at 740,063 Calls and 90 s at three
  million (above), and pass two seconds over a quota week at 1,180,000 Calls.
- **An attribute's values for a filter's pane, the Calls**, over all time take 1.5 s at
  740,063 Calls and 16.6 s at three million, 11.1 s before slice 069, passing two seconds at
  810,000 Calls. The planner estimates 200 groups of the Call where there are as many as Calls,
  plans a partial hashed grouping in each worker that reduces nothing, then sorts every row to
  disk in each process. Under `EXPLAIN` the statement took 20.0 s at the cluster's workers and
  7.3 s at none at three million, 1.67 s and 1.85 s on the copy.
- **Pilot's inventory**, a collector's call, takes 0.56 s at 740,063 Calls and 3.7 s at three
  million, passing two seconds at about 1.78 million Calls. Its statements take about 370 ms at
  three million; the rest is the route's work in the process, which neither slice changed.
