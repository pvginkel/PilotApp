import { expect, test } from 'vitest';
import { hue, lightness } from './colours';

test.each([
  { colour: 'red', bytes: [255, 0, 0], degrees: 0, light: 0.5 },
  { colour: 'green', bytes: [0, 128, 0], degrees: 120, light: 0.25 },
  { colour: 'blue', bytes: [0, 0, 255], degrees: 240, light: 0.5 },
  { colour: 'a pink past the end of the circle', bytes: [255, 51, 153], degrees: 330, light: 0.6 },
] as const)('$colour has its hue in degrees and its lightness', ({ bytes, degrees, light }) => {
  const [r, g, b] = bytes;
  expect(hue([r, g, b])).toBeCloseTo(degrees);
  expect(lightness([r, g, b])).toBeCloseTo(light, 2);
});
