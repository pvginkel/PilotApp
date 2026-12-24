/**
 * The avatars' palette (F132; ui-conventions.md, "Answering: the options"): six colours, the
 * primary's tint first and the mockup's pink second, every pair at 4.5:1 or better in both themes,
 * and Pilot's mark outside the palette, a grey circle, its lines the primary blue (D118), the light
 * theme's in its strong shade (D179), so that the mark stands at 3:1 or better, as WCAG asks of a
 * graphic, in both themes. The palette is app-theme.css's, and slot n's colour (n - 1) mod 6 + 1.
 */

import { describe, expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { Avatar } from '@/components/shared/avatar';
import { coloursOf, computedColour, hue } from '@/testing/colours';
import { mount } from '@/testing/mount';

const SLOTS = [1, 2, 3, 4, 5, 6];

describe('The avatars’ palette', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`every colour of the palette reaches 4.5:1, ${theme}`, async () => {
      await commands.emulateMedia({ colorScheme: theme });
      const screen = await mount(
        <>
          {SLOTS.map((slot) => (
            <Avatar key={slot} who={{ name: `Person ${slot}`, initials: 'MB', slot }} />
          ))}
          <Avatar who="pilot" />
        </>,
      );
      await expect.poll(() => document.documentElement.dataset.theme).toBe(theme);
      const palette = screen.css('.avatar[data-colour]');
      await expect.element(palette).toHaveLength(6);

      const colours = palette.elements().map(coloursOf);
      for (const [i, { ratio }] of colours.entries()) {
        expect(ratio, `colour ${i + 1}`).toBeGreaterThanOrEqual(4.5);
      }
      expect(new Set(colours.map(({ background }) => background.join())).size).toBe(6);

      // The primary's tint first, the mockup's pink second.
      expect(colours[0].background).toEqual(computedColour('hsl(var(--primary-muted))'));
      expect(Math.abs(hue(colours[1].background) - 330)).toBeLessThan(5);

      // Pilot's mark: a grey circle, none of the palette's colours, its lines the primary blue, the
      // light theme's in its strong shade, at 3:1 or better on the circle.
      const pilot = coloursOf(screen.getByTitle('Pilot').element());
      expect(pilot.text).toEqual(computedColour(theme === 'light' ? 'hsl(var(--primary-strong))' : 'hsl(var(--primary))'));
      expect(pilot.ratio, "Pilot's mark").toBeGreaterThanOrEqual(3);
      expect(Math.max(...pilot.background) - Math.min(...pilot.background)).toBeLessThan(40);
      expect(colours.map(({ background }) => background.join())).not.toContain(pilot.background.join());
    });
  }
});
