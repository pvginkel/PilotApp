/**
 * The frame off a phone (F98.1, F111): the top bar over the side column, which stands beside the
 * centre; at the narrow width (F98.2) the side column a drawer over the centre, opened from the top
 * bar's toggle, its first part, under the bar and behind its scrim, with no rule at its edge, the page
 * behind it darkening as far as it has come in, 30% black in the light theme and 80% in the dark; under
 * reduced motion it comes and goes at once. Which widths are the narrow one is
 * src/hooks/use-narrow.browser.test.tsx's; that the app draws the frame by them, and that switching
 * projects closes the drawer, tests/shell/layout.spec.ts's.
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { commands, page, type Locator } from 'vitest/browser';
import { DeskBody } from '@/components/shell/desk-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import { usePageListWidth } from '@/hooks/use-list-width';
import { useNarrow } from '@/hooks/use-narrow';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

/** How far out the closed drawer stands: its 300px and a twentieth, for its shadow. */
const OUT = -1.05 * 300;

/** The frame, its list a word, the drawer open or closed as its own presses leave it. */
function Frame() {
  const narrow = useNarrow();
  const [open, setOpen] = useState(false);
  usePageListWidth();
  const drawer = narrow ? { open, toggle: () => setOpen(!open), close: () => setOpen(false) } : null;
  return (
    <WindowFrame>
      <div className="screen-stack">
        <WholeTopBar drawer={drawer} />
        <DeskBody away={false} drawer={drawer} list={<p>Camping</p>}>
          <p>The timeline</p>
        </DeskBody>
      </div>
    </WindowFrame>
  );
}

/** The frame in a window of this size, by its parts. */
async function frame(width: number, height: number) {
  await page.viewport(width, height);
  const screen = await mount(<Frame />);
  return {
    bar: screen.getByTestId('app-shell.topbar'),
    toggle: screen.getByTestId('shell.drawer-toggle'),
    brand: screen.css('.brand'),
    app: screen.getByTestId('shell.app'),
    side: screen.getByTestId('shell.side'),
    scrim: screen.getByTestId('shell.scrim'),
    centre: screen.getByTestId('shell.centre'),
  };
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());

/**
 * Presses `button` and reads the drawer and its scrim as the frame changes, before the page paints:
 * where it moves, where it starts.
 */
function pressAndRead({ app, side, scrim }: Awaited<ReturnType<typeof frame>>, button: Locator) {
  return new Promise<{ x: number; darkening: string }>((resolve) => {
    const observer = new MutationObserver(() => {
      observer.disconnect();
      resolve({ x: boxOf(side).x, darkening: styleOf(scrim).opacity });
    });
    observer.observe(app.element(), { attributeFilter: ['data-drawer'] });
    (button.element() as HTMLElement).click();
  });
}

describe('The frame off a phone', () => {
  test('stands the top bar over the side column beside the centre, with no drawer', async () => {
    const { bar, toggle, side, scrim, centre } = await frame(1280, 720);
    await expect.element(bar).toBeVisible();
    await expect.element(side).toBeVisible();
    expect(toggle.query()).toBeNull();
    expect(scrim.query()).toBeNull();
    const [top, column, middle] = [bar, side, centre].map(boxOf);
    // The lists' width until set (F175.7).
    expect(column.width).toBe(300);
    expect(column.y).toBe(top.bottom);
    expect(middle.x).toBeGreaterThanOrEqual(column.right);
  });
});

describe('The frame at the narrow width', () => {
  test('stands the top bar over the centre, the drawer’s toggle its first part in the bar’s white, the drawer out of sight', async () => {
    const { bar, toggle, brand, side, scrim, centre } = await frame(1100, 800);
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();
    await expect.element(toggle).toBeVisible();
    await expect.element(toggle).toHaveAccessibleName('Projects');
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(styleOf(toggle).color).toBe('rgb(255, 255, 255)');
    expect(bar.element().querySelector('button, a[href], input, select, [tabindex]')).toBe(toggle.element());
    const [top, own, name, middle] = [bar, toggle, brand, centre].map(boxOf);
    expect(own.width).toBe(36);
    // Its icon on the bar's padding.
    expect(own.x + 8).toBeCloseTo(20, 0);
    expect(own.right).toBeLessThanOrEqual(name.x);
    expect(middle).toMatchObject({ x: 0, y: top.bottom, width: 1100 });
  });

  test('opens the drawer from the toggle, under the top bar and behind its scrim; the toggle, which the drawer never covers, closes it, and so does a press on the scrim', async () => {
    const { bar, toggle, side, scrim } = await frame(1100, 800);
    await toggle.click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(() => boxOf(side).x).toBe(0);
    expect(boxOf(side)).toMatchObject({ y: boxOf(bar).bottom, width: 300 });
    await expect.element(side).toBeVisible();
    await expect.element(scrim).toBeVisible();
    expect(styleOf(scrim).opacity).toBe('1');
    // The top bar lies over the drawer: its toggle takes the press that closes it.
    const { x, y, width, height } = boxOf(toggle);
    expect(toggle.element().contains(document.elementFromPoint(x + width / 2, y + height / 2))).toBe(true);
    await toggle.click();
    await expect.element(side).not.toBeVisible();

    await toggle.click();
    await expect.element(side).toBeVisible();
    // Beside the drawer, which covers the scrim's left 300px.
    await scrim.click({ position: { x: 350, y: 300 } });
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
  });

  test('ends at 1200 px, where the side column stands again, and starts at 744 px', async () => {
    const { toggle, side, scrim } = await frame(1100, 800);
    await expect.element(toggle).toBeVisible();
    await page.viewport(1200, 800);
    await expect.element(toggle).not.toBeInTheDocument();
    expect(scrim.query()).toBeNull();
    await expect.element(side).toBeVisible();
    expect(boxOf(side).width).toBe(300);
    await page.viewport(744, 800);
    await expect.element(toggle).toBeVisible();
    await expect.element(side).not.toBeVisible();
  });

  test('stands the drawer on the list’s tint with no rule at its edge, the page behind it darkening as far as it has come', async () => {
    const { app, toggle, side, scrim } = await frame(1100, 800);
    await toggle.click();
    await expect.element(side).toBeVisible();
    await expect.element(scrim).toBeVisible();
    expect(styleOf(scrim).opacity).toBe('1');
    expect(styleOf(side).borderRightWidth).toBe('0px');
    for (const [colorScheme, darkness] of [
      ['light', 'rgba(0, 0, 0, 0.3)'],
      ['dark', 'rgba(0, 0, 0, 0.8)'],
    ] as const) {
      await commands.emulateMedia({ colorScheme });
      await expect.element(document.documentElement).toHaveAttribute('data-theme', colorScheme);
      expect(styleOf(side).backgroundColor).toBe(cssColour('hsl(var(--side))'));
      expect(styleOf(scrim).backgroundColor).toBe(darkness);
    }

    // Halfway in, the page half as dark.
    const own = app.element() as HTMLElement;
    own.style.transition = 'none';
    own.style.setProperty('--drawer', '0.5');
    expect(boxOf(side).x).toBeCloseTo(0.5 * OUT, 1);
    expect(styleOf(scrim).opacity).toBe('0.5');
  });

  test('slides the drawer in and out as the page darkens and lightens, and under reduced motion opens and closes it at once', async () => {
    const drawn = await frame(1100, 800);
    const { toggle, side, scrim } = drawn;
    await commands.emulateMedia({ reducedMotion: 'no-preference' });

    // It starts where it was, and moves.
    const opening = await pressAndRead(drawn, toggle);
    expect(opening.x).toBeCloseTo(OUT, 0);
    expect(opening.darkening).toBe('0');
    await expect.poll(() => boxOf(side).x).toBe(0);
    await expect.poll(() => styleOf(scrim).opacity).toBe('1');
    expect(await pressAndRead(drawn, scrim)).toEqual({ x: 0, darkening: '1' });
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();

    await commands.emulateMedia({ reducedMotion: 'reduce' });
    expect(await pressAndRead(drawn, toggle)).toEqual({ x: 0, darkening: '1' });
    await expect.element(side).toBeVisible();
    const closed = await pressAndRead(drawn, scrim);
    expect(closed.x).toBeCloseTo(OUT, 0);
    expect(closed.darkening).toBe('0');
    expect(styleOf(side).visibility).toBe('hidden');
  });
});
