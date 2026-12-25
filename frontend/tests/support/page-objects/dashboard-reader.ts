import type { Locator, Page } from '@playwright/test';

/**
 * The reader in the dashboard's drawer (F165.2 to F165.4): its head, the way back to the list and the
 * conversation's name; its facts, the conversation that started a sub-agent's, the lines that say where it
 * stops and why its texts cannot be read; its rail, a line a call with its time, what it did, its signs and
 * its cost, the days' heads and the long waits; and the conversation, a section a call, each with its bar
 * and its texts under it, or what stands for them while they have not come, and what stands between two calls.
 */
export class DashboardReader {
  readonly body: Locator;
  readonly back: Locator;
  readonly title: Locator;
  readonly facts: Locator;
  readonly startedBy: Locator;
  readonly stopped: Locator;
  readonly unread: Locator;
  readonly rail: Locator;
  readonly lines: Locator;
  readonly did: Locator;
  readonly days: Locator;
  readonly waits: Locator;
  readonly conversation: Locator;
  readonly calls: Locator;
  readonly bars: Locator;
  readonly gaps: Locator;
  readonly absent: Locator;

  constructor(readonly page: Page) {
    this.body = page.getByTestId('dashboard.reader');
    this.back = page.getByTestId('dashboard.reader.back');
    this.title = page.getByTestId('dashboard.reader.title');
    this.facts = page.getByTestId('dashboard.reader.facts');
    this.startedBy = page.getByTestId('dashboard.reader.started-by');
    this.stopped = page.getByTestId('dashboard.reader.stopped');
    this.unread = page.getByTestId('dashboard.reader.unread');
    this.rail = page.getByTestId('dashboard.reader.rail');
    this.lines = page.getByTestId('dashboard.reader.rail.call');
    this.did = this.lines.locator('.did');
    this.days = page.getByTestId('dashboard.reader.rail.day');
    this.waits = page.getByTestId('dashboard.reader.rail.wait');
    this.conversation = page.getByTestId('dashboard.reader.conversation');
    this.calls = page.getByTestId('dashboard.reader.call');
    this.bars = page.getByTestId('dashboard.reader.bar');
    this.gaps = page.getByTestId('dashboard.reader.gap');
    this.absent = page.getByTestId('dashboard.reader.call.absent');
  }

  /** The rail's line of the call named `name`, "Call 4". */
  line(name: string): Locator {
    return this.lines.and(this.page.getByTitle(name, { exact: true }));
  }

  /** The bar of the call named `name`, "Call 4". */
  bar(name: string): Locator {
    return this.calls.and(this.page.getByLabel(name, { exact: true })).getByTestId('dashboard.reader.bar');
  }

  /** The texts of the call named `name`, under its bar, once they have come. */
  texts(name: string): Locator {
    return this.calls.and(this.page.getByLabel(name, { exact: true })).getByTestId('dashboard.reader.call.texts');
  }

  /** The messages among a call's texts, each with who sent it over its words and its time under them. */
  messages(texts: Locator): Locator {
    return texts.getByTestId('dashboard.reader.message');
  }

  /** The words of a message, in its bubble. */
  words(message: Locator): Locator {
    return message.getByTestId('dashboard.reader.message.text');
  }

  /** Who sent a message, over it. */
  sender(message: Locator): Locator {
    return message.getByTestId('dashboard.reader.message.sender');
  }

  /** The tools' results among a call's texts. */
  results(texts: Locator): Locator {
    return texts.getByTestId('dashboard.reader.result');
  }

  /** The tools a call called, each a line that opens to all it was given. */
  tools(texts: Locator): Locator {
    return texts.getByTestId('dashboard.reader.tool');
  }

  /** The line of what Claude Code added to a call, which opens to its entries. */
  harness(texts: Locator): Locator {
    return texts.getByTestId('dashboard.reader.harness');
  }

  /** The calls selected, by the rail's line and by the bar, each by its call's name. */
  async selected(): Promise<{ lines: string[]; bars: string[] }> {
    return {
      lines: await this.lines.and(this.page.locator('.sel')).evaluateAll((lines) => lines.map((line) => line.getAttribute('title') ?? '')),
      bars: await this.bars.and(this.page.locator('.sel')).evaluateAll((bars) => bars.map((bar) => bar.closest('section')?.getAttribute('aria-label') ?? '')),
    };
  }

  /** The name of each figure a call's bar has, with what it says: "Cost $0.12". */
  figures(bar: Locator): Locator {
    return bar.getByTestId('dashboard.reader.bar.figure');
  }

  /** What a call's bar says went wrong, its signs left out. */
  wrongs(bar: Locator): Promise<string[]> {
    return bar.getByTestId('dashboard.reader.bar.wrong').evaluateAll((wrongs) => wrongs.map((wrong) => wrong.lastChild?.textContent ?? ''));
  }

  /** The signs of a rail's line, each a kind of event, named by its title. */
  signs(line: Locator): Promise<string[]> {
    return line.getByTestId('dashboard.reader.rail.sign').evaluateAll((signs) => signs.map((sign) => sign.getAttribute('title') ?? ''));
  }

  /** The conversation's scroll. */
  scrollTop(): Promise<number> {
    return this.conversation.evaluate((box) => box.scrollTop);
  }

  /** Whether `element`, a line or a bar, stands in sight in the box around it that scrolls. */
  inSight(element: Locator): Promise<boolean> {
    return element.evaluate((each) => {
      const box = each.closest('.rd-rail, .rd-conversation')!.getBoundingClientRect();
      const { top, bottom } = each.getBoundingClientRect();
      return top >= box.top - 1 && bottom <= box.bottom + 1;
    });
  }
}
