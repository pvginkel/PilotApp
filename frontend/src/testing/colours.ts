/** Colours as the browser computes them and WCAG's contrast between them, tests/support/contrast.ts's read in the page itself, and a colour's hue and lightness. */

type Rgb = [number, number, number];

/** A colour as its sRGB bytes, by the browser's own parser: any syntax, painted and read back. */
function rgb(colour: string): Rgb {
  const probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!;
  probe.fillStyle = colour;
  probe.fillRect(0, 0, 1, 1);
  const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
  return [r, g, b];
}

function luminance([r, g, b]: Rgb): number {
  const linear = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

/** An element's text against its own, opaque, background: their bytes, and WCAG 2's ratio. */
export function coloursOf(element: Element) {
  const style = getComputedStyle(element);
  const [text, background] = [rgb(style.color), rgb(style.backgroundColor)];
  const [hi, lo] = [luminance(text), luminance(background)].sort((a, b) => b - a);
  return { text, background, ratio: (hi + 0.05) / (lo + 0.05) };
}

/** A colour from the page's tokens, `hsl(var(--primary) / 0.5)`, in the words `getComputedStyle` gives it. */
export function cssColour(css: string): string {
  const probe = document.createElement('div');
  probe.style.backgroundColor = css;
  document.body.append(probe);
  const computed = getComputedStyle(probe).backgroundColor;
  probe.remove();
  return computed;
}

/** A colour from the page's tokens, `hsl(var(--primary))`, as its bytes. */
export const computedColour = (css: string): Rgb => rgb(cssColour(css));

/** A colour's hue, in degrees. */
export function hue([r, g, b]: Rgb): number {
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

/** A colour's lightness, from 0 to 1. */
export const lightness = (colour: Rgb): number => (Math.max(...colour) + Math.min(...colour)) / 2 / 255;
