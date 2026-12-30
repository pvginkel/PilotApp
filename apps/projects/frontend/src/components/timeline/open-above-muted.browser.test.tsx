/**
 * "N open above" (F11) while the project's badge is a ring: a plain button in the muted colour,
 * readable in light and dark, and in the primary's while the badge is none. What it counts and where
 * it goes is timeline-urgent.browser.test.tsx's, the ring components/projects/tab-badge.browser.test.tsx's,
 * and that a fold mutes it live tests/projects/badge.spec.ts's.
 */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { coloursOf, cssColour } from 'pilot-ui/testing/colours';
import { feedOf } from '@/testing/feed';
import { block, item, prose, timeline } from '@/testing/timeline';

const ask = item({ id: 'ask', kind: 'question', title: 'Move the camp?', body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }] });
/** Taller than the window, so that at the timeline's end the ask is out above. */
const long = item({ id: 'long', kind: 'notice', title: 'News', body: [prose(Array.from({ length: 40 }, (_, index) => `Paragraph ${index + 1}.`).join('\n\n'))] });

test('“N open above” is in the muted colour while the project’s badge is a ring, readable in light and dark, and in its own again after it', async () => {
  const at = await feedOf({ data: timeline([ask, long]), muted: true });
  const chip = at.screen.getByTestId('timeline.open-above');
  await expect.element(chip).toHaveTextContent('1 open above');
  await expect.element(chip).toHaveAttribute('data-muted', 'true');
  const colour = () => getComputedStyle(chip.element()).color;
  for (const theme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme: theme });
    expect(document.documentElement.dataset.theme).toBe(theme);
    expect(colour()).toBe(cssColour('hsl(var(--muted-foreground))'));
    expect(coloursOf(chip.element()).ratio, `the muted chip's contrast in ${theme}`).toBeGreaterThanOrEqual(4.5);
  }

  await at.redraw({ muted: false });
  await expect.element(chip).toHaveAttribute('data-muted', 'false');
  await expect.element(chip).toHaveTextContent('1 open above');
  expect(colour()).not.toBe(cssColour('hsl(var(--muted-foreground))'));
});
