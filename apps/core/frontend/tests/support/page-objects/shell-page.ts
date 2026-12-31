import type { Locator, Page } from '@playwright/test';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { waitTestEvent } from '../helpers';

/** What the page has around every screen: the bar in its two forms, with the avatar and its menu, and the sign-in's screens. */
export class ShellPage {
  readonly topBar: Locator;
  /** On a phone, the head of its home. */
  readonly homeHead: Locator;
  readonly user: Locator;
  readonly avatar: Locator;
  readonly userName: Locator;
  readonly theme: Locator;
  /** The menu's slider of the UI's size, its value the step from 0. */
  readonly size: Locator;
  readonly signOut: Locator;
  /** The list of keys. */
  readonly keys: Locator;
  /** What lies over the page's own parts while a modal dialog of an app's is open. */
  readonly dimmed: Locator;
  /** The tint over the whole page while the connection is down or slow, and the words in its middle. */
  readonly connection: Locator;
  readonly connectionBadge: Locator;
  /** In the page's place: blank while nobody can say who is signed in, for an account without the role, and for an error. */
  readonly blank: Locator;
  readonly noAccess: Locator;
  readonly error: Locator;

  constructor(private readonly page: Page) {
    this.topBar = page.getByTestId('app-shell.topbar');
    this.homeHead = page.getByTestId('shell.home-head');
    this.user = page.getByTestId('app-shell.topbar.user');
    this.avatar = this.user.locator('.avatar');
    this.userName = page.getByTestId('app-shell.topbar.user.name');
    this.theme = page.getByTestId('shell.profile.theme');
    this.size = page.getByTestId('shell.profile.size');
    this.signOut = page.getByTestId('app-shell.topbar.user.logout');
    this.keys = page.getByTestId('shell.keys');
    this.dimmed = page.getByTestId('shell.dimmed');
    this.connection = page.getByTestId('shell.connection');
    this.connectionBadge = page.getByTestId('shell.connection.badge');
    this.blank = page.getByTestId('auth.gate.loading');
    this.noAccess = page.getByTestId('auth.gate.forbidden');
    this.error = page.getByTestId('auth.gate.error');
  }

  /**
   * Opens the page at `path`, once the signed-in person is read: not at the ready StrictMode's first unmount
   * reports, marked aborted.
   */
  async open(path = '/'): Promise<void> {
    await this.page.goto(path);
    await waitTestEvent<UiStateTestEvent>(
      this.page,
      'ui_state',
      (event) => event.scope === 'people.self' && event.phase === 'ready' && event.metadata?.status !== 'aborted',
    );
  }
}
