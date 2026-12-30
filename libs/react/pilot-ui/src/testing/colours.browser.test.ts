import { expect, test } from 'vitest';
import { coloursOf, computedColour, cssColour } from './colours';

test('an element’s text stands against its background by their bytes, and by WCAG’s ratio', () => {
  const label = document.createElement('p');
  label.style.cssText = 'color: hsl(0 0% 0%); background: white';
  document.body.append(label);
  expect(coloursOf(label)).toEqual({ text: [0, 0, 0], background: [255, 255, 255], ratio: 21 });

  // The least grey that WCAG takes on white.
  label.style.color = '#767676';
  expect(coloursOf(label).ratio).toBeCloseTo(4.54, 2);
});

test('a colour of the page’s tokens is read in the browser’s own words, and as its bytes', () => {
  const root = document.documentElement;
  root.style.setProperty('--grass', '120 100% 25%');
  expect(cssColour('hsl(var(--grass) / 0.5)')).toBe('rgba(0, 128, 0, 0.5)');
  expect(computedColour('hsl(var(--grass))')).toEqual([0, 128, 0]);
  root.style.removeProperty('--grass');
  // The probe is off the page again.
  expect(document.body.childElementCount).toBe(0);
});
