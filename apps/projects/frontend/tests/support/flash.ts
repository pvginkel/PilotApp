/**
 * The flash the page gives what a jump goes to, the class `flash`, and what comes in live, `fresh`.
 * It ends by itself within two seconds, and a spec on a busy host may look later than that. So a
 * spec holds the flashes before its act, and ends one, or lets them run out, once it has looked;
 * before it looks for a second flash of the same element it ends the first.
 */

import { expect, type Locator, type Page } from '@playwright/test';

/** What has a flash's animation: what flashes itself, and the sections in the box of Pilot's questions. */
const HELD = '.flash, .fresh, .clarifications.flash .clarification { animation-play-state: paused !important; }';

type Holding = Window & { flashesHeld?: CSSStyleSheet };

/**
 * Every flash stands from its start, in the page's document and in each it opens after, until the
 * returned call, from which on each runs its time and ends by itself.
 */
export async function holdFlashes(page: Page): Promise<() => Promise<void>> {
  const hold = (rule: string) => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(rule);
    document.adoptedStyleSheets.push(sheet);
    (window as Holding).flashesHeld = sheet;
  };
  const opened = await page.addInitScript(hold, HELD);
  await page.evaluate(hold, HELD);
  return async () => {
    await opened.dispose();
    await page.evaluate(() => {
      const sheets = document.adoptedStyleSheets;
      sheets.splice(sheets.indexOf((window as Holding).flashesHeld!), 1);
    });
  };
}

/**
 * Ends the flash a jump gave `part`, which stands there: the browser runs the flash's animation to
 * its end at once, and the page hears its end as it hears any.
 */
export async function endFlash(part: Locator): Promise<void> {
  await expect(part).toHaveClass(/\bflash\b/);
  await part.evaluate((element) => {
    for (const each of element.getAnimations()) if ((each as CSSAnimation).animationName === 'jump') each.finish();
  });
  await expect(part).not.toHaveClass(/\bflash\b/);
}

/** Nothing at `part` or in it flashes, while the flashes are held, once the frames are drawn that one takes to begin. */
export async function expectNoFlash(part: Locator): Promise<void> {
  await part.evaluate(async () => {
    for (let frame = 0; frame < 3; frame += 1) await new Promise(requestAnimationFrame);
  });
  await expect(part).not.toHaveClass(/\b(flash|fresh)\b/);
  await expect(part.locator('.flash, .fresh')).toHaveCount(0);
}
