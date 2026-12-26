/** The lines of the pointer's panel over a chart as text, whichever the chart. */

import type { TipLine } from '@/lib/dashboard/pointer';

/** `lines` as text: a head as it is, an inner one after `#`, a figure "name: words", after `>` the one the pointer is on and `-` one of the line above it, its hue after it. */
export const said = (lines: readonly TipLine[]) =>
  lines.map((line) => {
    switch (line.kind) {
      case 'head':
        return `${line.inner ? '# ' : ''}${line.words}`;
      case 'figure':
        return `${line.tone === 'on' ? '> ' : line.tone === 'sub' ? '- ' : ''}${line.name}: ${line.words}${line.fill === undefined ? '' : ` ${line.fill}`}`;
      default:
        return line.words;
    }
  });
