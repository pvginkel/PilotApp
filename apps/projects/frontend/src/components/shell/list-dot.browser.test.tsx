/**
 * The amber dot on the way back to the list (F98.7), while a tile has its badge tinted: on a phone's
 * arrow to the home, at its icon's corner, and at the narrow width on the button that slides the list in.
 * When a badge is tinted is src/hooks/use-projects.test.ts's; that the dot comes and goes live, on
 * each arrow and on the button, tests/shell/amber-dot.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { DrawerButton } from '@/components/shell/drawer';
import { HomeArrow } from '@/components/shell/home-button';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

const drawer = { open: false, toggle: () => undefined };

for (const { what, name, dot, size, drawn } of [
  {
    what: 'a phone’s arrow to the home',
    name: 'All projects',
    dot: 'shell.home-button.dot',
    size: [390, 844],
    drawn: (tinted: boolean) => <HomeArrow tinted={tinted} onHome={() => undefined} />,
  },
  {
    what: 'the button for the list',
    name: 'Projects',
    dot: 'shell.drawer-toggle.dot',
    size: [1000, 800],
    drawn: (tinted: boolean) => <DrawerButton drawer={drawer} tinted={tinted} />,
  },
] as const) {
  test(`The amber dot stands on ${what} while a tile’s badge is tinted, in that tint`, async () => {
    await page.viewport(size[0], size[1]);
    const screen = await mount(drawn(false));
    const mark = screen.getByRole('button', { name, exact: true }).getByTestId(dot);
    expect(mark.query()).toBeNull();
    await screen.rerender(drawn(true));
    await expect.element(mark).toBeVisible();
    expect(getComputedStyle(mark.element()).backgroundColor).toBe(cssColour('hsl(var(--urgent-text))'));
    await screen.rerender(drawn(false));
    expect(mark.query()).toBeNull();
  });
}

test('The amber dot stands on the corner of the arrow’s icon, inside the button', async () => {
  await page.viewport(390, 844);
  const screen = await mount(<HomeArrow tinted onHome={() => undefined} />);
  const button = screen.getByRole('button', { name: 'All projects' });
  const [own, icon, mark] = [button, button.css('svg'), button.getByTestId('shell.home-button.dot')].map(boxOf);
  expect(mark.x).toBeGreaterThan(icon.x + icon.width / 2);
  expect(mark.y + mark.height / 2).toBeLessThan(icon.y + icon.height / 2);
  expect(mark.right).toBeLessThanOrEqual(own.right);
});
