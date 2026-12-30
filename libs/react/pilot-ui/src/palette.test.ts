/** The two themes' colours, and Tailwind's names for them, as the stylesheets have them. */

import { readFileSync } from 'node:fs';
import { expect, test } from 'vitest';

const sheet = (name: string) => readFileSync(new URL(name, import.meta.url), 'utf8');

/** The names that a theme's block of palette.css sets. */
function coloursOf(theme: 'light' | 'dark'): string[] {
  const block = sheet('palette.css').split(`:root[data-theme="${theme}"] {`)[1].split('\n}')[0];
  return [...block.matchAll(/^ {2}([\w-]+):/gm)].map(([, name]) => name);
}

test('each theme sets every colour that the other does, and its scheme, each once', () => {
  const [light, dark] = [coloursOf('light'), coloursOf('dark')];
  expect(light).toContain('--background');
  expect(light).toContain('color-scheme');
  expect(new Set(light).size).toBe(light.length);
  expect(dark.sort()).toEqual(light.sort());
});

test('each of Tailwind’s names is that of the palette’s colour', () => {
  const names = [...sheet('theme.css').matchAll(/--color-([\w-]+): (.+);/g)];
  expect(names.length).toBeGreaterThan(30);
  for (const [, name, value] of names) expect(value).toBe(`hsl(var(--${name}))`);
  expect(coloursOf('light')).toEqual(expect.arrayContaining(names.map(([, name]) => `--${name}`)));
});
