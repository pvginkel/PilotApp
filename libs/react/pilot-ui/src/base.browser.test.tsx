/** Plain text, as a page has it with no class: a link, code, a key, and the ring of what the keyboard has. */

import { expect, test } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { cssColour } from './testing/colours';

const styleOf = (element: Element) => getComputedStyle(element);

test('the body is at the scale’s base, its line 1.6 of it', async () => {
  const { fontSize, lineHeight, fontFeatureSettings } = styleOf(document.body);
  expect({ fontSize, lineHeight, fontFeatureSettings }).toEqual({ fontSize: '15px', lineHeight: '24px', fontFeatureSettings: '"calt", "rlig"' });
});

for (const theme of ['light', 'dark'] as const) {
  test(`a link has the ${theme} theme’s colour, and is underlined under the mouse alone`, async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const link = (await render(<a href="#camp">The camp</a>)).getByRole('link');
    await expect.element(link).toHaveStyle({ textDecorationLine: 'none', color: cssColour('hsl(var(--link))') });
    await link.hover();
    await expect.element(link).toHaveStyle({ textDecorationLine: 'underline' });
  });

  test(`code, its block and a key are in mono, on the ${theme} theme’s grounds, a key with its edge`, async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const screen = await render(
      <>
        <code>make camp</code>
        <pre>
          <code>make fire</code>
        </pre>
        <kbd>K</kbd>
      </>,
    );
    const [code, block, inBlock, key] = ['code', 'pre', 'pre > code', 'kbd'].map((each) => styleOf(screen.css(each).elements()[0]));
    const muted = cssColour('hsl(var(--muted))');
    for (const each of [code, block, inBlock, key]) expect(each.fontFamily).toMatch(/^ui-monospace/);
    expect([code.fontSize, block.fontSize, key.fontSize]).toEqual(['12.9px', '13px', '11px']);
    expect([code.backgroundColor, block.backgroundColor, inBlock.backgroundColor]).toEqual([muted, muted, 'rgba(0, 0, 0, 0)']);
    expect([key.borderTopWidth, key.borderRightWidth, key.borderBottomWidth, key.borderLeftWidth]).toEqual(['1px', '2px', '2px', '1px']);
    expect(key.borderBottomColor).toBe(cssColour('hsl(var(--border))'));
  });
}

test('what has the keyboard’s focus has a ring of 2px, and what the mouse pressed has none', async () => {
  const link = (await render(<a href="#camp">The camp</a>)).getByRole('link');
  await userEvent.tab();
  await expect.element(link).toHaveFocus();
  await expect.element(link).toHaveStyle({ outlineStyle: 'solid', outlineWidth: '2px', outlineOffset: '2px', outlineColor: cssColour('hsl(var(--ring))') });
  (document.activeElement as HTMLElement).blur();
  await link.click();
  await expect.element(link).toHaveFocus();
  await expect.element(link).toHaveStyle({ outlineStyle: 'none' });
  history.replaceState(null, '', location.pathname + location.search);
});
