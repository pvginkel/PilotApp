/**
 * The pages of the specs, in which the app stands in the shell's frame. A spec's `page` is the app's: what looks into the
 * page, a locator, a script or a wait on one, looks into the app's frame. All else is of the browser's tab: the address,
 * its history, the keys, the mouse, the window, the requests and the console. So is every page that a spec opens or waits
 * for, in any context (fixtures.ts).
 *
 * `topPage()` is the same tab with the shell's page in it, for what the shell draws, and for a page that has no frame: an
 * editor's, an attachment's, Keycloak's form.
 */

import type { Browser, BrowserContext, Frame, FrameLocator, Locator, Page } from '@playwright/test';

/** The frame that the shell has the app in. */
const FRAME = 'iframe[data-testid="shell.frame.projects"]';

/** How long a script of a spec's waits for it, as long as an expectation does: a tab that is at no app's screen has none. */
const FRAME_TIMEOUT_MS = 10_000;

/** What of a page finds something in it. */
const LOCATES = ['frameLocator', 'getByAltText', 'getByLabel', 'getByPlaceholder', 'getByRole', 'getByTestId', 'getByText', 'getByTitle', 'locator'] as const;
/** What of it runs in it. */
const RUNS = ['evaluate', 'evaluateHandle', 'waitForFunction', 'waitForSelector'] as const;

/** What of it takes the tab to another entry of its history, or loads the page again. */
const LEAVES = ['goBack', 'goForward', 'goto', 'reload'] as const;

type Calls = Record<string | symbol, (...args: unknown[]) => unknown>;

/** The tab behind each framed page, and the other way round. */
const tops = new WeakMap<Page, Page>();
const framed = new WeakMap<Page, Page>();

/** The browser's tab that `page` is of, with the page that is in it. */
export const topPage = (page: Page): Page => tops.get(page) ?? page;

/** What `target` has, each call on it bound to it, but for what `instead` has in its place. */
function withInstead<Target extends object>(target: Target, instead: Record<string, (...args: never[]) => unknown>): Target {
  return new Proxy(target, {
    get: (_, name) => {
      if (typeof name === 'string' && Object.hasOwn(instead, name)) return instead[name];
      const value: unknown = Reflect.get(target, name, target);
      return typeof value === 'function' ? (value as Calls[string]).bind(target) : value;
    },
  });
}

/** The app's frame in the tab, once its page is there. A tab in which nothing was opened yet has none, and is itself the page. */
async function frameIn(top: Page): Promise<Frame> {
  if (top.url() === 'about:blank') return top.mainFrame();
  const frame = (await (await top.waitForSelector(FRAME, { state: 'attached', timeout: FRAME_TIMEOUT_MS })).contentFrame())!;
  await frame.waitForLoadState('domcontentloaded');
  return frame;
}

/** What the frame posts to the shell behind the app's own words. */
const LAST_WORD = 'playwright.last-word';

/**
 * Returns once the shell has heard all that the app in `page` has said to it so far. The app is at once where a move of its
 * own leads, and the address and the history follow as the shell hears of it. So a spec that reads either by itself, where
 * it doesn't wait for what it expects, waits for this first.
 */
export async function shellHeard(page: Page): Promise<void> {
  const frame = await (await topPage(page).$(FRAME))?.contentFrame();
  await frame
    ?.evaluate(
      (word) =>
        new Promise<void>((heard) => {
          const { parent } = window;
          parent.addEventListener('message', function hear({ data }) {
            if (data !== word) return;
            parent.removeEventListener('message', hear);
            heard();
          });
          parent.postMessage(word, window.location.origin);
        }),
      LAST_WORD,
    )
    .catch((error: Error) => {
      // A page that goes as it is asked has nothing more to say.
      if (!/context was destroyed|frame was detached|Frame was detached|Target.*closed/.test(error.message)) throw error;
    });
}

/** The page with the app in the frame of the tab `top`. */
export function framedPage(top: Page): Page {
  if (tops.has(top)) return top;
  const known = framed.get(top);
  if (known) return known;
  const inside = top.frameLocator(FRAME);
  letWithin(inside);
  const page = withInstead(top, {
    ...Object.fromEntries(LOCATES.map((name) => [name, (...args: unknown[]) => (inside as unknown as Calls)[name](...args)])),
    ...Object.fromEntries(RUNS.map((name) => [name, async (...args: unknown[]) => ((await frameIn(top)) as unknown as Calls)[name](...args)])),
    // What takes the tab elsewhere comes after what the app did, as a person's own press does.
    ...Object.fromEntries(LEAVES.map((name) => [name, async (...args: unknown[]) => shellHeard(top).then(() => (top as unknown as Calls)[name](...args))])),
    context: () => framedContext(top.context()),
    waitForEvent: waitsFor(top, 'popup'),
  });
  tops.set(page, top);
  framed.set(top, page);
  return page;
}

/** `of`'s own wait for an event, by which a page that comes with `opens` is framed. */
function waitsFor(of: Page | BrowserContext, opens: string) {
  return async (event: string, ...rest: unknown[]) => {
    const came = await (of as unknown as Calls).waitForEvent(event, ...rest);
    return event === opens ? framedPage(came as Page) : came;
  };
}

/** The context, each of whose pages is framed as a spec opens it or waits for it. */
function framedContext(context: BrowserContext): BrowserContext {
  return withInstead(context, {
    newPage: async () => framedPage(await context.newPage()),
    waitForEvent: waitsFor(context, 'page'),
  });
}

/** The browser, each of whose contexts and pages is framed: those of Playwright's own fixtures too, which it makes here. */
export const framedBrowser = (browser: Browser): Browser =>
  withInstead(browser, {
    newContext: async (...args: Parameters<Browser['newContext']>) => framedContext(await browser.newContext(...args)),
    newPage: async (...args: Parameters<Browser['newPage']>) => framedPage(await browser.newPage(...args)),
  });

/** What a locator is by, its frame's own included, which the browser's types leave out. */
type Found = Locator & { _frame: unknown; _selector: string };

let lets = false;

/**
 * Has a locator of the framed page taken within another, as `{ has }` and `.and()` take one. Playwright looks for it from
 * that other, in the frame already, so it is taken there without its way into the frame.
 */
function letWithin(inside: FrameLocator): void {
  if (lets) return;
  lets = true;
  const html = inside.locator('html') as Found;
  const intoFrame = html._selector.slice(0, -'html'.length);
  const Locator = html.constructor as new (frame: unknown, selector: string) => Locator;
  const within = (given: unknown): unknown => {
    if (given instanceof Locator) {
      const { _frame, _selector } = given as Found;
      return _selector.startsWith(intoFrame) ? new Locator(_frame, _selector.slice(intoFrame.length)) : given;
    }
    if (given === null || typeof given !== 'object') return given;
    return Object.fromEntries(Object.entries(given).map(([name, value]) => [name, name === 'has' || name === 'hasNot' ? within(value) : (value as unknown)]));
  };
  const take = (of: object, names: string[]) => {
    const calls = of as Calls;
    for (const name of names) {
      const own = calls[name];
      calls[name] = function (this: unknown, ...args: unknown[]) {
        return own.apply(this, args.map(within));
      };
    }
  };
  take(Locator.prototype as object, ['and', 'filter', 'locator', 'or']);
  take(Object.getPrototypeOf(inside) as object, ['locator']);
}
