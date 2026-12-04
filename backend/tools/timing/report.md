# The engine's timing (F154.9)

The engine was timed before and after slice 069 rewrote its statements, on a copy of
production's record, 740,063 Calls, and on a generated history of 2,982,086, at production's
database settings, each record read at one instant both times. Every part answered after on both
records, and every answer after is the one before but the lanes', a run's cost one unit apart in
the tenth significant digit ([The answers compared](#the-answers-compared)). By's counts over all
time at three million, refused before at the database's limit on temporary files, answer in 90 s.

At production's size every part answers in under two seconds but the lanes by project over all
time, 12.5 s, an errand's dots over all time, 6.5 s, and the two counts, which are tasks: the quick
filters' 3.6 s and By's 13.6 s over all time. At three million every view over a quota week
answers within 2.4 s, all but the lanes and an errand's dots within two. Over all time the rows
by project take 1.7 s, beside PostgreSQL's own read over the same joins, 1.1 s on three cores,
and every other view 0.1 to 7.0 s but a filter pane's values of the Calls, 16.6 s, an errand's
dots, 17.0 s, and the lanes by project, 89 s, past the engine's 45 s.

The walk's event, every 30 s, has a page with the dashboard open read its view's rows and the
quick filters' counts again: 1.1 to 1.3 s over a quota week and 3.9 to 4.7 s over all time at
production's size, against 2.4 to 3.1 s and 6.2 to 7.0 s before; at three million 17.2 to 19.0 s
and 26.8 to 30.1 s, the quick filters' counts nearly all of it ([One walk](#one-walk)).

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
- **Before and after**: each record was timed on the engine as it stood before the slice, then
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
figures were read at revision `0060`, before the slice's indexes; the history's after them.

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

## The engine's defaults

- **The timeout bounds a read whole, 45 s**, its wait for a slot and every statement it runs
  sharing one deadline, below the 60 s the proxies in front of `/api/` wait. At three million
  every view's read answers within it but the lanes by project over all time, 89 s, which it
  refuses from about 1.69 million Calls, against 1.12 million before the slice.
- **A count's task is held to it a read at a time.** By's counts read each dimension whose values
  are open in a statement and a read of its own, the rest together. Over all time at three
  million they took 30 statements and 90 s; the slowest, of three groupings, took 43.5 s under
  `EXPLAIN` and wrote 1.84 GB of temporary files, near a read's 45 s and the 2 GB the database
  allows a statement.
- **Two statements at once**, at least two: the count tasks hold one fewer, so that a view's read
  always has one.

## Past two seconds

Every part that passes two seconds below three million Calls, and what its plans show at three
million:

- **Over all time, a view reads every Call**, and those past two seconds below three million add
  a sort or a hashed grouping that goes to disk at `work_mem` 4MB, or several statements over
  every Call: the lanes by conversation (passing at 800,000; 820,000 colored by model), the items
  (1,160,000), the rows under a condition on each conversation (1,300,000), the medians
  (1,700,000), each In order view (1,770,000 and 1,780,000, each with the markers' statement over
  all time whatever the range), a kind's rows and a kind as a color (1,870,000), Where the week
  went (2,020,000), the series by day (2,350,000) and the events strip (2,570,000, the Event
  fact over all time, every tool call among it). An errand's dots over all time are past two seconds at
  production's size already, 6.5 s: their conversations' and their band's statements each read
  every Call and sort to disk, the first given one worker. Only figures kept somewhere other than the
  Calls would hold a view over all time under two seconds as the record grows.
- **The lanes by project over all time** take 12.5 s at production's size and 89 s at three
  million, past the engine's 45 s from about 1.69 million Calls: their runs' statement, 51.6 s
  under `EXPLAIN` at three million, keeps the runs in a common table expression that goes to disk
  and is read four times. Over a quota week they pass two seconds at about 2.5 million Calls.
- **The quick filters' counts**, a task, take 3.6 s over all time at production's size and 25.5 s
  at three million, and pass two seconds over a quota week at 870,000 Calls: one statement of
  hashed groupings that go to disk in 41 batches, 28.4 s under `EXPLAIN` at three million, on one
  process.
- **By's counts**, a task, take 13.6 s over all time at production's size and 90 s at three
  million (above), and pass two seconds over a quota week at 1,180,000 Calls.
- **An attribute's values for a filter's pane, the Calls**, over all time take 1.5 s at
  production's size and 16.6 s at three million, 11.1 s before the slice, passing two seconds at
  810,000 Calls. The planner estimates 200 groups of the Call where there are as many as Calls,
  plans a partial hashed grouping in each worker that reduces nothing, then sorts every row to
  disk in each process. Under `EXPLAIN` the statement took 20.0 s at the cluster's workers and
  7.3 s at none at three million, 1.67 s and 1.85 s on the copy.
- **An errand's dots over a quota week** pass two seconds at about 2.8 million Calls: the
  markers' statement, read over all time whatever the range, took 1.8 s under `EXPLAIN` of their
  2.1 s at three million.
- **Pilot's inventory**, a collector's call, takes 0.56 s at production's size and 3.7 s at three
  million, passing two seconds at about 1.78 million Calls. Its statements take about 370 ms at
  three million; the rest is the route's work in the process, which the slice did not change.
