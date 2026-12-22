import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { askOf } from '../ask';
import { dragLine } from '../drag-line';
import { waitForUiState, waitTestEvent } from '../helpers';
import { projectAddress } from '../projects';

type Group = 'others';
type ListView = 'finished' | 'archived';

/**
 * The project list in the side column (F1), or on a phone in the home (F98.6), a tab's status icon,
 * the pause and its question (F1.3, F141), its head with the find field and New project, which
 * starts a new project (F1.8, F46.1), and the rows at its foot, Finished and Archived, and the views
 * they open (D012, F128.2); off a phone and the narrow width's drawer, the divider at the side
 * column's right edge, which sets the lists' width (F175.7).
 */
export class ProjectListPage {
  readonly head: Locator;
  /** The head's find field, and the line that says no project matches it. */
  readonly find: Locator;
  readonly none: Locator;
  readonly newProject: Locator;
  readonly mine: Locator;
  readonly tabs: Locator;
  /** The rows at the list's foot. */
  readonly foot: Locator;
  readonly empty: Locator;
  /** The divider at the side column's right edge: the width in `aria-valuenow`, its bounds in `aria-valuemin` and `aria-valuemax`. */
  readonly divider: Locator;
  /** The question a tab's status icon opens (F141.2), the app's one question under it: its act Pause or Resume and Cancel. */
  readonly pauseAsk: ReturnType<typeof askOf>;

  constructor(private readonly page: Page) {
    this.head = page.getByTestId('projects.head');
    this.find = page.getByTestId('projects.find');
    this.none = page.getByTestId('projects.none');
    this.newProject = page.getByTestId('projects.new');
    this.mine = page.getByTestId('projects.mine');
    this.tabs = page.getByTestId('projects.tab');
    this.foot = page.getByTestId('projects.foot');
    this.empty = page.getByTestId('projects.empty');
    this.divider = page.getByTestId('shell.side.divider');
    this.pauseAsk = askOf(page, 'projects.tab.pause-ask');
  }

  /** Opens a project at its own address, once the person and the list are read. */
  async open(id: string): Promise<void> {
    await this.page.goto(projectAddress(id));
    await waitForUiState(this.page, 'projects.list', 'ready');
  }

  /** Resolves once the server took the plus's new project, with the draft's id as `fields.project`. */
  created(): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(this.page, 'form', (event) => event.formId === 'projects.new' && event.phase === 'success');
  }

  /** The tab named `name`, in the side column or the phone's home unless `within` says where. */
  tab(name: string, within: Locator = this.page.getByTestId('shell.side').or(this.page.getByTestId('home.list'))): Locator {
    return within
      .getByTestId('projects.tab')
      .filter({ has: this.page.getByTestId('projects.tab.name').getByText(name, { exact: true }) });
  }

  /**
   * The name on the tab named `name`: where a touch that opens the project aims. The status icon
   * stands before the name and takes a tap that lands within a few pixels of it, so a tap that
   * opens the project aims at the name rather than at the tab's start.
   */
  tabName(name: string): Locator {
    return this.tab(name).getByTestId('projects.tab.name');
  }

  /** Presses the divider at its middle and moves it `by` pixels across, rightwards the list the wider; `drop` false holds it there. */
  async drag(by: number, drop = true): Promise<void> {
    await dragLine(this.page, this.divider, by, drop);
  }

  /** The badge on the tab named `name` (F1.4). */
  badge(name: string): Locator {
    return this.tab(name).getByTestId('projects.tab.badge');
  }

  /** The status icon on the tab named `name` (F1.3): its glyph at rest, and the one under the pointer and the focus. */
  statusIcon(name: string, within?: Locator): { root: Locator; rest: Locator; hover: Locator } {
    const root = this.tab(name, within).getByTestId('projects.tab.status-icon');
    return {
      root,
      rest: root.getByTestId('projects.tab.status-icon.rest'),
      hover: root.getByTestId('projects.tab.status-icon.hover'),
    };
  }

  /** Resolves once the pause or the resume a tab's icon asked for project `id` is written and the list read again (F141.2). */
  written(id: string, kind: 'paused' | 'resumed'): Promise<FormTestEvent> {
    return waitTestEvent<FormTestEvent>(
      this.page,
      'form',
      (event) => event.formId === 'projects.tab.pause' && event.phase === 'success' && event.fields?.project === id && event.fields.kind === kind,
    );
  }

  /** The row at the list's foot that opens `view`, and its count. */
  row(view: ListView): { root: Locator; count: Locator } {
    return { root: this.page.getByTestId(`projects.row.${view}`), count: this.page.getByTestId(`projects.row.${view}.count`) };
  }

  /** The view a row at the list's foot opens: its back arrow, its find field and the line that says none is listed or matches. */
  view(view: ListView): { root: Locator; back: Locator; find: Locator; none: Locator } {
    return {
      root: this.page.getByTestId(`projects.${view}`),
      back: this.page.getByTestId(`projects.${view}.back`),
      find: this.page.getByTestId(`projects.${view}.find`),
      none: this.page.getByTestId(`projects.${view}.none`),
    };
  }

  group(group: Group): { root: Locator; toggle: Locator; count: Locator } {
    return {
      root: this.page.getByTestId(`projects.group.${group}`),
      toggle: this.page.getByTestId(`projects.group.${group}.toggle`),
      count: this.page.getByTestId(`projects.group.${group}.count`),
    };
  }
}
