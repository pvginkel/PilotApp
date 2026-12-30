/**
 * The palette in each theme, the page's `data-theme`: the dividers at 26 % and a field's edge, a token of its
 * own, at 36 % on Dark, both at 91 % on Light (P-6), and the text of every colour that has one, at 4.5:1 or
 * better on what it stands on. The avatars' is avatar.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { coloursOf, computedColour, cssColour, hue } from './testing/colours';

/** Text, and the ground it stands on, by their tokens. */
const PAIRS = [
  ['--foreground', '--background'],
  ['--foreground', '--side'],
  ['--foreground', '--bubble'],
  ['--muted-foreground', '--background'],
  ['--link', '--background'],
  ['--destructive-text', '--background'],
  ['--success-text', '--background'],
  ['--warning-text', '--background'],
  ['--info-text', '--background'],
  ['--urgent-text', '--background'],
  ['--primary-foreground', '--primary-strong'],
  ['--primary-foreground', '--primary-edge'],
  ['--primary-muted-foreground', '--primary-muted'],
  ['--gold-foreground', '--gold'],
] as const;

describe.each([
  { theme: 'light', ground: 'rgb(255, 255, 255)', border: '220 13% 91%', input: '220 13% 91%' },
  { theme: 'dark', ground: 'rgb(3, 7, 17)', border: '216 28% 26%', input: '216 24% 36%' },
] as const)('The $theme theme', ({ theme, ground, border, input }) => {
  test('has its own ground, dividers and field’s edge, and the browser’s own parts in its scheme', async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const page = getComputedStyle(document.documentElement);
    expect(getComputedStyle(document.body).backgroundColor).toBe(ground);
    expect(getComputedStyle(document.body).color).toBe(cssColour('hsl(var(--foreground))'));
    expect([page.getPropertyValue('--border'), page.getPropertyValue('--input')]).toEqual([border, input]);
    expect(page.colorScheme).toBe(theme);
  });

  test('has its text at 4.5:1 or better', async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const screen = await render(
      <>
        {PAIRS.map(([text, on]) => (
          <p key={text + on} title={`${text} on ${on}`} style={{ color: `hsl(var(${text}))`, background: `hsl(var(${on}))` }}>
            Tent
          </p>
        ))}
      </>,
    );
    for (const pair of screen.getByText('Tent').elements()) {
      expect(coloursOf(pair).ratio, (pair as HTMLElement).title).toBeGreaterThanOrEqual(4.5);
    }
  });

  test('has a gold that is gold', async () => {
    await commands.emulateMedia({ colorScheme: theme });
    expect(Math.abs(hue(computedColour('hsl(var(--gold))')) - 44)).toBeLessThan(5);
  });
});
