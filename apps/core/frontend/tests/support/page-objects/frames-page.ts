import { expect, type FrameLocator, type Locator, type Page } from '@playwright/test';
import type { Weather } from '../weather';

/** What an app of the tests' says in its frame. */
class TinyPage {
  readonly element: Locator;
  readonly name: Locator;
  /** Where the app is. */
  readonly address: Locator;
  /** How the person came there, at which entry of the browser's history, and at which one the page was loaded. */
  readonly came: Locator;
  /** What the app keeps at the entry. */
  readonly note: Locator;
  /** Whether the shell says that it is shown. */
  readonly shown: Locator;
  /** Whether it is on a phone, and how wide its window was as it drew first. */
  readonly screen: Locator;
  readonly words: Locator;
  /** Whether a phone's keyboard is up, by the shell's word, and which version of the app's page this is. */
  readonly keyboard: Locator;
  readonly version: Locator;
  /** Whether the shell says that the page's stream stands. */
  readonly stream: Locator;
  /** Who is signed in by the shell's word, and the theme and the zoom that the page was drawn with at first. */
  readonly person: Locator;
  readonly look: Locator;
  /** The app's modal dialog. */
  readonly dialog: Locator;
  /** The app's popover, its list that Esc alone closes, and how many crates its crane has lifted. */
  readonly manifest: Locator;
  readonly cargo: Locator;
  readonly crates: Locator;
  /** The answers of the harbour's book. */
  readonly book: Locator;
  readonly inside: FrameLocator;

  constructor(page: Page, app: string) {
    this.element = page.getByTestId(`shell.frame.${app}`);
    this.inside = this.element.contentFrame();
    this.name = this.inside.getByTestId('tiny.name');
    this.address = this.inside.getByTestId('tiny.address');
    this.came = this.inside.getByTestId('tiny.came');
    this.note = this.inside.getByTestId('tiny.note');
    this.shown = this.inside.getByTestId('tiny.shown');
    this.screen = this.inside.getByTestId('tiny.screen');
    this.words = this.inside.getByTestId('tiny.words');
    this.keyboard = this.inside.getByTestId('tiny.keyboard');
    this.version = this.inside.getByTestId('tiny.version');
    this.stream = this.inside.getByTestId('tiny.stream');
    this.person = this.inside.getByTestId('tiny.person');
    this.look = this.inside.getByTestId('tiny.look');
    this.dialog = this.inside.getByTestId('tiny.dialog');
    this.manifest = this.inside.getByTestId('tiny.manifest');
    this.cargo = this.inside.getByTestId('tiny.cargo');
    this.crates = this.inside.getByTestId('tiny.crates');
    this.book = this.inside.getByTestId('tiny.book');
  }

  /** What it says of the harbour's log of this name, in each part of it that follows the log. */
  log(name: string): Locator {
    return this.inside.getByTestId(`tiny.log.${name}`);
  }

  /** What it says of the many logs whose names begin so. */
  many(name: string): Locator {
    return this.inside.getByTestId(`tiny.many.${name}`);
  }

  /** Has another part of the page follow the log, or many whose names begin so. */
  async follow(name: string, { many = false } = {}): Promise<void> {
    await this.inside.getByTestId('tiny.log-name').fill(name);
    await this.inside.getByRole('button', { name: many ? 'Follow 400' : 'Follow', exact: true }).click();
  }

  link(name: string): Locator {
    return this.inside.getByRole('link', { name });
  }

  button(name: string): Locator {
    return this.inside.getByRole('button', { name, exact: true });
  }

  /** Presses a link or a button from the page's own code, in view or not. */
  async press(name: string): Promise<void> {
    await this.inside.getByText(name, { exact: true }).evaluate((control: HTMLElement) => control.click());
  }
}

type App = 'harbour' | 'lighthouse';

type Answers = 'well' | 'not' | 'late' | 'halfway' | 'unchecked' | 'refusing' | 'strangely';

/** The apps' frames under the shell's bar, the navigation in its two forms, and what stands in an app's place. */
export class FramesPage {
  readonly harbour: TinyPage;
  readonly lighthouse: TinyPage;
  readonly entries: Locator;
  /** On a phone, the navigation at its foot. */
  readonly tabs: Locator;
  readonly screen: Locator;
  readonly noAnswer: Locator;
  /** What lies over the frames while a menu or a dialog of the page's own is open. */
  readonly clearLayer: Locator;
  private hasWeather = false;

  constructor(
    private readonly page: Page,
    private readonly siteUrl: string,
  ) {
    this.harbour = new TinyPage(page, 'harbour');
    this.lighthouse = new TinyPage(page, 'lighthouse');
    this.entries = page.getByTestId('shell.entries');
    this.tabs = page.getByTestId('shell.tabs');
    this.screen = page.getByTestId('shell.screen');
    this.noAnswer = page.getByTestId('shell.no-answer');
    this.clearLayer = page.getByTestId('shell.clear-layer');
  }

  entry(name: string): Locator {
    return this.entries.getByRole('link', { name, exact: true });
  }

  tab(name: string): Locator {
    return this.tabs.getByRole('tab', { name, exact: true });
  }

  /** The dot at an entry of the top bar. */
  dot(name: string): Locator {
    return this.entry(name).getByRole('img');
  }

  /** The address bar, the frame that shows and what the app in it says of where it is all have `href`. */
  async areAt(app: App, href: string): Promise<void> {
    const other = this[app === 'harbour' ? 'lighthouse' : 'harbour'];
    await expect(this[app].address).toHaveText(href);
    await expect(this[app].name).toBeVisible();
    await expect(this[app].shown).toHaveText('shown');
    await expect(other.name).toBeHidden();
    await expect.poll(() => this.page.evaluate(() => location.href.slice(location.origin.length))).toBe(href);
  }

  /**
   * Presses `control` in the app's page and does `then` in the same task of the browser's, which the shell hears of
   * first: an entry of the top bar by its name, or Back. The press is then on its way to the shell as the shell moves.
   */
  async crossed(app: App, control: string, then: { entry: string } | 'back'): Promise<void> {
    await this.page.evaluate(
      ({ app, control, then }) => {
        const inside = document.querySelector<HTMLIFrameElement>(`[data-testid="shell.frame.${app}"]`)!.contentDocument!;
        const press = () => Array.from(inside.querySelectorAll<HTMLElement>('a, button')).find(({ textContent }) => textContent === control)!.click();
        if (then === 'back') {
          // As the browser has gone back, and before the frame hears of it.
          window.addEventListener('popstate', press, { once: true });
          history.back();
        } else {
          press();
          document.querySelector<HTMLElement>(`[data-testid="shell.entries"] a[title="${then.entry}"]`)!.click();
        }
      },
      { app, control, then },
    );
  }

  /** From here on an app's servers answer so (apps/core/backend/tests/support/tiny_site.py), or what stands for today's app's. */
  async answers(app: App | 'projects', answers: Answers): Promise<void> {
    const response = await this.page.request.put(`${this.siteUrl}/testing/${app}`, { data: { answers } });
    expect(response.status()).toBe(204);
  }

  /** The app's page server has a newer version of its page from here on, which it names; the apps look for one as `roll()` ends their stream. */
  async release(app: App): Promise<string> {
    const response = await this.page.request.post(`${this.siteUrl}/testing/${app}/release`);
    expect(response.status()).toBe(200);
    return `Version ${((await response.json()) as { version: number }).version}`;
  }

  /** The harbour writes a line in its log of this name, and tells the pages; how many it has now. */
  async write(name: string): Promise<number> {
    const response = await this.page.request.post(`${this.siteUrl}/testing/harbour/logs/${name}`);
    expect(response.status()).toBe(200);
    return ((await response.json()) as { lines: number }).lines;
  }

  /** The harbour's backend ends and starts anew, by which Core ends every page's stream. */
  async roll(): Promise<void> {
    expect((await this.page.request.post(`${this.siteUrl}/testing/harbour/roll`)).status()).toBe(204);
    await expect.poll(async () => (await this.page.request.get(`${this.siteUrl}/testing/harbour/connected`)).status()).toBe(204);
  }

  /** The harbour has a message for the person with this handle, for which it asks Core for a dot. */
  async leaveAMessage(handle: string): Promise<void> {
    expect((await this.page.request.put(`${this.siteUrl}/testing/harbour/messages/${handle}`)).status()).toBe(204);
  }

  /** It has none for them any more. */
  async takeTheMessage(handle: string): Promise<void> {
    expect((await this.page.request.delete(`${this.siteUrl}/testing/harbour/messages/${handle}`)).status()).toBe(204);
  }

  /** The harbour has these conditions and no other, which it sends to Core for everybody. */
  async haveWeather(...weather: Weather[]): Promise<void> {
    expect((await this.page.request.put(`${this.siteUrl}/testing/harbour/weather`, { data: weather })).status()).toBe(204);
    this.hasWeather = weather.length > 0;
  }

  /** The apps as each spec finds them. */
  async clearUp(): Promise<void> {
    await this.answers('harbour', 'well');
    await this.answers('lighthouse', 'well');
    await this.answers('projects', 'well');
    if (this.hasWeather) await this.haveWeather();
  }
}
