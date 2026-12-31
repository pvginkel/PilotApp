import { expect, type FrameLocator, type Locator, type Page } from '@playwright/test';

/** What an app of the tests' says in its frame. */
class TinyPage {
  readonly element: Locator;
  readonly name: Locator;
  /** Where the app is. */
  readonly address: Locator;
  /** Whether the shell says that it is shown. */
  readonly shown: Locator;
  /** Whether it is on a phone, and how wide its window was as it drew first. */
  readonly screen: Locator;
  readonly words: Locator;
  readonly inside: FrameLocator;

  constructor(page: Page, app: string) {
    this.element = page.getByTestId(`shell.frame.${app}`);
    this.inside = this.element.contentFrame();
    this.name = this.inside.getByTestId('tiny.name');
    this.address = this.inside.getByTestId('tiny.address');
    this.shown = this.inside.getByTestId('tiny.shown');
    this.screen = this.inside.getByTestId('tiny.screen');
    this.words = this.inside.getByTestId('tiny.words');
  }

  link(name: string): Locator {
    return this.inside.getByRole('link', { name });
  }
}

type Answers = 'well' | 'not' | 'late';

/** The apps' frames under the shell's bar, the navigation in its two forms, and what stands in an app's place. */
export class FramesPage {
  readonly harbour: TinyPage;
  readonly lighthouse: TinyPage;
  readonly entries: Locator;
  /** On a phone, the navigation at its foot. */
  readonly tabs: Locator;
  readonly screen: Locator;
  readonly noAnswer: Locator;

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
  }

  entry(name: string): Locator {
    return this.entries.getByRole('link', { name, exact: true });
  }

  tab(name: string): Locator {
    return this.tabs.getByRole('tab', { name, exact: true });
  }

  /** From here on the page server of an app answers so. */
  async answers(app: 'harbour' | 'lighthouse', answers: Answers): Promise<void> {
    const response = await this.page.request.put(`${this.siteUrl}/testing/${app}`, { data: { answers } });
    expect(response.status()).toBe(204);
  }

  async answerWell(): Promise<void> {
    await this.answers('harbour', 'well');
    await this.answers('lighthouse', 'well');
  }
}
