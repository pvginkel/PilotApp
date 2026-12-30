import { expect, type CDPSession, type Locator, type Page } from '@playwright/test';

/** A pane's drawn scrollbar (pilot-ui's scroll-bar.tsx), by its test id: the bar and its thumb. */
export class DrawnBar {
  readonly root: Locator;
  readonly thumb: Locator;

  constructor(
    page: Page,
    /** The pane it scrolls. */
    readonly pane: Locator,
    testId: string,
  ) {
    this.root = page.getByTestId(testId);
    this.thumb = page.getByTestId(`${testId}.thumb`);
  }

  /** Drags the thumb by `dy` pixels with a finger, from its middle. */
  async touchDrag(cdp: CDPSession, dy: number): Promise<void> {
    const thumb = (await this.thumb.boundingBox())!;
    const [x, y] = [thumb.x + thumb.width / 2, thumb.y + thumb.height / 2];
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
    for (let step = 1; step <= 5; step += 1) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y + (dy * step) / 5 }] });
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  }
}

/**
 * The pane draws its bar: its own hidden, no gutter kept for it, and the drawn bar beside it in what
 * holds it.
 */
export async function expectDrawnBar(pane: Locator): Promise<void> {
  expect(
    await pane.evaluate((element) => [
      getComputedStyle(element).scrollbarWidth,
      (element as HTMLElement).offsetWidth - element.clientWidth,
      element.parentElement!.querySelectorAll(':scope > .scrollbar').length,
    ]),
  ).toEqual(['none', 0, 1]);
}
