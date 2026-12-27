/** A colour of the stylesheet's as the browser computes it. */

import type { Page } from '@playwright/test';

/** A colour as the browser computes it, from the page's tokens: `hsl(var(--primary))`. */
export function cssColour(page: Page, colour: string): Promise<string> {
  return page.evaluate((css) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = css;
    document.body.append(probe);
    const computed = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return computed;
  }, colour);
}
