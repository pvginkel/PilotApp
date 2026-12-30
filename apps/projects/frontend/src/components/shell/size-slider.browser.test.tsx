/**
 * The UI's size in the profile menu (src/lib/zoom.ts), a slider of five steps, 97 to 110 %: the arrows
 * and a tap on its track zoom the page at once, a drag moves its thumb alone and zooms the page once it
 * is let go, the pick kept in the browser; Esc is the shell's while it has the focus. What a reload
 * brings back is tests/shell/size.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { TopBarFrame } from '@/components/shell/top-bar';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { person } from '@/testing/people';
import { ShellKeys } from '@/testing/shell-keys';

const STEPS = [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30];

/** The page's zoom, which the browser keeps to six digits and `--zoom` whole. */
function zoom(): number {
  const { style } = document.documentElement;
  const property = Number(style.getPropertyValue('--zoom'));
  expect(Number(style.zoom)).toBeCloseTo(property, 5);
  return property;
}

const kept = () => (JSON.parse(localStorage.getItem('pilot') ?? '{}') as { size?: number }).size ?? null;

/** Where the slider's thumb stands at a step, in the window: 8 px in at each end of its 112. */
function stepPoint(slider: Locator, step: number) {
  const { x, y, width, height } = boxOf(slider);
  return { x: x + (width * (8 + 24 * step)) / 112, y: y + height / 2 };
}

/** The profile menu open in the top bar. */
async function opened() {
  const screen = await mount(
    <>
      <ShellKeys />
      <TopBarFrame
        conditions={[]}
        onOverrule={() => Promise.reject(new Error('An overrule was made'))}
        menu={<AvatarMenu self={person()} onProfile={() => undefined} onSignOut={() => undefined} />}
      />
    </>,
  );
  await screen.getByTestId('app-shell.topbar.user').click();
  const size = screen.getByRole('slider', { name: 'Size' });
  return {
    menu: screen.getByTestId('app-shell.topbar.user.dropdown'),
    size,
    /** The step its thumb stands at, from 0, and how it reads. */
    stands: async (step: number, reads: string) => {
      await expect.element(size).toHaveValue(String(step));
      await expect.element(size).toHaveAttribute('aria-valuetext', reads);
    },
    focus: () => (size.element() as HTMLElement).focus(),
  };
}

describe('The UI’s size in the profile menu', () => {
  test('stands at 100 % of its five steps until one is picked; the arrows and a tap zoom the page at once, the menu staying open', async () => {
    const { menu, size, stands, focus } = await opened();
    expect(zoom()).toBe(1);
    await expect.element(size).toHaveAttribute('min', '0');
    await expect.element(size).toHaveAttribute('max', '4');
    await stands(1, '100%');
    expect(kept()).toBeNull();

    focus();
    await userEvent.keyboard('{ArrowRight}');
    await stands(2, '103%');
    expect(zoom()).toBeCloseTo(STEPS[2], 6);
    expect(kept()).toBe(2);
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    await stands(0, '97%');
    expect(zoom()).toBeCloseTo(STEPS[0], 6);
    expect(kept()).toBe(0);

    await userEvent.pointer({ coords: stepPoint(size, 3), keys: '[MouseLeft]' });
    await stands(3, '107%');
    expect(zoom()).toBeCloseTo(STEPS[3], 6);
    expect(kept()).toBe(3);
    await expect.element(menu).toBeVisible();
  });

  test('moves its thumb alone under a drag, and zooms the page once it is let go', async () => {
    const { size, stands } = await opened();
    const [from, to] = [stepPoint(size, 1), stepPoint(size, 4)];
    await userEvent.pointer([
      { coords: from, keys: '[MouseLeft>]' },
      ...Array.from({ length: 8 }, (_, move) => ({ coords: { x: from.x + ((to.x - from.x) * (move + 1)) / 8, y: to.y } })),
    ]);
    await stands(4, '110%');
    expect(zoom()).toBe(1);
    expect(kept()).toBeNull();

    await userEvent.pointer('[/MouseLeft]');
    await expect.poll(zoom).toBeCloseTo(STEPS[4], 6);
    expect(kept()).toBe(4);
    await stands(4, '110%');
  });

  test('leaves Esc the shell’s while it has the focus: Esc after the arrows closes the profile menu', async () => {
    const { menu, size, stands, focus } = await opened();
    focus();
    await userEvent.keyboard('{ArrowRight}');
    await stands(2, '103%');
    await expect.element(size).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    await expect.element(menu).not.toBeInTheDocument();
    expect(zoom()).toBeCloseTo(STEPS[2], 6);
  });

  test('stands at 107 % on a phone until a step is picked, which stands off a phone and back on one', async () => {
    await page.viewport(390, 844);
    const { stands, focus } = await opened();
    await stands(3, '107%');
    focus();
    await userEvent.keyboard('{ArrowLeft}');
    await stands(2, '103%');
    expect(kept()).toBe(2);
    await page.viewport(1280, 800);
    expect(zoom()).toBeCloseTo(STEPS[2], 6);
    await page.viewport(390, 844);
    expect(zoom()).toBeCloseTo(STEPS[2], 6);
  });
});
