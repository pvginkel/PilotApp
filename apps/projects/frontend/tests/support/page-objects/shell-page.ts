import type { Locator, Page } from '@playwright/test';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { waitTestEvent } from '../helpers';

/**
 * The frame every screen of the app's sits in: the side column and at the narrow width its drawer with its
 * button, on a phone the home and the arrow to it. What stands around it is the shell's (`AroundPage`).
 */
export class ShellPage {
  /** At the narrow width, the button that slides the project list in, at the start of a project's head. */
  readonly drawerToggle: Locator;
  /** On a phone, the home (F98.6), and its list. */
  readonly home: Locator;
  readonly homeList: Locator;
  /** On a phone, the arrow to the home, a head's first part. */
  readonly homeButton: Locator;
  readonly app: Locator;
  readonly side: Locator;
  readonly scrim: Locator;
  readonly centre: Locator;
  /** The loading bar, while a wait for the next screen's reads has lasted 200 ms. */
  readonly loading: Locator;
  /** The tint of a dropped connection, over the whole page (F149), and its badge. */
  readonly connection: Locator;
  readonly connectionBadge: Locator;

  constructor(private readonly page: Page) {
    this.drawerToggle = page.getByTestId('shell.drawer-toggle');
    this.home = page.getByTestId('home');
    this.homeList = page.getByTestId('home.list');
    this.homeButton = page.getByTestId('shell.home-button');
    this.app = page.getByTestId('shell.app');
    this.side = page.getByTestId('shell.side');
    this.scrim = page.getByTestId('shell.scrim');
    this.centre = page.getByTestId('shell.centre');
    this.loading = page.getByTestId('shell.loading');
    this.connection = page.getByTestId('shell.connection');
    this.connectionBadge = page.getByTestId('shell.connection.badge');
  }

  /**
   * Opens the app at `path`, once the signed-in person is read: not at the ready StrictMode's first
   * unmount reports, marked aborted.
   */
  async open(path = '/'): Promise<void> {
    await this.page.goto(path);
    await waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'people.self' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
  }

  /**
   * Resolves once the page hears its person's input, on which it beats (`shell.app-page`): past the
   * ready StrictMode's first unmount reports, marked aborted.
   */
  async listening(): Promise<void> {
    await waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'shell.app-page' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
  }
}
