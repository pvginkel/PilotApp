import { expect, type Locator, type Page } from '@playwright/test';
import { cssColour } from './contrast';

/** How far the middle of `step` stands under the middle of `scroller`, the box its list scrolls in, in pixels. */
export async function underMiddle(scroller: Locator, step: Locator): Promise<number> {
  const middle = (locator: Locator) =>
    locator.evaluate((element) => {
      const box = element.getBoundingClientRect();
      return box.top + box.height / 2;
    });
  return (await middle(step)) - (await middle(scroller));
}

/** How far `scroller` is scrolled, and the furthest it scrolls. */
export async function scrolled(scroller: Locator): Promise<{ top: number; furthest: number }> {
  return scroller.evaluate((element) => ({ top: element.scrollTop, furthest: element.scrollHeight - element.clientHeight }));
}

/**
 * How a step's row is drawn, as the browser computes it: its title's colour and weight, its row's
 * background, its mark's border and fill, and the half that fills the mark of a step in progress,
 * none on another's.
 */
export async function stepLook(row: Locator) {
  return row.evaluate((element) => {
    const title = getComputedStyle(element.querySelector('.step-title')!);
    const mark = element.querySelector('.mark')!;
    const half = getComputedStyle(mark, '::after');
    return {
      colour: title.color,
      weight: title.fontWeight,
      background: getComputedStyle(element).backgroundColor,
      border: getComputedStyle(mark).borderTopColor,
      fill: getComputedStyle(mark).backgroundColor,
      half: half.content === 'none' ? null : half.backgroundColor,
    };
  });
}

/** Holds a step in progress to its one look (F3.8), wherever it is listed: its mark half-filled, its title in the text's colour, not bold, on no tint. */
export async function expectInProgress(page: Page, row: Locator): Promise<void> {
  const primary = await cssColour(page, 'hsl(var(--primary))');
  expect(await stepLook(row)).toEqual({
    colour: await cssColour(page, 'hsl(var(--foreground))'),
    weight: '400',
    background: 'rgba(0, 0, 0, 0)',
    border: primary,
    fill: 'rgba(0, 0, 0, 0)',
    half: await cssColour(page, 'hsl(var(--primary) / 0.45)'),
  });
}

/** Counts the clicks that reach the page's document from here on: what it returns answers the count so far. */
export async function heardClicks(page: Page): Promise<() => Promise<number>> {
  await page.evaluate(() => {
    const counter = window as unknown as { heardClicks: number };
    counter.heardClicks = 0;
    document.addEventListener('click', () => (counter.heardClicks += 1));
  });
  return () => page.evaluate(() => (window as unknown as { heardClicks: number }).heardClicks);
}
