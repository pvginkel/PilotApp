/** The buttons' classes, in both themes: their edge, their sizes, their looks at rest, under the mouse and while they ask, and one that takes no press. */

import { describe, expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { boxOf } from './testing/boxes';
import { coloursOf, cssColour } from './testing/colours';

/** Each look: its ground at rest and under the mouse, and whether that ground is its own, on which its words stand. */
const LOOKS = [
  { look: 'btn', rest: '--background', over: '--accent' },
  { look: 'btn btn-primary', rest: '--primary-strong', over: '--primary-edge' },
  { look: 'btn btn-soft', rest: '--primary-muted', over: '--primary-muted-strong' },
  { look: 'btn btn-danger', rest: '--background', over: '--destructive) / 0.1' },
  { look: 'btn btn-ghost', rest: null, over: '--accent' },
] as const;

const ground = (token: string | null) => cssColour(token === null ? 'transparent' : token.includes(')') ? `hsl(var(${token})` : `hsl(var(${token}))`);

describe.each(['light', 'dark'] as const)('In the %s theme', (theme) => {
  test.each(LOOKS)('$look has its ground at rest, another under the mouse and while it asks, and none of that where it takes no press', async ({ look, rest, over }) => {
    await commands.emulateMedia({ colorScheme: theme });
    const screen = await render(
      <>
        <button type="button" className={look}>Pitch</button>
        <button type="button" className={`${look} asking`}>Ask</button>
        <button type="button" className={look} disabled>Wait</button>
      </>,
    );
    const [pitch, ask, wait] = ['Pitch', 'Ask', 'Wait'].map((name) => screen.getByRole('button', { name }));
    await expect.element(pitch).toHaveStyle({ backgroundColor: ground(rest), cursor: 'pointer' });
    await expect.element(ask).toHaveStyle({ backgroundColor: ground(over) });
    if (rest !== null) expect(coloursOf(pitch.element()).ratio).toBeGreaterThanOrEqual(4.5);
    await pitch.hover();
    await expect.element(pitch).toHaveStyle({ backgroundColor: ground(over) });
    await wait.hover({ force: true });
    await expect.element(wait).toHaveStyle({ backgroundColor: ground(rest), opacity: '0.45', cursor: 'default' });
  });

  test('a soft button that is on has the primary’s ground, white text on it', async () => {
    await commands.emulateMedia({ colorScheme: theme });
    const on = (await render(<button type="button" className="btn btn-soft on">Pitched</button>)).getByRole('button');
    await expect.element(on).toHaveStyle({ backgroundColor: ground('--primary-strong'), color: 'rgb(255, 255, 255)' });
  });
});

test('a button is 34px high, a small one 28px and one of an icon as wide as it is high, each with a key’s edge', async () => {
  const screen = await render(
    <>
      <button type="button" className="btn">Pitch</button>
      <button type="button" className="btn btn-sm">Strike</button>
      <button type="button" className="btn btn-sm btn-icon" aria-label="Map">
        <svg className="icon" />
      </button>
      <a className="btn" href="#camp">Go</a>
    </>,
  );
  const buttons = screen.css('.btn');
  expect(buttons.all().map((each) => boxOf(each).height)).toEqual([34, 28, 28, 34]);
  expect(boxOf(buttons.nth(2)).width).toBe(28);
  for (const each of buttons.elements()) {
    const { borderTopWidth, borderRightWidth, borderBottomWidth, borderLeftWidth } = getComputedStyle(each);
    expect([borderTopWidth, borderRightWidth, borderBottomWidth, borderLeftWidth]).toEqual(['1px', '2px', '2px', '1px']);
  }
  // A link drawn as one stays plain under the mouse.
  await buttons.nth(3).hover();
  await expect.element(buttons.nth(3)).toHaveStyle({ textDecorationLine: 'none' });
});

test('one that writes shows that it goes on, on its spinner', async () => {
  const screen = await render(
    <button type="button" className="btn" disabled>
      <svg className="icon spinner" />
      Pitch
    </button>,
  );
  await expect.element(screen.getByRole('button')).toHaveStyle({ cursor: 'progress' });
});

test('one that reads as a link has its colour, and no underline under the mouse', async () => {
  const more = (await render(<button type="button" className="link">Show more</button>)).getByRole('button');
  await more.hover();
  await expect.element(more).toHaveStyle({ color: cssColour('hsl(var(--link))'), textDecorationLine: 'none', borderTopWidth: '0px', cursor: 'pointer' });
});
