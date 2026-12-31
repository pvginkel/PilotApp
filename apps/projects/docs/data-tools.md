# The data tools' answers

What the projects' work cost and how it went, in words: four routes of the dashboard's query engine
([`dashboard.md`](dashboard.md)), under `/api/projects/dashboard`, which the projects surface's four
data tools call, one each ([`mcp.md`](mcp.md#the-data-tools)), and so do [the fleet's MCP
server's](../../mcp/docs/server.md#the-six-calls-that-no-package-has), under names of their own for three of
them. No control of the screen calls them,
and the screen's own are under `/api/projects/ui/dashboard`. Each reads the catalogue and the facts
the screen's routes read, its reads of the facts under the engine's bounds, and answers in the words
a session outside Pilot reads: what a view shows, the master data a view's state is written from,
things found by words, and the digest of one thing. They read every project and write nothing, and no
answer holds a transcript's text. As every route of the engine's, they answer a signed-in editor
alone, `401` and `403` otherwise ([`sign-in.md`](sign-in.md)), and a read past the engine's bounds is
its `409` ([`dashboard.md`](dashboard.md#the-bounds)).

| Route | Tool, and the fleet's MCP server's where it has another name | Answers |
|---|---|---|
| `GET /api/projects/dashboard/words?state=&things=&rows=&budget=` | `read_view`, `query_analytics` | what a view shows ([below](#a-view-in-words); `words.py`, `WordsService`) |
| `GET /api/projects/dashboard/master-data?part=&keys=&dimension=&state=&words=&budget=` | `describe_data`, `describe_analytics` | one part of the master data ([below](#the-master-data); `master_data.py`, `MasterDataService`) |
| `GET /api/projects/dashboard/things?words=&kind=&project=&budget=` | `find_work` | things found by words ([below](#things-found); `search.py`, `SearchService`) |
| `GET /api/projects/dashboard/digest?thing=&sections=&gap_min=&budget=` | `read_work`, `analyze_work` | a thing's digest ([below](#the-digest); `digest.py`, `DigestService`) |

`things`, `keys` and `sections` are repeated, one value each.

## What every answer holds to

- **A thing is one token**, `<dimension>:<key>`, as a view's focus writes it: a value of a part
  that has things ([`dashboard.md`](dashboard.md#things-and-their-peers)), a project by its id, a
  Pilot session by its Session's id, a unit of a Work Unit Kind by its id. `find_work` hands it
  back, a row of `read_view` carries it as its `token`, and the tools take it as written. A value
  of any other dimension is written the same way, `model:<value>`, and the row of none
  `<dimension>:~`.
- **A figure comes with its baseline** (`things.py`, `Baseline`): its peers' median, their first and
  third quartiles, how many they are, and what they are in words, `over`, "2 ended projects", on
  the engine's one rule of peers, so that the median an answer gives is the one the screen draws.
  A figure is rounded to four significant digits (`words_state.figure`), and its multiple of the median,
  `times`, to two places, none where the median is 0.
- **Times** are in the engine's zone, `DASHBOARD_ZONE`, with their offset, never UTC instants; a
  duration is a number of seconds. `as_of` is the end of the collector's last walk
  (`walk_service.latest_walk_end`), none before a first one.
- **An address** is `#dash/` and the state in its normal form, its time range fixed as it stands at
  the call (`planner.fixed`, as the address route's `fix_time` writes it), so that a link shows a
  week later what the answer read. A row's `drill` is the address of the view a click on it gives,
  its time fixed the same way, and its `open` the thing's page in the app, where it has one
  ([below](#where-a-row-leads)).
- **Each measure comes with its definition** (`words_state.definition`): its figure's line, then
  "<Aggregate> over the <items>: <the aggregate's line>.", then "Only the rows where …" for its
  filters; a ratio's line, then "<numerator> over <denominator>.".
- **The engine's texts are the outside's**: a definition, a note or a refusal a tool passes on names
  nothing of Pilot's inside ([`mcp.md`](mcp.md#the-projects-surface)). A refusal sends its reader to
  `describe_data` by that name, for which the fleet's MCP server puts its own.
- **16 KB at most**, the answer saying what it left out ([below](#the-cap)).

### Where a row leads

`drilled` (`drill.py`) is the page's rule for a click on a row
(`frontend/src/lib/dashboard/scope.ts`, `drilled`), on the server, the By moving to what the row
opens, its `next` ([`dashboard.md`](dashboard.md#the-catalogue)): a project's to its units of the
widest Work Unit Kind where it holds one in the view's time, else to its Pilot sessions. A part's
row pushes a level onto the drill, a level of a part the drill holds already replacing it and those
under it; an attribute's row adds a chip that keeps its value, in place of a plain chip on it. A
drill from a series in order lands on rows. A point over time is a span of time (`timed`): a quota
week or a day sets the view's time to itself and steps the grain down, and a weekday or an hour is a
chip that keeps it, on rows. A drill lets go of the sort, the drawer's row, its grain, its item, the
call selected and the chart's window, so that the engine reads it back as written. A row of a part
with nothing below it drills into nothing. A Call's row (`read_in`) opens the dashboard's reader on
its conversation, the call selected and the view's sort kept, or the drawer on its calls where it
has no conversation; it names its conversation, `conversation`, by its token and its name, and
carries no text of it.

`open` is the path of a thing's page in the app, which its part declares (`Thing.page`): a
project's `/projects/<folder>`; a Pilot session that runs an item, a work item or a job of Pilot's,
its session log, `/projects/<folder>/sessions/<id>`, and one of a conversation the conversation's
page, `/projects/<folder>/conversations/<id>`. A chat, a unit and the values of every other
dimension have none.

### The cap

`cap.py`, `BUDGET = 16 * 1024`. Each route takes `budget`, in bytes, 16384 by default and at most,
and counts its answer as the compact JSON it sends, in UTF-8 (`_size`, `backend/app/api/dashboard_data.py`),
returning the answer's schema whole so that spectree sends those very bytes. Past it, `within` cuts
the answer's parts in a fixed order, each by the fewest of its last items that bring the answer
within the budget, else whole, before the next is touched, and each cut names itself in `cut`:
"rows: the leading rows from rank 6 on, 1 of them, past the answer's 16384 bytes". What a route
never cuts stands whatever its size: a view whose own parts pass the budget is refused
([below](#a-view-in-words)), and an answer of another route whose uncut parts pass it answers past
it. The tools send no `budget`.

## A view in words

`GET /api/projects/dashboard/words` reads the state as the screen does and tells it as its presentation
draws it (`WordsService.view`): rows and a table through `RowsService.answer`, a series in order or
over time through `SeriesService.answer`, the lanes through `LanesService.answer`, every row of the
view read and the answer choosing what it tells. A state with faults is the engine's refusal
([`dashboard.md`](dashboard.md#a-views-state)). The answer, `ViewWordsResponseSchema`:

- `address` and `as_of`; `shown`, the view in one line, `<measures> by <By>, <presentation>,
  <time>[, colored by <color>]`, a measure named `<figure> (<aggregate>[ per <grain>])` or by its
  ratio's name, a preset time by its label, and a series over time leaving its By out, which plays
  no part there, "Cost (sum), over time by day, all time"; `presentation`; `scope`, the focus as
  its token, each drill level, each chip, "Keeps …" or "Marks the rows where …", and each quick
  filter on, a value named from its closed list, an instant in the zone, else as written;
  `window`, the view's time as spans; `by`; and `order`, the rows' order in words, "In time, the
  earliest first".
- `measures`: each `key`, `name`, `unit` in words, `definition`, `total` on the All row,
  `baseline`, `refused` and `stand_in` where the By refuses it, and `band`, the band's latest value
  `{first, median, third}`, none where none is drawn.
- `rows`: the leading `rows`, ten by default and none at 0, and every row the `things` name,
  whatever its rank; each with its `token`, `label`, `at`, `rank` in the view's order, `focus`,
  `marked`, `values` and `times`, one a measure, `drill`, `open`, `conversation` and `named`, and a
  point's or a lane's `starts_at` and `ends_at`. The rows that hold the view's focus come first, and
  `order` says so, "The focus first, then by …"; where every row holds it, none is marked. A series'
  rows are its points along the axis, each measure's baseline the median its panel draws, over its
  points or its dots; one cut to its latest points tells the leading of those, each by its rank
  among all. The lanes' rows are its lanes in the order they began. `total_rows` counts every row.
- `color`: its dimension, the measure its amounts are of, the first that splits by it or, in a
  series where none does, the one its points are colored by, its five largest values, each a token,
  a label and an amount, and `more`, how many it holds besides; the lanes' the one their runs are
  drawn in, its amounts the runs' cost.
- `markers`: a series' markers in range, of the kinds the state's `mk` names and of every kind where
  it has none, the earliest first, each `kind`, its label, `at`, and `label`, "2.1.317 → 2.1.318"
  or "<role>: <model effort> → <model effort>"; none where the view draws none, as with `mk=none`,
  whose rows then have the bytes the markers took.
- `notes`, each opening on its part as written: the parts dropped, as every answer's; how many of
  its points, or of a measure's dots, a series cut to the latest draws, its medians being over
  those; a thing asked for that no row holds or that is of another part than the By's; a chip's or a
  measure filter's value that keeps no row in the view's time and scope, with the nearest that would
  (`keeping_none`, through the filter pane's read, `CountsService.values_of`); a median over fewer
  than five peers, or over none where the view has rows (`few`); and a range the calls do not reach,
  or of which fewer quota weeks are known than it names (`reached`). Where the range reaches no
  call, the filters' notes are left out; fewer quota weeks known keeps them, since the view still
  reads rows:

  ```text
  c=model:a,b: no row in the view's time and scope has Model "b". The nearest that would: model:a.
  m=cost.sum: its median is over 2 ended Pilot sessions, fewer than 5 peers.
  t=l8: 2 quota weeks of the 8 it names are known, so the view reads those.
  ```

- `cut`. The cap cuts the leading rows the things did not name, from the last; then the color's
  values, the smallest first; then the markers, the earliest first; then the rows the things named,
  from the last. The address, the line, the scope, the measures and the notes are never cut, so a
  state whose answer is still past the budget with all of those cut is refused (`capped`), a
  fault of its `m`, saying how many bytes the view's own parts take and that fewer measures fit:

  ```text
  - m=cost.sum&…: the view's own parts, its address, its line, its scope, its measures with their definitions and its notes, take 16502 bytes, and no answer cuts them: with every row, value of the color and marker cut, the answer takes 16611, past its 16384. Fewer measures fit.
  ```

## The master data

`GET /api/projects/dashboard/master-data` answers one `part` of what a state may name, as it stands at the
call (`MasterDataService.part`), so that no tutorial lists it. The page reads its catalogue through
its own route, whole ([`dashboard.md`](dashboard.md#the-catalogue)), and this one reads the same
catalogue in the outside's words, within the cap:

- `dimensions`: each `key`, `label`, `group`, `definition`, `focus` where its values are things,
  `closed` where its values are a closed list, an order's `base`, a time's `unit`; and the kinds of
  marker.
- `measures`: the `figures`, each with its unit in words, the rows it is of, its default
  `aggregate`, and the `aggregates` and `grains` it takes (`Catalogue.grains_of`, the reader's rule
  too); the `aggregates`, the `grains` and the `ratios`, each defined.
- `values`, with `dimension`: that dimension's values in the scope of `state`, all time, `t=all`,
  where none is given, narrowed by `words`, each `token`, `label`, `count`, `cost` and
  `definition`, as the filter pane reads them, at most 200 with `total` counting all; a closed list
  whole, the values no row holds after the others in the list's order, their `count` 0, and their
  `cost` 0 where the dimension's fact has a cost; and the scope's `address`, its time fixed.
- `time`: the `ranges`; the `quota_weeks`, newest first, each `key` as `t=wk,` names it, `label`,
  "2026-W46", `starts_at` and `ends_at` in the zone, and `running`; and the `zone`.
- `views`: the `saved_views`, each `name`, `key`, `origin`, `note` and `address` as saved; the
  `quick_filters`, each `key`, `label`, `note`, `condition`, whether it `marks`, its `amount` and
  its `address`, the view `b=<key>` turns it on in.

`keys` narrows every list of the part to the entries it names, a saved view by its name too and a
value by its key as a state writes it or decoded. A key that names none is a note, never a
refusal, `keys=projekt: no dimension or kind of marker has that key. Did you mean "project"?`.
Every part carries `as_of`, its `notes`, the values' state's dropped parts among them, and `cut`;
the cap cuts the part's lists in their order (`CUTS`), each from its last entry. A refusal is `400`:
`VALIDATION_FAILED` for the values with no dimension, or one there is not, and for `dimension`,
`state` or `words` on another part; `STATE_REFUSED` for the values' state with faults.

```text
Cannot list values because no dimension is named: describe_data("values", dimension="model") lists the models, and describe_data("dimensions") lists the dimensions.
Cannot list the values of "projct" because it is no dimension. Did you mean "project"? describe_data("dimensions") lists them.
```

## Things found

`GET /api/projects/dashboard/things` searches every part that has things, in the catalogue's order, naming
none: the project, the Pilot session and each Work Unit Kind's part (`SearchService.find`). A
part's `Thing` declares what a thing of it is found by: its `name`, its `texts` (a project's folder,
a unit's key), its `card` (a project's ticket, a unit's card) and its `number` (a work item's
`seq`). A thing is found where every word of `words`, the case aside, is held by its name or a
text, or where the words whole are its name, a text, its card or its number, `12` or `#12`, one
past 2147483647, which no item's number holds, found as words alone; a card is matched whole
alone, so `P-23` does not find `P-230`. A project is named by its name, else its
folder; a Pilot session by its work item's number and title, else its chat's kind, else its kind's
name, as the rows name it.

`kind` narrows the search to one part, by its key; `project`, by the project's id, its folder, a
link of Pilot's to the project or a thing of it ([`permalinks.md`](permalinks.md)) or
`project:<id>`, to that project's things: a project and a Pilot session by their own table, a unit
by its Calls, so that a unit with no Call there is left out. At most ten (`FOUND`): those the words
are whole first, then by part in the catalogue's order, each part's latest begun first; `total`
counts every thing the words found. A note says how to narrow them where more were found, `1 more
thing holds the words: kind or project narrows them.`, and how they were looked for where none
was. Each thing carries its `token`, its `kind`, the part's key, and `kind_name`, its noun, its
`name`, its `project` `{token, label}`, its `state`, `running` or `ended`, its `first_call` and
`last_call`, their `cost`, read over the Calls down the part's path as the screen's rows read them,
a stand-in counting as a Call, and its `open`. A unit's project is the one its Calls cost most in; a
unit with no Call at all is found where no project is given, its project, calls and cost none. The
answer reads no view and carries no `address`; the cap cuts the things from the last.

A refusal: `400` `VALIDATION_FAILED` for words with nothing in them, and for a kind no thing is of,
with the nearest and the kinds there are; `404` `RECORD_NOT_FOUND` for a project no id or folder
names, as `get_project` has it.

```text
Cannot find work because no words are given: a name, a card or a number, as in find_work("Scale the recipes").
Cannot find work of the kind "erand" because no thing is of that kind. Did you mean "errand"? The kinds are "project", "psession", "errand" and "leg"; describe_data("dimensions") defines each, its focus true.
```

## The digest

`GET /api/projects/dashboard/digest` reads one `thing` as the entry `f=<thing>` reads it
([`dashboard.md`](dashboard.md#a-views-state)), in the `sections` asked for, of `now`, `figures`,
`timeline` and `problems`, every one where none is named (`DigestService.read`). A part no view
opens on, a key no thing of it has, or a token with `&` in it, is refused as a focus is, `400`
`STATE_REFUSED`, the fault named as the thing was written, with the nearest names, and a section
there is not, or a `gap_min` under 1 or past the most a duration holds (`GAP_MIN_MOST`), is `400`
`VALIDATION_FAILED`:

```text
Cannot read the work because its thing has 1 fault.
- thing=erand:<id>: "erand" is no focus. Did you mean "errand"? A focus is project, psession, errand or leg.
A thing reads <dimension>:<key>, its part one a view opens on, as find_work hands it back, as in psession:<id>.
```

The answer names the thing, `thing`, `kind`, `kind_name`, `name` and `project`, with `as_of`, each
section asked for, none for the others, and `cut`. A thing's Sessions are its own where it is a
Pilot session, those it works for a project, and for any other thing those its Calls ran in; its
asks are those of the items its Sessions put, a project's those of its items. Each section ends on
its `address`, its time fixed.

- **`now`**, where the thing stands: `ended` where its part says it ended; else `held` where one of
  its Sessions has an open Hold, `held` naming the hold's kind; else `waiting` where an ask handed
  to a person is open and none of its Sessions is starting or running; else `running`. `since` is
  the end, the hold's start, the earliest open ask's handing, or the earliest step in progress's
  start. `asks`, each document with its open asks and since when; `runs`, each of its Sessions that
  runs a Work and has not ended, a project's running work items and jobs alike, the earliest begun
  first, with its `steps` `{done, of, in_progress, since}`, its `open` and its `eta`, the badge in
  the app's words, as `get_project`'s running work carries it
  ([`projects-screen.md`](projects-screen.md#the-time-its-work-still-takes)), none where the badge shows none:
  no tool estimates. `last_call`; and for a thing that ended `ended_at` and `outcome`, its part's to
  say (`Thing.ended_at`, `Thing.outcome`): a project's latest finish, with no outcome; a Pilot
  session's item's done, else its Session's end, with the item's done cause, else the Session's
  state; a unit's end and its Unit Outcome. Its address is the entry's view.
- **`figures`**, read from two views By the thing's part opened on it over all time,
  `t=all&by=<part>&m=…&f=<thing>`, among every project's things, `every`, and with
  `c=project:<id>` among its project's, `project`, a project reading the first alone. The measures
  name no kind of the workflow: the cost, the Calls, the misses' cost, the rework share and the
  peak context (`FIGURES`); the parts one level down, `units.count.<next>` where the work units
  offer both parts, else `calls.count.<next>`, and their cost per part, `cost.mean.<next>`; and the
  labeller's own measures, `<figure>.sum` of each Unit Measure, where the part has units, one the
  thing has none of left out. Each figure is `{key, name, unit, definition, value, project,
  every}`, each of the last two `{baseline, times, rank, of}` or none: `rank` one more than the
  peers above it, none where the thing has no value of the figure, and `of` the peers and it. The
  time figures (`TIMES`) are read for the thing and every peer alike and set against the peers'
  rule as the others are: `elapsed`, from its first Call to its last; `held`, its Sessions' Holds
  merged and clipped to that span; `waited_on_person`, each of its asks from its handing to its
  answer or its close, merged and clipped alike; `active`, `elapsed` less the two. `partial` holds
  for a thing still running. Its address is the thing among every project's peers.
- **`timeline`**: its `parts` one level down (`Dimension.next`, a project's its Pilot sessions
  whatever its row opens), the earliest first, each its `token`, none for its Calls in no part,
  named by the part's row of none, its `name`, its `start` and `end`, its first and last Call, its
  `active` time, its span less the thing's holds and asks in it, its `cost`, and its `round` and
  `outcome` where its part says; `gap_min`, 30 by default; and its `gaps`, each stretch of `gap_min`
  minutes or more between two of its Calls, `start`, `end`, `seconds`, `cause`, `detail` and
  `before`, the part whose Call ended it. A gap's cause is the one whose spells, added up within it
  and those that overlap counted once, cover the most of it (`_cause`): `hold`, a Hold of its
  Sessions, detailed by its kind; `ask`, an ask of it handed to a person, by its document; `wait`, a
  Wait its Sessions put, a project's of its items, from its making to its close, by its title;
  `ci_build`, a CI build one of its Calls' tool calls waited on, from the request to the return,
  "job #number"; `unknown` where none covers it; and of two that cover as much, the first in that
  order. Its `detail` is that of its spell covering the most of the gap. Its address is the entry's
  view in lanes.
- **`problems`**: each kind of trouble its part has a measure of, over all time, against the median
  of its peers among every project's, a peer with none counted as 0: the error events, split by
  their kind; the failed turns; the cache misses, with their cost, split by their cause; the waits
  past the cache's lifetime; the compactions; the rewinds (`TROUBLES`); the parts done again, with
  their cost, where the work units offer the part and the one below it; and the flaky test runs,
  the Test Runs with a flaky failure run by a tool call of its Calls, by a CI build one of them
  waited on, or by one of its Work Units. Each `troubles` entry is `{key, name, definition, count,
  median, amount, amount_median, by}`, `by` its split. `outliers`: its parts far above their role's
  usual cost, by the outlier rule the screen draws ([`dashboard.md`](dashboard.md#the-answers))
  among the ended parts of their role, the furthest above first, five at most, `more` the rest.
  `none` holds where no trouble's count is above its peers' median, or above 0 where it has no
  peers, and no part is far above; `over` says what the peers are. Its address is the thing's
  events by kind.

The cap cuts the timeline's parts, its gaps and the parts far above, then the asks, the runs and
the figures, each from its last.

## Testing it

The engine's side is `backend/tests/dashboard/`: `test_things.py` the peers' rule, `test_words.py` a
view in words, `test_master_data.py`, `test_search.py` and `digest/` the other three answers,
`test_drill.py` each drill read back by the engine as written, `test_opens.py` what a row opens, and
`test_cap.py`; the routes are `TestGetViewInWords`, `TestGetMasterData`, `TestFindThings` and
`TestDigest` in `tests/api/dashboard/`, where `test_dashboard_data_digest.py`'s
`test_a_data_tools_answer_is_sent_as_the_bytes_its_cap_counted` holds each route's body to the bytes
its cap counted, on a project named in several scripts, and `test_dashboard_data_texts.py` holds the
texts of the four answers and of their refusals to the outside's words. The tools on an invented scenario are
[`mcp.md`](mcp.md#testing-it)'s, and [the fleet's MCP server's](../../mcp/docs/server.md#testing-it).
