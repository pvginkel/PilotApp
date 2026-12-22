/** Colours as the browser computes them, WCAG's contrast between them, and a colour's hue and lightness. */

import type { Locator, Page } from '@playwright/test';

interface Colours {
  /** The text's colour and the element's own background, as sRGB bytes. */
  text: [number, number, number];
  background: [number, number, number];
  /** WCAG 2's contrast ratio of the text against the background. */
  ratio: number;
}

/** An element's text against its own, opaque, background. */
export async function coloursOf(locator: Locator): Promise<Colours> {
  return locator.evaluate((element) => {
    const probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!;
    // The browser's own parser: any colour syntax, painted and read back as sRGB bytes.
    const rgb = (colour: string): [number, number, number] => {
      probe.clearRect(0, 0, 1, 1);
      probe.fillStyle = colour;
      probe.fillRect(0, 0, 1, 1);
      const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
      return [r, g, b];
    };
    const luminance = ([r, g, b]: [number, number, number]) => {
      const linear = (c: number) => {
        const s = c / 255;
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
    };
    const style = getComputedStyle(element);
    const text = rgb(style.color);
    const background = rgb(style.backgroundColor);
    const [hi, lo] = [luminance(text), luminance(background)].sort((a, b) => b - a);
    return { text, background, ratio: (hi + 0.05) / (lo + 0.05) };
  });
}

/** An element's text against the first opaque background at or above it: one drawn with none of its own. */
export async function coloursOver(locator: Locator): Promise<Colours> {
  return locator.evaluate((element) => {
    const probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!;
    const rgba = (colour: string): [number, number, number, number] => {
      probe.clearRect(0, 0, 1, 1);
      probe.fillStyle = colour;
      probe.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = probe.getImageData(0, 0, 1, 1).data;
      return [r, g, b, a];
    };
    const luminance = ([r, g, b]: [number, number, number]) => {
      const linear = (c: number) => {
        const s = c / 255;
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
    };
    const [r, g, b] = rgba(getComputedStyle(element).color);
    const text: [number, number, number] = [r, g, b];
    let under: Element | null = element;
    let background: [number, number, number] = [255, 255, 255];
    while (under !== null) {
      const [br, bg, bb, alpha] = rgba(getComputedStyle(under).backgroundColor);
      if (alpha === 255) {
        background = [br, bg, bb];
        break;
      }
      under = under.parentElement;
    }
    const [hi, lo] = [luminance(text), luminance(background)].sort((x, y) => y - x);
    return { text, background, ratio: (hi + 0.05) / (lo + 0.05) };
  });
}

/** A colour's hue, in degrees. */
export function hue([r, g, b]: [number, number, number]): number {
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

/** A colour as the browser computes it, from the page's tokens: `hsl(var(--primary))`. */
export function cssColour(page: Page, colour: string): Promise<string> {
  return page.evaluate((css) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = css;
    document.body.append(probe);
    const computed = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return computed;
  }, colour);
}

/** A colour's lightness, from 0 to 1. */
export function lightness(colour: [number, number, number]): number {
  return (Math.max(...colour) + Math.min(...colour)) / 2 / 255;
}
