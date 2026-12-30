/**
 * The avatars' palette (F132; ui-conventions.md, "Answering: the options"): six colours, the
 * primary's tint first and the mockup's pink second, every pair at 4.5:1 or better in both themes,
 * and Pilot's mark outside the palette, a grey circle, its lines the primary blue (D118), the light
 * theme's in its strong shade (D179), so that the mark stands at 3:1 or better, as WCAG asks of a
 * graphic, in both themes. The palette is palette.css's, and slot n's colour (n - 1) mod 6 + 1.
 */

import { describe, expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { Avatar } from './avatar';
import { boxOf } from './testing/boxes';
import { coloursOf, computedColour, hue } from './testing/colours';

const SLOTS = [1, 2, 3, 4, 5, 6];

describe('The avatars’ palette', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`every colour of the palette reaches 4.5:1, ${theme}`, async () => {
      await commands.emulateMedia({ colorScheme: theme });
      const screen = await render(
        <>
          {SLOTS.map((slot) => (
            <Avatar key={slot} who={{ name: `Person ${slot}`, initials: 'MB', slot }} />
          ))}
          <Avatar who="pilot" />
        </>,
      );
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

describe('An avatar', () => {
  test('has the palette’s colours over again from the seventh slot on, and none until its person has a slot', async () => {
    const screen = await render([1, 6, 7, 12, 13, null].map((slot) => <Avatar key={slot} who={{ name: 'Mina Bird', initials: 'MB', slot }} />));
    expect(screen.css('.avatar').elements().map((each) => (each as HTMLElement).dataset.colour)).toEqual(['1', '6', '1', '6', '1', undefined]);
  });

  test('has a person’s initials, or an icon where there are none, their name its tooltip', async () => {
    const screen = await render(
      <>
        <Avatar who={{ name: 'Mina Bird', initials: 'MB', slot: 1 }} />
        <Avatar who={{ name: '42', initials: null, slot: 2 }} />
      </>,
    );
    await expect.element(screen.getByTitle('Mina Bird')).toHaveTextContent('MB');
    await expect.element(screen.getByTitle('42').css('svg.icon')).toBeVisible();
  });

  test('is a circle of 38px, 29px or 24px, and Pilot’s mark 13 of its 20', async () => {
    const screen = await render(([undefined, 'sm', 'xs'] as const).map((size) => <Avatar key={size ?? 'whole'} who="pilot" size={size} />));
    const widths = (what: string) => screen.css(what).all().map((each) => Math.round(boxOf(each).width * 10) / 10);
    expect(widths('.avatar')).toEqual([38, 29, 24]);
    expect(widths('.avatar svg')).toEqual([24.7, 18.8, 15.6]);
  });
});
