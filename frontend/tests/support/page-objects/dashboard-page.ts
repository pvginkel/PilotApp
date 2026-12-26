import { expect, type Locator, type Page, type Request } from '@playwright/test';
import { DashboardReader } from './dashboard-reader';

/** A dashboard address of a view tab and its view's state, after the app's path (F160.3). */
export const dashboardAddress = (state: string, tab = 't1') => `#dash/${tab}/${state}`;

/**
 * The dashboard (F160), the second screen beside Projects: its screen, and the reads of its module,
 * which the page loads at its first opening (F160.2); the line of view tabs, Close all and the new
 * view's copy-plus (F161.2); the new tab's panel, its find, Start from scratch and its two lists of
 * views (F161.4); the global toolbar, the one view's tab at its left, the time and its picker
 * (F162.2), Reset and Save view, its pane asking a name (F161.5), the banner under it, the main
 * area, which scrolls; the scope above the card, the drill path and its segments, each a level's
 * kind and value (F162.3), the chips, each its sign, its words and its ×, the filter picker and a
 * dimension's pane, its search, its values, Is or Is not, Filter or Mark, Add or Apply, Add as quick
 * filter and its name, and Remove (F162.4); the quick filters' line under them, each its name, its
 * count, its amount and its ×, and the dialog its × asks (F162.6); and the view's card: its head, By
 * and its list, the presentation's Rows, In order, Over time and Table, the grain over time, Color
 * and its list, Relative, and the table's Copy and CSV (F163.1 to F163.3, F163.7), each list's search, its groups and its entries, each its pick,
 * its count and its star, By's "n hidden"; + Measure and its groups of measures (F163.4); a
 * measure's heading, its name, its arrow, its menu's sign and its ×, its panel with the aggregate
 * and the grain, Filter… and Edit…, a heading dragged and the line of its drop; a threshold's pane,
 * its way back, what it is on, its operator and number, Is or Is not, Filter or Mark, Add or Apply,
 * Add as quick filter and Remove (F162.5); + Measure's ratios, a person's pencil and ×, New ratio…,
 * the dialog the × asks, and the ratio's form, its name, its sides, each its figure, aggregate,
 * items and filters, its format and Save (F163.6); what the By refuses (F163.5); the
 * legend, the headings' row, the All row and a row per
 * value of the By, each its label, its time where it has one, and a figure per measure; the medians,
 * each with its hover's words, and the cut past 40 rows; the table, its headings, its All row and its rows, each its label, its
 * time and its cells; a series (F163.3, F164.1), its plot, a panel per measure with its scale's
 * figures, its columns, its line, its dots, its band, its medians and its rings, and what it says
 * beside its title (F164.2), the points named on its axis and the axis' own name, the running quota
 * week, what lies off the axis, and the lines under it past the points and the dots answered; and
 * what follows the pointer over a chart (F164.3), its panel and its lines, the crosshair and the dot
 * under it, and a series' surface it is read on; and the window of a series on a line (F164.5), its
 * tools in the card's head, its Undo and the words of what is in view, and the brush of a drag that
 * zooms; and a series' markers, their lines and their labels, and Options (F164.2), its panel, its
 * switches, each with its count where it has one, its choice of the dots and what the automatic one
 * chose, and the two fields of the band's length; and the events under a series (F164.6), their strip,
 * its cells and the line that says why it holds none, the line under the chart where they failed, and
 * Options' switch of each kind; and the legend's values, which light and mute the chart's (F164.4), and
 * the focus's ring on a row and its label in a series (F164.7); and the drawer (F165.1), the head's
 * Items toggle and a row's sign that open it, its divider, its head, its cross, how many items it lists,
 * their grain, the way back from an item's calls, and the list, its headings, which sort it, and its items,
 * each its name, its time, its cells, its ring and, where a press on it reads a conversation, the
 * transcript's sign, as a row by Call has it; and the reader in its place (F165.2, `dashboard-reader.ts`).
 */
export class DashboardPage {
  /** The conversation read in the drawer. */
  readonly reader: DashboardReader;
  readonly screen: Locator;
  readonly toolbar: Locator;
  readonly reset: Locator;
  readonly saveView: Locator;
  readonly savePane: Locator;
  readonly saveName: Locator;
  readonly saveNote: Locator;
  readonly save: Locator;
  readonly time: Locator;
  readonly timeWords: Locator;
  readonly timePicker: Locator;
  readonly from: Locator;
  readonly to: Locator;
  readonly apply: Locator;
  readonly month: Locator;
  readonly monthBefore: Locator;
  readonly monthAfter: Locator;
  readonly days: Locator;
  readonly ranges: Locator;
  readonly weeks: Locator;
  readonly timeFoot: Locator;
  readonly tab: Locator;
  readonly tabClose: Locator;
  readonly line: Locator;
  readonly lineTabs: Locator;
  readonly lineNames: Locator;
  readonly closeAll: Locator;
  readonly newView: Locator;
  readonly panel: Locator;
  readonly find: Locator;
  readonly scratch: Locator;
  readonly systemViews: Locator;
  readonly savedViews: Locator;
  readonly removeDialog: Locator;
  readonly banner: Locator;
  readonly bannerText: Locator;
  readonly retry: Locator;
  readonly closeBanner: Locator;
  readonly main: Locator;
  readonly scope: Locator;
  readonly path: Locator;
  readonly pathSegments: Locator;
  readonly pathKinds: Locator;
  readonly pathValues: Locator;
  readonly chips: Locator;
  readonly addFilter: Locator;
  readonly filterDimensions: Locator;
  readonly pane: Locator;
  readonly paneSearch: Locator;
  readonly paneValues: Locator;
  readonly paneLabels: Locator;
  readonly paneAmounts: Locator;
  readonly paneIsNot: Locator;
  readonly paneMark: Locator;
  readonly paneApply: Locator;
  readonly paneRemove: Locator;
  readonly paneQuickFilter: Locator;
  readonly quickFilterName: Locator;
  readonly quickFilterSave: Locator;
  readonly quickFilters: Locator;
  readonly quickFilterRemoveDialog: Locator;
  readonly card: Locator;
  readonly cardHead: Locator;
  readonly by: Locator;
  readonly byWords: Locator;
  readonly byMore: Locator;
  readonly color: Locator;
  readonly colorWords: Locator;
  readonly presentation: Locator;
  readonly rowsPresentation: Locator;
  readonly orderPresentation: Locator;
  readonly timePresentation: Locator;
  readonly tablePresentation: Locator;
  readonly grains: Locator;
  readonly relative: Locator;
  readonly copy: Locator;
  readonly csv: Locator;
  readonly table: Locator;
  readonly tableHeads: Locator;
  readonly tableAll: Locator;
  readonly tableRows: Locator;
  readonly tableLabels: Locator;
  readonly tableTimes: Locator;
  readonly legend: Locator;
  readonly legendValues: Locator;
  readonly byHeading: Locator;
  readonly measureHeadings: Locator;
  readonly measurePane: Locator;
  readonly measurePaneName: Locator;
  readonly measurePaneClose: Locator;
  readonly measurePaneFilter: Locator;
  readonly measurePaneEdit: Locator;
  readonly threshold: Locator;
  readonly thresholdBack: Locator;
  readonly thresholdName: Locator;
  readonly thresholdRows: Locator;
  readonly thresholdItems: Locator;
  readonly thresholdRowsAlone: Locator;
  readonly thresholdNumber: Locator;
  readonly thresholdIsNot: Locator;
  readonly thresholdMark: Locator;
  readonly thresholdApply: Locator;
  readonly thresholdQuickFilter: Locator;
  readonly thresholdRemove: Locator;
  readonly newRatio: Locator;
  readonly ratioRemoveDialog: Locator;
  readonly ratioForm: Locator;
  readonly ratioName: Locator;
  readonly ratioTaken: Locator;
  readonly ratioFormat: Locator;
  readonly ratioSave: Locator;
  readonly ratioBack: Locator;
  readonly addMeasure: Locator;
  readonly addMeasureGroups: Locator;
  readonly dragGhost: Locator;
  readonly dropMark: Locator;
  readonly refused: Locator;
  readonly all: Locator;
  readonly allValues: Locator;
  readonly rows: Locator;
  readonly labels: Locator;
  readonly times: Locator;
  readonly medians: Locator;
  readonly medianTitles: Locator;
  readonly empty: Locator;
  readonly cut: Locator;
  readonly series: Locator;
  readonly seriesPanels: Locator;
  readonly seriesNames: Locator;
  readonly seriesCaption: Locator;
  readonly runningWeek: Locator;
  readonly runningWords: Locator;
  readonly offAxis: Locator;
  readonly seriesCut: Locator;
  readonly seriesSaid: Locator;
  readonly seriesDotsCut: Locator;
  readonly seriesSurface: Locator;
  readonly rowsChart: Locator;
  readonly tip: Locator;
  readonly tipHeads: Locator;
  readonly cross: Locator;
  readonly crossWords: Locator;
  readonly hotDot: Locator;
  readonly brush: Locator;
  readonly windowTools: Locator;
  readonly inViewWords: Locator;
  readonly undoZoom: Locator;
  readonly seriesMarkers: Locator;
  readonly seriesMarkerLabels: Locator;
  readonly eventStrip: Locator;
  readonly eventCells: Locator;
  readonly errorCells: Locator;
  readonly noEvents: Locator;
  readonly eventsFailed: Locator;
  readonly options: Locator;
  readonly optionsPanel: Locator;
  readonly optionsClose: Locator;
  readonly dotsOption: Locator;
  readonly dotsInfo: Locator;
  readonly dotsInfoWords: Locator;
  readonly bandLength: Locator;
  readonly bandReads: Locator;
  readonly bandBefore: Locator;
  readonly focusLabels: Locator;
  readonly items: Locator;
  readonly drawer: Locator;
  readonly drawerDivider: Locator;
  readonly drawerTitle: Locator;
  readonly drawerClose: Locator;
  readonly drawerCount: Locator;
  readonly drawerGrain: Locator;
  readonly drawerBack: Locator;
  readonly drawerList: Locator;
  readonly drawerSorts: Locator;
  readonly drawerItems: Locator;
  readonly drawerNames: Locator;
  readonly drawerTimes: Locator;
  readonly drawerEmpty: Locator;

  constructor(private readonly page: Page) {
    this.reader = new DashboardReader(page);
    this.screen = page.getByTestId('dashboard');
    this.toolbar = page.getByTestId('dashboard.toolbar');
    this.reset = page.getByTestId('dashboard.reset');
    this.saveView = page.getByTestId('dashboard.save-view');
    this.savePane = page.getByTestId('dashboard.save');
    this.saveName = page.getByTestId('dashboard.save.name');
    this.saveNote = page.getByTestId('dashboard.save.note');
    this.save = page.getByTestId('dashboard.save.save');
    this.time = page.getByTestId('dashboard.time');
    this.timeWords = page.getByTestId('dashboard.time.words');
    this.timePicker = page.getByTestId('dashboard.time-picker');
    this.from = page.getByTestId('dashboard.time-picker.from');
    this.to = page.getByTestId('dashboard.time-picker.to');
    this.apply = page.getByTestId('dashboard.time-picker.apply');
    this.month = page.getByTestId('dashboard.time-picker.month');
    this.monthBefore = page.getByTestId('dashboard.time-picker.before');
    this.monthAfter = page.getByTestId('dashboard.time-picker.after');
    this.days = page.getByTestId('dashboard.time-picker.day');
    this.ranges = page.getByTestId('dashboard.time-picker.range');
    this.weeks = page.getByTestId('dashboard.time-picker.week');
    this.timeFoot = page.getByTestId('dashboard.time-picker.foot');
    this.tab = page.getByTestId('dashboard.tab');
    this.tabClose = page.getByTestId('dashboard.tab.close');
    this.line = page.getByTestId('dashboard.tabs');
    this.lineTabs = page.getByTestId('dashboard.tabs.tab');
    this.lineNames = page.getByTestId('dashboard.tabs.tab.name');
    this.closeAll = page.getByTestId('dashboard.tabs.close-all');
    this.newView = page.getByTestId('dashboard.new');
    this.panel = page.getByTestId('dashboard.panel');
    this.find = page.getByTestId('dashboard.panel.find');
    this.scratch = page.getByTestId('dashboard.panel.scratch');
    this.systemViews = page.getByTestId('dashboard.panel.system');
    this.savedViews = page.getByTestId('dashboard.panel.saved');
    this.removeDialog = page.getByTestId('dashboard.panel.remove-dialog');
    this.banner = page.getByTestId('dashboard.banner');
    this.bannerText = page.getByTestId('dashboard.banner.text');
    this.retry = page.getByTestId('dashboard.banner.retry');
    this.closeBanner = page.getByTestId('dashboard.banner.close');
    this.main = page.getByTestId('dashboard.main');
    this.scope = page.getByTestId('dashboard.scope');
    this.path = page.getByTestId('dashboard.path');
    this.pathSegments = page.getByTestId('dashboard.path.segment');
    this.pathKinds = page.getByTestId('dashboard.path.kind');
    this.pathValues = page.getByTestId('dashboard.path.value');
    this.chips = page.getByTestId('dashboard.chip');
    this.addFilter = page.getByTestId('dashboard.add-filter');
    this.filterDimensions = page.getByTestId('dashboard.filter.dimension');
    this.pane = page.getByTestId('dashboard.pane');
    this.paneSearch = page.getByTestId('dashboard.pane.search');
    this.paneValues = page.getByTestId('dashboard.pane.value');
    this.paneLabels = page.getByTestId('dashboard.pane.value.label');
    this.paneAmounts = page.getByTestId('dashboard.pane.value.amount');
    this.paneIsNot = page.getByTestId('dashboard.pane.is-not');
    this.paneMark = page.getByTestId('dashboard.pane.mark');
    this.paneApply = page.getByTestId('dashboard.pane.apply');
    this.paneRemove = page.getByTestId('dashboard.pane.remove');
    this.paneQuickFilter = page.getByTestId('dashboard.pane.quick-filter');
    this.quickFilterName = page.getByTestId('dashboard.pane.quick-filter.name');
    this.quickFilterSave = page.getByTestId('dashboard.pane.quick-filter.save');
    this.quickFilters = page.getByTestId('dashboard.quick-filters');
    this.quickFilterRemoveDialog = page.getByTestId('dashboard.quick-filter.remove-dialog');
    this.card = page.getByTestId('dashboard.card');
    this.cardHead = page.getByTestId('dashboard.card.head');
    this.by = page.getByTestId('dashboard.by');
    this.byWords = page.getByTestId('dashboard.by.words');
    this.byMore = page.getByTestId('dashboard.by.more');
    this.color = page.getByTestId('dashboard.color');
    this.colorWords = page.getByTestId('dashboard.color.words');
    this.presentation = this.cardHead.getByRole('group', { name: 'Presentation' }).getByRole('button');
    this.rowsPresentation = page.getByTestId('dashboard.presentation.rows');
    this.orderPresentation = page.getByTestId('dashboard.presentation.order');
    this.timePresentation = page.getByTestId('dashboard.presentation.time');
    this.tablePresentation = page.getByTestId('dashboard.presentation.table');
    this.grains = this.cardHead.getByRole('group', { name: 'Grain' }).getByRole('button');
    this.relative = page.getByTestId('dashboard.relative');
    this.copy = page.getByTestId('dashboard.copy');
    this.csv = page.getByTestId('dashboard.csv');
    this.table = page.getByTestId('dashboard.table');
    this.tableHeads = page.getByTestId('dashboard.table.head');
    this.tableAll = page.getByTestId('dashboard.table.all');
    this.tableRows = page.getByTestId('dashboard.table.row');
    this.tableLabels = page.getByTestId('dashboard.table.row.label');
    this.tableTimes = page.getByTestId('dashboard.table.row.at');
    this.legend = page.getByTestId('dashboard.legend');
    this.legendValues = page.getByTestId('dashboard.legend.value');
    this.byHeading = page.getByTestId('dashboard.heads.by');
    this.measureHeadings = page.getByTestId('dashboard.heads.measure');
    this.measurePane = page.getByTestId('dashboard.measure-pane');
    this.measurePaneName = page.getByTestId('dashboard.measure-pane.name');
    this.measurePaneClose = page.getByTestId('dashboard.measure-pane.close');
    this.measurePaneFilter = page.getByTestId('dashboard.measure-pane.filter');
    this.measurePaneEdit = page.getByTestId('dashboard.measure-pane.edit');
    this.threshold = page.getByTestId('dashboard.threshold');
    this.thresholdBack = page.getByTestId('dashboard.threshold.back');
    this.thresholdName = page.getByTestId('dashboard.threshold.name');
    this.thresholdRows = page.getByTestId('dashboard.threshold.rows');
    this.thresholdItems = page.getByTestId('dashboard.threshold.items');
    this.thresholdRowsAlone = page.getByTestId('dashboard.threshold.rows-alone');
    this.thresholdNumber = page.getByTestId('dashboard.threshold.number');
    this.thresholdIsNot = page.getByTestId('dashboard.threshold.is-not');
    this.thresholdMark = page.getByTestId('dashboard.threshold.mark');
    this.thresholdApply = page.getByTestId('dashboard.threshold.apply');
    this.thresholdQuickFilter = page.getByTestId('dashboard.threshold.quick-filter');
    this.thresholdRemove = page.getByTestId('dashboard.threshold.remove');
    this.newRatio = page.getByTestId('dashboard.add-measure.new-ratio');
    this.ratioRemoveDialog = page.getByTestId('dashboard.ratio.remove-dialog');
    this.ratioForm = page.getByTestId('dashboard.ratio-form');
    this.ratioName = page.getByTestId('dashboard.ratio-form.name');
    this.ratioTaken = page.getByTestId('dashboard.ratio-form.taken');
    this.ratioFormat = page.getByTestId('dashboard.ratio-form.format');
    this.ratioSave = page.getByTestId('dashboard.ratio-form.save');
    this.ratioBack = page.getByTestId('dashboard.ratio-form.back');
    this.addMeasure = page.getByTestId('dashboard.add-measure');
    this.addMeasureGroups = page.getByTestId('dashboard.add-measure.group');
    this.dragGhost = page.getByTestId('dashboard.drag-ghost');
    this.dropMark = page.getByTestId('dashboard.drop-mark');
    this.refused = page.getByTestId('dashboard.refused');
    this.all = page.getByTestId('dashboard.all');
    this.allValues = page.getByTestId('dashboard.all.value');
    this.rows = page.getByTestId('dashboard.row');
    this.labels = page.getByTestId('dashboard.row.label');
    this.times = page.getByTestId('dashboard.row.at');
    this.medians = page.getByTestId('dashboard.median');
    this.medianTitles = page.locator('g:has(> [data-testid="dashboard.median"]) > title');
    this.empty = page.getByTestId('dashboard.empty');
    this.cut = page.getByTestId('dashboard.cut');
    this.series = page.getByTestId('dashboard.series');
    this.seriesPanels = page.getByTestId('dashboard.series.panel');
    this.seriesNames = page.getByTestId('dashboard.series.name');
    this.seriesCaption = page.getByTestId('dashboard.series.caption');
    this.runningWeek = page.getByTestId('dashboard.series.running');
    this.runningWords = page.getByTestId('dashboard.series.running.words');
    this.offAxis = page.getByTestId('dashboard.series.off');
    this.seriesCut = page.getByTestId('dashboard.series.cut');
    this.seriesSaid = page.getByTestId('dashboard.series.said');
    this.seriesDotsCut = page.getByTestId('dashboard.series.dots-cut');
    this.seriesSurface = page.getByTestId('dashboard.series.surface');
    this.rowsChart = page.getByTestId('dashboard.rows');
    this.tip = page.getByTestId('dashboard.tip');
    this.tipHeads = this.tip.locator('.t');
    this.cross = page.getByTestId('dashboard.cross').locator('line');
    this.crossWords = page.getByTestId('dashboard.cross.words');
    this.hotDot = page.getByTestId('dashboard.cross').locator('.hotdot');
    this.brush = page.getByTestId('dashboard.brush');
    this.windowTools = page.getByTestId('dashboard.window');
    this.inViewWords = page.getByTestId('dashboard.window.words');
    this.undoZoom = page.getByTestId('dashboard.window.undo');
    this.seriesMarkers = page.getByTestId('dashboard.series.marker');
    this.seriesMarkerLabels = page.getByTestId('dashboard.series.marker.label');
    this.eventStrip = page.getByTestId('dashboard.series.events');
    this.eventCells = this.eventStrip.locator('path.evcell:not(.err)');
    this.errorCells = this.eventStrip.locator('path.evcell.err');
    this.noEvents = page.getByTestId('dashboard.series.events.none');
    this.eventsFailed = page.getByTestId('dashboard.series.events-failed');
    this.options = page.getByTestId('dashboard.options');
    this.optionsPanel = page.getByTestId('dashboard.options.panel');
    this.optionsClose = page.getByTestId('dashboard.options.close');
    this.dotsOption = page.getByTestId('dashboard.options.dots');
    this.dotsInfo = page.getByTestId('dashboard.options.dots.info');
    this.dotsInfoWords = page.getByTestId('dashboard.options.dots.info.words');
    this.bandLength = page.getByTestId('dashboard.options.length');
    this.bandReads = page.getByTestId('dashboard.options.length.read');
    this.bandBefore = page.getByTestId('dashboard.options.length.before');
    this.focusLabels = page.getByTestId('dashboard.series.focus');
    this.items = page.getByTestId('dashboard.items');
    this.drawer = page.getByTestId('dashboard.drawer');
    this.drawerDivider = page.getByTestId('dashboard.drawer.divider');
    this.drawerTitle = page.getByTestId('dashboard.drawer.title');
    this.drawerClose = page.getByTestId('dashboard.drawer.close');
    this.drawerCount = page.getByTestId('dashboard.drawer.count');
    this.drawerGrain = page.getByTestId('dashboard.drawer.grain');
    this.drawerBack = page.getByTestId('dashboard.drawer.back');
    this.drawerList = page.getByTestId('dashboard.drawer.list');
    this.drawerSorts = page.getByTestId('dashboard.drawer.sort');
    this.drawerItems = page.getByTestId('dashboard.drawer.item');
    this.drawerNames = page.getByTestId('dashboard.drawer.item.name');
    this.drawerTimes = page.getByTestId('dashboard.drawer.item.at');
    this.drawerEmpty = page.getByTestId('dashboard.drawer.empty');
  }

  /** A switch of Options, a part of a series, or a kind of marker or of event, by its key. */
  option(part: 'cols' | 'med' | 'band' | `marker.${string}` | `event.${string}`): Locator {
    return this.page.getByTestId(`dashboard.options.${part}`);
  }

  /** Options' choice of which dots a series draws. */
  dotsChoice(dots: 'all' | 'out' | 'none'): Locator {
    return this.page.getByTestId(`dashboard.options.dots.${dots}`);
  }

  /** Options' switches, or the line in their place, under the heading `heading`. */
  optionGroup(heading: 'Markers' | 'Events' | 'Error events' | 'Other events'): Locator {
    return this.optionsPanel.getByRole('group', { name: heading, exact: true });
  }

  /** The switches of Options' kinds of marker, or of event that are errors or are none, each its name and its count, "Model and effort 2". */
  kindOptions(heading: 'Markers' | 'Error events' | 'Other events'): Promise<string[]> {
    return this.optionGroup(heading).evaluate((group) =>
      Array.from(group.querySelectorAll('.l'), (kind) => Array.from(kind.childNodes).filter((part) => !(part instanceof Element && part.ariaHidden === 'true')).map((part) => part.textContent).join(' ')),
    );
  }

  /** The lines of the pointer's panel under its head, each a figure at its name, "Cost: $1.18 · n 3", a marker or a note, one of the figure the pointer is on after a `>`, one of a kind of event the chart does not draw in brackets. */
  tipLines(): Promise<string[]> {
    return this.tip.evaluate((tip) =>
      Array.from(tip.querySelectorAll('.r, .marker, .note'), (line) => {
        const [name, words] = Array.from(line.children, (part) => part.textContent);
        const said = line.children.length === 0 ? line.textContent : `${name}: ${words}`;
        return line.classList.contains('off') ? `(${said})` : `${line.classList.contains('on') ? '> ' : ''}${said}`;
      }),
    );
  }

  /** Resolves once the view stands where it stays: its quick filters' counts have come, and nothing over the card moves it any more; and its figures, with a series' events, which are asked after it. */
  async settled(): Promise<void> {
    await expect(this.quickFilter('Cache misses').count).toHaveText(/\d/);
    await expect(this.measureHeadings).not.toHaveCount(0);
    await expect(this.series.and(this.page.locator('[aria-busy="true"]'))).toHaveCount(0);
  }

  /** The row whose label is `label`. */
  row(label: string): Locator {
    return this.rows.filter({ has: this.page.getByTestId('dashboard.row.label').getByText(label, { exact: true }) });
  }

  /** The row by Call of the call `id`, the record's. */
  callRow(id: string): Locator {
    return this.rows.and(this.page.locator(`[data-key="${id}"]`));
  }

  /** The keys of the rows marked as the call selected in the reader. */
  selectedRows(): Promise<string[]> {
    return this.rows.and(this.page.locator('.sel[aria-current="true"]')).evaluateAll((rows) => rows.map((row) => row.getAttribute('data-key') ?? ''));
  }

  /** Whether a row stands whole in sight in the main area, under the headings there. */
  rowInSight(row: Locator): Promise<boolean> {
    return row.locator('.bg').evaluate((drawn) => {
      const { top, bottom } = drawn.getBoundingClientRect();
      const [heads, main] = [document.querySelector('[data-testid="dashboard.heads"]')!, drawn.closest('.dash-main')!].map((each) => each.getBoundingClientRect());
      return top >= heads.bottom && bottom <= main.bottom;
    });
  }

  /** A row's sign that opens the drawer on the items behind it, there while the pointer is on the row. */
  rowItems(row: Locator): Locator {
    return row.getByTestId('dashboard.row.items');
  }

  /** The drawer's heading named `name`, its arrow left out, which sorts the list. */
  drawerSort(name: string): Locator {
    return this.drawerSorts.filter({ hasText: new RegExp(`^${name}[▲▼]?$`) });
  }

  /** The item of the drawer's list named `name`. */
  drawerItem(name: string): Locator {
    return this.drawerItems.filter({ has: this.page.getByTestId('dashboard.drawer.item.name').getByText(name, { exact: true }) });
  }

  /** What the drawer's list says of each of its items under the heading `name`, in its order. */
  async drawerColumn(name: string): Promise<string[]> {
    return this.drawerList.evaluate((list, heading) => {
      const at = Array.from(list.querySelectorAll('th'), (head) => head.textContent.replace(/[▲▼]$/, '')).indexOf(heading);
      if (at < 0) throw new Error(`The drawer's list has no column ${heading}`);
      return Array.from(list.querySelectorAll('tbody tr'), (row) => row.children[at].textContent);
    }, name);
  }

  /** The drawer's list's scroll, down and sideways. */
  drawerScroll(): Promise<{ top: number; left: number }> {
    return this.drawerList.evaluate((list) => ({ top: list.scrollTop, left: list.scrollLeft }));
  }

  /** The transcript's sign of a row, or of an item of the drawer's list, where a press on it reads a conversation; the one drawn, of the two a chart's row has for its label at rest and under the pointer. */
  transcriptSign(row: Locator): Locator {
    return row.getByTestId('dashboard.transcript-sign').filter({ visible: true });
  }

  /** The focus's ring on a row, or on an item of the drawer's list: at rest where the row holds the focus, else there while the pointer is on the row. */
  ring(row: Locator): Locator {
    return row.getByTestId('dashboard.focus-ring');
  }

  /** The legend's value labelled `label`, which lights it. */
  legendValue(label: string): Locator {
    return this.legendValues.filter({ hasText: label });
  }

  /** How strongly each of `marks` is drawn, a bar's part, or a hue's columns or dots in a series: 0.3 where its value is muted. */
  strengths(marks: Locator): Promise<number[]> {
    return marks.evaluateAll((all) => all.map((mark) => Number(getComputedStyle(mark).opacity)));
  }

  /** The heading of the measure named `name`: the heading, its name's button, which sorts, its arrow, its menu's sign and its ×. */
  measure(name: string): { head: Locator; sort: Locator; arrow: Locator; menu: Locator; remove: Locator } {
    const head = this.page.getByTestId('dashboard.measure').filter({ has: this.page.getByTestId('dashboard.heads.measure').getByText(name, { exact: true }) });
    return {
      head,
      sort: head.getByTestId('dashboard.measure.sort'),
      arrow: head.getByTestId('dashboard.measure.arrow'),
      menu: head.getByTestId('dashboard.measure.menu'),
      remove: head.getByTestId('dashboard.measure.remove'),
    };
  }

  /** The grain over time named `name`: Week, Day, Weekday or Hour. */
  grain(name: string): Locator {
    return this.grains.filter({ hasText: new RegExp(`^${name}$`) });
  }

  /**
   * A series' panel `index`: its scale's figures, from 0 up; its paths, one a hue, its columns and its dots; its line over time;
   * its band and the rolling median through it; the peers' median, its line and its name; and the outliers' rings and the focus's, a path each.
   */
  seriesPanel(index: number): Record<'scale' | 'columns' | 'dots' | 'line' | 'band' | 'rolling' | 'median' | 'medianName' | 'rings' | 'focusRings', Locator> {
    const panel = this.seriesPanels.nth(index);
    return {
      scale: panel.getByTestId('dashboard.series.scale'),
      columns: panel.locator('path.column'),
      dots: panel.locator('path.dot'),
      line: panel.locator('path.pline'),
      band: panel.locator('path.band'),
      rolling: panel.locator('path.bandmed'),
      median: panel.locator('line.medline'),
      medianName: panel.getByTestId('dashboard.series.median'),
      rings: panel.locator('path.outring'),
      focusRings: panel.locator('path.focusring'),
    };
  }

  /** A tool of the chart's window in the card's bar: a pan to its left or right, a zoom in or out, or Fit. */
  windowTool(tool: 'left' | 'right' | 'in' | 'out' | 'fit'): Locator {
    return this.page.getByTestId(`dashboard.window.${tool}`);
  }

  /** A choice of the heading's panel: an aggregate or a grain, by its key. */
  paneChoice(of: 'aggregate' | 'grain', key: string): Locator {
    return this.page.getByTestId(`dashboard.measure-pane.${of}.${key}`);
  }

  /** The labels of the choices of the heading's panel's aggregates or grains, in their order. */
  paneChoices(of: 'Aggregate' | 'Grain'): Locator {
    return this.measurePane.getByRole('group', { name: of }).getByRole('button');
  }

  /** + Measure's entry labelled `label`, which adds it. */
  addMeasureEntry(label: string): Locator {
    return this.page.getByTestId('dashboard.add-measure.list').getByRole('button', { name: label, exact: true });
  }

  /** + Measure's row of the measure labelled `label`: its pick, and a person's ratio's pencil and ×. */
  addMeasureRow(label: string): { row: Locator; pick: Locator; edit: Locator; remove: Locator } {
    const row = this.page.getByTestId('dashboard.add-measure.entry').filter({ has: this.page.getByTestId('dashboard.add-measure.entry.pick').getByText(label, { exact: true }) });
    return {
      row,
      pick: row.getByTestId('dashboard.add-measure.entry.pick'),
      edit: row.getByTestId('dashboard.add-measure.entry.edit'),
      remove: row.getByTestId('dashboard.add-measure.entry.remove'),
    };
  }

  /** The threshold pane's operator, by its key. */
  thresholdOperator(operator: 'gt' | 'ge' | 'lt' | 'le'): Locator {
    return this.page.getByTestId(`dashboard.threshold.op.${operator}`);
  }

  /** A side of the ratio's form: its figure, its aggregate, its items, its filters, each's ×, and its + Filter. */
  ratioSide(side: 'numerator' | 'denominator'): { figure: Locator; aggregate: Locator; grain: Locator; filters: Locator; removeFilter: Locator; addFilter: Locator } {
    const at = `dashboard.ratio-form.${side}`;
    return {
      figure: this.page.getByTestId(`${at}.figure`),
      aggregate: this.page.getByTestId(`${at}.aggregate`),
      grain: this.page.getByTestId(`${at}.grain`),
      filters: this.page.getByTestId(`${at}.filter`),
      removeFilter: this.page.getByTestId(`${at}.filter.remove`),
      addFilter: this.page.getByTestId(`${at}.add-filter`),
    };
  }

  /** A chip's words, which open its pane where it has one. */
  chipWords(chip: Locator): Locator {
    return chip.getByTestId('dashboard.chip.words');
  }

  /** The quick filter named `label` on the line: its toggle, its count, its amount and its ×. */
  quickFilter(label: string): { item: Locator; toggle: Locator; count: Locator; amount: Locator; remove: Locator } {
    const item = this.page
      .getByTestId('dashboard.quick-filter')
      .filter({ has: this.page.getByTestId('dashboard.quick-filter.label').getByText(label, { exact: true }) });
    return {
      item,
      toggle: item.getByTestId('dashboard.quick-filter.toggle'),
      count: item.getByTestId('dashboard.quick-filter.count'),
      amount: item.getByTestId('dashboard.quick-filter.amount'),
      remove: item.getByTestId('dashboard.quick-filter.remove'),
    };
  }

  /** The search of By's list or Color's. */
  listSearch(of: 'by' | 'color'): Locator {
    return this.page.getByTestId(`dashboard.${of}.search`);
  }

  /** The groups of By's list or Color's, in its order, each its heading where it has one. */
  listGroups(of: 'by' | 'color'): Locator {
    return this.page.getByTestId(`dashboard.${of}.group`);
  }

  /** The labels of the entries of By's list or Color's, `group` one of its groups or the whole list, in its order. */
  listLabels(of: 'by' | 'color', group?: Locator): Locator {
    return (group ?? this.page.getByTestId(`dashboard.${of}.list`)).getByTestId(`dashboard.${of}.entry.label`);
  }

  /** The entry of By's list or Color's labelled `label`: its row, its pick, its count and its star. */
  entry(of: 'by' | 'color', label: string): { item: Locator; pick: Locator; count: Locator; star: Locator } {
    const item = this.page.getByTestId(`dashboard.${of}.entry`).filter({ has: this.page.getByTestId(`dashboard.${of}.entry.label`).getByText(label, { exact: true }) });
    return {
      item,
      pick: item.getByTestId(`dashboard.${of}.entry.pick`),
      count: item.getByTestId(`dashboard.${of}.entry.count`),
      star: item.getByTestId(`dashboard.${of}.entry.star`),
    };
  }

  /** A row's cells of the table, its All row's among them, after its label. */
  cells(row: Locator): Locator {
    return row.getByTestId('dashboard.table.cell');
  }

  /** The picker's group of dimensions `group`, Parts or Attributes. */
  filterGroup(group: 'Parts' | 'Attributes'): Locator {
    return this.page.getByTestId('dashboard.filter.picker').getByRole('group', { name: group }).getByTestId('dashboard.filter.dimension');
  }

  /** The pane's value whose label is `label`. */
  paneValue(label: string): Locator {
    return this.paneValues.filter({ has: this.page.getByTestId('dashboard.pane.value.label').getByText(label, { exact: true }) });
  }

  /** The calendar's day `day` of the month it shows. */
  day(day: number): Locator {
    return this.days.filter({ hasText: new RegExp(`^${day}$`) });
  }

  /** The line's tab named `name`. */
  lineTab(name: string): Locator {
    return this.lineTabs.filter({ has: this.page.getByTestId('dashboard.tabs.tab.name').getByText(name, { exact: true }) });
  }

  /** The names of a list of the panel's views, `list` the system views or the saved ones, in its order. */
  viewNames(list: Locator): Locator {
    return list.getByTestId('dashboard.panel.view.name');
  }

  /** The row of the view named `name` in `list`. */
  view(list: Locator, name: string): Locator {
    return list.getByTestId('dashboard.panel.view').filter({ has: this.page.getByTestId('dashboard.panel.view.name').getByText(name, { exact: true }) });
  }

  /** A view's act in its row on hover: its rename, its remove or its star. */
  async act(row: Locator, act: 'rename' | 'remove' | 'star'): Promise<void> {
    await row.hover();
    await row.getByTestId(`dashboard.panel.view.${act}`).click();
  }

  /** A row's figures, one per measure, in the view's order. */
  values(row: Locator): Locator {
    return row.getByTestId('dashboard.row.value');
  }

  /**
   * Records the page's reads of the dashboard's module from the call on, the dev server's source or
   * a build's chunk; read by the answer.
   */
  moduleReads(): () => number {
    let reads = 0;
    this.page.on('request', (request) => {
      if (/\/dashboard-screen(\.tsx|-[\w-]+\.js)$/.test(new URL(request.url()).pathname)) reads += 1;
    });
    return () => reads;
  }

  /** The states the page asks the rows of from the call on, as it sends them; read by the answer. */
  rowsReads(): () => string[] {
    return this.reads('/api/dashboard/rows');
  }

  /** The states the page asks the series of from the call on, as it sends them; read by the answer. */
  seriesReads(): () => string[] {
    return this.reads('/api/dashboard/series');
  }

  /**
   * The states whose rows the server answered from the call on, a read the page cancelled left
   * out, as the dev server's second mount of a query cancels the first's; read by the answer.
   */
  rowsAnswered(): () => string[] {
    return this.reads('/api/dashboard/rows', 'requestfinished');
  }

  /** The states whose series the server answered from the call on, a read the page cancelled left out as `rowsAnswered()` leaves it; read by the answer. */
  seriesAnswered(): () => string[] {
    return this.reads('/api/dashboard/series', 'requestfinished');
  }

  /** The states the page asks the quick filters' counts of from the call on, each a task started; read by the answer. */
  countsReads(): () => string[] {
    return this.reads('/api/dashboard/counts/quick-filters');
  }

  /** The states the page asks By's counts of from the call on, each a task started; read by the answer. */
  byCountsReads(): () => string[] {
    return this.reads('/api/dashboard/counts/attributes');
  }

  /** The id of the next task of By's counts the page starts, as the server answers it. */
  async byCountsStarted(): Promise<string> {
    const response = await this.page.waitForResponse((each) => new URL(each.url()).pathname === '/api/dashboard/counts/attributes');
    return ((await response.json()) as { task_id: string }).task_id;
  }

  /** The tasks the page cancels from the call on, by their ids, each `POST /api/tasks/<id>/cancel`; read by the answer. */
  cancels(): () => string[] {
    const tasks: string[] = [];
    this.page.on('request', (request) => {
      const cancel = /^\/api\/tasks\/([^/]+)\/cancel$/.exec(new URL(request.url()).pathname);
      if (cancel !== null && request.method() === 'POST') tasks.push(cancel[1]);
    });
    return () => tasks;
  }

  /** The states the page asks the normal form of from the call on; read by the answer. */
  addressReads(): () => string[] {
    return this.reads('/api/dashboard/address');
  }

  /**
   * Every request the page sends to a route of the dashboard's from the call on, as `<path> <state>`,
   * the state it names, and for a dimension's values `<dimension>` after it; read by the answer.
   */
  dashboardReads(): () => string[] {
    const reads: string[] = [];
    this.page.on('request', (request) => {
      const url = new URL(request.url());
      if (!url.pathname.startsWith('/api/dashboard/')) return;
      const dimension = url.searchParams.get('dimension');
      reads.push(`${url.pathname} ${url.searchParams.get('state') ?? ''}${dimension === null ? '' : ` ${dimension}`}`);
    });
    return () => reads;
  }

  /**
   * The tab `hash` names moved to the state it names, a new entry, as the dashboard's own moves
   * write one (F160.4): its entry carries in the history's state the tab's id, and the saved view
   * and the state it opened with that the entry before held of the same tab.
   */
  async go(hash: string): Promise<void> {
    await this.page.evaluate((to) => {
      const tab = /^#dash\/([^/=]+)\//.exec(to)?.[1];
      const was = (history.state as { dash?: { tab: string; view: unknown; opened: unknown } } | null)?.dash;
      const kept = was !== undefined && was.tab === tab ? was : { view: null, opened: null };
      history.pushState({ dash: { tab, view: kept.view, opened: kept.opened } }, '', to);
    }, hash);
  }

  /** The page's address moved to `hash`, as a link from outside the dashboard moves it: typed, or followed. */
  async follow(hash: string): Promise<void> {
    await this.page.evaluate((to) => (location.hash = to), hash);
  }

  /** The tabs the browser keeps, each its id and its state now, in the order opened. */
  keptTabs(): Promise<{ id: string; now: string | null }[]> {
    return this.page.evaluate(() =>
      (JSON.parse(localStorage.getItem('pilot') ?? '{}').viewTabs?.tabs ?? []).map((each: { id: string; now: string | null }) => ({ id: each.id, now: each.now })),
    );
  }

  /** The sorts the tab at hand keeps in the browser, by what was asked (F161.1). */
  keptSorts(): Promise<Record<string, { direction: string; column: string } | null>> {
    return this.page.evaluate(() => {
      const { tabs, seen } = JSON.parse(localStorage.getItem('pilot') ?? '{}').viewTabs ?? {};
      return (tabs ?? []).find((each: { id: string }) => each.id === seen?.[0])?.sorts ?? {};
    });
  }

  /** Where the browser keeps the boxes of the tab `id` scrolled to: its main area, its drawer, and its table down and sideways. */
  keptScroll(id: string): Promise<unknown> {
    return this.page.evaluate((tab) => (JSON.parse(localStorage.getItem('pilot') ?? '{}').viewTabs?.tabs ?? []).find((each: { id: string }) => each.id === tab)?.scroll, id);
  }

  /** The table's scroll, down and sideways. */
  tableScroll(): Promise<{ top: number; left: number }> {
    return this.table.evaluate((wrap) => ({ top: wrap.scrollTop, left: wrap.scrollLeft }));
  }

  /** The main area's scroll. */
  scrollTop(): Promise<number> {
    return this.main.evaluate((main) => main.scrollTop);
  }

  /** The states of the requests to `path` from the call on, each as it is sent, or as its answer ends. */
  private reads(path: string, at: 'request' | 'requestfinished' = 'request'): () => string[] {
    const states: string[] = [];
    const seen = (request: Request) => {
      const url = new URL(request.url());
      if (url.pathname === path) states.push(url.searchParams.get('state') ?? '');
    };
    if (at === 'request') this.page.on('request', seen);
    else this.page.on('requestfinished', seen);
    return () => states;
  }
}
