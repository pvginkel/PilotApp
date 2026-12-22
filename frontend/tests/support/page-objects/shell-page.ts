import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { barColour, pageThemeColours } from '../browser-bar';
import { waitTestEvent } from '../helpers';

type ConditionCode = components['schemas']['ConditionsSchema.6c014b4.ConditionCode'];

/**
 * The frame every screen sits in: the offer of the browser's notifications, the top bar, the
 * screens' tabs, its gold badges, the week's halt's popover and its profile menu, the gold bar, its lines and their flyout,
 * the side column and at the narrow width its drawer, on a phone the home, its head and the arrow to
 * it, the keys list.
 */
export class ShellPage {
  /** The offer of the browser's notifications, across the page's top, and its two buttons. */
  readonly offer: Locator;
  readonly offerOn: Locator;
  readonly offerNotNow: Locator;
  readonly topBar: Locator;
  readonly brand: Locator;
  /** The three screens' tabs after the name (F160.1, F175.1), and each; Chat's dot (F175.4). */
  readonly screens: Locator;
  readonly projectsTab: Locator;
  readonly chatTab: Locator;
  readonly chatDot: Locator;
  readonly dashboardTab: Locator;
  /** At the narrow width, the drawer's toggle, in the top bar. */
  readonly drawerToggle: Locator;
  /** On a phone, the home (F98.6): its head, the top bar's block of colour, and Pilot's name in it, and its list. */
  readonly home: Locator;
  readonly homeHead: Locator;
  readonly homeBrand: Locator;
  readonly homeList: Locator;
  /** On a phone, the arrow to the home: a head's first part, or alone on a screen with no head. */
  readonly homeButton: Locator;
  /**
   * On a phone, the home's tab line showing (F175.5), at the foot of the home or of Chat's list, each
   * drawing its own: Projects, and Chat and its dot. None shows while a view lies over them.
   */
  readonly homeTabs: Locator;
  readonly homeProjectsTab: Locator;
  readonly homeChatTab: Locator;
  readonly homeChatDot: Locator;
  readonly goldBadges: Locator;
  /** The week's halt's popover off a phone, under its badge: its line, with the overrule. */
  readonly goldPopover: Locator;
  readonly app: Locator;
  readonly goldBar: Locator;
  /** A condition's flyout on a phone, under the bar's last line: its whole line, with the overrule it offers. */
  readonly goldFlyout: Locator;
  readonly side: Locator;
  readonly scrim: Locator;
  readonly centre: Locator;
  /** The loading bar, while a wait for the next screen's reads has lasted 200 ms. */
  readonly loading: Locator;
  readonly user: Locator;
  readonly avatar: Locator;
  readonly userName: Locator;
  readonly profileMenu: Locator;
  readonly profileName: Locator;
  readonly theme: Locator;
  /** The profile menu's UI size: its slider between a small A and a large one, its value the step from 0. */
  readonly size: Locator;
  readonly profileItem: Locator;
  readonly signOut: Locator;
  /** The profile menu's foot: the short hash of the commit the page is built from. */
  readonly profileVersion: Locator;
  readonly keys: Locator;
  readonly keysBackdrop: Locator;
  /** The tint of a dropped connection, over the whole page (F149), and its badge. */
  readonly connection: Locator;
  readonly connectionBadge: Locator;

  constructor(private readonly page: Page) {
    this.offer = page.getByTestId('shell.notifications-offer');
    this.offerOn = page.getByTestId('shell.notifications-offer.on');
    this.offerNotNow = page.getByTestId('shell.notifications-offer.not-now');
    this.topBar = page.getByTestId('app-shell.topbar');
    this.brand = this.topBar.locator('.brand');
    this.screens = page.getByTestId('shell.screens');
    this.projectsTab = page.getByTestId('shell.screens.projects');
    this.chatTab = page.getByTestId('shell.screens.chat');
    this.chatDot = page.getByTestId('shell.screens.chat.unread');
    this.dashboardTab = page.getByTestId('shell.screens.dashboard');
    this.drawerToggle = page.getByTestId('shell.drawer-toggle');
    this.home = page.getByTestId('home');
    this.homeHead = page.getByTestId('shell.home-head');
    this.homeBrand = this.homeHead.locator('.brand');
    this.homeList = page.getByTestId('home.list');
    this.homeTabs = page.getByTestId('home.tabs').filter({ visible: true });
    this.homeProjectsTab = this.homeTabs.getByTestId('home.tabs.projects');
    this.homeChatTab = this.homeTabs.getByTestId('home.tabs.chat');
    this.homeChatDot = this.homeTabs.getByTestId('home.tabs.chat.unread');
    this.homeButton = page.getByTestId('shell.home-button');
    this.goldBadges = page.getByTestId('shell.gold-badges');
    this.goldPopover = page.getByTestId('shell.gold-badges.popover');
    this.app = page.getByTestId('shell.app');
    this.goldBar = page.getByTestId('shell.gold-bar');
    this.goldFlyout = page.getByTestId('shell.gold-bar.popover');
    this.side = page.getByTestId('shell.side');
    this.scrim = page.getByTestId('shell.scrim');
    this.centre = page.getByTestId('shell.centre');
    this.loading = page.getByTestId('shell.loading');
    this.user = page.getByTestId('app-shell.topbar.user');
    this.avatar = this.user.locator('.avatar');
    this.userName = page.getByTestId('app-shell.topbar.user.name');
    this.profileMenu = page.getByTestId('app-shell.topbar.user.dropdown');
    this.profileName = page.getByTestId('shell.profile.name');
    this.theme = page.getByTestId('shell.profile.theme');
    this.size = page.getByTestId('shell.profile.size');
    this.profileItem = page.getByTestId('shell.profile.page');
    this.signOut = page.getByTestId('app-shell.topbar.user.logout');
    this.profileVersion = page.getByTestId('shell.profile.version');
    this.keys = page.getByTestId('shell.keys');
    this.keysBackdrop = page.getByTestId('shell.keys.backdrop');
    this.connection = page.getByTestId('shell.connection');
    this.connectionBadge = page.getByTestId('shell.connection.badge');
  }

  /** The top bar's badge for a condition off a phone, by its code. */
  goldBadge(code: ConditionCode): Locator {
    return this.goldBadges.locator(`[data-testid="shell.gold-badges.badge"][data-condition="${code}"]`);
  }

  /** The gold bar's line for a condition on a phone, by its code: the button that opens its flyout. */
  goldLine(code: ConditionCode): Locator {
    return this.goldBar.locator(`[data-testid="shell.gold-bar.line"][data-condition="${code}"]`);
  }

  /** The words on a phone's line (`goldLine()`), which are cut where they do not fit. */
  goldLineWords(line: Locator): Locator {
    return line.getByTestId('shell.gold-bar.line.words');
  }

  /** A condition's whole line, in the popover (`goldPopover`) or a phone's flyout (`goldFlyout`), without its button. */
  goldText(line: Locator): Locator {
    return line.getByTestId('shell.gold-line.text');
  }

  /** The overrule button of a condition's whole line, in the popover (`goldPopover`) or a phone's flyout (`goldFlyout`). */
  goldOverrule(line: Locator): Locator {
    return line.getByTestId('shell.gold-line.overrule');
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

  /** The colour the page asks the browser to paint its own bar in, as the browser computes it. */
  async browserBarColour(): Promise<string | null> {
    return barColour(this.page, await pageThemeColours(this.page));
  }

  /** The page's theme, as app-theme.css reads it. */
  async pageTheme(): Promise<string | undefined> {
    return this.page.evaluate(() => document.documentElement.dataset.theme);
  }
}
