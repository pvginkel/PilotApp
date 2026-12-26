import { expect, type Locator } from '@playwright/test';

/** Auto pilot's mark in `mark`: Pilot's mark, masked by a cut-out its own mask defines, and the filled bolt. */
export async function expectAutopilotIcon(mark: Locator): Promise<void> {
  const svg = mark.locator('svg');
  await expect(svg).toHaveCount(1);
  expect(
    await svg.evaluate((element) => {
      const masked = element.querySelector('g[mask]')!;
      const id = /^url\(#(.+)\)$/.exec(masked.getAttribute('mask')!)![1];
      return {
        masks: element.ownerDocument.querySelectorAll(`mask[id="${id}"]`).length,
        inside: element.querySelector(`mask[id="${id}"]`) !== null,
        paths: masked.querySelectorAll('path').length,
        bolt: element.querySelector(':scope > path')!.getAttribute('fill'),
      };
    }),
  ).toEqual({ masks: 1, inside: true, paths: 3, bolt: 'currentColor' });
}
