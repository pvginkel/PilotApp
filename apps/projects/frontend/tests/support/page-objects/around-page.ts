import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { topPage } from '../framed-page';

type ConditionCode = components['schemas']['ConditionsSchema.6c014b4.ConditionCode'];

/**
 * What Pilot's shell, Core's page, has around the app: the offer of this browser's notifications, the top bar with the
 * navigation and the gold bar's badges, and on a phone the bar over the home, the navigation at its foot and the gold
 * bar's lines; the avatar with its menu, the list of keys, the tint, and what dims all of that under a dialog of the
 * app's. The usage ring is a `UsagePage`, and the profile page a `ProfilePage`.
 */
export class AroundPage {
  /** The offer of this browser's notifications, across the page's top, its Turn on and its Not now. */
  readonly offer: Locator;
  readonly offerOn: Locator;
  readonly offerNotNow: Locator;
  readonly topBar: Locator;
  /** The navigation in the top bar, and the app's three entries there (F160.1, F175.1); Chat's dot (F175.4). */
  readonly entries: Locator;
  readonly projectsEntry: Locator;
  readonly chatEntry: Locator;
  readonly chatDot: Locator;
  readonly dashboardEntry: Locator;
  /** On a phone, Pilot's bar over the home (F98.6). */
  readonly homeHead: Locator;
  /** On a phone, the navigation at the foot of the home and of Chat's list (F175.5), its entries tabs; Chat's dot there. */
  readonly tabs: Locator;
  readonly projectsTab: Locator;
  readonly chatTab: Locator;
  readonly chatTabDot: Locator;
  /** The gold bar's badges in the top bar, and the week's halt's popover, which holds its line with the overrule. */
  readonly goldBadges: Locator;
  readonly goldPopover: Locator;
  /** A condition's flyout on a phone, under its line: its whole line, with the overrule it offers. */
  readonly goldFlyout: Locator;
  readonly user: Locator;
  readonly profileMenu: Locator;
  readonly theme: Locator;
  /** The menu's slider of the UI's size, its value the step from 0. */
  readonly size: Locator;
  readonly profileItem: Locator;
  readonly signOut: Locator;
  readonly keys: Locator;
  /** The toasts, the shell's own and the app's, which it draws too. */
  readonly toasts: Locator;
  /** The tint of a connection that is down or slow, over the shell's page and the app in it (F149), and its badge. */
  readonly connection: Locator;
  readonly connectionBadge: Locator;
  /** What lies over the shell's own parts under a modal dialog of the app's (D505), as dark as the app's page is there. */
  readonly dimmed: Locator;

  private readonly page: Page;

  constructor(appPage: Page) {
    const page = topPage(appPage);
    this.page = page;
    this.offer = page.getByTestId('shell.notifications-offer');
    this.offerOn = page.getByTestId('shell.notifications-offer.on');
    this.offerNotNow = page.getByTestId('shell.notifications-offer.not-now');
    this.topBar = page.getByTestId('app-shell.topbar');
    this.entries = page.getByTestId('shell.entries');
    this.projectsEntry = this.entries.getByRole('link', { name: 'Projects', exact: true });
    this.chatEntry = this.entries.getByRole('link', { name: 'Chat', exact: true });
    this.chatDot = this.chatEntry.getByTestId('shell.entries.unread');
    this.dashboardEntry = this.entries.getByRole('link', { name: 'Dashboard', exact: true });
    this.homeHead = page.getByTestId('shell.home-head');
    this.tabs = page.getByTestId('shell.tabs');
    this.projectsTab = page.getByTestId('shell.tabs./projects');
    this.chatTab = page.getByTestId('shell.tabs./projects/chat');
    this.chatTabDot = page.getByTestId('shell.tabs./projects/chat.unread');
    this.goldBadges = page.getByTestId('shell.gold-badges.badge');
    this.goldPopover = page.getByTestId('shell.gold-badges.popover');
    this.goldFlyout = page.getByTestId('shell.gold-bar.popover');
    this.user = page.getByTestId('app-shell.topbar.user');
    this.profileMenu = page.getByTestId('app-shell.topbar.user.dropdown');
    this.theme = page.getByTestId('shell.profile.theme');
    this.size = page.getByTestId('shell.profile.size');
    this.profileItem = page.getByTestId('shell.profile.page');
    this.signOut = page.getByTestId('app-shell.topbar.user.logout');
    this.keys = page.getByTestId('shell.keys');
    this.toasts = page.getByTestId('app-shell.toast.item');
    this.connection = page.getByTestId('shell.connection');
    this.connectionBadge = page.getByTestId('shell.connection.badge');
    this.dimmed = page.getByTestId('shell.dimmed');
  }

  /** The top bar's badge for a condition off a phone, by its code. */
  goldBadge(code: ConditionCode): Locator {
    return this.page.locator(`[data-testid="shell.gold-badges.badge"][data-condition="${code}"]`);
  }

  /** The gold bar's line for a condition on a phone, by its code: the button that opens its flyout. */
  goldLine(code: ConditionCode): Locator {
    return this.page.locator(`[data-testid="shell.gold-bar.line"][data-condition="${code}"]`);
  }

  /** A condition's whole line, in the popover (`goldPopover`) or a phone's flyout (`goldFlyout`), without its button. */
  goldText(line: Locator): Locator {
    return line.getByTestId('shell.gold-line.text');
  }

  /** The overrule's button on a condition's whole line, in the popover (`goldPopover`) or a phone's flyout (`goldFlyout`). */
  goldOverrule(line: Locator): Locator {
    return line.getByTestId('shell.gold-line.button');
  }
}
