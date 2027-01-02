# The dashboard's query engine

One engine in the backend answers every view of the analysis dashboard from Pilot's record at the
query, and the projects surface's data tools in words ([`data-tools.md`](data-tools.md)): the
package `backend/app/dashboard/`, beside the record's engine ([`engine.md`](engine.md)) and not
inside it, writing nothing. A view's whole state travels as the URL writes it, and the server alone
gives it its meaning, down one path: read, checked against the catalogue in every part, written back
in its normal form as the answer's `address`, planned, run under the engine's bounds, shaped. No
copy of the calls is kept and nothing is fed, so a change in the record shows at the next read. No
copy is built in advance for what it may be good for. One is built only for a cause a timing shows,
and only on the operator's explicit ruling (D299). The facts it reads are the transcripts' a
collector publishes ([`collection.md`](collection.md)) with the caches each publication derives, the
workflow's labels the publications carry and the vocabularies its labeller declares
([`collection.md`](collection.md#the-labels)), Pilot's own Sessions and Turns, the Prices and the
Quota Weeks ([`record.md`](record.md#the-tables)). What the dashboard stores, the saved views, quick
filters, custom ratios and favourites, is [below](#what-the-dashboard-stores); the screen that reads
it is [`dashboard-screen.md`](dashboard-screen.md), with its charts
([`dashboard-charts.md`](dashboard-charts.md)) and its drawer and reader
([`dashboard-reader.md`](dashboard-reader.md)).

The routes that the screen calls are under `/api/projects/ui/dashboard` (`dashboard.py`,
`dashboard_charts.py`, `dashboard_items.py` and `dashboard_store.py` in `backend/app/api/`), and the
five that both sets of the fleet's tools call, [this app's](mcp.md#the-projects-surface) and [the fleet's
MCP server's](../../mcp/docs/server.md), the data tools' four (`dashboard_data.py`) and the workflow's
load, under `/api/projects/dashboard`. Each is for a signed-in editor ([`sign-in.md`](sign-in.md)):
`401` with no one signed in and `403` without the role, on every route below.

## The catalogue

What a view may name (`catalogue.py`), assembled and never written down (`assembly.py`): from
Pilot's code, its facts, joins, dimensions, figures, aggregates, built-in ratios and time ranges;
from the record's rows, a vocabulary's codes as a dimension's values and a version dimension per
Component, `<code>_version` (`claude_code_version`), with the marker of its versions; from the
labeller's declared rows ([`collection.md`](collection.md#the-labellers-vocabularies)) a part per
Work Unit Kind, each along its order, a figure per Unit Measure, and the values of its lists, each
with its line and its place; from the stored configuration, the custom ratios and the quick
filters. Every entry is a row of one shape whatever source gave it, so a source that declares more
adds rows and no shape. Pilot's code declares nothing of a workflow: its dimensions are Pilot's own
sessions, turns and work items, the collector's facts and the labels' columns, and where it reads
the workflow's kinds of work it holds one rule for every kind and names none.

- **The facts** (`facts.py`), each a table of the record or a union of a few, one row a thing that
  happened. **Call**: a Call, and each Turn of Pilot's whose conversation's main thread was never
  collected standing in with its own `cost`, marked `estimate`, with its Turn's tokens by the kinds
  a Turn counts and none of a Call's other facts. **Turn**: a Turn of Pilot's. **Event**: an Event,
  or an occurrence of one of the ten kinds another table records (a compaction, a rewind, a cache
  miss, a wait past the cache's lifetime, a model's fallback, a response cut at its token limit, a
  refusal, a saved output, a denied tool call and a failed hook), each at its own moment on the
  Call it is held on, with its `is_error` and one short detail from the fact behind it (D274): an API
  error's status, a saved output's tool and size, a denial's kind and tool, a hook's command, a
  compaction's trigger, a fallback's model. **Work unit**: a Work Unit the labeller recognised, at
  its `started_at`, which the Unit Measures' figures are read on. Every fact's row but a Work
  Unit's carries the thread, Pilot's Session and Turn and its moment, so a filter falls from one
  fact to another by the conversation; a Work Unit lies in no conversation, so a filter on another
  fact's dimension keeps none of its rows (`statements_rows._threaded`). A Call's and an Event's row
  carry the Work Unit their Launch carried out, the lowest, and the Call's Segment.
- **The joins** reach the record from a fact's row, all of them many to one, so that a row is never
  lost or doubled. A Call's work item is reached through its Launch's Session. A row's project, work
  type and source are read from two sets each statement resolves, nothing stored (D299):
  `by_session`, each Session's project, work type and source, on the row's Session, a Call's its
  Launch's and a stand-in's and a Turn's their own; and `by_thread`, each thread's main thread and
  that main thread's adopted project, which gives a row with no Session of Pilot's its project.
  Both are derived tables of the statement, never a sub-select run once a row. A row's quota week
  is the week whose start is the latest at or before its moment, found among the weeks' starts read
  once a statement, and whose end is after it. A row's Work Unit is reached through `unit` and each
  unit above it through `unit_1`, `unit_2`… (`facts.unit_joins`), as many steps as the longest
  chain of the declared nestings; a Call's Segment through `segment`; and a unit's figure of a Unit
  Measure through `measure_<code>`.
- **The dimensions** (`dimensions.py`) are what a view is By, filtered on and colored by: the parts
  `project`, `psession` (a Session of Pilot's), `pturn`, `sitting`, `conversation`, `call` and
  `work_unit` (a Call's the lowest Work Unit its Launch carried out), and a part per Work Unit Kind;
  the attributes `source` (`work`, "Work items"; `pilot`, "Pilot's jobs and runs"; `chat`, "Pilot's
  chats", a project's chat, a definition chat or a conversation; `standalone`, "Chat", a chat on no
  project of either kind, apart from Pilot's chats, so that its cost never reads "(Outside Pilot)",
  D332), `work_type` (`chat:<kind>`, `conversation`, `standalone:environment` "Chat in an
  environment" and `standalone:pilot` "Chat with Pilot", by the run's chat's kind, `job:<trigger>`,
  `clarification`, `research`, `claimed` or `work`), `session_kind`, `turn_cause`, `person`,
  `failed`, `environment`, `repository`, `agent_type`, `sub`, `model`, `effort`, `stop_reason`,
  `miss`, `miss_cause`, `past_ttl`, `rewind`, `compaction`, `compact_trigger`, `estimate`,
  `event_kind`, `event_error` and the version dimensions; the labels' attributes, a Call's
  `call_class`, `avoidable_kind`, `wait_cause` and `segment_kind` (its Segment's kind), and its Work
  Unit's `role`, `round`, `variant`, `outcome`, `rework_kind` and `rework` (any rework kind); the
  times `qweek`, `day`, `weekday` and `hod`, the last three derived in `DASHBOARD_ZONE`; and the
  orders `session_start`, `turn_seq` and each Work Unit Kind's. A two-valued dimension's values are
  `1` and `0`. A sitting is the threads on no project that follow one another within
  `DASHBOARD_SITTING_GAP_SECONDS`, keyed by the first one's first Call: every thread but one a
  Session that works a project launched, so that a run of a chat on no project falls in the sitting
  it ran in. Four parts read their names from what Pilot records (D287) and carry the instant a
  value is at (`Dimension.at`): a Pilot session its work item's number and title, "#2 Sort the
  spices", else its chat's kind, "Project chat", else its Session Kind's name, at its start; a Pilot
  turn its number and its cause, underscores as spaces, "Turn 1 · brief", at its start; a
  conversation as below, at its first Call; a Call its place in its conversation, "Call 12", at its
  end. Every reader of a dimension's name reads them: the rows, the items, a series, its points in
  order and its dots, a color's values, a filter's pane and its search, the reader and the data
  tools. A value of a list the labeller declares carries its line and its place, the values standing
  in their list's order and one it no longer declares last, with no place; an Event Kind it declares
  carries its own too.
- **A conversation's name** is the same in every view, whatever rows the view keeps
  (`dimensions_record.conversation_name`; D401). A sub-agent's is its type and its task, "Explore ·
  Find where the jars are counted", "Sub-agent" with neither. A main conversation's is the work it
  ran: the title of the first Work Unit a Launch of its carried out, then of the unit that one sits
  in and of the widest, each once, "Halve the stew · Scale the recipes"; where it carried out none,
  the name of the first Pilot session that ran it; and "Main thread" where Pilot recorded neither.
  The part has no `Dimension.name` but a `Dimension.naming`, a sub-select on the key alone, which a
  statement reads once a row over its grouped or limited rows (`statements_rows.with_names`).
- **What a row opens** (`opens.py`, `Opens`) is one rule, the click's on the screen and the data
  tools' `drill`: the By a click on a row moves to. A part's row opens the part one level down,
  `Dimension.next`, or `next_null` from the row of none. A project's opens its units of the widest
  Work Unit Kind the labeller declares, `next_held`, the kind the most kinds sit in, where it holds
  one in the view's time, whatever the view's chips keep, its Calls in no unit then under the kind's
  row of none; else its Pilot sessions (D297, D400). An attribute's row opens its `next`, else the
  parts' level under the drill. A row of a time opens no By, nor does a Call's. Every row, lane and
  point answers it as its `next`, and so does a dot of a series, of its own part. Whether a project
  holds a unit is one read more, `statements.holding`, of a view whose rows or dots are projects.
- **A Work Unit Kind's part** is a row's unit of that kind, its own Work Unit or the nearest one it
  sits in (`dimensions._level`, a `CASE` up the unit joins), named by the unit's title and by the
  kind's name for one and many alike, `(No <kind>)` for a row with none. It can be an entry's
  focus. Its row opens the first kind by its place that sits in it, else `conversation`, and its
  row of none `work_unit`, whose row opens `conversation` and its row of none `psession`. It lies along its order, `<key>_start` ("<kind>, in the order started",
  `dimensions.kind_order`), each unit by its `started_at`, else its first row's moment, so that the
  units of one parent stand in the order of their start. A key the labeller's code takes is its
  code where Pilot's code has not taken it, else the code with `_2`, `_3`… after it
  (`dimensions.declared_keys`), so a declared code never displaces an entry of Pilot's; a kind's
  order and a Unit Measure's figure are keyed the same way.
- **The figures** (`measures.py`) are numbers of one fact's row: `cost`, `tokens`, `calls`,
  `misses`, `miss_cost`, `rework_cost`, the cost of the Calls whose Work Unit has a rework kind,
  `past_ttl`, `compactions`, `rewinds`, `ctx` (the context's tokens), `waited`, `took`, `turns`,
  `turn_time`, `failed_turns`, `reported_cost`, `events`, `error_events` and `units`, the Work
  Units; and a figure of the Work Unit fact per Unit Measure the labeller declares
  (`measures.measure_figure`), a unit's amount of it. A measure is a figure under an **aggregate**,
  `sum`, `median`, `mean`, `max`, `p90` or `count`, at a **grain**: any part, or a fact's own rows.
  A figure says how an item takes its rows together, a sum but for `ctx`, the largest.
- **The built-in ratios**: `overhead`, the cost of Pilot's chats, jobs and runs over that of its
  work items, what ran outside Pilot and Chat's chats in neither; `miss_share`, the misses' cost over all;
  `rework_share`, the cost of work done again, `cost.sum(rework=1)`, over all; and `per_call`, cost
  over Calls. A stored ratio joins them ([below](#what-the-dashboard-stores)).
- **The time ranges**: `today`, `d2`, `d7`, `qw` (the running quota week), `lqw` (the one before
  it), `l2`, `l4`, `l8` and `all`, each a unit of days or quota weeks, a count and a step back.
- **The markers**: a version marker per Component, a line where a version was first seen; and
  `model`, "Model and effort", where a role's configuration changed as it ran, which names no
  dimension ([below](#the-answers)).

**The process keeps its catalogue** (`CatalogueService`, the container's `catalogue_service`)
until something it was assembled from changes: a publication that writes a vocabulary's row, a
declaration of the labeller's vocabularies that writes one, a write of a quick filter or a ratio,
and a load of the workflow's views and ratios each drop it
after their commit, and the next read assembles it again. A stored ratio or quick filter is offered
only where what it names reads under the rest of the catalogue, its measures, its chip and its
amount's figure, and a ratio only under a key no built-in ratio has: one that does not is left out,
so a state naming it drops it with a note.

**`GET /api/projects/ui/dashboard/catalogue?part=`** answers one part: `dimensions`, each with its closed list
of values where it has one and the markers; `measures`, the facts, figures, aggregates, grains and
ratios; `time`, the ranges, the zone, the sitting's gap and `quota_weeks`, every quota week the
record holds, newest first, read from the record at each call: each its `starts_at`, the key a
state names it by, its `ends_at`, exclusive, its label as facts, `year` and `week`, the ISO week of
its Thursday, or `starts_on`, the date of a week cut short with no Thursday in it, and `running`,
true on the first alone, the words being the page's; or `stored`, the saved views with their
addresses and every quick filter and stored ratio row with whether the catalogue offers it. A part
it does not have is a `400`. A data tool reads the same catalogue through a route of its own, in
the outside's words ([`data-tools.md`](data-tools.md#the-master-data)).

| Setting | Default | |
|---|---|---|
| `DASHBOARD_ZONE` | `Europe/Amsterdam` | the IANA zone the day, the weekday and the hour are derived in; checked at the load |
| `DASHBOARD_SITTING_GAP_SECONDS` | 14400 | the gap between one transcript's last Call and the next one's first at which a sitting ends; above 0 |

## A view's state

A view is one form, its state, as [an address of the dashboard's](dashboard-screen.md#the-address-and-its-history)
carries it, behind `#dash/` in a link (`state.py`), in the mockup's grammar with what the record adds to it:

```text
t=<range>|wk,<week's key>,…|c,<from>,<to>   by=<dimension>
p=order[,<order dimension>]|time,<grain>|lanes|table     (rows: absent)
m=<measure>, in order    dr=<level>, outermost first    c=<chip>, in order
b=<quick filter>,…    col=<dimension>|token_kind|none    o=<dir>,<column>
d=items    sel=<value>    ig=<grain>    it=<grain>,<key>    call=<call>
f=<dimension>:<key>    rel=1    mk=<kind>,…|none    dw=<part>:<value>,…
roll=<items read>,<items before it draws>    lit=<value>,…    ev=[-]<kind>,…
z=<from>,<to>

measure := <figure>.<aggregate>[.<grain>][(<filter>;…)] | r:<key>
           | r:<name>:<simple>/<simple>
filter  := [!]<dimension>=<value>|<value>…
level   := <part>:<value>[@<dimension drilled from>]
chip    := [~][!]<dimension>:<value>,… | [~]@rows,<op>,<number>,<measure>
           | [~][!]@items,<op>,<number>,<simple> | [~]@outliers
```

A value is percent-encoded, a bare `~` is none, and `~` before a chip marks what it keeps rather
than filtering to it. A value is read by its dimension's type: a whole number, an id, a date, an
instant with its zone, or a text, a closed list's codes alone. A quota week's key is the instant it
starts, `2025-01-02T10%3A00%3A00Z`, never its label, which two weeks can share
([`usage.md`](usage.md#the-quota-weeks)); a bound of `c` is a date or a time of day in the
catalogue's zone, a date-only end holding its day. `roll` is the length of a series' rolling median
and its band, the items it reads and the items before it draws, `10,15` where the state names none.
`d`, `rel`, `mk`, `dw`, `lit`, `ev` and `z` are look-only parts, which change what the page draws
and no answer, but for the view told in words, whose markers are of the kinds `mk` names
([`data-tools.md`](data-tools.md)).

**Its normal form** (`write`) makes two spellings of one view one address: `wk`, `b`, `mk`, `lit`
and `ev` sorted with no repeat, the chips, levels and measures in their order, and `t`, `by`, `m`
and `col` always written. **An entry**, a state that names its focus alone, `f=<dimension>:<key>`,
the app's way into the dashboard on one thing, is filled in from the record
(`AddressService.entry`): its focus's path as the drill, By what a click on the focus opens
([above](#the-catalogue)) in rows, cost and the cache misses, and the quota weeks its Calls fall in,
all time where it has none, with a note, "f=<part>: it has no calls yet, so the view takes all
time.". A part above the focus is a level of the path only where every Call of the focus lies in one
of it, a project above a Pilot session and above a unit alike (`address.parents`). A state that
names a time as its By, `by=day`, is read over time at that grain, its By then what its last drill
level opens.

**A refusal** (`refusal.py`) names every fault at once, each on a line with its part as written,
what is wrong, the nearest names by spelling and what is allowed there, the short list itself or
the data tool's call that lists it, `describe_data("dimensions") lists them`, and ends on a correct
example of each kind of part refused: `400` `STATE_REFUSED`, the text whole in `error`, built in
this one place for the screen and a tool alike. A part the view cannot have is a fault, among them a
presentation its By lacks, a call selected outside an opened conversation, values lit with no color
and a number that is not finite. What a state names by key and is gone, a quick filter or a ratio,
is dropped with a note, never a fault: every answer carries `notes`, one per part dropped.

**Did you mean**, in a refusal and a note alike (`refusal.nearest`), offers the names nearest the one
written, its case aside, by the edits between them, a swap of two neighbouring letters counting as
one: within a third of its length, at least one edit and at most three, the nearest three at most.
A dimension, a measure, an aggregate, a value and a thing's key are matched alike.

**`GET /api/projects/ui/dashboard/address?state=&fix_time=`** answers `{address, look, notes}`: the view's
address, `#dash/` and the state in its normal form, the state taken with `#dash/` before it or
without, its look-only parts as that form writes them, and the notes. `fix_time` writes the time
range as it stands now (`planner.fixed`): a range of days as its two dates, a range of quota weeks
as their keys, "this quota week" the latest week the record holds, so that a link shows the time an
answer was about.

**The file of states**, `backend/dashboard-states/states.json`, holds states as written, each with
its normal form, its look-only parts, its notes and the query it means, the planner's, or the
refusal's exact text. `tests/dashboard/test_states.py` reads it whole; its `about` says what each
entry carries.

## Things and their peers

A part that has things declares where they are on their own table, `Dimension.thing`
(`catalogue.py`, `Thing`): the project, the Pilot session and each Work Unit Kind's part. A thing's
key there is the value of its part, which rows of the table are the part's things, whether one has
ended, its role where the part's things have one, the path of its page in the app, and what a data
tool finds it by and says of its end ([`data-tools.md`](data-tools.md)). A part that has things is
one a view opens on (`Dimension.focus`), and its things are what the data tools take; a focus whose
key no thing of its part has is a fault, with the nearest keys by spelling, before any answer reads
(`AddressService.known`). A thing has ended (`dimensions_record.py`, a unit's in `dimensions.py`): a project once it is finished, never
while it is open or adopted; a Pilot session once its Session has ended or the item that shares its
id is done; a unit once it has its end.

**The peers** (`things.py`) are the one rule every median of a thing reads, the screen's and the
data tools' alike: the things of the part, and of the role of the thing the view is opened on where
it has one, that have ended; never the focus's row, a thing still running or the row of none. A
dimension whose values are no things has every value a peer but those two. Where everything a view
draws holds the focus, every row, every point or every dot of a panel, as in a view drilled into the
thing it is opened on, the focus tells nothing apart (`told_apart`): none is marked as holding it,
and each is a peer as in a view with no focus. A measure's **baseline** is the peers' median, their
first and third quartiles, how many they are and what they are in words, its `over`: "2 ended
projects", "3 ended Pilot sessions", "1 ended Errand of the role cook". The rows read each row's
standing, and the focus's, in one more statement of the read, by key over the rows kept
(`standings`).

## The answers

Each answer route takes the state as `state` and runs the path above, the planner
(`planner.py`) reading the facts the measures need, the joins the By, the color, the drill and the
chips name, and each measure's grain, and the statements (`statements.py`) reading what the answer
needs, the process rolling up the rest ([below](#how-a-statement-is-built)). Every answer carries
`address`, `look` and `notes`, and its times as instants with the engine's zone beside them, never
text: the page writes them.

| Route | Answers |
|---|---|
| `GET /api/projects/ui/dashboard/rows` | each measure on every row of the By and on the All row, split by the color, in the view's sort; each row with its `next`, the By a click on it moves to, one of the four parts that carry an instant with its `at`, and a Call's with its `conversation` (`rows.py`) |
| `GET /api/projects/ui/dashboard/series` | a view in order or over time: its latest points along the axis, with how many there are, each measure as a panel with its dots, outliers, rolling band and median, the points' colors and the markers (`series.py`) |
| `GET /api/projects/ui/dashboard/series/events` | a series' events strip: each point's events by kind and how many are errors, apart from the series so that it never holds the chart up (`strip.py`) |
| `GET /api/projects/ui/dashboard/lanes` | a lane per row of the By that holds Calls, with each measure, its runs, its waits and its events, and `run_color`, what the runs are colored by (`lanes.py`) |
| `GET /api/projects/ui/dashboard/items` | the items of the row selected, else of every row, at the view's grain, or an opened item's calls (`items.py`) |
| `GET /api/projects/ui/dashboard/conversations/<transcript_id>/calls` | every Call of one thread over all time, in its file's order, each with its events and whether the view's window and scope hold it; `404` for a thread the record lacks |
| `GET /api/projects/ui/dashboard/values?dimension=&search=` | one attribute's values for a filter's pane, at once ([below](#the-two-counts)) |
| `POST /api/projects/ui/dashboard/counts/attributes`, `…/counts/quick-filters` | `202`: By's counts and the quick filters' counts, each a task ([below](#the-two-counts)) |
| `GET /api/projects/ui/dashboard/conversations/<transcript_id>/reading`, `…/reading/texts`, `…/reading/block` | a conversation in the reader ([below](#a-conversations-reading)) |
| `GET /api/projects/dashboard/words`, `…/master-data`, `…/things`, `…/digest` | the data tools' answers: a view in words, the master data, things found and a thing's digest, which no control of the screen calls ([`data-tools.md`](data-tools.md)) |

- **The rows.** A row is a value of the By any statement reads, `n` its items with a value. A ratio
  is its two sides divided in the process, none over none or zero. The rows that hold the focus come
  first, where it tells them apart ([above](#things-and-their-peers)), each group in the state's
  sort, else by the first measure, the largest first, at most 2,000 with the count of all; the
  color's values are those the stacking measures hold on the All row, past 12 folded into one. A
  measure's `median` is its baseline's, its peers' among the rows
  ([above](#things-and-their-peers)), and `over` says what they are, none where no row is a peer. A
  measure whose fact has no By is refused with why, and answered by its stand-in where a figure of a
  fact that has the By stands for it (`Figure.stands_for`).
- **Thresholds and the outlier rows.** A chip on the By's rows, `@rows`, keeps or marks the rows
  whose measure passes its number, and `@outliers` the rows whose first measure is an outlier among
  them, above Q3 + 1.5·IQR and at least twice the median, none among fewer than five values or on a
  median of zero or less (`outliers.py`). Both are judged on every row before any is dropped, and
  the All row is then the rows kept's ([below](#how-a-statement-is-built)). They narrow the items,
  the lanes and the series to the rows they keep, and never By's counts or a filter's pane, which
  keep the scope before them (D273). A chip on each item, `@items`, keeps the rows of the items of
  its measure's grain whose figure over all their rows passes, or with `!` fails, its measure a
  plain one. A ratio's threshold is on the By's rows alone, an item having no ratio of its own
  (D290). A row is marked where every mark on the view holds.
- **The series** takes the By's order dimension in order, the grain over time, the By then playing
  no part. It answers the latest 2,000 points, `total_points` counting all (D402). A sum or a count
  is a column per point, stacked by the color; a measure over the items of a part other than the
  points' is the items' dots, of the series' latest 4,000 those in a point answered, its
  `total_dots` counting all; any other one dot a point. A panel's median, its dashed line, is its
  points' or its dots' baseline, their peers' as the rows' is; the medians, the outliers and the
  markers are those of what is answered. The band is the rolling median and its quartiles over
  `roll`'s items, and is the whole series': ahead of the first point or dot answered it reads those
  the cut left out and, where they are too few, the members or items before the window under the
  scope alone, the latest first (`series.before`), a panel's `before` saying how many it read ahead.
  A value whose part has a start of its own, a Pilot session's creation, a Pilot turn's start, a
  Work Unit's start or a conversation's first Call, is placed at that start and found by it (D311):
  a few at a time, the latest first, through the index on the start, twice as many each round until
  enough have rows, their figures read for those found alone. A value with none, a unit with no
  start or a conversation with no Call, and every value of a part that has no start, the project,
  the sitting and the Call, is found among the rows of the values with none. So a conversation
  stands at its first Call whatever a filter keeps of it. A panel's outliers, its points' in order
  and its dots', are judged by the outlier rows' rule above among the items every row of which
  carries one `role`, the rest together, and over time the points all together (`series._outlying`).
  A point's `color` is the place, among the color's values, of its largest value by one measure, the
  cost, or for a color the Calls lack its fact's count (`point_colors.py`), which `colored_by`
  names; none with the token kinds, and none where every panel draws its items' dots, which take no
  color. Where no measure stacks, the color's values are the points' own, with that measure's
  amounts. The measure is read by its fact's scan where the view has one, else by a scan of its own:
  a series that reads no Call has its points colored too, over all time at the price of that scan
  (D406). The markers are the latest 24 of a kind within the axis: a version first seen, with the
  one it followed, or a `Shift` of the marker `model`, where a Work Unit's model and effort, those
  of its first Call on a main thread, differ from those of the unit of the same role before it,
  under the scope over all time, at the unit's start, else its first Call's moment, with its `role`,
  the configuration it ran on and the one before. Every marker is read in one statement on the Calls
  (`statements.markers`), the Calls grouped first by Launch, thread, model and effort, then those
  few rows by a grouping set a marker.
- **The lanes**, at most 200, the earliest first: a wait is a gap of 60 s or more between a lane's
  rows, past the cache's lifetime where the Call ending it waited past it; an event carries its
  thread, the Call it is held on and that Call's cost, and its detail (D274). A run is a stretch of
  a lane's consecutive rows of one value and one thread with no wait in it, from its first row's
  moment to the next run's first, or to its own last row's where a wait or the lane's end follows,
  with its conversation, its rows and their cost (`statements.runs`). Its value is the view's
  color's where the Calls carry that color, else its Segment's kind (`lanes.run_dimension`; D294), so
  `col=token_kind` and a color the Calls do not carry color them by the Segment's kind; `run_color`
  lists the values the runs hold, a color's by their runs' cost, the largest first, past 12 folded
  into one, the Segment kinds in their list's order, none last, and a run names its value by its
  place there. Past 12,000 runs, waits and events in all they merge at the whole span's resolution,
  the span over 4,000, doubled until they fit: two abutting runs where either is shorter than the
  resolution, or both are of one value and one thread, into one of the costlier's value and thread
  holding both's rows and cost; a merged wait or event says how many it holds, and an event of more
  than one carries no detail. Past that bound the runs' statement reads a lane's runs at the first
  resolution, so that the database hands over about what is drawn: a run that opens a segment, the
  lane's first, one after a wait or one lasting the resolution or more, comes as it is, and so does
  one that costs more than nothing and at least the runs before it in its segment; the others come
  summed with their like next to them as a filler (`lanes.Filler`), which the merge merges into the
  run before it and counts as the runs it holds, so that it draws what it would from every run.
- **The items** are those of the state's `ig`, else the first measure's grain, else the
  conversations; with an item opened (`it`) its calls; at most 2,000, the earliest first, with the
  count of all. Each is named as its row of the By is, a call "Call 12", and carries the figures the
  catalogue gives its grain, which the answer's `figures` name, a part's rework cost and a call's
  cache miss's cost and its number of events among them. An item that is one row of a fact, a call
  or an event, has the dimensions shown with it, the answer's `shows`: a call's model, effort,
  class, avoidable kind, miss cause, compaction trigger and person among them, and its conversation,
  by its name, only where the calls listed lie in several. A call's events are all it holds,
  whatever the view's time and scope keep of them. An event's key is its kind and the id of the row
  that records it, `cache_miss:42`.
- **A conversation's calls**, at most 2,000, are what the reader's calls are: each with a call's
  columns but its conversation, its name, its events, each with its detail, and whether the view's
  window and scope hold it. *Took* runs from a Call's sending to its completion, none where Claude
  Code recorded no sending time (D275); *Waited* is the Call's `waited_seconds`, from its
  predecessor's completion to its own sending, or to its completion where it has no sending time, so
  the two never overlap.

### How a statement is built

Each statement reads what its answer needs and no more, and the process does what adds up from
the rows it hands over:

- **A fact's union is merged into the statement.** The branches of the Call fact's union, and of
  the Event fact's, take one type per column, so that PostgreSQL merges the union into each
  statement and each branch hands on only the columns the statement reads. A stand-in reads its
  Turn's token counts by their key, a join a kind. Each kind of event joins its own Call inside its
  branch and takes its moment from its own row, so that a conversation's or a window's condition
  bounds the scan of each kind's own rows; a read bounded in time reaches the Calls, and a Call's
  own occurrences, by their completion (`ix_calls_completed_at`).
- **Each scan is grouped once**, by the By, or by the By and the color where a measure stacks: one
  grouped scan a fact a measure is answered from, each measure over the fact's own rows a part that
  rolls up, a sum, a count or a largest value, a mean as its sum and its count. The process sums a
  By's row from its rows by the color, and the All row from the By's rows, those a threshold or the
  outlier rows' chip keeps where they keep fewer.
- **A measure over items** is one statement a fact and grain: each item's figure by the By, then,
  over those few rows, each item whole across the By's rows for the All row, and the aggregate
  across the items. **A median or a P90 of a fact's own rows** is a statement of the rows by the By
  and for the All row, in one grouping of two sets. Where a threshold or the outlier rows' chip
  keeps fewer rows, these statements alone run again, narrowed to the rows kept, for the All row no
  sum of the kept rows gives.
- **A list's count and its lookups are apart from it.** The calls of a list are counted by a read of
  their own, what a call shows from another table, its trigger and its person, is joined to the
  calls answered alone, and their figures of another fact, their events, are read by the calls' ids
  over all time (`statements_items.py`, `items.told`). A pane's search by a conversation's name
  reads every name in one read where the view is over all time
  (`dimensions_record.conversation_names`), and each by a read of its own over a window.
- **A read of a few values** of a Pilot session, a Pilot turn, a conversation, a Work Unit or a
  Work Unit Kind's part, such as a series' members before its range, their roles or their dots,
  also bounds the fact's own column by those values, the rows' Session, the Turns' Sessions, the
  thread, or the Work Units and those sitting in them, which PostgreSQL reads by an index.

No statement takes a distinct count, which PostgreSQL takes by a sort, and the By's values a read
is narrowed to are one array, bound once whatever their number.

## The bounds

Every read of the engine runs inside `Bounds.read` (`bounds.py`, the container's
`dashboard_bounds`):

- **A read-only transaction of its own under one deadline.** A read commits the caller's
  transaction first, so a caller with writes makes them after, then waits for a slot holding no
  connection, opens a read-only transaction and rolls it back at its end. The deadline is
  `DASHBOARD_STATEMENT_TIMEOUT_SECONDS` from the moment the state's check begins, and every read of
  one answer shares it, an entry's read and the answer's own, but for the digest's: before each
  statement is sent its `statement_timeout` is set, `SET LOCAL`, to what is left. So the wait for a
  slot and the statements together end within the timeout, by default below the 60 s that the UI's
  nginx waits for an answer under `/api/`. Both are per transaction, as the pooler in transaction mode requires
  ([`deployment.md`](../../../docs/deployment.md#the-databases)).
- **Two answers can take longer than that minute**, and the UI's nginx gives their addresses 300 s
  (`frontend/nginx.conf`, pinned by `frontend/src/nginx.test.ts`). Only [the data tools](data-tools.md)
  call them, never a page. `GET /api/projects/dashboard/digest` makes many reads one after the other,
  each under a deadline of its own. `GET /api/projects/dashboard/words` shapes every row of its view,
  and the process's own work after a statement is bounded by nothing: by Call over all time that is
  most of its time.
- **`work_mem` is never raised**: every statement runs at the cluster's own.
- **A view's reads parallel, a count's serial**: a view's read, the one a person waits on, runs at
  the cluster's own parallel workers; a count task's read at none, `max_parallel_workers_per_gather`
  set to 0 as it opens, its numbers coming after the view's. One view's read runs at none as well,
  a filter pane's values of the Calls (D334): PostgreSQL estimates 200 groups of them where there
  are as many as Calls, so each worker's grouping reduces nothing and each process sorts every row
  to disk. On one process the statement took 7.3 s at three million Calls where it took 20.0 s at
  two workers, and 0.2 s more at production's size.
- **Statements at once**: each read holds one of `DASHBOARD_STATEMENTS_AT_ONCE` slots, which must
  be fewer than the app's pool holds, its size and its overflow, else the engine's first read fails
  on the setting (`ConfigurationError`); so a burst from several tabs leaves the pool to the rest of
  the app, and the slots cap the disk a burst's temporary files can take. The count tasks' reads,
  all of them together, hold one slot fewer, a count's read taking one of theirs before one of the
  engine's, so that a view's read always finds one. A slot that frees goes to the read that has
  waited longest, so that a task reading statement after statement takes its next slot behind the
  reads already waiting.
- **A read stops once whoever asked for it is gone**: a view's read once its request's client has
  closed the connection, as Waitress, which serves both stages, tells while the request runs
  (`waitress.client_disconnected`; Werkzeug, under the local dev stack and the Playwright backends,
  tells nothing, and a read there runs on), and a count's read once its task is cancelled
  ([below](#the-two-counts)). The read checks before it waits, while it waits for a slot, before
  each statement, and every 0.1 s while one runs, which it then cancels through the database's
  cancel request; it sends no further statement, frees its slot and is refused, `409`
  `READ_STOPPED`.
- **A refusal with a reason**, `409`, told apart by PostgreSQL's error code: `QUERY_TIMEOUT`, a read
  past the deadline, "its read ran past the engine's timeout of 45 s: a shorter time range or a
  narrower scope reads less", which a read that starts with nothing left of it gets at once;
  `QUERY_TEMP_FILE_LIMIT`, a statement the cluster ended at its `temp_file_limit`; and
  `QUERY_BUSY`, the engine busy: no slot freed within what was left, the refusal saying that none
  ended or that those that did went to reads that had waited longer; or a statement past the
  deadline of a read whose wait for its slot took longer than its statements then ran, the refusal
  naming the wait.

The engine's statements run longer than the suite's statement cap and declare their own bound
([`suites.md`](../../../docs/suites.md#what-a-tests-teardown-checks)).

How much one answer carries is `Limits` (`limits.py`, the container's `dashboard_limits`), one
object of the process: a series' 2,000 points and a panel's 4,000 dots, a list's 2,000 items, and
the reader's 2,000 calls in batches of 200. No setting changes them.

| Setting | Default | |
|---|---|---|
| `DASHBOARD_STATEMENT_TIMEOUT_SECONDS` | 45 | one answer's reads, the wait for a slot and every statement together; above 0 |
| `DASHBOARD_STATEMENTS_AT_ONCE` | 2 | the engine's reads at once, each a connection of the pool, the count tasks' together one fewer; at least 2 and below the pool's size with its overflow |

## The two counts

The counts that would slow every view are tasks (`counts.py`, `tasks.py`), on the app's task form: the route checks
the state, starts the task and answers `202` at once, `{task_id, status, address, look, notes}`, running no
statement but an entry's; the task's events come as `task_event` on [the channel at Core that has the page's
`request_id` in its name](core.md#its-events-on-cores-channels). A task is held to the engine's timeout one read at
a time, never whole, so no count is refused for the task's length. Both POSTs take `request_id`, which the page
draws at random and has for as long as it is open. It asks once it hears the channel, and again as [the stream is
back](ui.md#what-the-page-hears) after a break, the count before cancelled (`frontend/src/lib/dashboard/task.ts`).
Nothing ends a count by itself but the engine's timeout, so the page cancels what it no longer waits for, as it goes
away too, by `POST /api/projects/ui/tasks/<task_id>/cancel`. A cancelled task stops at the statement it runs, reads
no further and never answers; one cancelled before a worker takes it never runs.

- **By's counts**, `POST /api/projects/ui/dashboard/counts/attributes`, asked when By's panel opens: each
  dimension's count of values in the view's scope, none counting as one, under every chip, its own
  included, so that a drilled project reads one; an order dimension counts as its part. Each
  dimension is counted on the first fact that offers it: one whose values are open in a statement
  and a read of its own, so that no grouping needs more temporary disk than the database allows a
  statement, those with a closed list together, and a fact's own part with its first statement.
  Each statement's counts come as a `progress_update` whose `data` holds them alone, then every
  count as the task's result.
- **The quick filters' counts and amounts**, `POST /api/projects/ui/dashboard/counts/quick-filters`, asked with
  the view: each quick filter's count of what it keeps and its amount's figure summed over it, in
  the view's scope and under the quick filters that are on, so that one that is on narrows the
  others'. One on the By's rows, the outlier rows' or a threshold's, counts the By's rows it keeps.
  Its result comes whole.
- **A filter's pane**, `GET /api/projects/ui/dashboard/values?state=&dimension=&search=`, answers at once: one
  attribute's values in the view's scope without the attribute's own chips, so that its other
  values show, each with its rows and their cost, the largest cost first, a time's in its order, at
  most 200 with the count of all; `search` keeps those whose label or key holds its words.

A task's refusal is its `task_failed`, its `error` the refusal's text.

## A conversation's reading

The collector serves a conversation's reading, its texts, to the backend alone
([`collector.md`](collector.md#the-reading)), and the backend keeps it (`readings.py`,
`ReadingsService`, the container's `readings_service`, one a process):

- **Asked at every read.** Each read of a Transcript asks the collector at
  `COLLECTOR_URL`'s `readings/<session_id>[/<agent_id>]`, under `COLLECTOR_TOKEN` and the reading's
  version, conditionally with `If-None-Match` where a reading is kept. `304` serves the kept one,
  `200` keeps the new one in its place, and `404` `TRANSCRIPT_GONE` drops it and answers the
  transcript gone. Any other answer, or none, is a refusal with why, which leaves a kept reading
  kept and logs a warning naming the Transcript; an empty `COLLECTOR_URL` or `COLLECTOR_TOKEN`
  refuses every read. Two reads of one Transcript at once share one ask.
- **Kept on scratch storage, never in the database** (`ReadingCache`): one file a Transcript, named
  by its id, the collector's validator its first line, then the reading as the collector gzipped
  it, in `DASHBOARD_READINGS_DIR`, at most `DASHBOARD_READINGS_MAX_BYTES` of them, the least
  recently read evicted first and the reading just kept never, so one reading over the bound is kept
  alone. A process takes the files a process before it kept. Each stage mounts a scratch volume of
  the pod's there ([`deployment.md`](../../../docs/deployment.md#what-runs)).

The reader's routes (`reader.py`, `ReaderService`) take a conversation by its transcript's id and
the view's state, and read the calls a conversation's calls answer, so that the reader's calls are
the chart's, each joined to its reading's blocks by its `message_id`:

- **`GET …/conversations/<transcript_id>/reading?state=&batch=`** answers a batch of 200 calls with
  their blocks, each text of a block cut to its first 1,500 characters, a cut block carrying its
  full `length`, a tool call's input cut with its texts taken together; with no `batch`, the batch
  that holds the call the state selects. Its head says `status`, `served`, `gone` or `refused`, and
  `why`; `total`, `held`, and `stopped` where the reader stopped at 2,000 calls; `batches`, in the
  order to take them, the selected call's first; `characters`, the full texts' sum, and `whole`,
  whether that is 2,000,000 or less. A gone or refused reading answers `200` with no batch. Whatever
  the status, the head names the conversation, `label`, and on a sub-agent's the one that started
  it, `started_by`, its id, its name and the `call` that did (D404): the call of the Tool Call the
  record joins the thread to, else, for a sub-agent of an older Claude Code whose record names none,
  its main thread with no call; none on a main thread, and where the record does not hold the Tool
  Call named.
- **`…/reading/texts?state=`** answers every block a batch cut, whole, in one answer where `whole`
  holds, and none where it does not.
- **`…/reading/block?state=&call=&part=&index=`** answers one block whole as it opens, by its call,
  its part, `received`, `sent` or `after`, and its place in it; `404` for a block the reading lacks
  on a call the reader holds.

**Who sent a message** (`reader_senders.py`, `Senders`; D403). A message's block has a `writer`,
`person`, `brief`, `parent`, `notice` or `unknown`, and a `person`. The reading names every message
Pilot sends alike, a `brief`, so a message a person sent in one of Pilot's chats is told by Pilot's
Turns: the first message, on from a Turn's `started_at` and before the next Turn's, over every
Session that names the conversation, whose words are the Turn's `message`, as it was sent or as the
command Claude Code writes of one that opens on a skill, white space aside. Such a block's `writer`
is `person`, its `person` the author as an avatar draws them, their handle, name, initials and
avatar slot, and its `text` the Turn's own `words`, without what Pilot sent ahead of them. A message
sent again after a lost session is taken with the first. An author who is a service user is no
person, and a person who typed in Claude Code has a null `person`. A tool call's block has
`conversation`, the id of the sub-agent's conversation it started.

What follows the reading's last Call stands on that Call where the reader holds it; a Call the
reading lacks is `held` false, with no block. The reader's reads of the record run under the bounds
and its ask of the collector after them, holding no slot.

| Setting | Default | |
|---|---|---|
| `COLLECTOR_URL` | empty | the base URL of the collector's readings; empty refuses every read of a conversation |
| `DASHBOARD_READINGS_DIR` | empty | the folder the readings are kept in; empty keeps them in a temporary folder of the process's own |
| `DASHBOARD_READINGS_MAX_BYTES` | 268435456 (256 MiB) | the readings' bytes kept at most, as the collector compressed them |

## What the dashboard stores

The saved views, quick filters and custom ratios everyone shares, and a person's favourites
(`backend/app/services/dashboard_store_service.py`, `DashboardStoreService`; the tables in
[`record.md`](record.md#the-tables)). A stored expression is one value, kept in the
normal form a state writes and read whole; a key it names that is gone is dropped at the read, with
a note. The server holds no view tab and nothing of a By's look.

- **The saved views** are the system views and those people saved. Saving a view's whole state
  under a name, its band's length with it, replaces the view a person saved under that name, its
  id and stars kept (`200`), or saves a new one (`201`); a system view of the name stands beside
  it, a name standing once among the system views and once among the saved. A rename to another
  saved view's name is a `409`. A system view is the system's: nobody renames, removes or replaces
  one, `409`, and a person's star is all they change.
- **The quick filters** are a chip under a label, filtering or marking as written, with a figure
  whose sum shows beside its count, made by anyone under a code the server draws, four letters and
  digits, a letter first, never changed, and removed by anyone; one the dashboard shipped with stays
  removed. Revision 0054 wrote the five once: *Waits past the cache TTL* (`past_ttl:1`, the misses'
  cost), *Cache misses* (`miss:1`, the misses' cost), *Compactions* (`compaction:1`), *Outlier rows*
  (`@outliers`) and *Expensive calls* (`@items,gt,1,cost.sum`, their cost).
- **The custom ratios** are two measures under a name. One a person makes is anyone's to change and
  remove, its key made from its name, `person_` and the name's words within 24 letters, `_2` on
  where taken, a space no built-in or loaded ratio's key is in; a name two ratios of people's
  share is a `409`. Its format is the person's pick, made with it and changed by an edit (D284):
  `usd`, `tokens`, `count`, `seconds` or `share`, so that Calls over Turns reads 3.2 and not 320%.
  A loaded ratio is nobody's to change or remove, `409`, and has no format: it is written, as a
  state's inline ratio is, as a share where its two figures have one format, else in its
  numerator's.
- **A person's favourites** are their stars, on a system view and a saved one alike, in the order
  starred, and their dimensions in By's list, any dimension, and in Color's, a part, an attribute
  or the token kind; one the catalogue no longer offers there is left out of the read. A favourite's
  route is a person's alone: `409` for a caller with no handle or a service user.

| Route | |
|---|---|
| `POST /api/projects/ui/dashboard/saved-views` `{name, state, note?}` | save a view, `201` made or `200` replaced, with the notes |
| `PATCH`, `DELETE /api/projects/ui/dashboard/saved-views/<id>` | rename, remove a saved view |
| `PUT`, `DELETE /api/projects/ui/dashboard/saved-views/<id>/star` | the caller's star |
| `GET /api/projects/ui/dashboard/favourites` | the caller's stars and favourite dimensions |
| `POST /api/projects/ui/dashboard/favourites/dimensions` `{menu, dimension}`, `DELETE` with the two as its query | a favourite in By's list (`by`) or Color's (`color`) |
| `POST /api/projects/ui/dashboard/quick-filters` `{label, chip, amount?, note?}`, `DELETE …/<id>` | make, remove a quick filter |
| `POST /api/projects/ui/dashboard/custom-ratios` `{name, numerator, denominator, format, note?}`, `PUT`, `DELETE …/<id>` | make, change, remove a person's ratio |
| `PUT /api/projects/dashboard/workflow` `{views, ratios}` | the workflow's load, the service user's alone ([below](#the-workflows-load)) |

A state, a chip or a ratio's side with faults is the refusal's `400`, every fault of both sides of
a ratio named at once. A write of a quick filter or a ratio drops the process's catalogue once it
has committed, so that the next read offers what it wrote; a saved view is read at each call.

**Pilot's own system views** name nothing of a workflow (`backend/app/dashboard/views.py`):
*Projects*, each project's cost, tokens, cache misses and largest context over all time, colored by
work type; *Work types*, the same By work type, colored by model; and *Where the week went*, the
cost of each of the last eight quota weeks and the overhead ratio, colored by source. A deploy
makes the stored ones what the release holds, matched by key, a changed one in place with its
stars, after the migrations ([`deployment.md`](../../../docs/deployment.md#what-runs)), and so does the dev
seed's load.

### The workflow's load

The workflow's system views and its ratios, those that name a declared kind or value, come from a
file the workflow's plugin keeps; Pilot's image holds nothing of it. The plugin's command reads the
file and hands its entries to the tool `load_workflow_views` on the projects surface
([`mcp.md`](mcp.md#the-projects-surface)), which calls **`PUT /api/projects/dashboard/workflow`** as the
service user (D272); a person calling it is a `409`. After a load the workflow's views and ratios
are the entries, each by its key: an entry a row holds changes that row in place, a view keeping its
stars; a new key is added; a row whose key the entries no longer hold is removed, a view's stars with
it. At most 200 of each.

Every entry is checked before any is written, and a load with a fault anywhere is refused whole,
every fault named after its entry, `view "<key>"` or `ratio "<key>"`: a state or a measure that
does not read, a key on two entries, a name an entry before it has, a view under the name of one of
Pilot's own views, a ratio under a built-in ratio's key or one that begins `person_`. A view's state
may name a ratio of the same load. A view's state and a ratio's sides are kept in their normal form,
a view's band as its state writes it; a part of a view's state a read drops is a note in the answer,
`{views, ratios, notes}`, each of the first two the rows added, changed and removed.

## The timing

`backend/tools/timing/` times every part of the engine at production's database settings, on two
records: a copy of production's and a generated history. `instance.py` makes a PostgreSQL of its
own in the prd cluster's `development` namespace (`instance.yaml`, run in `cexec iac`) and keeps it
between timings, `stop` ending one with the database's volume kept and `down` removing it all; it
holds both records, the history's database `pilot` and the copy's `production`.

- **The copy** (`production.py`) is production's record dumped through its read-only login and
  restored over the copy before it, then vacuumed and analysed. A restore is written dense, without
  the dead rows and free space production's updates leave, so the copy's read times leave
  production's churn out, and production's own size on disk and bytes per Call are read from
  production at the copy (D310): `results/production/copy.json`, with the settings read on both.
- **The history** (`history.py`) is a given number of Calls in the scenario's invented words, a day
  of `pilot_scenario.history`'s at a time, through the app's own publication, each conversation
  labelled by the stub labeller and its vocabularies declared first, ending yesterday and skipping a
  day already written, so that on a kept database it writes only the days since the last timing's
  and those before them stay. Over each day it draws Work Units from a seed of their own (`draw`):
  each work session of Pilot's carries out a leg of its project's errand of the day in one of three
  roles (`ROLES`), under six kinds nested as the workflow's labeller nests its own (`KINDS`,
  `NESTING`), a role's model drawn again every four weeks (`configured`) and a later round now and
  then work done again.
- **The parts** (`parts.py`) are read through the app as the page reads them, over all time and
  over a quota week, a count's task through the service it runs and a collector's call under the
  collector's bearer: a read to warm, then three, or one where the first took longer than 20 s,
  their median the part's time. Each part is read once more with every read statement explained
  where it is sent, `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)` on the read's own connection, so that
  the plan is made under what the read set; of each plan the timing keeps what went to disk, the
  widest row, the widest a union handed on, the parallel workers planned and launched and a
  sub-select's loops.
  Every read's answer is digested, its numbers at ten significant digits, and a part keeps the
  digest and whether every read gave it. A record is read at one instant, its last Call unless
  `--at` names another; `--before`, a timing of the same record before, gives the instant and the
  thresholds and has each part say whether its answer is the one before, and `--answers` keeps each
  answer in a folder outside every repo, to be read against the one before where it moved. A
  results file holds figures and digests alone, a statement by its head with its string literals
  blanked, and the settings the database was read at, so that a timing of production's copy can be
  committed: `results/production/` and `results/3000000/`, each a `before.json` and an
  `after.json`. A burst reads the Projects view over all time from one to four clients at once.
- **Some parts alone** (`--only`): a change that reaches a few statements has their parts timed by
  themselves, before it and after it, on a fresh copy and on the history,
  `results/series_items/production/` and `results/series_items/3000000/`. The instance's node is
  shared and its speed wanders, so the two engines are read in turns, part by part in one sitting,
  and a row's two times are compared with each other alone.

`report.py` prints the report's tables from the four timings, each record's before and after,
`--copy` giving production's own size on disk; `report.md` holds them. The report gives each part's
time on both records before and after, whether its answer after is the one before, the size at which
it passes two seconds, the plans, the record's size on disk and the burst, and the engine's two
defaults above are read off it. The parts timed alone since have a section of their own, whose times
stand for those parts, and *Past two seconds* names each part by its last timing. Its *One walk*
prices what the walk's event makes one page with the dashboard open read again, the view in view's
rows and its quick filters' counts ([`dashboard-screen.md`](dashboard-screen.md#kept-current)),
summed from the parts on both records against the walk's 30 s, with an open filter's pane's values
beside them (D288); no bar is set for it. `tests/tools/` pins the tools.

## Testing it

The engine's suite is `backend/tests/dashboard/`, a module a file of the package, and the one rule
for every kind of work, a kind's order, the configuration's marker, the outliers among one role and
work done again, in `test_rules.py`, on invented units and on the scenario's units as the stub
labeller gives them; the peers' rule in `tests/dashboard/test_things.py`; what a series cut to its
latest answers in `test_series_latest.py`, and who sent a message in `test_reader_senders.py`; with
the routes' in `tests/api/dashboard/` and `tests/api/test_dashboard_store.py`, the store in
`tests/services/dashboard_store_service/` and `tests/models/test_dashboard.py`, and the load's tool
in `tests/pilot_mcp/`. `tests/support/dashboard.py` assembles a test's own catalogue and reads its
answers; the suite drops the process's catalogue before every test. Every test database holds
Pilot's three system views and the five quick filters, the price file's Prices and the fixed rule's
quota weeks, which the revisions and `post_migration_hook` write into the suite's template. The load
is pinned on an invented file of the workflow's, `tests/fixtures/workflow_views.json`. A test of a
statement's plan reads it on `cloned_app`, a clone of the template that no other test has written to
([`suites.md`](../../../docs/suites.md#the-backends-databases)), as what earlier tests wrote weighs in the
planner's estimates, though it was rolled back or emptied. The refusals' texts are pinned in
`tests/dashboard/test_refusal.py` and the file of states, and the tally's figures
([`collection.md`](collection.md#testing-it)) in `tests/dashboard/test_tally.py`. A read's stop is
proved on the suite's PostgreSQL, a statement held running behind a table's lock
(`tests/support/dashboard.py`, `locked`), a view's read under Waitress serving the app, its client
gone.

**The bounds on a running backend.** `PUT /api/projects/testing/dashboard-bounds`, in testing mode alone
(`backend/app/api/testing_dashboard_bounds.py`), takes, each left out what the app booted with, for
the reads that start from then on:

- `timeout_seconds`, the engine's timeout;
- `hold`, By's counts waiting after their first statement until the next `PUT` or their deadline, so
  that a spec sees the task between its first progress update and its end;
- `strip`, a series' events read alone `held`, until the next `PUT` or its deadline, or `refused`,
  its series answered;
- `points`, `dots`, `items`, `calls` and `batch`, the answers' limits ([above](#the-bounds)), so
  that a test meets each on a few rows.

The Playwright fixture `dashboardBounds` (`frontend/tests/support/dashboard-bounds.ts`) sets it and
gives the backend its own back after the spec; `NONE_LEFT` has the engine refuse every read at its
start, `QUERY_TIMEOUT`.

**The fake collector** (`backend/app/services/fake_collector.py`, `FakeCollector`) serves the
collector's readings route as the collector does, its bearer, its version's `426`, `404`
`TRANSCRIPT_GONE`, `304` and the gzipped reading with its `ETag`, so that no suite asks a collector.
Under pytest the fixture `fake_collector` serves it on a free port and `readings_service` reads it
into the test's `tmp_path` (`tests/conftest.py`, `tests/support/fake_collector.py`). For Playwright
it is mounted at `/api/projects/testing/collector`, in testing mode on a stage other than prd, and each
backend's `COLLECTOR_URL` and `COLLECTOR_TOKEN` point at its own mount
(`frontend/tests/support/backend-env-extensions.ts`). It serves the readings of the scenario a load
handed it, each the collector's own reading of the scenario's files, so a reading's calls are the
facts' ([`collection.md`](collection.md#testing-it)), and those a test hands it. A test drives it
through its verbs, in process or as `POST <base>/fake/<verb>`: `gone` makes a conversation's file
gone, `too-large` has it go on with a line of so many characters, by default past the reader's
bounds, `refuse` refuses every ask (`426` or `500`) or, with none, no more, and `asks` lists each
ask taken with the validator it named. A Playwright spec has them of the `collection` fixture,
`gone`, `goesOn` and `refuse`, which takes a refusal back after the spec.
