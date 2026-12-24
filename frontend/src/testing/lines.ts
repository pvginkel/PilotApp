/** Measures of a step line or a working cue in a browser test: its icon against its words, tests/support/lines.ts's. */

import type { Locator } from 'vitest/browser';
import { boxOf } from '@/testing/boxes';

/**
 * Where a line's icon stands: `off`, its middle from the middle of the capitals of the words after
 * it, in pixels, negative above it (the capitals' middle is half a capital's height over the
 * words' baseline); `left`, its left edge on the page; `inLine`, its middle from the line's top.
 */
export function iconOf(line: Locator): { off: number; left: number; inLine: number } {
  const svg = line.element().querySelector('svg')!;
  const icon = svg.getBoundingClientRect();
  const words = svg.parentElement!.nextElementSibling!;
  const probe = document.createElement('span');
  probe.style.cssText = 'display: inline-block; width: 0; height: 1cap;';
  words.prepend(probe);
  const capital = probe.getBoundingClientRect();
  probe.remove();
  const middle = (icon.top + icon.bottom) / 2;
  return { off: middle - (capital.top + capital.bottom) / 2, left: icon.left, inLine: middle - boxOf(line).top };
}
