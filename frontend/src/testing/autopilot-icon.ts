/** Auto pilot's icon (autopilot-icon.tsx), whose bolt is cut out of Pilot's mark by a mask of the icon's own. */

import { expect } from 'vitest';
import type { Locator } from 'vitest/browser';

/** Auto pilot's icon in `mark`: Pilot's mark, masked by a cut-out its own mask defines, and the filled bolt. */
export function expectAutopilotIcon(mark: Locator) {
  const icons = mark.css('svg').elements();
  expect(icons).toHaveLength(1);
  const masked = icons[0].querySelector('g[mask]')!;
  const id = /^url\(#(.+)\)$/.exec(masked.getAttribute('mask')!)![1];
  expect(document.querySelectorAll(`mask[id="${id}"]`)).toHaveLength(1);
  expect(icons[0].querySelector(`mask[id="${id}"]`)).not.toBeNull();
  expect(masked.querySelectorAll('path')).toHaveLength(3);
  expect(icons[0].querySelector(':scope > path')!.getAttribute('fill')).toBe('currentColor');
}
