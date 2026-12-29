# The dashboard's charts

What a view's card draws on the dashboard's screen ([`dashboard-screen.md`](dashboard-screen.md)):
its rows, a table, or a series in order or over time, with the pointer, the clicks, the window, the
legend and the focus that work on them. Every figure is the engine's answer
([`dashboard.md`](dashboard.md#the-answers)), and no chart library is used. The items behind a row
and a conversation read whole stand beside the chart in the drawer
([`dashboard-reader.md`](dashboard-reader.md)). A view in lanes is drawn as its rows, no
presentation pressed.

## How they are drawn

React renders what changes with the state or with an answer: the rows, a table, the headings, the
legend. What moves by itself is drawn by hand into a node React renders empty: a series' whole plot,
and in every chart what follows the pointer, its panel, the crosshair, the grown dot, a drag's brush
and a dragged heading's name. So a move of the pointer or a gesture under way renders no chart.

- **The geometry** has no DOM: a module of `frontend/src/lib/dashboard/` takes an answer, the
  chart's width and a text measure and gives the marks, `rows-layout.ts` the rows' and
  `series-layout.ts` (`layOutSeries`) a series'. A painter puts them on the page (`rows-chart.tsx`,
  `series-paint.ts`), a series' columns and its dots one path a hue, however many there are.
- **The width** is the card's, down to 320 px (`use-chart-box.ts`), and a chart is laid out anew as
  it changes.
- **The pieces every chart uses** are apart from any one chart: the pointer's panel and the
  crosshair (`use-chart-pointer.ts`, `lib/dashboard/pointer.ts`), the window with its gestures and
  tools (`use-chart-window.ts`, `lib/dashboard/window.ts`, `window-tools.tsx`), Options' frame
  (`options.tsx`), the kinds of event with their signs (`lib/dashboard/events.ts`,
  `event-options.tsx`, `event-sign.tsx`), the legend with what it lights (`legend.tsx`,
  `lib/dashboard/lit.ts`) and the focus's ring (`lib/dashboard/focus.ts`, `focus-ring.tsx`).

## Rows and a table

- **Rows** (`rows-chart.tsx` over `rows-layout.ts`): the legend of the color's values
  ([below](#the-legend)), the headings' row, in sight while the rows scroll, the All row, then a row
  per value of the By, the first 40 and up to 1,000 with Show all, each label cut to its column,
  each measure's bar split by the color, its figure and the peers' median as a tick, titled with
  what the peers are, "the peers' median, over 2 ended projects"
  ([`dashboard.md`](dashboard.md#things-and-their-peers)). A By of Pilot sessions, Pilot turns,
  conversations or Calls gives each row a second line, its time. A row is a button where the view
  drills into its value, and where it is a Call's, whose conversation it reads, the transcript's
  sign after its label. Under the pointer and with the keyboard's focus a row has its controls at
  the label's end, the label cut short of them (`row-control.tsx`): the ring ([below](#the-focus)),
  where a view can be opened on its value, and `≡`, the items behind it in the drawer. The All row
  opens the drawer on all of them.
- **Table** (`rows-table.tsx`, `table.ts`): the All row and the By's rows, a column per measure and
  its n, a row's share of All where the first measure sums or counts, and with a color the first
  stacking measure split over its values; it scrolls both ways inside the card, its headings in
  sight, and draws the first 1,000 rows. A press on a row opens the drawer on its items, and on the
  All row on all; the row the drawer lists is marked. Copy and CSV take every row as its figures,
  unformatted, the instant after the label where the By's values have one: tab-separated to the
  clipboard, comma-separated to a file built on the page.

## A series

A view in order draws the By's values as points in the order they began, and one over time a point
per week, day, weekday or hour, its By playing no part (`series-chart.tsx` over `series-layout.ts`).
A panel per measure stands one under the other over one axis, each on its own scale:

- **A sum or a count** draws a column a point, stacked by the color. **A measure over the items of a
  part** draws each item as a dot, side by side within its point. **Any other measure**, and a sum
  with the columns off, draws a dot a point, in the hue of the point's largest value of the color,
  joined by a line over time.
- **The axis** names as many points as have room: a quota week by its number and the day it starts
  on, a day with its weekday, an hour, a point in order by its day, each day in the short numeric
  form of the browser's locale, "24-12" or "12/24". A name the same as the last one is left out. The
  running quota week is hatched, for as long as the catalogue has it running. A marked point stands
  on the marks' tint.
- **Off the axis**: what has no value on the axis, as the row of none, is no point; a line over the
  plot says what it is and its first figure.
- **What a panel says of itself** stands beside its heading, cut to its room and whole in its
  tooltip (`series-words.ts`): its measure on All, the median and the peers it is over, the items it
  draws as dots, and how many items the band reads and from which on it draws, or that it is
  withheld.
- **The latest points and dots.** The engine answers the latest 2,000 points and the latest 4,000
  dots a panel ([`dashboard.md`](dashboard.md#the-answers)), and a line under the chart says how
  many there are: "The latest 2,000 of 8,250 points", and one per panel cut, "The latest 4,000 of
  12,345 dots of Cost per conversation (median)" (D402).
- **Relative** reads each panel that has a median in multiples of it, the median's line "1×". No
  mark moves, each panel being on its own scale: the scale's words and the median's change alone.

A panel's heading sorts nothing, a series having no sort, and is dragged down the chart to move its
panel; its menu and its × are a column's
([`dashboard-screen.md`](dashboard-screen.md#the-measures)). A series with no point keeps its
headings.

### What it draws

Options, the icon after Relative in the card's head, opens one panel, "What the chart draws", over a
series, and is greyed over rows and a table. It stays open over a change, each change taking the
entry in place (`series-options.tsx`, `lib/dashboard/series-options.ts`). What it chooses is the
state's `dw`, `roll`, `mk` and `ev` ([`dashboard.md`](dashboard.md#a-views-state)), so the tab's and
a saved view's:

- **Columns**, on by default; off, a sum is drawn as a dot a point.
- **Dots**: All, The outliers or None. Until one is picked the choice is automatic, every dot while
  at most 200 are in view and the outliers alone past that, by the panel that would draw the most; a
  circled i says what it chose and why. The focus's dot is drawn whatever is chosen. A ring stands
  round each outlier, at the top of its column where columns are drawn, but with None.
- **Median**, on by default: the peers' median, dashed, and the rolling one.
- **Band**, on by default: the rolling quartiles as an area. Under it its length in two number
  fields, the items the band reads and the items that come before the first it draws at, greyed with
  Band off. A number is taken as its field ends on it, by Enter, a step or leaving it; one that is
  no whole number from 1 to 9,999 gives way to the view's.
- **A switch per kind of marker** the series has, and on a line one per kind of event, each with its
  count in view.

A part that none of the points in view can draw is greyed, with why in its tooltip and its setting
kept. Only the length asks anything: the band is the engine's, so the series is read again.

### The markers

A marker is a dashed line across the panels at its moment (`series-markers.ts`): where a version was
first seen, or, in another colour, where the model or the effort a role runs with changed. Its kinds
and their names are the catalogue's, every kind shown until one is turned off. Its label stands over
the plot, on the first of two lines where it meets no other label, right of its line or, where that
runs off the chart, left of it; one that fits on neither is left out and its line kept, and the
pointer's panel names it. No marker stands on a weekday's or an hour's axis, on which no moment
falls.

### The events

Under a series on a line, in order or over time by the week or the day, stands a strip that marks
each point holding an event of a kind drawn, an error's in the danger colour (`series-events.ts`).
The errors alone are drawn until a person chooses otherwise in Options, where the kinds stand under
*Error events* and *Other events*, each with its sign. The kinds, their order and which are errors
are the answer's; a kind the page has no sign for, as one the labeller declares, has a dot.

The events are a read of their own, `GET /api/projects/ui/dashboard/series/events`, asked once the series stands
and never holding it up (`use-series-events.ts`). The strip's room is kept while they are on their
way. A scope with no event says so in the strip's place. Where the read fails the strip is left out,
and the line under the chart, Options and the banner, with its Retry, say so. A weekday's or an
hour's axis has no strip and asks nothing.

## The pointer

Over a chart the pointer has a panel beside it, right of it or, where there is no room, left of it,
and under or over it where neither side has room. The page moving under a pointer that stands still,
by a scroll or as the chart is drawn anew, is read as a move. While a button is held the pointer
reads nothing, and nothing follows it but a drag's own brush.

- **Over a series** (`series-pointer.ts`) a crosshair stands at the point across every panel, and
  the dot under the pointer grows and brightens. The panel has each measure's figure there, its
  multiple of the median and its n, the part a mark in the scope holds with its share, and the
  rolling median with its quartiles; the point's events by kind, the errors first, a kind not drawn
  faint; the item whose dot the pointer is on; what a click does; and the point's first six markers
  with how many more there are.
- **Over a row** (`rows-pointer.ts`) the panel has the row's figures in the same way and, over a
  column the color splits, the split with each value's share; over a row's label, the By and the
  whole name. A crosshair stands at the same place on every column's scale, each line with the
  amount it stands for there.

## What a click leads to

`use-drills.ts`, by the rules of `lib/dashboard/scope.ts`; each is a new entry of the history but a
Call's. The data tools' `drill` on a row leads to the same views
([`data-tools.md`](data-tools.md#where-a-row-leads)).

- **A row, and a point in order**, drills into its value: a part's is a level pushed onto the drill
  path, an attribute's a chip that keeps it. The By moves to what the answer says that row opens,
  its `next` ([`dashboard.md`](dashboard.md#the-answers)). A series lands on rows.
- **An item's dot** drills into the item, a level of the item's part.
- **A point over time**: a quota week or a day sets the view's time to itself and steps the grain
  down, from the week to the day and from the day to the hour; a weekday or an hour, whose value
  comes round again, is a chip that keeps it, on rows.
- **A Call's row or dot** opens its conversation in the reader, at that call, in place of the entry
  ([`dashboard-reader.md`](dashboard-reader.md#the-reader)).

A step back up the path to a level drilled from a series brings that series back, in its order or at
its grain. A drill and a step back up let go the sort, the drawer's row, its grain, its item and the
call selected in it. A click leads somewhere only while the answer drawn is of the view at hand.

## The window

A series on a line zooms and pans (`use-chart-window.ts`): the state's `z`, a slice of the points
that were loaded, two at the least where there are two. It asks nothing: each panel's scale, dots, band and words, the
markers, the strip and the counts in Options are of what is in view.

- **A drag** over the plot zooms to the whole points it takes in, under a brush with a panel of its
  own. **A right-button drag** pans; a right click that does not drag does nothing. **Ctrl or Cmd
  with the wheel** zooms about the pointer; **Shift with it**, or a sideways wheel, pans.
- **The tools** stand in the card's head after the presentation (`window-tools.tsx`): pan left and
  right by half the window, zoom in and out by two, Fit, the whole axis, Undo while there is a zoom
  to go back over, and the words of what is in view. A pan is no step of Undo's.
- **A gesture holds its window outside React.** The plot is painted by hand, a frame at a time, and
  the state and the address are written once, as it ends, in place of the entry. A turn of the wheel
  ends 400 ms after its last notch, or at the next press or key. Figures read again meanwhile by the
  walk's event are drawn as it ends.
- **The window lies in one place**, the view's time, By, presentation, grain, drill, chips, quick
  filters and focus: a move that changes one of them lets it go (`windowed`,
  `lib/dashboard/window.ts`). The walk's event leaves it.
- **Undo's steps** (`use-windowing.ts`) are the page's, kept for as long as the tab is open and the
  window is the one they led to: after a reload the window stands and Undo is gone.

On a weekday's or an hour's axis there is no window, a drag does nothing, and its release opens
nothing.

## The legend

Over the rows and over a series stand the color's values, each its hue, its label, its amount and
its share (`legend.tsx`, `lib/dashboard/legend.ts`). The amounts are of the first measure that
stacks; in a series where none does, of the measure the points' dots take their color by, which the
answer names (`colored_by`).

A press on a label while every value is lit lights that one and mutes the rest in the chart; on a
muted one it lights that as well, on a lit one it mutes it, and on the last one lit it lights them
all. A lit label keeps the look it has under the pointer, and none is faint. With the pointer over a
label the chart shows what lighting its value would do. It is the state's `lit`, in place of the
entry, and asks nothing; a new color lets it go. A legend of one value takes no press.

## The focus

The thing a view is opened on, the state's `f`, has no chip: its ring `◎` is its control
(`lib/dashboard/focus.ts`, `use-focus.ts`). Which parts have things a view can be opened on is the
catalogue's (`Dimension.focus`), and which rows, points and items hold the focus the answer's.

- **Where it stands**: on the focus's rows, which stand first with a line under them; on its item's
  row in the drawer; and in a series round each point or dot that holds it, with a label that names
  it and its multiples of the median, points whose labels would meet sharing one. A table draws no
  ring. Where everything a view draws holds the focus nothing is ringed.
- **A press on it** drops the focus, the drill path and the chips staying.
- **On another thing's row**, under the pointer, the ring opens the view on that thing: the engine's
  entry on it ([`dashboard.md`](dashboard.md#a-views-state)), its time, its drill and its By in
  rows, with the columns, the color, Relative and what Options chose as the tab has them, and none
  of the values lit. Where the entry's By refuses every one of those columns with none standing in,
  the entry's own cost and cache misses take their place. The opening reads the rows it leads to
  before it moves there, the card faded meanwhile; a move made in the meantime lets it go.

## Testing them

What a chart draws, says and offers is the unit suite's ([`unit-tests.md`](unit-tests.md)), on the
invented series of `src/testing/dashboard-series.ts`: its rules beside their modules in
`lib/dashboard/`, its marks, its presses and its gestures beside the components in
`components/dashboard/` and the hooks in `hooks/`. The specs `series`, `series-drill`, `events`,
`options`, `pointer`, `window`, `legend` and `focus` of `frontend/tests/dashboard/` hold what takes
the page and the API: that a chart draws and says what the engine answers, what a click, a choice or
a gesture writes to the address and what it asks, what a reload, a tab come back to or Back brings
again, a read refused, and the walk's event. They drive the page through the page object's
`seriesPanel(index)`, `seriesSurface`, `tip`, `option(part)`, `windowTool(name)` and their
neighbours. A spec that needs weeks of days, with their events and markers, loads the scenario
`weeks`, whose figures `backend/tests/dashboard/test_weeks.py` pins, and one that needs the running
week, or a walk that brings more, loads `tally` ([`collection.md`](collection.md#testing-it)).
`dashboardBounds` holds or refuses the events' read alone
([`dashboard.md`](dashboard.md#testing-it)).
