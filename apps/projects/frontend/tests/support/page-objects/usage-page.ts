import type { Locator, Page } from '@playwright/test';
import { topPage } from '../framed-page';

/** The usage ring (F196), which the shell has in the top bar and on a phone in the bar over the home, and its popover. */
export class UsagePage {
  /** The ring, the button that opens its popover, its accessible name the week's share. */
  readonly ring: Locator;
  /** Its filled part, none while it is empty. */
  readonly arc: Locator;
  readonly notch: Locator;
  readonly popover: Locator;
  /** The plan's limits: their heading, with the age of a stale reading's figures, and each limit's line. */
  readonly limitsHeading: Locator;
  readonly limits: Locator;
  /** The week by product, a row each. */
  readonly products: Locator;
  /** What may be pre-approved for the week's next halt, its heading naming the halt, and its two buttons. */
  readonly aheadSection: Locator;
  readonly aheadHeading: Locator;
  readonly extension: Locator;
  readonly runOut: Locator;

  constructor(appPage: Page) {
    const page = topPage(appPage);
    this.ring = page.getByTestId('shell.usage');
    this.arc = page.getByTestId('shell.usage.arc');
    this.notch = page.getByTestId('shell.usage.notch');
    this.popover = page.getByTestId('shell.usage.popover');
    this.limitsHeading = page.getByTestId('shell.usage.limits.heading');
    this.limits = page.getByTestId('shell.usage.limit');
    this.products = page.getByTestId('shell.usage.product');
    this.aheadSection = page.getByTestId('shell.usage.ahead');
    this.aheadHeading = page.getByTestId('shell.usage.ahead.heading');
    this.extension = page.getByTestId('shell.usage.ahead.allowance');
    this.runOut = page.getByTestId('shell.usage.ahead.run_out');
  }

  /** The parts of a limit's line, by its place. */
  limit(index: number): { name: Locator; resets: Locator; share: Locator } {
    const line = this.limits.nth(index);
    return {
      name: line.getByTestId('shell.usage.limit.name'),
      resets: line.getByTestId('shell.usage.limit.resets'),
      share: line.getByTestId('shell.usage.limit.share'),
    };
  }

  /** The parts of a product's row, by its place. */
  product(index: number): { name: Locator; share: Locator } {
    const row = this.products.nth(index);
    return {
      name: row.getByTestId('shell.usage.product.name'),
      share: row.getByTestId('shell.usage.product.share'),
    };
  }

  /** How much of the ring is filled, in per cent, as it is drawn; 0 while it is empty. */
  async filled(): Promise<number> {
    if ((await this.arc.count()) === 0) return 0;
    return parseFloat((await this.arc.getAttribute('stroke-dasharray'))!);
  }

  /** Where the notch stands on the ring, in per cent of the way round from its top, as it is drawn; null where it has none. */
  async notchAt(): Promise<number | null> {
    if ((await this.notch.count()) === 0) return null;
    const [x, y] = /L([\d.]+) ([\d.]+)$/.exec((await this.notch.getAttribute('d'))!)!.slice(1).map(Number);
    const turn = Math.atan2(y - 18, x - 18) / (2 * Math.PI);
    return Math.round(((turn + 1) % 1) * 100);
  }
}
